fn main() {
    // The only app command the page may call; its permission is generated as "allow-set-window-mode".
    tauri_build::try_build(
        tauri_build::Attributes::new()
            .app_manifest(tauri_build::AppManifest::new().commands(&["set_window_mode"])),
    )
    .expect("failed to run tauri-build");
}
