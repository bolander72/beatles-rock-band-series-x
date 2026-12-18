use crate::{
    game::{valid_title, Entry},
    Result,
};
use reqwest::{
    blocking::{
        multipart::{Form, Part},
        Client, RequestBuilder, Response,
    },
    cookie::{CookieStore, Jar},
    Url,
};
use rustls::{
    client::danger::{HandshakeSignatureValid, ServerCertVerified, ServerCertVerifier},
    crypto::{ring, verify_tls12_signature, verify_tls13_signature},
    pki_types::{CertificateDer, ServerName, UnixTime},
    ClientConfig, ClientConnection, DigitallySignedStruct, SignatureScheme,
};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    fs::File,
    io::{Read, Seek, SeekFrom},
    net::{Ipv4Addr, SocketAddr, TcpStream},
    path::Path,
    sync::Arc,
    time::{Duration, Instant},
};

const PKG: &str = "/api/app/packagemanager";
const FS: &str = "/api/filesystem/apps";
const GAME: &str = "Games/xbox360/Beatles-Rock-Band";
const ID: &str = "XeniaRiffmasterLab_0.6.0.22_x64__d77wa0gxx6n9e";
const APP: &str = "Beatles-Rock-Band-Launcher-0.6.0.22-x64.appx";
const LIB: &str = "Microsoft.VCLibs.x64.14.00.appx";
const APP_HASH: &str = "0b1b452c502cbb102fa5f1ab4ed0ecf33bea11b3e984214b8b619ebcb155bef5";
const LIB_HASH: &str = "9c17b521f9d690a1f504da5108ed6eec5669eb3a8fd1331eef43e40d84e74283";
const OFFLINE:&str="Xbox unavailable. Leave Dev Home open, enable Device Portal and check the address and network.";
const INVALID: &str = "Unexpected response. Check that this is your Xbox Device Portal.";
const MISSING: &str =
    "No complete game found in the default Xbox folder. Select your ISO or game folder instead.";
const PACKAGE_ERROR: &str =
    "The launcher package is missing or changed. Extract the entire setup kit again.";
const WAIT: Duration = Duration::from_secs(7);

pub fn target(address: &str) -> Result<SocketAddr> {
    let addr = address.trim();
    let host = addr.strip_prefix("https://").unwrap_or(addr);
    let host = host.strip_suffix('/').unwrap_or(host);
    let ip = host
        .strip_suffix(":11443")
        .unwrap_or(host)
        .parse::<Ipv4Addr>()
        .ok()
        .filter(Ipv4Addr::is_private)
        .ok_or("Use the private IPv4 address from Dev Home, for example 192.168.1.30:11443.")?;
    Ok(SocketAddr::from((ip, 11443)))
}

// Device Portal uses a console-specific self-signed certificate. The anonymous
// probe only performs a TLS handshake. Every HTTP client requires its exact pin.
// Xbox Device Portal uses conventional TLS. Keep reqwest's ring provider
// for both handshakes and for validating CertificateVerify signatures.
#[allow(deprecated)]
fn provider() -> rustls::crypto::CryptoProvider {
    ring::default_provider()
}

