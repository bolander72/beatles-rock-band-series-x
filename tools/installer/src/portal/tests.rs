use super::*;
use crate::game::inspect;
use rustls::{pki_types::PrivatePkcs8KeyDer, ServerConfig, ServerConnection, StreamOwned};
use serde_json::json;
use std::{
    fs,
    io::{BufRead, BufReader, Write},
    net::TcpListener,
    sync::Mutex,
    thread,
};
fn xex() -> Vec<u8> {
    let mut v = vec![0u8; 96];
    for (i, w) in [
        0x58455832u32,
        1,
        96,
        0,
        0,
        1,
        0x40006,
        32,
        0,
        0,
        0,
        0x454108b1,
    ]
    .iter()
    .enumerate()
    {
        v[4 * i..4 * i + 4].copy_from_slice(&w.to_be_bytes())
    }
    v
}
fn folder() -> tempfile::TempDir {
    let tmp = tempfile::tempdir().unwrap();
    let p = tmp.path();
    fs::create_dir(p.join("gen")).unwrap();
    fs::write(p.join("default.xex"), xex()).unwrap();
    fs::write(p.join("gen/main_xbox.hdr"), b"hdr").unwrap();
    fs::write(p.join("gen/test.ark"), b"data").unwrap();
    tmp
}
#[test]
fn xbox_addresses_and_packages() {
    assert!(target("https://192.168.1.30:11443/").is_ok());
    for bad in [
        "https://bob@10.0.0.1",
        "10.0.0.1:80",
        "127.0.0.1",
        "8.8.8.8",
        "localhost",
        "10.0.0.1/path",
        "http://192.168.0.1",
    ] {
        assert!(target(bad).is_err())
    }
    let versions = |n: &[u32]| {
        inventory(
            &json!({"InstalledPackages":n.iter().map(|v|json!({"PackageFullName":ID.replace(".22_",&format!(".{v}_")),"RegisteredUsers":["test"]})).collect::<Vec<_>>()}),
        )
    };
    assert!(versions(&[10]).is_err());
    assert!(!versions(&[10, 20]).unwrap().installed);
    assert!(versions(&[10, 22]).unwrap().installed);
    assert!(versions(&[23]).is_err());
    assert!(inventory(&json!({"InstalledPackages":[{"PackageFullName":"Microsoft.VCLibs.140.00_14.0.33519.0_x64__8wekyb3d8bbwe"}]})).unwrap().runtime);
}
#[test]
fn local_folder_checks() {
    let tmp = folder();
    let p = tmp.path();
    let entries = inspect(p).unwrap();
    assert_eq!(entries.last().unwrap().name, "default.xex");
    fs::write(p.join("gen/test.ark"), b"changed").unwrap();
    assert!(entries
        .iter()
        .find(|f| f.name.ends_with(".ark"))
        .unwrap()
        .open()
        .is_err());
    fs::write(p.join("default.xex"), [0; 96]).unwrap();
    assert!(inspect(p).is_err());
    fs::write(p.join("default.xex"), xex()).unwrap();
    fs::remove_file(p.join("gen/main_xbox.hdr")).unwrap();
    assert!(inspect(p).is_err());
}

#[test]
fn xbox_iso_checks() {
    let tmp = tempfile::tempdir().unwrap();
    let file = tmp.path().join("test.iso");
    let mut iso = vec![0u8; 43 * 2048];
    let h = 32 * 2048;
    iso[h..h + 20].copy_from_slice(b"MICROSOFT*XBOX*MEDIA");
    iso[h + 20..h + 24].copy_from_slice(&35u32.to_le_bytes());
    iso[h + 24..h + 28].copy_from_slice(&2048u32.to_le_bytes());
    for (base, name, sector, size, next, attr) in [
        (35 * 2048, "default.xex", 40u32, 96u32, 12u16, 0),
        (35 * 2048 + 48, "gen", 36, 2048, 0, 16),
        (36 * 2048, "main_xbox.hdr", 41, 3, 12, 0),
        (36 * 2048 + 48, "test.ark", 42, 4, 0, 0),
    ] {
        iso[base + 2..base + 4].copy_from_slice(&next.to_le_bytes());
        iso[base + 4..base + 8].copy_from_slice(&sector.to_le_bytes());
        iso[base + 8..base + 12].copy_from_slice(&size.to_le_bytes());
        iso[base + 12] = attr;
        iso[base + 13] = name.len() as u8;
        iso[base + 14..base + 14 + name.len()].copy_from_slice(name.as_bytes());
    }
    iso[40 * 2048..40 * 2048 + 96].copy_from_slice(&xex());
    fs::write(&file, &iso).unwrap();
    let files = inspect(&file).unwrap();
    assert_eq!(files.len(), 3);
    let mut title = Vec::new();
    files
        .last()
        .unwrap()
        .open()
        .unwrap()
        .read_to_end(&mut title)
        .unwrap();
    assert_eq!(title, xex());
    for (pos, value) in [
        (35 * 2048 + 50, 12),
        (35 * 2048 + 14, b'/'),
        (40 * 2048 + 44, 0),
        (36 * 2048 + 52, 99),
    ] {
        let mut bad = iso.clone();
        bad[pos] = value;
        fs::write(&file, bad).unwrap();
        assert!(inspect(&file).is_err());
    }
}

