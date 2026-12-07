"""Phase 3: ONVIF LAN WS-Discovery camera scanner & multi-vendor RTSP template builder."""

from __future__ import annotations

import socket
import time
from typing import Any
from urllib.parse import quote, urlparse
import uuid
import xml.etree.ElementTree as ET


WS_DISCOVERY_MULTICAST_IP = "239.255.255.250"
WS_DISCOVERY_PORT = 3702


def _build_ws_discovery_probe(message_id: str | None = None) -> bytes:
    msg_uuid = message_id or f"urn:uuid:{uuid.uuid4()}"
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
        'xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" '
        'xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
        'xmlns:dn="http://www.onvif.org/ver10/network/wsdl">'
        "<e:Header>"
        f"<w:MessageID>{msg_uuid}</w:MessageID>"
        "<w:To e:mustUnderstand=\"true\">urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>"
        "<w:Action e:mustUnderstand=\"true\">http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action>"
        "</e:Header>"
        "<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body>"
        "</e:Envelope>"
    )
    return xml.encode("utf-8")


def infer_vendor_from_text(text: str) -> str:
    lower = str(text or "").lower()
    if any(k in lower for k in ("hikvision", "ds-ipc", "ds-2cd")):
        return "hikvision"
    if any(k in lower for k in ("dahua", "dh-ipc", "lecheng")):
        return "dahua"
    if any(k in lower for k in ("uniview", "unv", "ipc2", "ezstation")):
        return "uniview"
    if any(k in lower for k in ("ezviz", "ys7", "cs-c")):
        return "ezviz"
    if "tiandy" in lower or "td-" in lower:
        return "tiandy"
    return "onvif_generic"


def parse_ws_discovery_response(xml_bytes: bytes, source_ip: str = "") -> dict[str, Any] | None:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return None

    xaddrs_text = ""
    scopes_text = ""
    types_text = ""
    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        txt = (elem.text or "").strip()
        if not txt:
            continue
        if tag == "xaddrs":
            xaddrs_text = f"{xaddrs_text} {txt}".strip()
        elif tag == "scopes":
            scopes_text = f"{scopes_text} {txt}".strip()
        elif tag == "types":
            types_text = f"{types_text} {txt}".strip()

    xaddrs = [item for item in xaddrs_text.split() if item.startswith("http")]
    if not xaddrs and not source_ip:
        return None

    host = source_ip
    onvif_port = 80
    if xaddrs:
        parsed = urlparse(xaddrs[0])
        if parsed.hostname:
            host = parsed.hostname
        try:
            if parsed.port:
                onvif_port = int(parsed.port)
        except ValueError:
            pass

    vendor = infer_vendor_from_text(f"{scopes_text} {xaddrs_text} {types_text}")
    return {
        "ip": host,
        "onvif_port": onvif_port,
        "vendor": vendor,
        "xaddrs": xaddrs,
        "scopes": scopes_text.split(),
        "suggested_rtsp_templates": build_rtsp_templates(host, vendor=vendor),
    }


def build_rtsp_templates(
    ip: str,
    *,
    username: str = "admin",
    password: str = "",
    vendor: str = "hikvision",
    channel: int = 1,
    port: int = 554,
) -> list[dict[str, str]]:
    clean_ip = str(ip or "").strip() or "192.168.1.64"
    if any(ch in clean_ip for ch in ("@", "/", "?", "#", " ", "\r", "\n")):
        clean_ip = "192.168.1.64"
    user = quote(str(username or "admin").strip(), safe="")
    pw = quote(str(password or "").strip(), safe="")
    auth = f"{user}:{pw}@" if pw else f"{user}@"
    ch = max(1, int(channel))
    rtsp_port = max(1, min(65535, int(port)))
    base = f"rtsp://{auth}{clean_ip}:{rtsp_port}"

    v = str(vendor or "").strip().lower()
    catalog = {
        "hikvision": [
            {"label": "海康主码流", "url": f"{base}/Streaming/Channels/{ch}01"},
            {"label": "海康子码流", "url": f"{base}/Streaming/Channels/{ch}02"},
        ],
        "dahua": [
            {"label": "大华主码流", "url": f"{base}/cam/realmonitor?channel={ch}&subtype=0"},
            {"label": "大华子码流", "url": f"{base}/cam/realmonitor?channel={ch}&subtype=1"},
        ],
        "uniview": [
            {"label": "宇视主码流", "url": f"{base}/media/video{ch}"},
            {"label": "宇视子码流", "url": f"{base}/media/video{ch * 2}"},
        ],
        "ezviz": [
            {"label": "萤石局域网主码流", "url": f"{base}/h264/ch{ch}/main/av_stream"},
            {"label": "萤石局域网子码流", "url": f"{base}/h264/ch{ch}/sub/av_stream"},
        ],
        "tiandy": [
            {"label": "天地伟业标准流", "url": f"{base}/live/ch0{ch}_0"},
        ],
        "onvif_generic": [
            {"label": "通用 ONVIF / H.264", "url": f"{base}/Streaming/Channels/{ch}01"},
            {"label": "通用子码流", "url": f"{base}/live/ch{ch}"},
        ],
    }
    return catalog.get(v, catalog["onvif_generic"])


def discover_lan_cameras(timeout_seconds: float = 1.5) -> dict[str, Any]:
    """Send a UDP WS-Discovery probe over the local subnet to locate ONVIF IP cameras."""
    probe = _build_ws_discovery_probe()
    timeout = max(0.3, min(5.0, float(timeout_seconds)))
    found: dict[str, dict[str, Any]] = {}
    warning = ""

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.settimeout(timeout)
        sock.sendto(probe, (WS_DISCOVERY_MULTICAST_IP, WS_DISCOVERY_PORT))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            remaining = max(0.05, deadline - time.monotonic())
            sock.settimeout(remaining)
            try:
                data, addr = sock.recvfrom(8192)
            except socket.timeout:
                break
            parsed = parse_ws_discovery_response(data, source_ip=addr[0])
            if parsed and parsed["ip"] not in found:
                found[parsed["ip"]] = parsed
    except OSError as exc:
        warning = f"multicast_probe_unavailable:{exc}"
    finally:
        sock.close()

    return {
        "discovered_count": len(found),
        "cameras": list(found.values()),
        "warning": warning,
    }