#[derive(Debug)]
struct Pinned(Option<String>);
fn digest(cert: &CertificateDer<'_>) -> String {
    format!("{:x}", Sha256::digest(cert.as_ref()))
}
impl ServerCertVerifier for Pinned {
    fn verify_server_cert(
        &self,
        cert: &CertificateDer<'_>,
        _: &[CertificateDer<'_>],
        _: &ServerName<'_>,
        _: &[u8],
        _: UnixTime,
    ) -> std::result::Result<ServerCertVerified, rustls::Error> {
        if self.0.as_ref().is_some_and(|v| v != &digest(cert)) {
            return Err(rustls::Error::General(
                "The Xbox certificate changed".into(),
            ));
        }
        Ok(ServerCertVerified::assertion())
    }
    fn supported_verify_schemes(&self) -> Vec<SignatureScheme> {
        provider()
            .signature_verification_algorithms
            .supported_schemes()
    }
    fn verify_tls12_signature(
        &self,
        m: &[u8],
        c: &CertificateDer<'_>,
        s: &DigitallySignedStruct,
    ) -> std::result::Result<HandshakeSignatureValid, rustls::Error> {
        verify_tls12_signature(m, c, s, &provider().signature_verification_algorithms)
    }
    fn verify_tls13_signature(
        &self,
        m: &[u8],
        c: &CertificateDer<'_>,
        s: &DigitallySignedStruct,
    ) -> std::result::Result<HandshakeSignatureValid, rustls::Error> {
        verify_tls13_signature(m, c, s, &provider().signature_verification_algorithms)
    }
}
fn tls(pin: Option<String>) -> ClientConfig {
    ClientConfig::builder_with_provider(Arc::new(provider()))
        .with_safe_default_protocol_versions()
        .unwrap()
        .dangerous()
        .with_custom_certificate_verifier(Arc::new(Pinned(pin)))
        .with_no_client_auth()
}
pub fn probe(addr: SocketAddr) -> Result<String> {
    let mut tcp = TcpStream::connect_timeout(&addr, WAIT).map_err(|_| OFFLINE)?;
    tcp.set_read_timeout(Some(WAIT)).map_err(|_| OFFLINE)?;
    tcp.set_write_timeout(Some(WAIT)).map_err(|_| OFFLINE)?;
    let mut client =
        ClientConnection::new(Arc::new(tls(None)), addr.ip().into()).map_err(|_| OFFLINE)?;
    client.complete_io(&mut tcp).map_err(|_| OFFLINE)?;
    Ok(digest(
        client
            .peer_certificates()
            .and_then(|v| v.first())
            .ok_or(OFFLINE)?,
    ))
}

// Anonymous, read-only first contact. Take the pin from this same TLS
// connection. No retries, redirects, cookies, proxies or login credentials.
pub fn identify(addr: SocketAddr) -> Option<(String, bool)> {
    let response = Client::builder()
        .use_preconfigured_tls(tls(None))
        .tls_info(true)
        .http1_only()
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .timeout(Duration::from_secs(2))
        .build()
        .ok()?
        .get(format!("https://{addr}/api/resourcemanager/processes"))
        .send()
        .ok()?;
    let cert = response
        .extensions()
        .get::<reqwest::tls::TlsInfo>()?
        .peer_certificate()?;
    let pin = digest(&CertificateDer::from(cert));
    match response.status().as_u16() {
        401 | 403 => Some((pin, true)),
        200 => {
            let data: Value = serde_json::from_reader(response.take(2 << 20)).ok()?;
            data["Processes"].as_array()?;
            Some((pin, false))
        }
        _ => None,
    }
}

pub struct Portal {
    client: Client,
    root: Url,
    jar: Arc<Jar>,
    user: String,
    password: String,
}
struct Inventory {
    installed: bool,
    runtime: bool,
}
type Listing = HashMap<String, Item>;
#[derive(serde::Deserialize, Clone)]
#[serde(rename_all = "PascalCase")]
struct Item {
    name: String,
    #[serde(rename = "Type")]
    flags: u32,
    file_size: Option<u64>,
}
impl Item {
    fn dir(&self) -> bool {
        self.flags & 16 != 0
    }
}
fn field<'a>(v: &'a Value, key: &str) -> &'a str {
    v[key].as_str().unwrap_or("")
}
fn inventory(data: &Value) -> Result<Inventory> {
    let mut out = Inventory {
        installed: false,
        runtime: false,
    };
    let (mut legacy, mut current) = (false, false);
    for item in data["InstalledPackages"].as_array().ok_or(INVALID)? {
        let name = field(item, "PackageFullName");
        let registered = item["RegisteredUsers"]
            .as_array()
            .is_some_and(|a| !a.is_empty());
        if name.starts_with("XeniaRiffmasterLab_") {
            let rev = name
                .strip_prefix("XeniaRiffmasterLab_0.6.0.")
                .and_then(|s| s.strip_suffix("_x64__d77wa0gxx6n9e"))
                .and_then(|s| s.parse::<u32>().ok())
                .filter(|v| *v <= 22)
                .ok_or("A newer or different launcher is installed. Setup won't replace it.")?;
            if registered {
                legacy |= rev < 11;
                current |= rev >= 11;
                out.installed |= name == ID;
            }
        }
        if name.starts_with("Microsoft.VCLibs.140.00_") && name.contains("_x64__") {
            let version = name
                .split('_')
                .nth(1)
                .unwrap_or("")
                .split('.')
                .map(str::parse::<u32>)
                .collect::<std::result::Result<Vec<_>, _>>();
            if let Ok(v) = version {
                out.runtime |= v.len() == 4 && v.as_slice() >= &[14, 0, 33519, 0][..]
            }
        }
    }
    if legacy && !current {
        return Err("Back up and migrate legacy saves before updating this launcher.".into());
    }
    Ok(out)
}

