#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
mod discovery;
mod game;
mod portal;
use serde::Serialize;
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc, Mutex,
};
use tauri::{ipc::Channel, AppHandle, Manager};
type Result<T> = std::result::Result<T, String>;

#[derive(Default)]
struct Session {
    source: Mutex<Option<Arc<Vec<game::Entry>>>>,
    active: AtomicBool,
    stop: AtomicBool,
}
#[derive(Serialize)]
struct Selected {
    name: String,
    count: usize,
    bytes: u64,
}
#[derive(Serialize, Clone)]
struct Progress {
    stage: &'static str,
    message: String,
    done: u64,
    total: u64,
}

async fn background<T: Send + 'static>(
    run: impl FnOnce() -> Result<T> + Send + 'static,
) -> Result<T> {
    tauri::async_runtime::spawn_blocking(run)
        .await
        .map_err(|_| "Setup was interrupted. Please try again.")?
}

#[tauri::command]
async fn discover() -> Result<Vec<discovery::Console>> {
    background(|| Ok(discovery::find())).await
}
#[tauri::command]
async fn connect(address: String) -> Result<String> {
    background(move || portal::probe(portal::target(&address)?)).await
}
#[tauri::command]
async fn choose(window: tauri::Window, folder: bool) -> Result<Option<Selected>> {
    let file = rfd::AsyncFileDialog::new().set_parent(&window);
    let picked = if folder {
        file.set_title("Choose the folder containing default.xex")
            .pick_folder()
            .await
    } else {
        file.set_title("Choose your Xbox 360 disc image")
            .add_filter("Xbox 360 image", &["iso"])
            .pick_file()
            .await
    };
    let Some(handle) = picked else {
        return Ok(None);
    };
    let path = handle.path().to_path_buf();
    let name = path
        .file_name()
        .unwrap_or_default()
        .to_string_lossy()
        .into_owned();
    let entries = background(move || game::inspect(&path)).await?;
    let selection = Selected {
        name,
        count: entries.len(),
        bytes: entries.iter().map(|e| e.size).sum(),
    };
    let state = window.state::<Session>();
    *state.source.lock().unwrap() = Some(Arc::new(entries));
    Ok(Some(selection))
}

#[derive(serde::Deserialize)]
struct Request {
    address: String,
    pin: String,
    user: String,
    password: String,
    existing: bool,
}
#[tauri::command]
async fn install(app: AppHandle, request: Request, events: Channel<Progress>) -> Result<usize> {
    let state = app.state::<Session>();
    if state.active.swap(true, Ordering::SeqCst) {
        return Err("Setup is already running.".into());
    }
    state.stop.store(false, Ordering::SeqCst);
    let handle = app.clone();
    let result = background(move || run(handle, request, events)).await;
    state.active.store(false, Ordering::SeqCst);
    result
}
fn run(app: AppHandle, r: Request, events: Channel<Progress>) -> Result<usize> {
    let state = app.state::<Session>();
    let check = || {
        if state.stop.load(Ordering::SeqCst) {
            Err("Setup stopped between files. Your completed files are still on Xbox.".to_string())
        } else {
            Ok(())
        }
    };
    let step = |stage, message: &str| {
        let _ = events.send(Progress {
            stage,
            message: message.to_owned(),
            done: 0,
            total: 0,
        });
    };
    let files = if r.existing {
        Arc::new(Vec::new())
    } else {
        state
            .source
            .lock()
            .unwrap()
            .clone()
            .ok_or("Select your game first.")?
    };
    let dir = app
        .path()
        .resource_dir()
        .map_err(|_| "Cannot locate setup resources.")?
        .join("payload");
    let p = portal::Portal::new(portal::target(&r.address)?, r.pin, r.user, r.password)?;
    step("check", "Checking Dev Home and launcher packages");
    p.preflight(&dir)?;
    let plan = p.plan(&files)?;
    let total = plan.iter().map(|&i| files[i].size).sum();
    let mut done = 0;
    for (n, &idx) in plan.iter().enumerate() {
        check()?;
        let f = &files[idx];
        let channel = events.clone();
        let message = format!("File {} of {}  ·  {}", n + 1, plan.len(), f.name);
        let report = move |current: u64| {
            let _ = channel.send(Progress {
                stage: "transfer",
                message: message.clone(),
                done: done + current,
                total,
            });
        };
        report(0);
        p.transfer(f, report)?;
        done += f.size;
    }
    check()?;
    step("verify", "Verifying the game folder on Xbox");
    if !p.plan(&files)?.is_empty() {
        return Err("Xbox did not confirm all files. Reconnect and retry.".into());
    }
    check()?;
    step("deploy", "Registering the launcher and runtime");
    p.deploy(&dir)?;
    Ok(plan.len())
}
#[tauri::command]
fn stop(state: tauri::State<Session>) {
    state.stop.store(true, Ordering::SeqCst)
}
#[tauri::command]
fn finish(app: AppHandle) {
    if !app.state::<Session>().active.load(Ordering::SeqCst) {
        app.exit(0)
    }
}

fn main() {
    let context = tauri::generate_context!();
    #[cfg(target_os = "linux")]
    if std::env::args_os()
        .nth(1)
        .is_some_and(|arg| arg == "--verify-kit")
    {
        let resources =
            tauri::utils::platform::resource_dir(context.package_info(), &Default::default())
                .expect("Could not locate packaged resources");
        portal::verify_kit(&resources.join("payload")).expect("Invalid Linux setup kit");
        return;
    }
    tauri::Builder::default()
        .manage(Session::default())
        .invoke_handler(tauri::generate_handler![
            discover, connect, choose, install, stop, finish
        ])
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                if window.state::<Session>().active.load(Ordering::SeqCst) {
                    api.prevent_close()
                }
            }
        })
        .run(context)
        .expect("Could not open Beatles Setup")
}
