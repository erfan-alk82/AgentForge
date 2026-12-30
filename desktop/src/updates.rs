use tauri::AppHandle;
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons};
use tauri_plugin_updater::UpdaterExt;

pub fn check(app: &AppHandle) {
    let Some(key) = option_env!("AGENTFORGE_UPDATE_PUBKEY").filter(|s| !s.trim().is_empty()) else {
        return;
    };
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        if let Err(err) = update(&app, key).await {
            eprintln!("Desktop update unavailable: {err}");
        }
    });
}

async fn update(
    app: &AppHandle,
    key: &str,
) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
    let endpoint = "https://github.com/erfan-alk82/AgentForge/releases/latest/download/latest.json";
    let updater = app
        .updater_builder()
        .pubkey(key.trim())
        .endpoints(vec![endpoint.parse()?])?
        .build()?;
    let Some(release) = updater.check().await? else {
        return Ok(());
    };
    let question = format!(
        "Install AgentForge {} and restart? Finish any running tasks first.",
        release.version
    );
    let dialog = app.clone();
    let accepted = tauri::async_runtime::spawn_blocking(move || {
        dialog
            .dialog()
            .message(question)
            .buttons(MessageDialogButtons::OkCancel)
            .blocking_show()
    })
    .await?;
    if accepted {
        // The plugin verifies the detached signature before invoking the installer.
        if let Err(err) = release.download_and_install(|_, _| {}, || {}).await {
            app.dialog()
                .message("Update failed. The new version was not activated.")
                .show(|_| {});
            return Err(err.into());
        }
        app.restart();
    }
    Ok(())
}