fn checked(response: reqwest::Result<Response>) -> Result<Response> {
    let r = response.map_err(|_| {
        "Connection lost or the Xbox certificate changed. Verify the address and reconnect."
    })?;
    match r.status().as_u16() {
        200..=299 => Ok(r),
        401 | 403 => Err("Access refused. Check the Device Portal login set in Dev Home.".into()),
        409 => Err("Xbox is busy or the destination already exists. Check Dev Home.".into()),
        413 => Err("Xbox refused a large file. Use the manual transfer guide.".into()),
        507 => Err("Developer storage is full. Back up your data before making room.".into()),
        code => Err(format!(
            "Device Portal returned HTTP {code}. Check Dev Home and available storage."
        )),
    }
}
fn part(name: &str, reader: impl Read + Send + 'static, size: u64) -> Part {
    Part::reader_with_length(reader, size)
        .file_name(name.to_owned())
        .mime_str("application/octet-stream")
        .unwrap()
}
fn package(dir: &Path, name: &str, expected: &str) -> Result<Part> {
    let mut f = File::open(dir.join(name)).map_err(|_| PACKAGE_ERROR)?;
    let mut hash = Sha256::new();
    let len = std::io::copy(&mut f, &mut hash).map_err(|_| PACKAGE_ERROR)?;
    if format!("{:x}", hash.finalize()) != expected {
        return Err(PACKAGE_ERROR.into());
    }
    f.seek(SeekFrom::Start(0)).map_err(|_| PACKAGE_ERROR)?;
    Ok(part(name, f, len))
}

#[cfg(target_os = "linux")]
pub fn verify_kit(dir: &Path) -> Result<()> {
    package(dir, APP, APP_HASH)?;
    package(dir, LIB, LIB_HASH)?;
    Ok(())
}

