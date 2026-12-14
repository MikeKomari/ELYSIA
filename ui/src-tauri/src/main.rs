//! ELYSIA desktop app (ADR 0006, ADR 0023): one window that is either a small floating orb or the
//! full-screen HUD, a tray icon, optional start at Windows sign-in, and the Python core as a child process.
//!
//! Security: the page is served by the core on 127.0.0.1 and may call exactly one command
//! (`set_window_mode`) plus window dragging (capabilities/main.json). No file, shell or network access.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod core;

use std::sync::Mutex;
use std::time::Duration;

use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, PhysicalPosition, PhysicalSize, WebviewWindow};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};

const ORB: u32 = 260; // orb window size, logical px
const START_TIMEOUT: Duration = Duration::from_secs(90); // first start loads Whisper and the brain

struct CoreState(Mutex<Option<core::Core>>);

fn main_window(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window("main")
}

/// Orb: small, frameless, always on top, bottom-right of the screen. HUD: covers the screen.
fn apply_mode(win: &WebviewWindow, mode: &str) -> tauri::Result<()> {
    let monitor = win.current_monitor()?.or(win.primary_monitor()?);
    let Some(m) = monitor else { return Ok(()) };
    let scale = m.scale_factor();
    let (pos, size) = (m.position(), m.size());
    match mode {
        "hud" => {
            win.set_always_on_top(false)?;
            win.set_skip_taskbar(false)?;
            win.set_position(PhysicalPosition::new(pos.x, pos.y))?;
            win.set_size(PhysicalSize::new(size.width, size.height))?;
        }
        _ => {
            let orb = (ORB as f64 * scale) as u32;
            let margin = (24.0 * scale) as i32;
            win.set_size(PhysicalSize::new(orb, orb))?;
            win.set_position(PhysicalPosition::new(
                pos.x + size.width as i32 - orb as i32 - margin,
                pos.y + size.height as i32 - orb as i32 - margin * 3, // clear of the taskbar
            ))?;
            win.set_skip_taskbar(true)?;
            win.set_always_on_top(true)?;
        }
    }
    win.show()?;
    Ok(())
}

/// Called by the page when its display mode changes (F key, double-click, or the core's `mode` message).
#[tauri::command]
fn set_window_mode(window: WebviewWindow, mode: String) -> Result<(), String> {
    if mode != "hud" && mode != "compact" {
        return Err("mode must be hud or compact".into());
    }
    apply_mode(&window, &mode).map_err(|e| e.to_string())
}

/// Tell the page to switch mode; it then calls set_window_mode back, so both stay in step.
/// Call one of the page's fixed tray hooks (names are constants here, never user input).
fn page_call(app: &AppHandle, hook: &'static str) {
    if let Some(win) = main_window(app) {
        let _ = win.eval(format!("window.{hook} && window.{hook}()"));
    }
}

fn ask_page_mode(app: &AppHandle, mode: &str) {
    if let Some(win) = main_window(app) {
        let _ = win.show();
        let _ = win.set_focus();
        let js = format!("window.elysiaSetMode && window.elysiaSetMode({:?})", mode);
        if win.eval(&js).is_err() {
            let _ = apply_mode(&win, mode);
        }
    }
}

fn splash(app: &AppHandle, text: &str, error: bool) {
    if let Some(win) = main_window(app) {
        let _ = win.eval(format!("window.elysiaSplash && window.elysiaSplash({:?}, {})", text, error));
        let _ = win.show();
    }
}

/// Start the core off the UI thread, then point the window at its page.
fn start_core(app: AppHandle) {
    std::thread::spawn(move || {
        splash(&app, "", false);
        match core::Core::start(START_TIMEOUT) {
            Ok((c, url)) => {
                *app.state::<CoreState>().0.lock().unwrap() = Some(c);
                if let (Some(win), Ok(parsed)) = (main_window(&app), url.parse()) {
                    let _ = win.navigate(parsed);
                }
                watch_core(app);
            }
            Err(e) => splash(&app, &e.to_string(), true),
        }
    });
}

