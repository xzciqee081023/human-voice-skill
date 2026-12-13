#!/usr/bin/env python3
"""
inspector_server.py — Localhost-only, zero-dependency HTTP server for the
Human-Voice Inspector Web Workbench.
"""

from __future__ import annotations

import argparse
import base64
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
from typing import Any
from urllib.parse import unquote, urlparse
import webbrowser

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
STATIC_INDEX = TOOLS_DIR / "static" / "index.html"
MAX_BODY_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_PPT_BODY_BYTES = 28 * 1024 * 1024  # ~20 MB raw .pptx base64-encoded

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.auto_fixer import auto_fix_text, review_emotion_with_llm  # noqa: E402
from tools.card_svg import render_compare_card_svg, render_single_card_svg  # noqa: E402
from tools.inspector_core import (  # noqa: E402
    compare_with_report,
    extract_voice_dna,
    inspect_with_annotations,
    list_benchmarks,
    load_benchmark,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


class InspectorHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress noisy per-request logs in automated tests / normal usage
        return

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, status: int, html_bytes: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html_bytes)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(html_bytes)

    def _read_json_body(self, max_bytes: int = MAX_BODY_BYTES) -> dict[str, Any]:
        raw_len = self.headers.get("Content-Length")
        if not raw_len:
            raise ValueError("Missing Content-Length header.")
        try:
            length = int(raw_len)
        except ValueError as exc:
            raise ValueError("Invalid Content-Length.") from exc
        if length < 0 or length > max_bytes:
            raise ValueError(f"Request body exceeds limit ({max_bytes} bytes).")
        raw_bytes = self.rfile.read(length)
        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid JSON payload: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object.")
        return data

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            if not STATIC_INDEX.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "index.html not found"})
                return
            self._send_html(HTTPStatus.OK, STATIC_INDEX.read_bytes())
            return

        if path == "/api/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "version": "3.3.0",
                    "lan_url": getattr(self.server, "lan_url", None),
                },
            )
            return

        if path == "/api/ppt/capabilities":
            try:
                from tools.ppt_audit.renderer import get_render_capabilities

                caps = get_render_capabilities()
            except Exception as exc:
                caps = {
                    "pptx_available": False,
                    "pillow_available": False,
                    "pymupdf_available": False,
                    "win32com_available": False,
                    "libreoffice_available": False,
                    "can_render_pixels": False,
                    "preferred_backend": None,
                    "error": str(exc),
                }
            self._send_json(HTTPStatus.OK, caps)
            return

        if path == "/api/benchmarks":
            self._send_json(HTTPStatus.OK, {"benchmarks": list_benchmarks()})
            return

        if path.startswith("/api/benchmarks/"):
            bench_id = unquote(path[len("/api/benchmarks/"):]).strip()
            try:
                data = load_benchmark(bench_id)
            except KeyError:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown benchmark id: {bench_id}"})
                return
            except FileNotFoundError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, data)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Not found: {path}"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        limit = MAX_PPT_BODY_BYTES if path == "/api/ppt/audit" else MAX_BODY_BYTES
        try:
            payload = self._read_json_body(max_bytes=limit)
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if path == "/api/inspect":
            text = payload.get("text")
            if not isinstance(text, str):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Field 'text' (string) is required."})
                return
            preset = str(payload.get("preset") or "general")
            lang = str(payload.get("lang") or "auto")
            lock_terms = payload.get("lock_terms")
            res = inspect_with_annotations(text, preset=preset, lang=lang, lock_terms=lock_terms)
            self._send_json(HTTPStatus.OK, res)
            return

        if path == "/api/compare":
            before = payload.get("before")
            after = payload.get("after")
            if not isinstance(before, str) or not isinstance(after, str):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Fields 'before' and 'after' (strings) are required."})
                return
            preset = str(payload.get("preset") or "general")
            lang = str(payload.get("lang") or "auto")
            lock_terms = payload.get("lock_terms")
            include_details = bool(payload.get("include_details", False))
            res = compare_with_report(
                before,
                after,
                preset=preset,
                lang=lang,
                lock_terms=lock_terms,
                include_details=include_details,
            )
            self._send_json(HTTPStatus.OK, res)
            return

        if path == "/api/voice":
            samples = payload.get("samples")
            if not isinstance(samples, list):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Field 'samples' (list of strings) is required."})
                return
            name = str(payload.get("name") or "My Voice")
            try:
                res = extract_voice_dna([str(x) for x in samples], name=name)
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, res)
            return

        if path == "/api/autofix":
            text = payload.get("text")
            if not isinstance(text, str) or not text.strip():
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Field 'text' (non-empty string) is required."})
                return
            preset = str(payload.get("preset") or "general")
            lang = str(payload.get("lang") or "auto")
            lock_terms = payload.get("lock_terms")
            api_base = str(payload.get("api_base") or "")
            api_key = str(payload.get("api_key") or "")
            model = str(payload.get("model") or "")
            try:
                target_score = float(payload.get("target_score", 25.0))
                max_rounds = int(payload.get("max_rounds", 3))
                temperature = float(payload.get("temperature", 0.4))
            except (TypeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid numeric parameter for autofix."})
                return
            try:
                res = auto_fix_text(
                    text,
                    preset=preset,
                    lang=lang,
                    lock_terms=lock_terms,
                    target_score=target_score,
                    max_rounds=max_rounds,
                    api_base=api_base,
                    api_key=api_key,
                    model=model,
                    temperature=temperature,
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            except RuntimeError as exc:
                msg = str(exc)
                if api_key:
                    msg = msg.replace(api_key, "***")
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": msg})
                return
            self._send_json(HTTPStatus.OK, res)
            return

        if path == "/api/emotion-review":
            text = payload.get("text")
            if not isinstance(text, str) or not text.strip():
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Field 'text' (non-empty string) is required."})
                return
            preset = str(payload.get("preset") or "general")
            lang = str(payload.get("lang") or "auto")
            api_base = str(payload.get("api_base") or "")
            api_key = str(payload.get("api_key") or "")
            model = str(payload.get("model") or "")
            try:
                temperature = float(payload.get("temperature", 0.3))
            except (TypeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid numeric parameter for emotion-review."})
                return
            try:
                res = review_emotion_with_llm(
                    text,
                    preset=preset,
                    lang=lang,
                    api_base=api_base,
                    api_key=api_key,
                    model=model,
                    temperature=temperature,
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            except RuntimeError as exc:
                msg = str(exc)
                if api_key:
                    msg = msg.replace(api_key, "***")
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": msg})
                return
            self._send_json(HTTPStatus.OK, res)
            return

        if path == "/api/card":
            preset = str(payload.get("preset") or "general")
            lang = str(payload.get("lang") or "auto")
            lock_terms = payload.get("lock_terms")
            before = payload.get("before")
            after = payload.get("after")
            text = payload.get("text")
            if isinstance(before, str) and isinstance(after, str) and before.strip() and after.strip():
                title = str(payload.get("title") or "Human-Voice Rewrite Scorecard")
                cmp_res = compare_with_report(before, after, preset=preset, lang=lang, lock_terms=lock_terms)
                svg = render_compare_card_svg(cmp_res, title=title)
                self._send_json(HTTPStatus.OK, {"svg": svg})
                return
            if isinstance(text, str) and text.strip():
                title = str(payload.get("title") or "Human-Voice Audit Report")
                insp = inspect_with_annotations(text, preset=preset, lang=lang, lock_terms=lock_terms)
                svg = render_single_card_svg(insp["report"], title=title)
                self._send_json(HTTPStatus.OK, {"svg": svg})
                return
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "Provide 'text' or both 'before' and 'after' strings."},
            )
            return

        if path == "/api/ppt/audit":
            b64_data = payload.get("content_base64")
            filename = str(payload.get("filename") or "deck.pptx").strip()
            render_pixels = bool(payload.get("render_pixels", False))
            if not isinstance(b64_data, str) or not b64_data.strip():
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "Field 'content_base64' (base64-encoded .pptx) is required."},
                )
                return
            safe_name = Path(filename).name
            if not safe_name.lower().endswith(".pptx"):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "Only .pptx files are supported."},
                )
                return
            try:
                raw_pptx = base64.b64decode(b64_data, validate=True)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid base64 payload: {exc}"})
                return
            if not raw_pptx:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Uploaded .pptx file is empty."})
                return

            try:
                from tools.ppt_audit import audit_pptx

                with tempfile.TemporaryDirectory(prefix="hv_ppt_upload_") as tmp_dir:
                    tmp_path = Path(tmp_dir) / safe_name
                    tmp_path.write_bytes(raw_pptx)
                    res = audit_pptx(tmp_path, render_pixels=render_pixels)
                ev = res["evaluation"]
                ev["file"] = safe_name
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "evaluation": ev,
                        "report_markdown": res["report_markdown"],
                    },
                )
            except RuntimeError as exc:
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Failed to audit .pptx: {exc}"})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Not found: {path}"})