impl Portal {
    pub fn new(addr: SocketAddr, pin: String, user: String, password: String) -> Result<Self> {
        if pin.len() != 64 {
            return Err("Check the Xbox address before installing.".into());
        }
        let jar = Arc::new(Jar::default());
        let client = Client::builder()
            .use_preconfigured_tls(tls(Some(pin)))
            .http1_only()
            .no_proxy()
            .cookie_provider(jar.clone())
            .redirect(reqwest::redirect::Policy::none())
            .connect_timeout(WAIT)
            .timeout(Duration::from_secs(45))
            .build()
            .map_err(|_| OFFLINE)?;
        Ok(Self {
            client,
            root: Url::parse(&format!("https://{addr}")).map_err(|_| OFFLINE)?,
            jar,
            user,
            password,
        })
    }
    fn auth(&self, r: RequestBuilder) -> RequestBuilder {
        if self.user.is_empty() {
            r
        } else {
            r.basic_auth(&self.user, Some(&self.password))
        }
    }
    fn get(&self, p: &str) -> RequestBuilder {
        self.auth(self.client.get(self.root.join(p).unwrap()))
    }
    fn json(&self, r: RequestBuilder) -> Result<Value> {
        serde_json::from_reader(checked(r.send())?.take(16 << 20)).map_err(|_| INVALID.into())
    }
    fn post(&self, p: &str) -> Result<RequestBuilder> {
        let url = self.root.join(p).unwrap();
        let token = self
            .jar
            .cookies(&url)
            .and_then(|v| {
                v.to_str()
                    .ok()?
                    .split(';')
                    .find_map(|s| s.trim().strip_prefix("CSRF-Token=").map(str::to_owned))
            })
            .filter(|s| !s.is_empty())
            .ok_or("Missing Device Portal security token. Reconnect to your Xbox.")?;
        Ok(self
            .auth(self.client.post(url))
            .header("X-CSRF-Token", token)
            .timeout(Duration::from_secs(7200)))
    }
    pub fn idle(&self) -> Result<()> {
        let data = self.json(self.get("/api/resourcemanager/processes"))?;
        let mut home = false;
        for v in data["Processes"].as_array().ok_or(INVALID)? {
            let img = field(v, "ImageName").to_ascii_lowercase();
            let id = format!(
                "{} {} {}",
                img,
                field(v, "PackageFullName"),
                field(v, "PackageFamilyName")
            )
            .to_ascii_lowercase();
            let running = v["IsRunning"].as_bool() == Some(true);
            home |= id.contains("devhome") && running;
            if id.contains("xenia") && (running || img != "runtimebroker.exe") {
                return Err(
                    "Fully quit the game and return to Dev Home. Your session was left alone."
                        .into(),
                );
            }
        }
        if !home {
            return Err("Leave Dev Home open during setup.".into());
        }
        Ok(())
    }
    fn packages(&self) -> Result<Inventory> {
        inventory(&self.json(self.get(&format!("{PKG}/packages")))?)
    }
    pub fn preflight(&self, dir: &Path) -> Result<()> {
        let inv = self.packages()?;
        self.idle()?;
        if !inv.installed {
            package(dir, APP, APP_HASH)?;
            if !inv.runtime {
                package(dir, LIB, LIB_HASH)?;
            }
        }
        Ok(())
    }
    pub fn deploy(&self, dir: &Path) -> Result<()> {
        let inv = self.packages()?;
        self.idle()?;
        if inv.installed {
            return Ok(());
        }
        let mut form = Form::new().part(APP, package(dir, APP, APP_HASH)?);
        if !inv.runtime {
            form = form.part(LIB, package(dir, LIB, LIB_HASH)?)
        }
        self.register(form)
    }
    fn register(&self, form: Form) -> Result<()> {
        checked(
            self.post(&format!("{PKG}/package"))?
                .query(&[("package", APP)])
                .multipart(form)
                .send(),
        )?;
        let start = Instant::now();
        while start.elapsed() < Duration::from_secs(180) {
            let r = checked(self.get(&format!("{PKG}/state")).send())?;
            let mut state = String::new();
            r.take(1 << 20)
                .read_to_string(&mut state)
                .map_err(|_| INVALID)?;
            if !state.trim().is_empty() {
                let status: Value = serde_json::from_str(&state).map_err(|_| INVALID)?;
                if status["Success"] == false {
                    return Err(format!(
                        "The Xbox declined the package (code {}). Check Device Portal.",
                        status["Code"]
                    ));
                }
            }
            if self.packages()?.installed {
                return Ok(());
            }
            std::thread::sleep(Duration::from_secs(2));
        }
        Err("Registration not confirmed. Check Dev Home before trying again.".into())
    }
}

