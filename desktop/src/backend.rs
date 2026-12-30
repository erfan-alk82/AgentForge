use std::{
    io::{BufRead, BufReader},
    path::PathBuf,
    process::{Child, Command, Stdio},
    sync::{mpsc, Mutex},
    thread,
    time::{Duration, Instant},
};
use tauri::{AppHandle, Manager, Url};

pub struct Backend(pub Mutex<Child>);

impl Backend {
    pub fn stop(&self) {
        let mut child = self.0.lock().unwrap();
        child.stdin.take();
        let start = Instant::now();
        while matches!(child.try_wait(), Ok(None)) {
            if start.elapsed() > Duration::from_secs(8) {
                let _ = child.kill();
                let _ = child.wait();
                break;
            }
            thread::sleep(Duration::from_millis(50));
        }
    }
}

impl Drop for Backend {
    fn drop(&mut self) {
        self.stop();
    }
}

pub fn command(app: &AppHandle) -> Result<(Command, PathBuf), Box<dyn std::error::Error>> {
    let root = if cfg!(debug_assertions) {
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
    } else {
        app.path().resource_dir()?
    };
    let data = if crate::smoke() {
        let profile = if std::env::var_os("AGENTFORGE_SMOKE_REINSTALL").is_some() {
            "reinstall".to_string()
        } else {
            std::process::id().to_string()
        };
        std::env::temp_dir()
            .join("agentforge-desktop-ci")
            .join(profile)
    } else {
        app.path().app_data_dir()?.join("data")
    };
    std::fs::create_dir_all(&data)?;
    let python = if cfg!(windows) {
        "python.exe"
    } else {
        "bin/python3"
    };
    let mut cmd = Command::new(root.join("payload/runtime").join(python));
    for (name, _) in std::env::vars_os() {
        let key = name.to_string_lossy().to_ascii_uppercase();
        if key.starts_with("AGENTFORGE_") && key != "AGENTFORGE_WORKSPACE_ROOTS" {
            cmd.env_remove(name);
        }
    }
    cmd.current_dir(&data)
        .env("AGENTFORGE_DATA_DIR", data)
        .args(["-I", "-B"])
        .arg(root.join("server.py"));
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    Ok((cmd, root))
}

pub fn start(app: &AppHandle) -> Result<Url, Box<dyn std::error::Error>> {
    let (mut cmd, root) = command(app)?;
    let ui = if cfg!(debug_assertions) {
        root.join("../frontend/dist")
    } else {
        root.join("ui")
    };
    let mut child = cmd
        .arg(ui)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    let reader = BufReader::new(child.stdout.take().unwrap());
    app.manage(Backend(Mutex::new(child)));
    let (tx, rx) = mpsc::channel();
    let handle = app.clone();
    thread::spawn(move || {
        for line in reader.lines().map_while(Result::ok) {
            if let Some(ready) = line.strip_prefix("READY ") {
                let _ = tx.send(ready.to_owned());
            } else if let Some(status) = line.strip_prefix("STATUS ") {
                crate::tray::update(&handle, status);
            }
        }
        if !crate::STOPPING.load(std::sync::atomic::Ordering::SeqCst) {
            handle.exit(1);
        }
    });
    let ready = rx.recv_timeout(Duration::from_secs(90))?;
    let (port, nonce) = ready
        .split_once(' ')
        .ok_or("Malformed readiness response")?;
    let port: u16 = port.parse()?;
    Ok(Url::parse(&format!(
        "http://127.0.0.1:{port}/launch/{nonce}"
    ))?)
}
