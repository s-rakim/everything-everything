// No console window behind the app on Windows.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod engine;
mod focus;

use engine::Engine;
use serde_json::{json, Value};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Arc;
use std::time::Duration;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{
    AppHandle, LogicalSize, Manager, PhysicalPosition, RunEvent, State, WebviewUrl, WebviewWindow,
    WebviewWindowBuilder, WindowEvent,
};

const BAR: &str = "bar";
const BAR_WIDTH: f64 = 500.0;
const BAR_HEIGHT: f64 = 96.0;

type Shared = Arc<Engine>;

// --- commands the windows call ------------------------------------------------------

/// Ask the engine something and wait for its answer.
#[tauri::command]
async fn engine(engine: State<'_, Shared>, cmd: String, args: Option<Value>) -> Result<Value, String> {
    let engine = Arc::clone(&engine);
    tauri::async_runtime::spawn_blocking(move || {
        engine.request(&cmd, args.unwrap_or(Value::Null), Duration::from_secs(20))
    })
    .await
    .map_err(|e| e.to_string())?
}

/// The latest state and settings, for a window that has just opened.
#[tauri::command]
fn snapshot(engine: State<'_, Shared>) -> Value {
    json!({
        "state": engine.state.lock().unwrap().clone(),
        "settings": engine.settings.lock().unwrap().clone(),
        "version": env!("CARGO_PKG_VERSION"),
    })
}

#[tauri::command]
fn open_window(app: AppHandle, name: String) -> Result<(), String> {
    show_window(&app, &name).map_err(|e| e.to_string())
}

#[tauri::command]
fn resize_bar(app: AppHandle, width: f64, height: f64) {
    if let Some(bar) = app.get_webview_window(BAR) {
        let _ = bar.set_size(LogicalSize::new(width.clamp(200.0, 900.0), height.clamp(40.0, 600.0)));
    }
}

#[tauri::command]
fn hide_bar(app: AppHandle) {
    if let Some(bar) = app.get_webview_window(BAR) {
        let _ = bar.hide();
        report_bar(&app);
    }
}

/// Called after any click on the bar: if it somehow took focus, hand it back.
#[tauri::command]
fn give_focus_back() -> bool {
    focus::give_back()
}

#[tauri::command]
fn open_log() {
    let path = engine::log_path();
    let _ = std::fs::create_dir_all(engine::data_dir());
    let _ = std::fs::OpenOptions::new().create(true).append(true).open(&path);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let _ = std::process::Command::new("cmd")
            .args(["/c", "start", ""])
            .arg(&path)
            .creation_flags(0x0800_0000)
            .spawn();
    }
    #[cfg(target_os = "macos")]
    let _ = std::process::Command::new("open").arg(&path).spawn();
    #[cfg(all(unix, not(target_os = "macos")))]
    let _ = std::process::Command::new("xdg-open").arg(&path).spawn();
}

#[tauri::command]
fn quit(app: AppHandle) {
    app.exit(0);
}

// --- windows ------------------------------------------------------------------------

fn create_bar(app: &AppHandle) -> tauri::Result<WebviewWindow> {
    let bar = WebviewWindowBuilder::new(app, BAR, WebviewUrl::App("bar.html".into()))
        .title("VoiceType")
        .inner_size(BAR_WIDTH, BAR_HEIGHT)
        .decorations(false)
        .transparent(true)
        .shadow(false)
        .always_on_top(true)
        .visible_on_all_workspaces(true)
        .skip_taskbar(true)
        // GTK ignores set_size on fixed-size windows; Windows would add resize borders instead.
        .resizable(cfg!(target_os = "linux"))
        .focused(false)
        // Never take keyboard focus: your words go to the app you were typing in.
        .focusable(false)
        .visible(false)
        .build()?;
    place_bar(&bar);
    bar.show()?;
    Ok(bar)
}