fn remote(folder: &str) -> [(&'static str, String); 2] {
    [
        ("knownfolderid", "DevelopmentFiles".into()),
        ("path", format!("\\{}", folder.replace('/', "\\"))),
    ]
}
impl Portal {
    fn list(&self, folder: &str) -> Result<Listing> {
        #[derive(serde::Deserialize)]
        struct Items {
            #[serde(rename = "Items")]
            items: Vec<Item>,
        }
        let data: Items = serde_json::from_value(
            self.json(self.get(&format!("{FS}/files")).query(&remote(folder)))?,
        )
        .map_err(|_| INVALID)?;
        Ok(data
            .items
            .into_iter()
            .map(|e| (e.name.to_lowercase(), e))
            .collect())
    }
    fn folder(&self, dir: &str, create: bool) -> Result<Option<Listing>> {
        let mut parent = String::new();
        for name in dir.split('/') {
            let content = self.list(&parent)?;
            match content.get(&name.to_lowercase()) {
                Some(e) if !e.dir() => return Err("A file blocks the Xbox game folder.".into()),
                None if !create => return Ok(None),
                None => {
                    checked(
                        self.post(&format!("{FS}/folder"))?
                            .query(&remote(&parent))
                            .query(&[("newfoldername", name)])
                            .body("")
                            .send(),
                    )?;
                }
                _ => (),
            }
            if !parent.is_empty() {
                parent.push('/')
            }
            parent.push_str(name);
        }
        Ok(Some(self.list(&parent)?))
    }
    pub fn plan(&self, files: &[Entry]) -> Result<Vec<usize>> {
        let root = self.folder(GAME, false)?;
        if let Some(e) = root.as_ref().and_then(|l| l.get("default.xex")) {
            let r = checked(
                self.get(&format!("{FS}/file"))
                    .query(&remote(GAME))
                    .query(&[("filename", &e.name)])
                    .send(),
            )?;
            if e.dir() || !valid_title(r, e.file_size.unwrap_or(0)) {
                return Err(
                    "The existing Xbox game could not be verified. It was left untouched.".into(),
                );
            }
        }
        if files.is_empty() {
            let root = root.ok_or(MISSING)?;
            if !root.contains_key("default.xex") || !root.get("gen").is_some_and(Item::dir) {
                return Err(MISSING.into());
            }
            let gen = self.list(&format!("{GAME}/gen"))?;
            let present = |e: &Item| !e.dir() && e.file_size.unwrap_or_default() > 0;
            if !gen.get("main_xbox.hdr").is_some_and(present)
                || !gen.iter().any(|(n, e)| n.ends_with(".ark") && present(e))
            {
                return Err(MISSING.into());
            }
            return Ok(Vec::new());
        }
        let mut todo = Vec::new();
        let Some(root) = root else {
            return Ok((0..files.len()).collect());
        };
        let mut cache = HashMap::from([("", root)]);
        for (i, f) in files.iter().enumerate() {
            let (dir, name) = f.name.rsplit_once('/').unwrap_or(("", &f.name));
            if !cache.contains_key(dir) {
                cache.insert(
                    dir,
                    self.folder(&format!("{GAME}/{dir}"), false)?
                        .unwrap_or_default(),
                );
            }
            match cache[dir].get(&name.to_lowercase()){
    Some(e) if e.dir()||e.file_size!=Some(f.size)=>return Err(format!("{} on Xbox differs in size or type. Check the game folder in Device Portal before trying again.",f.name)),
    None=>todo.push(i),
    _=>()
   }
        }
        Ok(todo)
    }
    pub fn transfer(&self, file: &Entry, report: impl Fn(u64) + Send + 'static) -> Result<()> {
        let (folder, name) = file
            .name
            .rsplit_once('/')
            .map(|(d, n)| (format!("{GAME}/{d}"), n))
            .unwrap_or((GAME.to_string(), &file.name));
        let key = name.to_lowercase();
        if self
            .folder(&folder, true)?
            .ok_or(INVALID)?
            .contains_key(&key)
        {
            return Err("A file appeared on Xbox during setup. Reconnect to check it.".into());
        }
        let reader = ProgressRead {
            reader: file.open()?,
            done: 0,
            last: Instant::now(),
            report,
        };
        let form = Form::new().part("file", part(name, reader, file.size));
        checked(
            self.post(&format!("{FS}/file"))?
                .query(&remote(&folder))
                .query(&[("extract", "false")])
                .multipart(form)
                .send(),
        )?;
        if !self
            .list(&folder)?
            .get(&key)
            .is_some_and(|e| !e.dir() && e.file_size == Some(file.size))
        {
            return Err(format!(
                "Xbox did not confirm the size of {name}. Check developer storage."
            ));
        }
        Ok(())
    }
}
struct ProgressRead<T, F> {
    reader: T,
    done: u64,
    last: Instant,
    report: F,
}
impl<T: Read, F: Fn(u64)> Read for ProgressRead<T, F> {
    fn read(&mut self, b: &mut [u8]) -> std::io::Result<usize> {
        let n = self.reader.read(b)?;
        self.done += n as u64;
        if self.last.elapsed() >= Duration::from_millis(100) {
            (self.report)(self.done);
            self.last = Instant::now()
        }
        Ok(n)
    }
}

#[cfg(test)]
mod tests;