_VIRTUAL_TUN_NETS = (
    ipaddress.ip_network("198.18.0.0/15"),  # Clash / Mihomo Fake-IP TUN
    ipaddress.ip_network("100.64.0.0/10"),  # CGNAT / Tailscale
)


def _detect_lan_ip() -> str:
    """Detect local Wi-Fi/LAN IPv4 address while skipping proxy TUN virtual adapters."""
    candidates: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in candidates:
                candidates.append(ip)
    except OSError:
        pass

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if ip and ip not in candidates:
            candidates.append(ip)
    except OSError:
        pass
    finally:
        sock.close()

    net_192 = ipaddress.ip_network("192.168.0.0/16")
    net_10 = ipaddress.ip_network("10.0.0.0/8")
    net_172 = ipaddress.ip_network("172.16.0.0/12")

    ranked: list[tuple[int, str]] = []
    for ip_str in candidates:
        try:
            addr = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if addr.version != 4 or addr.is_loopback or addr.is_link_local or addr.is_unspecified:
            continue
        if any(addr in net for net in _VIRTUAL_TUN_NETS):
            continue
        if addr in net_192:
            prio = 0
        elif addr in net_10:
            prio = 1
        elif addr in net_172:
            prio = 2
        else:
            prio = 3
        ranked.append((prio, ip_str))

    if not ranked:
        return ""
    ranked.sort(key=lambda item: item[0])
    return ranked[0][1]