#[derive(Default)]
struct Console {
    files: HashMap<String, Vec<u8>>,
    dirs: Vec<String>,
    busy: bool,
    installed: bool,
    reject: bool,
    writes: usize,
}
impl Console {
    fn respond(&mut self, request: &str, body: &[u8]) -> Vec<u8> {
        let url = Url::parse(&format!(
            "https://fixture{}",
            request.split_whitespace().nth(1).unwrap()
        ))
        .unwrap();
        let q = url.query_pairs().collect::<HashMap<_, _>>();
        let mut dir = String::new();
        if url.path().starts_with(FS) {
            assert_eq!(q["knownfolderid"], "DevelopmentFiles");
            dir = q["path"].trim_start_matches('\\').replace('\\', "/");
            assert!(dir.is_empty() || self.dirs.contains(&dir));
        }
        let data = match (request.split_whitespace().next().unwrap(), url.path()) {
            ("GET", "/api/resourcemanager/processes") => {
                json!({"Processes":[{"ImageName":if self.busy{"xeniacanary.exe"}else{"DevHome.exe"},"IsRunning":true}]})
            }
            ("GET", "/api/app/packagemanager/packages") => {
                let packages = if self.installed {
                    vec![json!({"PackageFullName":ID,"RegisteredUsers":["test"]})]
                } else {
                    vec![]
                };
                json!({"InstalledPackages":packages})
            }
            ("GET", "/api/filesystem/apps/files") => {
                let mut items = vec![];
                for name in &self.dirs {
                    let (parent, leaf) = name.rsplit_once('/').unwrap_or(("", name));
                    if parent == dir {
                        items.push(json!({"Type":16,"Name":leaf}))
                    }
                }
                for (name, bytes) in &self.files {
                    let (parent, leaf) = name.rsplit_once('/').unwrap();
                    if parent == dir {
                        items.push(json!({"Type":32,"Name":leaf,"FileSize":bytes.len()}))
                    }
                }
                json!({"Items":items})
            }
            ("POST", "/api/filesystem/apps/folder") => {
                self.dirs.push(
                    format!("{dir}/{}", q["newfoldername"])
                        .trim_start_matches('/')
                        .to_owned(),
                );
                json!({})
            }
            ("POST", "/api/filesystem/apps/file") => {
                assert_eq!(q["extract"], "false");
                let text = String::from_utf8_lossy(body);
                let name = text
                    .split("name=\"file\"; filename=\"")
                    .nth(1)
                    .unwrap()
                    .split('"')
                    .next()
                    .unwrap();
                let first = body.windows(4).position(|x| x == b"\r\n\r\n").unwrap() + 4;
                let last = body.windows(4).rposition(|x| x == b"\r\n--").unwrap();
                assert!(self
                    .files
                    .insert(format!("{dir}/{name}"), body[first..last].to_vec())
                    .is_none());
                self.writes += 1;
                json!({})
            }
            ("GET", "/api/filesystem/apps/file") => {
                return self.files[&format!("{dir}/{}", q["filename"])].clone()
            }
            ("POST", "/api/app/packagemanager/package") => {
                assert_eq!(q["package"], APP);
                let text = String::from_utf8_lossy(body);
                for name in [APP, LIB] {
                    assert!(text.contains(&format!("name=\"{name}\"; filename=\"{name}\"")))
                }
                self.installed = !self.reject;
                json!({})
            }
            ("GET", "/api/app/packagemanager/state") => json!({"Success":self.installed,"Code":5}),
            _ => panic!("Unexpected request {request}"),
        };
        serde_json::to_vec(&data).unwrap()
    }
}

