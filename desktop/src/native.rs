use tauri::{AppHandle, Manager};
use tauri_plugin_dialog::DialogExt;

pub fn pick(app: &AppHandle) {
    let owner = app.clone();
    app.dialog().file().pick_folder(move |selected| {
        let Some(path) = selected.and_then(|p| p.into_path().ok()) else {
            return;
        };
        let Ok(value) = serde_json::to_string(&path) else {
            return;
        };
        if let Some(window) = owner.get_webview_window("main") {
            let _ = window.eval(format!(
                "window.dispatchEvent(new CustomEvent('desktop-folder', {{detail:{value}}}))"
            ));
        }
    });
}

pub fn export(app: &AppHandle) {
    let owner = app.clone();
    app.dialog()
        .file()
        .set_file_name("AgentForge.db")
        .save_file(move |file| {
            let Some(path) = file.and_then(|p| p.into_path().ok()) else {
                return;
            };
            std::thread::spawn(move || {
                let ok = crate::backend::command(&owner)
                    .ok()
                    .and_then(|(mut cmd, _)| cmd.arg("--backup").arg(path).status().ok())
                    .is_some_and(|status| status.success());
                let message = if ok {
                    "Database exported. Store it privately."
                } else {
                    "Export failed. Choose a new writable file."
                };
                owner.dialog().message(message).show(|_| {});
            });
        });
}
