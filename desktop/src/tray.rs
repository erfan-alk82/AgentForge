use tauri::{
    menu::{CheckMenuItem, MenuBuilder, MenuItem},
    tray::TrayIconBuilder,
    AppHandle, Manager, Wry,
};
use tauri_plugin_autostart::ManagerExt;
use tauri_plugin_notification::NotificationExt;

struct Status(MenuItem<Wry>);

pub fn install(app: &AppHandle) -> tauri::Result<()> {
    let login = CheckMenuItem::with_id(
        app,
        "login",
        "Start at login",
        true,
        app.autolaunch().is_enabled().unwrap_or(false),
        None::<&str>,
    )?;
    let status = MenuItem::new(app, "Connecting…", false, None::<&str>)?;
    let menu = MenuBuilder::new(app)
        .text("show", "Open AgentForge")
        .item(&status)
        .separator()
        .text("export", "Export database…")
        .item(&login)
        .separator()
        .text("quit", "Quit AgentForge")
        .build()?;
    app.manage(Status(status));
    TrayIconBuilder::new()
        .icon(app.default_window_icon().unwrap().clone())
        .menu(&menu)
        .tooltip("AgentForge")
        .on_menu_event(move |app, event| match event.id.as_ref() {
            "show" => crate::show(app),
            "quit" => app.exit(0),
            "export" => crate::native::export(app),
            "login" => {
                let manager = app.autolaunch();
                let result = if login.is_checked().unwrap_or(false) {
                    manager.enable()
                } else {
                    manager.disable()
                };
                if result.is_err() {
                    let _ = login.set_checked(manager.is_enabled().unwrap_or(false));
                }
            }
            _ => {}
        })
        .build(app)?;
    Ok(())
}

pub fn update(app: &AppHandle, line: &str) {
    let Some(status) = app.try_state::<Status>() else {
        return;
    };
    let Ok((active, pending, notify)) = serde_json::from_str::<(u64, u64, bool)>(line) else {
        let _ = status.0.set_text("Reconnecting…");
        return;
    };
    let _ = status
        .0
        .set_text(format!("{active} active • {pending} awaiting approval"));
    if notify {
        let _ = app
            .notification()
            .builder()
            .title("AgentForge")
            .body("A task needs your approval. Open AgentForge to review it.")
            .show();
    }
}
