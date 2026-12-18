// Discover advertised Xbox services only. Never resolve a name or follow a
// URL from a packet. The only HTTPS destination is an on-link IPv4 address
// on Xbox Device Portal's standard port.
use crate::portal;
use if_addrs::{IfAddr, Ifv4Addr};
use mdns_sd::{IfKind, ServiceDaemon, ServiceEvent};
use serde::Serialize;
use socket2::SockRef;
use std::{
    collections::BTreeMap,
    net::{Ipv4Addr, SocketAddr, UdpSocket},
    thread,
    time::{Duration, Instant},
};

const PORT: u16 = 5050;
// https://openxbox.org/smartglass-documentation/simple_message/
// Discovery request, flags 0, desktop client, protocol versions 0 through 2.
const REQUEST: [u8; 16] = [0xdd, 0, 0, 10, 0, 0, 0, 0, 0, 0, 0, 3, 0, 0, 0, 2];
const LIMIT: usize = 8;

#[derive(Serialize)]
pub struct Console {
    name: String,
    address: String,
    pin: String,
    login: bool,
}

fn number(bytes: &mut &[u8]) -> Option<u16> {
    Some(u16::from_be_bytes(bytes.split_off(..2)?.try_into().ok()?))
}

fn string<'a>(bytes: &mut &'a [u8]) -> Option<&'a str> {
    let size = number(bytes)? as usize;
    let s = std::str::from_utf8(bytes.split_off(..size)?).ok()?;
    (bytes.split_off_first()? == &0 && !s.is_empty() && !s.contains(char::is_control)).then_some(s)
}

fn console_name(mut data: &[u8]) -> Option<&str> {
    if number(&mut data)? != 0xdd01
        || number(&mut data)? as usize != data.len().checked_sub(2)?
        || number(&mut data)? > 2
    {
        return None;
    }
    data.split_off(..4)?; // device flags
    if number(&mut data)? != 1 {
        return None;
    }
    let name = string(&mut data)?;
    string(&mut data)?; // discard UUID
    data.split_off(..4)?; // last error
    let len = number(&mut data)? as usize;
    (len == data.len()
        && name.len() <= 64
        && !name.trim().is_empty()
        && !name.contains(['\u{202a}', '\u{202b}', '\u{202c}', '\u{202d}', '\u{202e}']))
    .then_some(name)
}

fn on_link(net: &Ifv4Addr, ip: Ipv4Addr) -> bool {
    let network = net.ip & net.netmask;
    ip.is_private()
        && ip != net.ip
        && (ip & net.netmask) == network
        && ip != network
        && ip != (network | !net.netmask)
}

// Device Portal publishes its device family and HTTPS port in DNS-SD TXT
// properties. The SRV port may be for HTTP, so never connect to that port.
fn xbox_portal(device: Option<&str>, secure_port: Option<&str>) -> bool {
    secure_port == Some("11443")
        && device.is_some_and(|d| {
            ["Windows.Xbox", "Windows.XboxOne", "Xbox"]
                .iter()
                .any(|v| d.eq_ignore_ascii_case(v))
        })
}

fn candidate(
    net: &Ifv4Addr,
    sender: SocketAddr,
    data: &[u8],
    found: &mut BTreeMap<Ipv4Addr, String>,
) {
    let SocketAddr::V4(addr) = sender else { return };
    let ip = *addr.ip();
    if addr.port() != PORT || !on_link(net, ip) || found.len() >= LIMIT {
        return;
    }
    if let Some(name) = console_name(data) {
        found.insert(ip, name.to_owned());
    }
}

fn interfaces() -> Vec<(Ifv4Addr, UdpSocket)> {
    if_addrs::get_if_addrs()
        .unwrap_or_default()
        .into_iter()
        .filter_map(|iface| {
            let IfAddr::V4(net) = iface.addr else {
                return None;
            };
            let broadcast = net.broadcast?;
            if !net.ip.is_private()
                || !broadcast.is_private()
                || net.prefixlen > 30
                || broadcast != net.ip | !net.netmask
            {
                return None;
            }
            let socket = UdpSocket::bind((net.ip, 0)).ok()?;
            socket.set_nonblocking(true).ok()?;
            socket.set_broadcast(true).ok()?;
            socket.set_ttl(1).ok()?;
            Some((net, socket))
        })
        .collect()
}

