#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;
mod native;
use tauri::{Manager, WebviewUrl, WebviewWindowBuilder};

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
        .setup(|app| {
            let url = backend::start(app.handle())?;
            let origin = url.origin();
            let handle = app.handle().clone();
            WebviewWindowBuilder::new(app, "main", WebviewUrl::External(url))
                .initialization_script("window.agentForgeNative = true")
                .on_navigation(move |next| {
                    if next.origin() != origin { return false; }
                    match next.path() {
                        "/desktop/pick" => { native::pick(&handle); false }
                        "/desktop/export" => { native::export(&handle); false }
                        _ => true,
                    }
                })
                .title("AgentForge")
                .inner_size(1280.0, 840.0)
                .min_inner_size(800.0, 560.0)
                .build()?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("AgentForge Desktop failed to start")
        .run(|app, event| {
            if matches!(event, tauri::RunEvent::Exit) {
                if let Some(server) = app.try_state::<backend::Backend>() {
                    server.stop();
                }
            }
        });
}