/// If the core dies, show it and restart it (at most 3 times in a row).
fn watch_core(app: AppHandle) {
    std::thread::spawn(move || {
        let mut restarts = 0;
        loop {
            std::thread::sleep(Duration::from_secs(2));
            let state = app.state::<CoreState>();
            let mut guard = state.0.lock().unwrap();
            let alive = match guard.as_mut() {
                Some(c) => c.running(),
                None => return, // quitting
            };
            if alive {
                continue;
            }
            *guard = None;
            drop(guard);
            if restarts >= 3 {
                splash(&app, "The core keeps stopping. See the log in %LOCALAPPDATA%\\ELYSIA\\logs, then restart ELYSIA.", true);
                return;
            }
            restarts += 1;
            if let Some(win) = main_window(&app) {
                let _ = win.navigate("tauri://localhost".parse().unwrap()); // back to the splash page
            }
            std::thread::sleep(Duration::from_secs(1 << restarts));
            start_core(app.clone());
            return; // the new start runs its own watcher
        }
    });
}

fn stop_core(app: &AppHandle) {
    if let Some(c) = app.state::<CoreState>().0.lock().unwrap().take() {
        c.stop(Duration::from_secs(4));
    }
}

fn tray(app: &AppHandle) -> tauri::Result<()> {
    let hud = MenuItem::with_id(app, "hud", "Open HUD", true, None::<&str>)?;
    let orb = MenuItem::with_id(app, "orb", "Compact orb", true, None::<&str>)?;
    let hide = MenuItem::with_id(app, "hide", "Hide", true, None::<&str>)?;
    let mic = MenuItem::with_id(app, "mic", "Mute / unmute mic", true, None::<&str>)?;
    let cam = MenuItem::with_id(app, "camera", "Camera on / off", true, None::<&str>)?;
    let autostart_on = app.autolaunch().is_enabled().unwrap_or(false);
    let autostart = CheckMenuItem::with_id(app, "autostart", "Start at sign-in", true, autostart_on, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit ELYSIA", true, None::<&str>)?;
    let sep = PredefinedMenuItem::separator(app)?;
    let menu = Menu::with_items(app, &[&hud, &orb, &hide, &sep, &mic, &cam, &sep, &autostart, &sep, &quit])?;
    let autostart_item = autostart.clone();
    TrayIconBuilder::with_id("elysia")
        .icon(app.default_window_icon().cloned().expect("app icon"))
        .tooltip("ELYSIA")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(move |app, event| match event.id().as_ref() {
            "hud" => ask_page_mode(app, "hud"),
            "orb" => ask_page_mode(app, "compact"),
            // the page owns the switches: it asks the core, which saves them and shows the badge
            "mic" => page_call(app, "elysiaToggleMic"),
            "camera" => page_call(app, "elysiaToggleCamera"),
            "hide" => {
                if let Some(w) = main_window(app) {
                    let _ = w.hide();
                }
            }
            "autostart" => {
                let al = app.autolaunch();
                let on = al.is_enabled().unwrap_or(false);
                let _ = if on { al.disable() } else { al.enable() };
                let _ = autostart_item.set_checked(al.is_enabled().unwrap_or(false));
            }
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = event {
                let app = tray.app_handle();
                if let Some(w) = main_window(app) {
                    if w.is_visible().unwrap_or(false) {
                        let _ = w.hide();
                    } else {
                        let _ = w.show();
                        let _ = w.set_focus();
                    }
                }
            }
        })
        .build(app)?;
    Ok(())
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            // a second launch just brings the running ELYSIA forward
            if let Some(w) = main_window(app) {
                let _ = w.show();
                let _ = w.set_focus();
            }
        }))
        .plugin(tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, None))
        .manage(CoreState(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![set_window_mode])
        .setup(|app| {
            tray(app.handle())?;
            if let Some(win) = main_window(app.handle()) {
                apply_mode(&win, "compact")?;
            }
            start_core(app.handle().clone());
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building ELYSIA")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                stop_core(app);
            }
        });
}