pub fn find() -> Vec<Console> {
    let networks = interfaces();
    let mut found = BTreeMap::new();
    if networks.is_empty() {
        return vec![];
    }
    let mdns = ServiceDaemon::new().ok();
    let events = mdns.as_ref().and_then(|daemon| {
        daemon.disable_interface(IfKind::All).ok()?;
        let allowed: Vec<_> = networks
            .iter()
            .map(|(net, _)| IfKind::Addr(net.ip.into()))
            .collect();
        daemon.enable_interface(allowed).ok()?;
        daemon.browse("_wdp._tcp.local.").ok()
    });
    let mut buf = [0; 4096];
    for _ in 0..2 {
        for (net, sock) in &networks {
            let _ = sock.send_to(&REQUEST, (net.ip | !net.netmask, PORT));
            if SockRef::from(sock).set_multicast_if_v4(&net.ip).is_ok() {
                let _ = sock.send_to(&REQUEST, (Ipv4Addr::new(239, 255, 255, 250), PORT));
            }
        }
        let until = Instant::now() + Duration::from_millis(850);
        while Instant::now() < until && found.len() < LIMIT {
            for (net, sock) in &networks {
                for _ in 0..16 {
                    let Ok((size, addr)) = sock.recv_from(&mut buf) else {
                        break;
                    };
                    candidate(net, addr, &buf[..size], &mut found);
                }
            }
            thread::sleep(Duration::from_millis(25));
        }
    }
    if let Some(queue) = events {
        for event in queue.try_iter().take(128) {
            let ServiceEvent::ServiceResolved(info) = event else {
                continue;
            };
            if !xbox_portal(
                info.get_property_val_str("D"),
                info.get_property_val_str("S"),
            ) {
                continue;
            }
            let host = info.get_hostname().split('.').next().unwrap_or("");
            let name = if !host.is_empty()
                && host.len() <= 63
                && host.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
            {
                host
            } else {
                "Xbox"
            };
            for ip in info.get_addresses_v4() {
                if found.len() < LIMIT && networks.iter().any(|(net, _)| on_link(net, ip)) {
                    found.entry(ip).or_insert_with(|| name.to_owned());
                }
            }
        }
    }
    if let Some(daemon) = mdns {
        let _ = daemon.shutdown();
    }
    // Check in parallel so a sleeping console cannot delay every other one.
    let checks: Vec<_> = found
        .into_iter()
        .map(|(ip, name)| {
            thread::spawn(move || {
                let addr = portal::target(&ip.to_string()).ok()?;
                let (pin, login) = portal::identify(addr)?;
                Some(Console {
                    name,
                    address: addr.to_string(),
                    pin,
                    login,
                })
            })
        })
        .collect();
    checks
        .into_iter()
        .filter_map(|t| t.join().ok().flatten())
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn reply() -> Vec<u8> {
        let mut data = b"\xdd\x01\0\0\0\x02\0\0\0\x02\0\x01\0\x04Xbox\0\0\x24".to_vec();
        data.extend(b"01234567-89ab-cdef-0123-456789abcdef\0\0\0\0\0\0\x03DER");
        let size = (data.len() - 6) as u16;
        data[2..4].copy_from_slice(&size.to_be_bytes());
        data
    }

    #[test]
    fn accepts_only_xbox_device_portal_services() {
        assert!(xbox_portal(Some("Windows.Xbox"), Some("11443")));
        assert!(!xbox_portal(Some("Windows.Desktop"), Some("11443")));
        assert!(!xbox_portal(Some("Windows.Xbox"), Some("0")));
        assert!(!xbox_portal(None, Some("11443")));
        assert!(!xbox_portal(Some("Windows.Xbox"), None));
    }

    #[test]
    fn parses_only_complete_discovery_replies() {
        let data = reply();
        assert_eq!(console_name(&data), Some("Xbox"));
        for end in 0..data.len() {
            let mut short = data[..end].to_vec();
            if end >= 6 {
                short[2..4].copy_from_slice(&((end - 6) as u16).to_be_bytes());
            }
            assert_eq!(console_name(&short), None);
        }
        for i in [1, 3, 5, 11, 13, 14, 18, 20, data.len() - 4] {
            let mut bad = data.clone();
            bad[i] = 0xff;
            assert_eq!(console_name(&bad), None);
        }
    }

    #[test]
    fn accepts_distinct_on_link_consoles_only() {
        let net = Ifv4Addr {
            ip: Ipv4Addr::new(192, 168, 1, 10),
            netmask: Ipv4Addr::new(255, 255, 255, 0),
            prefixlen: 24,
            broadcast: Some(Ipv4Addr::new(192, 168, 1, 255)),
        };
        let mut found = BTreeMap::new();
        for sender in [
            "192.168.1.10:5050",
            "192.168.1.255:5050",
            "192.168.1.0:5050",
            "192.168.2.20:5050",
            "192.168.1.20:80",
            "127.0.0.1:5050",
            "192.168.1.20:5050",
            "192.168.1.20:5050",
            "192.168.1.21:5050",
        ] {
            candidate(&net, sender.parse().unwrap(), &reply(), &mut found);
        }
        assert_eq!(
            found.keys().map(|ip| ip.octets()[3]).collect::<Vec<_>>(),
            [20, 21]
        );
    }

    #[test]
    #[ignore = "sends discovery packets to the local network"]
    fn local_discovery() {
        eprintln!("Eligible interfaces: {}", interfaces().len());
        eprintln!("Available Xbox portals: {}", find().len());
    }
}
