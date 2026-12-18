// Only accept native picker results. The webview never supplies a filesystem path.
use crate::Result;
use encoding_rs::WINDOWS_1252;
use std::{
    collections::HashSet,
    fs::{self, File},
    io::{Read, Seek, SeekFrom, Take},
    path::{Path, PathBuf},
    time::SystemTime,
};
const INVALID:&str="This image is damaged or unsupported. Try a complete Xbox 360 ISO or the extracted game folder.";
const FILES: &str = "Choose the folder containing default.xex and its complete gen folder.";
const CHANGED: &str =
    "The selected files changed or are no longer readable. Choose the game again.";
const LIMIT: usize = 50000;

#[derive(Debug)]
pub struct Entry {
    pub name: String,
    pub size: u64,
    source: PathBuf,
    offset: u64,
    length: u64,
    modified: SystemTime,
}
impl Entry {
    pub fn open(&self) -> Result<Take<File>> {
        let mut f = File::open(&self.source).map_err(|_| CHANGED)?;
        let meta = f.metadata().map_err(|_| CHANGED)?;
        if !meta.is_file()
            || meta.len() != self.length
            || meta.modified().ok() != Some(self.modified)
            || fs::canonicalize(&self.source).ok().as_ref() != Some(&self.source)
        {
            return Err(CHANGED.into());
        }
        f.seek(SeekFrom::Start(self.offset)).map_err(|_| CHANGED)?;
        Ok(f.take(self.size))
    }
}

pub fn valid_title(reader: impl Read, size: u64) -> bool {
    let mut b = Vec::new();
    if reader.take(4 << 20).read_to_end(&mut b).is_err() || b.len() < 24 || &b[..4] != b"XEX2" {
        return false;
    }
    let word = |i: usize| u32::from_be_bytes(b[i..i + 4].try_into().unwrap()) as usize;
    let (flags, h, n) = (word(4), word(8), word(20));
    if flags & 1 == 0
        || flags & 120 != 0
        || h as u64 > size
        || n > 4096
        || 24 + 8 * n > h.min(b.len())
    {
        return false;
    }
    for i in 0..n {
        if word(24 + 8 * i) == 0x40006 {
            let p = word(28 + 8 * i);
            return p >= 24 + 8 * n && p + 24 <= h.min(b.len()) && word(p + 12) == 0x454108b1;
        }
    }
    false
}
fn safe(part: &str) -> bool {
    let stem = part.split('.').next().unwrap_or("").to_uppercase();
    !part.is_empty()
        && !part.ends_with([' ', '.'])
        && !part.contains(['/', '\\', ':', '*', '?', '"', '<', '>', '|'])
        && !part.chars().any(char::is_control)
        && !matches!(stem.as_str(), "NUL" | "CON" | "PRN" | "AUX")
        && !(stem.len() == 4
            && (stem.starts_with("COM") || stem.starts_with("LPT"))
            && stem.ends_with(|c: char| c.is_ascii_digit()))
}
fn folder(root: &Path) -> Result<Vec<Entry>> {
    let mut dirs = vec![(root.to_path_buf(), String::new())];
    let mut entries = Vec::new();
    let mut count = 0;
    while let Some((dir, prefix)) = dirs.pop() {
        for child in fs::read_dir(dir).map_err(|_| FILES)? {
            let child = child.map_err(|_| FILES)?;
            let leaf = child.file_name().into_string().map_err(|_| FILES)?;
            if leaf.starts_with('.') {
                continue;
            }
            count += 1;
            let name = format!("{prefix}{leaf}");
            if count > LIMIT || name.len() > 190 || !safe(&leaf) {
                return Err(FILES.into());
            }
            let ty = child.file_type().map_err(|_| FILES)?;
            let path = child.path();
            if ty.is_symlink()
                || !fs::canonicalize(&path)
                    .map_err(|_| CHANGED)?
                    .starts_with(root)
            {
                return Err("Choose a game folder without shortcuts or symbolic links.".into());
            }
            if ty.is_dir() {
                dirs.push((path, format!("{name}/")));
            } else if ty.is_file() {
                let meta = child.metadata().map_err(|_| FILES)?;
                entries.push(Entry {
                    name,
                    source: path,
                    offset: 0,
                    size: meta.len(),
                    length: meta.len(),
                    modified: meta.modified().map_err(|_| CHANGED)?,
                });
            } else {
                return Err(FILES.into());
            }
        }
    }
    Ok(entries)
}

fn read_at(f: &mut File, start: u64, size: usize) -> Result<Vec<u8>> {
    f.seek(SeekFrom::Start(start)).map_err(|_| INVALID)?;
    let mut b = vec![0; size];
    f.read_exact(&mut b).map_err(|_| INVALID)?;
    Ok(b)
}
fn u32_at(b: &[u8], i: usize) -> u64 {
    u32::from_le_bytes(b[i..i + 4].try_into().unwrap()).into()
}

