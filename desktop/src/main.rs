#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;
mod native;
mod tray;
mod updates;
use tauri::{Manager, WebviewUrl, WebviewWindowBuilder};

static STOPPING: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

fn smoke() -> bool {
    std::env::args_os().any(|arg| arg == "--desktop-smoke")
}

fn show(app: &tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_single_instance::init(|app, _, _| show(app)))
        .plugin(tauri_plugin_autostart::Builder::new().build())
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .setup(|app| {
            if smoke() {
                if let Ok(expected) = std::env::var("AGENTFORGE_SMOKE_VERSION") {
                    if app.package_info().version.to_string() != expected {
                        return Err("Unexpected installed desktop version".into());
                    }
                }
            }
            tray::install(app.handle())?;
            let url = backend::start(app.handle())?;
            let origin = url.origin();
            let handle = app.handle().clone();
            let mut builder = WebviewWindowBuilder::new(app, "main", WebviewUrl::External(url));
            if smoke() {
                builder = builder.visible(false).initialization_script(
                    r#"
                    window.addEventListener('load', async () => {
                      const r = await fetch('/api/v1/monitoring/summary');
                      if (r.ok && typeof (await r.json()).active_runs === 'number'
                          && document.documentElement.dataset.palette === 'patina') {
                        // AuthGate resolves asynchronously after window load.
                        let mark;
                        for (let i = 0; i < 200; i++) {
                          mark = document.querySelector('.brand__wordmark');
                          if (mark) break;
                          await new Promise(resolve => setTimeout(resolve, 100));
                        }
                        if (!mark) return;
                        await mark.decode();
                        const dark = new Image();
                        dark.src = '/brand/dark.svg';
                        await dark.decode();
                        // Exercise the installed WebView and packaged font, including offline upgrades.
                        const probe = document.createElement('textarea');
                        probe.dir = 'auto';
                        probe.value = '🌱 ۱۲۳، می‌خواهم سَلام';
                        document.body.appendChild(probe);
                        const style = getComputedStyle(probe);
                        if (style.direction !== 'rtl' || !style.fontFamily.includes('Vazir')) return;
                        for (const weight of [400, 700]) {
                          const faces = await document.fonts.load(weight + ' 16px Vazir', probe.value);
                          if (!faces.length || faces.some(face => face.status !== 'loaded')) return;
                        }
                        probe.value = 'English متن';
                        if (getComputedStyle(probe).direction !== 'ltr') return;
                        probe.remove();
                        location.assign('/desktop/ready');
                      }
                    });
                "#,
                );
                let timeout = app.handle().clone();
                std::thread::spawn(move || {
                    std::thread::sleep(std::time::Duration::from_secs(60));
                    timeout.exit(2);
                });
            }
            let window = builder
                .initialization_script("window.agentForgeNative = true")
                .on_navigation(move |next| {
                    if next.origin() != origin {
                        return false;
                    }
                    match next.path() {
                        "/desktop/ready" if smoke() => {
                            handle.exit(0);
                            false
                        }
                        "/desktop/pick" => {
                            native::pick(&handle);
                            false
                        }
                        "/desktop/export" => {
                            native::export(&handle);
                            false
                        }
                        _ => true,
                    }
                })
                .title("AgentForge")
                .inner_size(1280.0, 840.0)
                .min_inner_size(800.0, 560.0)
                .build()?;
            let target = window.clone();
            window.on_window_event(move |event| {
                if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                    api.prevent_close();
                    let _ = target.hide();
                }
            });
            if !smoke() {
                updates::check(app.handle());
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("AgentForge Desktop failed to start")
        .run(|app, event| {
            if matches!(event, tauri::RunEvent::Exit) {
                STOPPING.store(true, std::sync::atomic::Ordering::SeqCst);
                if let Some(server) = app.try_state::<backend::Backend>() {
                    server.stop();
                }
            }
        });
}
