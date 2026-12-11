//! Runs the Python speech engine (`voicetype-engine --engine`) next to the app and
//! relays between it and the windows. The engine speaks one JSON object per line:
//! replies carry the `id` of the request, everything else is an event that goes to
//! every window as `engine`.

use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::mpsc;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter};

type Waiters = HashMap<u64, mpsc::Sender<Value>>;
type StateHook = Box<dyn Fn(&Value) + Send>;

pub struct Engine {
    stdin: Mutex<Option<ChildStdin>>,
    child: Mutex<Option<Child>>,
    waiters: Arc<Mutex<Waiters>>,
    next_id: AtomicU64,
    quitting: AtomicBool,
    crashes: Mutex<Vec<Instant>>,
    /// Latest `state` and `settings` events, for windows that open later and for the tray.
    pub state: Mutex<Value>,
    pub settings: Mutex<Value>,
    on_state: Mutex<Option<StateHook>>,
}

impl Engine {
    pub fn new() -> Self {
        Engine {
            stdin: Mutex::new(None),
            child: Mutex::new(None),
            waiters: Arc::new(Mutex::new(HashMap::new())),
            next_id: AtomicU64::new(1),
            quitting: AtomicBool::new(false),
            crashes: Mutex::new(Vec::new()),
            state: Mutex::new(json!({"event": "state", "state": "loading", "busy": false, "detail": ""})),
            settings: Mutex::new(Value::Null),
            on_state: Mutex::new(None),
        }
    }

    /// Called with every state event (the tray uses it to keep its menu right).
    pub fn watch_state(&self, f: impl Fn(&Value) + Send + 'static) {
        *self.on_state.lock().unwrap() = Some(Box::new(f));
    }

    pub fn start(self: &Arc<Self>, app: &AppHandle) {
        let (program, args) = command_line();
        let mut cmd = Command::new(&program);
        cmd.args(&args)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(log_file().map(Stdio::from).unwrap_or_else(|_| Stdio::null()))
            .env("PYTHONIOENCODING", "utf-8")
            .env("PYTHONUNBUFFERED", "1");
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW: no console flashing up
        }
        match cmd.spawn() {
            Ok(mut child) => {
                let stdout = child.stdout.take().expect("piped stdout");
                *self.stdin.lock().unwrap() = child.stdin.take();
                *self.child.lock().unwrap() = Some(child);
                let me = Arc::clone(self);
                let app = app.clone();
                std::thread::spawn(move || me.read_loop(app, stdout));
            }
            Err(err) => {
                let detail = format!(
                    "Couldn't start the speech engine ({}): {err}. Reinstalling VoiceType usually fixes this.",
                    program.display()
                );
                self.publish(app, json!({"event": "state", "state": "error", "busy": false, "detail": detail}));
            }
        }
    }

    fn read_loop(self: Arc<Self>, app: AppHandle, stdout: std::process::ChildStdout) {
        for line in BufReader::new(stdout).lines() {
            let Ok(line) = line else { break };
            let Ok(msg) = serde_json::from_str::<Value>(&line) else { continue };
            if let Some(id) = msg.get("id").and_then(Value::as_u64) {
                if let Some(tx) = self.waiters.lock().unwrap().remove(&id) {
                    let _ = tx.send(msg);
                }
            } else {
                self.publish(&app, msg);
            }
        }
        // stdout closed: the engine has exited
        *self.stdin.lock().unwrap() = None;
        if let Some(mut child) = self.child.lock().unwrap().take() {
            let _ = child.wait();
        }
        for (_, tx) in self.waiters.lock().unwrap().drain() {
            let _ = tx.send(json!({"ok": false, "error": "The speech engine stopped."}));
        }
        if self.quitting.load(Ordering::SeqCst) {
            return;
        }
        let recent = {
            let mut crashes = self.crashes.lock().unwrap();
            crashes.retain(|t| t.elapsed() < Duration::from_secs(120));
            crashes.push(Instant::now());
            crashes.len()
        };
        if recent > 3 {
            let detail = "The speech engine keeps stopping. Open the log file from the tray menu to see why.";
            self.publish(&app, json!({"event": "state", "state": "error", "busy": false, "detail": detail}));
            return;
        }
        self.publish(
            &app,
            json!({"event": "state", "state": "loading", "busy": false, "detail": "The speech engine stopped. Restarting it…"}),
        );
        std::thread::sleep(Duration::from_millis(800));
        self.start(&app);
    }

    fn publish(&self, app: &AppHandle, msg: Value) {
        match msg.get("event").and_then(Value::as_str) {
            Some("state") => {
                *self.state.lock().unwrap() = msg.clone();
                if let Some(f) = self.on_state.lock().unwrap().as_ref() {
                    f(&msg);
                }
            }
            Some("settings") => *self.settings.lock().unwrap() = msg.clone(),
            _ => {}
        }
        let _ = app.emit("engine", msg);
    }

    /// Fire and forget (Start, Pause, the bar's position...).
    pub fn send(&self, cmd: &str, extra: Value) {
        let _ = self.write(json!({"cmd": cmd}), extra);
    }

    /// A request that waits for the engine's answer.
    pub fn request(&self, cmd: &str, extra: Value, timeout: Duration) -> Result<Value, String> {
        let id = self.next_id.fetch_add(1, Ordering::SeqCst);
        let (tx, rx) = mpsc::channel();
        self.waiters.lock().unwrap().insert(id, tx);
        if let Err(err) = self.write(json!({"id": id, "cmd": cmd}), extra) {
            self.waiters.lock().unwrap().remove(&id);
            return Err(err);
        }
        let reply = rx.recv_timeout(timeout).map_err(|_| {
            self.waiters.lock().unwrap().remove(&id);
            "The speech engine didn't answer.".to_string()
        })?;
        if reply.get("ok").and_then(Value::as_bool) == Some(true) {
            Ok(reply.get("result").cloned().unwrap_or(Value::Null))
        } else {
            Err(reply.get("error").and_then(Value::as_str).unwrap_or("Something went wrong.").to_string())
        }
    }

    fn write(&self, mut msg: Value, extra: Value) -> Result<(), String> {
        if let (Some(obj), Value::Object(more)) = (msg.as_object_mut(), extra) {
            obj.extend(more);
        }
        let mut guard = self.stdin.lock().unwrap();
        let stdin = guard.as_mut().ok_or("The speech engine isn't running.")?;
        let line = serde_json::to_string(&msg).map_err(|e| e.to_string())?;
        stdin
            .write_all(format!("{line}\n").as_bytes())
            .and_then(|_| stdin.flush())
            .map_err(|e| format!("Couldn't reach the speech engine: {e}"))
    }

    /// Ask the engine to finish up, and make sure it's gone.
    pub fn shutdown(&self) {
        self.quitting.store(true, Ordering::SeqCst);
        self.send("quit", Value::Null);
        *self.stdin.lock().unwrap() = None; // closing stdin also tells it to go
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            match self.child.lock().unwrap().as_mut().map(|c| c.try_wait()) {
                Some(Ok(None)) => {}
                _ => return,
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        if let Some(mut child) = self.child.lock().unwrap().take() {
            let _ = child.kill();
        }
    }
}