// Xbox disc directory records use little endian sector numbers and 4-byte tree offsets.
fn image(file: &Path) -> Result<Vec<Entry>> {
    let mut f = File::open(file).map_err(|_| INVALID)?;
    let meta = f.metadata().map_err(|_| INVALID)?;
    let length = meta.len();
    let modified = meta.modified().map_err(|_| CHANGED)?;
    let mut volume = None;
    for part in [0, 0xfb20, 0x20600, 0x2080000, 0xfd90000] {
        let pos = part + 32 * 2048;
        if pos + 28 <= length {
            let header = read_at(&mut f, pos, 28)?;
            if &header[..20] == b"MICROSOFT*XBOX*MEDIA" {
                volume = Some((part, header));
                break;
            }
        }
    }
    let (base, h) = volume.ok_or(INVALID)?;
    let mut dirs = vec![(u32_at(&h, 20), u32_at(&h, 24), String::new())];
    let mut visited = HashSet::new();
    let mut ranges = vec![];
    let mut out = Vec::new();
    let (mut total, mut count) = (0, 0);
    while let Some((sector, bytes, prefix)) = dirs.pop() {
        let start = base + 2048 * sector;
        total += bytes;
        if !(14..=32 << 20).contains(&bytes)
            || total > 64 << 20
            || start + bytes > length
            || !visited.insert(sector)
        {
            return Err(INVALID.into());
        }
        ranges.push((start, start + bytes));
        let b = read_at(&mut f, start, bytes as usize)?;
        let mut seek = vec![0usize];
        let mut nodes = HashSet::new();
        while let Some(p) = seek.pop() {
            count += 1;
            if p + 14 > b.len() || count > LIMIT || !nodes.insert(p) {
                return Err(INVALID.into());
            }
            let raw = b.get(p + 14..p + 14 + b[p + 13] as usize).ok_or(INVALID)?;
            let (leaf, _, bad) = WINDOWS_1252.decode(raw);
            if bad || !safe(&leaf) || prefix.len() + leaf.len() > 190 {
                return Err(INVALID.into());
            }
            let name = format!("{prefix}{leaf}");
            let s = u32_at(&b, p + 4);
            let size = u32_at(&b, p + 8);
            if b[p + 12] & 16 != 0 {
                if size > 0 {
                    dirs.push((s, size, format!("{name}/")))
                }
            } else {
                let offset = base + s * 2048;
                if size > 0 {
                    if offset + size > length {
                        return Err(INVALID.into());
                    }
                    ranges.push((offset, offset + size))
                }
                out.push(Entry {
                    name,
                    size,
                    source: file.into(),
                    offset,
                    length,
                    modified,
                });
            }
            for i in [p, p + 2] {
                let node = u16::from_le_bytes([b[i], b[i + 1]]);
                if node != 0 {
                    seek.push(node as usize * 4)
                }
            }
        }
    }
    ranges.sort_unstable();
    if ranges.windows(2).any(|r| r[0].1 > r[1].0) {
        return Err(INVALID.into());
    }
    Ok(out)
}

pub fn inspect(selected: &Path) -> Result<Vec<Entry>> {
    let path = fs::canonicalize(selected).map_err(|_| CHANGED)?;
    let mut files = if path.is_dir() {
        folder(&path)?
    } else {
        image(&path)?
    };
    let mut seen = HashSet::new();
    let mut dirs = HashSet::new();
    let mut total = 0u64;
    let (mut xex, mut hdr, mut ark) = (false, false, false);
    for file in &files {
        let key = file.name.to_lowercase();
        total = total.saturating_add(file.size);
        if key.split('/').count() > 33
            || !seen.insert(key.clone())
            || dirs.contains(&key)
            || total > 12 << 30
            || file.size >= 1 << 32
            || matches!(
                key.rsplit('.').next(),
                Some("iso" | "zip" | "7z" | "rar" | "key" | "pfx" | "pem" | "appx")
            )
        {
            return Err("Choose only the original game files. Check for duplicate paths, oversized files or extra archives.".into());
        }
        for (at, _) in key.match_indices('/') {
            if seen.contains(&key[..at]) {
                return Err(INVALID.into());
            }
            dirs.insert(key[..at].to_owned());
        }
        if key == "default.xex" {
            if !valid_title(file.open()?, file.size) {
                return Err("Wrong game. Choose The Beatles: Rock Band for Xbox 360.".into());
            }
            xex = true;
        }
        hdr |= key == "gen/main_xbox.hdr" && file.size > 0;
        ark |= key.starts_with("gen/")
            && key.ends_with(".ark")
            && key.matches('/').count() == 1
            && file.size > 0;
    }
    if !(xex && hdr && ark) {
        return Err(FILES.into());
    }
    // The launcher must not discover a first install until the data has arrived.
    files.sort_by_key(|f| {
        (
            f.name.eq_ignore_ascii_case("default.xex"),
            f.name.to_lowercase(),
        )
    });
    Ok(files)
}