fn place_bar(bar: &WebviewWindow) {
    if let Some((x, y)) = saved_position() {
        let fits = bar.available_monitors().unwrap_or_default().iter().any(|m| {
            let (p, s) = (m.position(), m.size());
            x >= p.x && y >= p.y && x < p.x + s.width as i32 - 40 && y < p.y + s.height as i32 - 20
        });
        if fits {
            let _ = bar.set_position(PhysicalPosition::new(x, y));
            return;
        }
    }
    if let Ok(Some(m)) = bar.primary_monitor() {
        let scale = m.scale_factor();
        let width = (BAR_WIDTH * scale) as i32;
        let x = m.position().x + (m.size().width as i32 - width) / 2;
        let y = m.position().y + (18.0 * scale) as i32;
        let _ = bar.set_position(PhysicalPosition::new(x, y));
    }
}

fn position_file() -> std::path::PathBuf {
    engine::data_dir().join("window.json")
}

fn saved_position() -> Option<(i32, i32)> {
    let raw = std::fs::read_to_string(position_file()).ok()?;
    let v: Value = serde_json::from_str(&raw).ok()?;
    Some((v.get("bar_x")?.as_i64()? as i32, v.get("bar_y")?.as_i64()? as i32))
}

static MOVES: AtomicU64 = AtomicU64::new(0);

/// Remember where you dragged the bar, once it has stopped moving.
fn save_position_soon(app: &AppHandle) {
    let n = MOVES.fetch_add(1, Ordering::SeqCst) + 1;
    let app = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(Duration::from_millis(500));
        if MOVES.load(Ordering::SeqCst) != n {
            return;
        }
        if let Some(pos) = app.get_webview_window(BAR).and_then(|b| b.outer_position().ok()) {
            let _ = std::fs::create_dir_all(engine::data_dir());
            let _ = std::fs::write(position_file(), json!({"bar_x": pos.x, "bar_y": pos.y}).to_string());
        }
    });
}

/// Tell the engine where the bar is, so clicking it doesn't count as clicking into your document.
fn report_bar(app: &AppHandle) {
    let Some(bar) = app.get_webview_window(BAR) else { return };
    let mut rects = vec![];
    if bar.is_visible().unwrap_or(false) {
        if let (Ok(p), Ok(s)) = (bar.outer_position(), bar.outer_size()) {
            rects.push(json!([p.x, p.y, s.width, s.height]));
        }
    }
    app.state::<Shared>().send("own_windows", json!({ "rects": rects }));
}

fn show_bar(app: &AppHandle) {
    if let Some(bar) = app.get_webview_window(BAR) {
        let _ = bar.show();
        report_bar(app);
    }
}

fn show_window(app: &AppHandle, name: &str) -> tauri::Result<()> {
    if name == BAR {
        show_bar(app);
        return Ok(());
    }
    if let Some(w) = app.get_webview_window(name) {
        w.show()?;
        w.unminimize()?;
        w.set_focus()?;
        return Ok(());
    }
    let (title, width, height) = match name {
        "settings" => ("VoiceType settings", 640.0, 760.0),
        "commands" => ("Things you can say", 700.0, 760.0),
        "dictionary" => ("Your dictionary", 620.0, 680.0),
        _ => return Ok(()),
    };
    WebviewWindowBuilder::new(app, name, WebviewUrl::App(format!("{name}.html").into()))
        .title(title)
        .inner_size(width, height)
        .min_inner_size(480.0, 480.0)
        .center()
        .build()?;
    Ok(())
}

// --- tray -----------------------------------------------------------------------------