/// Where the engine is: VOICETYPE_ENGINE (a JSON list, for development), else
/// `engine/voicetype-engine[.exe]` next to the app (what the installer sets up), else
/// the Python in the `.venv` of a source checkout the app was built in (install.py
/// makes one), else `python -m voicetype`.
fn command_line() -> (PathBuf, Vec<String>) {
    if let Ok(raw) = std::env::var("VOICETYPE_ENGINE") {
        if let Ok(parts) = serde_json::from_str::<Vec<String>>(&raw) {
            if let Some((first, rest)) = parts.split_first() {
                return (PathBuf::from(first), rest.to_vec());
            }
        }
    }
    let module = || vec!["-m".into(), "voicetype".into(), "--engine".into()];
    let name = if cfg!(windows) { "voicetype-engine.exe" } else { "voicetype-engine" };
    if let Some(dir) = std::env::current_exe().ok().and_then(|p| p.parent().map(PathBuf::from)) {
        let bundled = dir.join("engine").join(name);
        if bundled.is_file() {
            return (bundled, vec!["--engine".into()]);
        }
        let venv = if cfg!(windows) { ["Scripts", "python.exe"] } else { ["bin", "python"] };
        for up in dir.ancestors().take(6) {
            let python = up.join(".venv").join(venv[0]).join(venv[1]);
            if python.is_file() {
                return (python, module());
            }
        }
    }
    let python = if cfg!(windows) { "python" } else { "python3" };
    (PathBuf::from(python), module())
}

pub fn data_dir() -> PathBuf {
    let home = std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" })
        .map(PathBuf::from)
        .unwrap_or_else(std::env::temp_dir);
    home.join(".voicetype")
}

pub fn log_path() -> PathBuf {
    data_dir().join("voicetype.log")
}

/// The engine's own messages go to ~/.voicetype/voicetype.log (kept under ~1 MB).
fn log_file() -> std::io::Result<std::fs::File> {
    let path = log_path();
    std::fs::create_dir_all(data_dir())?;
    if std::fs::metadata(&path).map(|m| m.len() > 1_000_000).unwrap_or(false) {
        let _ = std::fs::rename(&path, path.with_extension("old.log"));
    }
    std::fs::OpenOptions::new().create(true).append(true).open(path)
}