def create_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), InspectorHandler)
    actual_port = server.server_address[1]
    lan_ip = _detect_lan_ip() if host in ("0.0.0.0", "::") else ""
    server.lan_url = f"http://{lan_ip}:{actual_port}/" if lan_ip else None  # type: ignore[attr-defined]
    return server


def run_server(port: int = 8765, open_browser: bool = True, host: str = "127.0.0.1") -> None:
    server = create_server(host, port)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    print(f"Human-Voice Inspector running at {url}  (Press Ctrl+C to stop)")
    lan_url = getattr(server, "lan_url", None)
    if lan_url:
        print(f"Mobile (same Wi-Fi): {lan_url}")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Human-Voice Inspector...")
    finally:
        server.shutdown()
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start the local Human-Voice Inspector Web Workbench.")
    parser.add_argument("--port", type=int, default=8765, help="Localhost port (default: 8765, 0 = ephemeral).")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1; use 0.0.0.0 for LAN).")
    parser.add_argument("--lan", action="store_true", help="Bind 0.0.0.0 so mobile devices on same Wi-Fi can access.")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically open browser.")
    args = parser.parse_args(argv)
    bind_host = "0.0.0.0" if args.lan else args.host
    run_server(port=args.port, open_browser=not args.no_browser, host=bind_host)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