fn tray_icon(state: &str) -> tauri::image::Image<'static> {
    let bytes: &'static [u8] = match state {
        "listening" => include_bytes!("../icons/tray-listening.png"),
        "paused" => include_bytes!("../icons/tray-paused.png"),
        "error" => include_bytes!("../icons/tray-error.png"),
        _ => include_bytes!("../icons/tray-idle.png"),
    };
    tauri::image::Image::from_bytes(bytes).expect("tray icon")
}

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let toggle = MenuItem::with_id(app, "toggle", "Start dictation", false, None::<&str>)?;
    let stop = MenuItem::with_id(app, "stop", "Stop", false, None::<&str>)?;
    let menu = Menu::with_items(
        app,
        &[
            &toggle,
            &stop,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "show", "Show the bar", true, None::<&str>)?,
            &MenuItem::with_id(app, "settings", "Settings…", true, None::<&str>)?,
            &MenuItem::with_id(app, "commands", "Voice commands…", true, None::<&str>)?,
            &MenuItem::with_id(app, "dictionary", "Personal dictionary…", true, None::<&str>)?,
            &MenuItem::with_id(app, "log", "Open log file", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "quit", "Quit VoiceType", true, None::<&str>)?,
        ],
    )?;
    let tray = TrayIconBuilder::with_id("main")
        .icon(tray_icon("idle"))
        .tooltip("VoiceType")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| {
            let engine = app.state::<Shared>();
            match event.id().as_ref() {
                "toggle" => {
                    let state = engine.state.lock().unwrap().get("state").and_then(Value::as_str).unwrap_or("").to_string();
                    let cmd = match state.as_str() {
                        "listening" => "pause",
                        "paused" => "resume",
                        _ => "start",
                    };
                    engine.send(cmd, Value::Null);
                }
                "stop" => engine.send("stop", Value::Null),
                "show" => show_bar(app),
                "log" => open_log(),
                "quit" => app.exit(0),
                other => {
                    let _ = show_window(app, other);
                }
            }
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = event {
                show_bar(tray.app_handle());
            }
        })
        .build(app)?;

    app.state::<Shared>().watch_state(move |msg| {
        let state = msg.get("state").and_then(Value::as_str).unwrap_or("idle");
        let (label, enabled) = match state {
            "listening" => ("Pause", true),
            "paused" => ("Resume", true),
            "loading" => ("Start dictation", false),
            "error" => ("Try again", true),
            _ => ("Start dictation", true),
        };
        let _ = toggle.set_text(label);
        let _ = toggle.set_enabled(enabled);
        let _ = stop.set_enabled(matches!(state, "listening" | "paused"));
        let _ = tray.set_icon(Some(tray_icon(state)));
        let words = match state {
            "listening" => "listening",
            "paused" => "paused",
            "loading" => "getting ready",
            "error" => "needs attention",
            _ => "ready",
        };
        let _ = tray.set_tooltip(Some(format!("VoiceType: {words}")));
    });
    Ok(())
}

fn main() {
    let speech: Shared = Arc::new(Engine::new());
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| show_bar(app)))
        .manage(Arc::clone(&speech))
        .invoke_handler(tauri::generate_handler![
            engine,
            snapshot,
            open_window,
            resize_bar,
            hide_bar,
            give_focus_back,
            open_log,
            quit
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            focus::start_tracking();
            build_tray(&handle)?;
            app.state::<Shared>().start(&handle);
            create_bar(&handle)?;
            report_bar(&handle);
            Ok(())
        })
        .on_window_event(|window, event| {
            if window.label() != BAR {
                return;
            }
            match event {
                WindowEvent::Moved(_) => {
                    save_position_soon(window.app_handle());
                    report_bar(window.app_handle());
                }
                WindowEvent::Resized(_) => report_bar(window.app_handle()),
                WindowEvent::CloseRequested { api, .. } => {
                    api.prevent_close();
                    let _ = window.hide();
                    report_bar(window.app_handle());
                }
                _ => {}
            }
        })
        .build(tauri::generate_context!())
        .expect("VoiceType couldn't start");

    app.run(move |_app, event| match event {
        // Closing the settings window mustn't quit; only Quit (exit with a code) does.
        RunEvent::ExitRequested { api, code: None, .. } => api.prevent_exit(),
        RunEvent::Exit => speech.shutdown(),
        _ => {}
    });
}