// Real TLS and HTTP on loopback only. No test routing code in the desktop build.
fn serve(
    listener: TcpListener,
    state: Arc<Mutex<Console>>,
    stop: Arc<std::sync::atomic::AtomicBool>,
) {
    let identity = rcgen::generate_simple_self_signed(vec!["localhost".into()]).unwrap();
    let key = PrivatePkcs8KeyDer::from(identity.signing_key.serialize_der());
    let config = Arc::new(
        ServerConfig::builder_with_provider(Arc::new(provider()))
            .with_safe_default_protocol_versions()
            .unwrap()
            .with_no_client_auth()
            .with_single_cert(vec![identity.cert.der().clone()], key.into())
            .unwrap(),
    );
    for connection in listener.incoming() {
        if stop.load(std::sync::atomic::Ordering::Relaxed) {
            break;
        }
        let client = connection.unwrap();
        let socket = StreamOwned::new(ServerConnection::new(config.clone()).unwrap(), client);
        let mut stream = BufReader::new(socket);
        let mut line = String::new();
        if !matches!(stream.read_line(&mut line),Ok(n) if n>0) {
            continue;
        }
        let mut headers = String::new();
        loop {
            let mut h = String::new();
            assert!(stream.read_line(&mut h).unwrap() > 0);
            if h == "\r\n" {
                break;
            }
            headers.push_str(&h.to_lowercase());
        }
        if !headers.contains("authorization: basic ") {
            assert!(line.starts_with("GET /api/resourcemanager/processes "));
            assert!(!headers.contains("authorization:") && !headers.contains("cookie:"));
            if state.lock().unwrap().reject {
                write!(
                    stream.get_mut(),
                    "HTTP/1.1 401 Unauthorized\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                )
                .unwrap();
                stream.get_mut().flush().unwrap();
                continue;
            }
        }
        if line.starts_with("POST") {
            assert!(headers.contains("x-csrf-token: sample"));
            assert!(headers.contains("cookie: csrf-token=sample"))
        }
        let size = headers
            .lines()
            .find_map(|s| s.strip_prefix("content-length: "))
            .unwrap_or("0")
            .parse()
            .unwrap();
        let mut body = vec![0; size];
        stream.read_exact(&mut body).unwrap();
        let response = state.lock().unwrap().respond(&line, &body);
        let stream = stream.get_mut();
        write!(stream,"HTTP/1.1 200 OK\r\nContent-Length: {}\r\nSet-Cookie: CSRF-Token=sample; Path=/; Secure\r\nConnection: close\r\n\r\n",response.len()).unwrap();
        stream.write_all(&response).unwrap();
        stream.flush().unwrap();
    }
}
#[test]
fn encrypted_transfer_resume_and_registration() {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let addr = listener.local_addr().unwrap();
    let state = Arc::new(Mutex::new(Console::default()));
    let stop = Arc::new(std::sync::atomic::AtomicBool::new(false));
    let server = {
        let state = state.clone();
        let stop = stop.clone();
        thread::spawn(move || serve(listener, state, stop))
    };
    let pin = probe(addr).unwrap();
    assert_eq!(identify(addr), Some((pin.clone(), false)));
    state.lock().unwrap().reject = true;
    assert_eq!(identify(addr), Some((pin.clone(), true)));
    state.lock().unwrap().reject = false;
    let portal = |pin| Portal::new(addr, pin, "dev".into(), "test".into()).unwrap();
    assert!(portal("0".repeat(64)).idle().is_err());
    let client = portal(pin);
    state.lock().unwrap().busy = true;
    assert!(client.idle().is_err());
    state.lock().unwrap().busy = false;
    client.idle().unwrap();
    let tmp = folder();
    let files = inspect(tmp.path()).unwrap();
    assert!(client.plan(&[]).is_err());
    assert_eq!(client.plan(&files).unwrap(), [0, 1, 2]);
    client.transfer(&files[0], |_| {}).unwrap();
    assert_eq!(client.plan(&files).unwrap(), [1, 2]);
    for entry in &files[1..] {
        client.transfer(entry, |_| {}).unwrap();
    }
    assert!(client.plan(&files).unwrap().is_empty());
    assert!(client.plan(&[]).unwrap().is_empty());
    assert!(client.transfer(&files[0], |_| {}).is_err());
    assert_eq!(state.lock().unwrap().writes, 3);
    let form = || {
        Form::new()
            .part(APP, part(APP, &b"app"[..], 3))
            .part(LIB, part(LIB, &b"lib"[..], 3))
    };
    state.lock().unwrap().reject = true;
    assert!(client.register(form()).is_err());
    state.lock().unwrap().reject = false;
    client.register(form()).unwrap();
    client.deploy(tmp.path()).unwrap();
    state
        .lock()
        .unwrap()
        .files
        .insert(format!("{GAME}/gen/test.ark"), vec![0; 9]);
    assert!(client.plan(&files).is_err());
    stop.store(true, std::sync::atomic::Ordering::Relaxed);
    let _ = TcpStream::connect(addr);
    server.join().unwrap();
}
