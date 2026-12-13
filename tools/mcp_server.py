#!/usr/bin/env python3
"""
mcp_server.py — Zero-dependency stdio JSON-RPC 2.0 MCP Server for human-voice-skill.

Exposes 4 tools reusing the exact same engine (`inspector_core` + `card_svg`):
  - audit_text
  - compare_rewrite
  - extract_voice_dna
  - render_audit_card_svg

Supports both newline-delimited JSON-RPC and Content-Length framed messages.
All diagnostics/errors go to stderr; stdout carries only protocol frames.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, BinaryIO

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.card_svg import render_compare_card_svg, render_single_card_svg  # noqa: E402
from tools.inspector_core import (  # noqa: E402
    compare_with_report,
    extract_voice_dna,
    inspect_with_annotations,
)

SERVER_INFO = {"name": "human-voice", "version": "3.3.0"}
DEFAULT_PROTOCOL_VERSION = "2024-11-05"
PRESET_ENUM = ["general", "tech", "essay", "workplace", "academic", "social"]

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "audit_text",
        "description": (
            "Quantified AI-writing diagnostic (6-dimension risk score 0-100 incl. emotional_flatness, "
            "over-humanization/greasy score, rhythm CV, sentence hotspots, and surgical Fix Prompt)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Prose text to audit."},
                "preset": {"type": "string", "enum": PRESET_ENUM, "default": "general"},
                "lang": {"type": "string", "enum": ["auto", "zh", "en"], "default": "auto"},
                "lock_terms": {
                    "type": "string",
                    "description": "Comma-separated domain/academic terms to enforce verbatim.",
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "compare_rewrite",
        "description": (
            "Compare Before vs After drafts with score deltas, over-humanization guardrail, "
            "code-level Fact-Lock diff (numbers/versions/dates/inline code), and Term-Lock check."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "before": {"type": "string", "description": "Original draft text."},
                "after": {"type": "string", "description": "Rewritten draft text."},
                "preset": {"type": "string", "enum": PRESET_ENUM, "default": "general"},
                "lang": {"type": "string", "enum": ["auto", "zh", "en"], "default": "auto"},
                "lock_terms": {"type": "string", "description": "Comma-separated locked terms."},
            },
            "required": ["before", "after"],
        },
    },
    {
        "name": "extract_voice_dna",
        "description": (
            "Extract personal Voice DNA (sentence-length CV, discourse markers, and exemplar sentences) "
            "from 1 or more authentic writing samples."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "samples": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of authentic writing samples.",
                },
                "name": {"type": "string", "default": "Author Voice"},
            },
            "required": ["samples"],
        },
    },
    {
        "name": "render_audit_card_svg",
        "description": (
            "Generate a shareable dark-mode SVG scorecard for a single text audit or a Before/After comparison."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to audit (or Before text if 'after' is provided)."},
                "after": {"type": "string", "description": "Optional rewritten text for comparison card."},
                "preset": {"type": "string", "enum": PRESET_ENUM, "default": "general"},
                "lang": {"type": "string", "enum": ["auto", "zh", "en"], "default": "auto"},
                "lock_terms": {"type": "string", "description": "Comma-separated locked terms."},
                "title": {"type": "string", "default": "Human-Voice Audit Report"},
            },
            "required": ["text"],
        },
    },
]


def _tool_result(text: str, *, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


def _handle_tool_call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(args, dict):
        return _tool_result("Tool arguments must be a JSON object.", is_error=True)

    if name == "audit_text":
        text = args.get("text")
        if not isinstance(text, str) or not text.strip():
            return _tool_result("Parameter 'text' must be a non-empty string.", is_error=True)
        preset = str(args.get("preset") or "general")
        lang = str(args.get("lang") or "auto")
        lock_terms = args.get("lock_terms")
        res = inspect_with_annotations(text, preset=preset, lang=lang, lock_terms=lock_terms)
        payload = {
            "report": res["report"],
            "hotspots": [s for s in res["sentences"] if s.get("issues")][:12],
            "fix_prompt": res["fix_prompt"],
        }
        return _tool_result(json.dumps(payload, ensure_ascii=False, indent=2))

    if name == "compare_rewrite":
        before = args.get("before")
        after = args.get("after")
        if not isinstance(before, str) or not isinstance(after, str):
            return _tool_result("Parameters 'before' and 'after' must be strings.", is_error=True)
        preset = str(args.get("preset") or "general")
        lang = str(args.get("lang") or "auto")
        lock_terms = args.get("lock_terms")
        res = compare_with_report(before, after, preset=preset, lang=lang, lock_terms=lock_terms)
        return _tool_result(json.dumps(res, ensure_ascii=False, indent=2))

    if name == "extract_voice_dna":
        samples = args.get("samples")
        if not isinstance(samples, list) or not samples:
            return _tool_result("Parameter 'samples' must be a non-empty list of strings.", is_error=True)
        name_val = str(args.get("name") or "Author Voice")
        try:
            res = extract_voice_dna([str(s) for s in samples], name=name_val)
        except ValueError as exc:
            return _tool_result(str(exc), is_error=True)
        return _tool_result(json.dumps(res, ensure_ascii=False, indent=2))

    if name == "render_audit_card_svg":
        text = args.get("text")
        if not isinstance(text, str) or not text.strip():
            return _tool_result("Parameter 'text' must be a non-empty string.", is_error=True)
        after = args.get("after")
        preset = str(args.get("preset") or "general")
        lang = str(args.get("lang") or "auto")
        lock_terms = args.get("lock_terms")
        title = str(args.get("title") or ("Human-Voice Rewrite Scorecard" if after else "Human-Voice Audit Report"))
        if isinstance(after, str) and after.strip():
            cmp_res = compare_with_report(text, after, preset=preset, lang=lang, lock_terms=lock_terms)
            svg = render_compare_card_svg(cmp_res, title=title)
        else:
            insp = inspect_with_annotations(text, preset=preset, lang=lang, lock_terms=lock_terms)
            svg = render_single_card_svg(insp["report"], title=title)
        return _tool_result(svg)

    return _tool_result(f"Unknown tool: {name}", is_error=True)


def handle_jsonrpc_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process a single JSON-RPC 2.0 request or notification."""
    method = msg.get("method")
    msg_id = msg.get("id")
    is_notification = "id" not in msg or msg_id is None

    if not isinstance(method, str):
        if is_notification:
            return None
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32600, "message": "Invalid Request: missing method"},
        }

    # Notifications have no id and must not receive a response
    if method.startswith("notifications/") or is_notification:
        return None

    params = msg.get("params") or {}
    if method == "initialize":
        proto = str(params.get("protocolVersion") or DEFAULT_PROTOCOL_VERSION)
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": MCP_TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name")
        tool_args = params.get("arguments") or {}
        if not isinstance(tool_name, str):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": "Invalid params: 'name' is required"},
            }
        try:
            result = _handle_tool_call(tool_name, tool_args)
        except Exception as exc:  # pragma: no cover - defensive guard
            result = _tool_result(f"Tool execution failed: {exc}", is_error=True)
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _read_message(in_stream: BinaryIO) -> tuple[dict[str, Any] | None, str]:
    """Read one JSON-RPC message (supports both Content-Length and newline JSON)."""
    while True:
        line = in_stream.readline()
        if not line:
            return None, "line"
        stripped = line.strip()
        if not stripped:
            continue

        lower = stripped.lower()
        if lower.startswith(b"content-length:"):
            try:
                length = int(stripped.split(b":", 1)[1].strip())
            except ValueError:
                raise ValueError("Invalid Content-Length header")
            while True:
                hdr = in_stream.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = in_stream.read(length)
            if not body:
                return None, "lsp"
            return json.loads(body.decode("utf-8")), "lsp"

        return json.loads(stripped.decode("utf-8")), "line"


def _write_message(out_stream: BinaryIO, payload: dict[str, Any], framing: str) -> None:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if framing == "lsp":
        header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
        out_stream.write(header + raw)
    else:
        out_stream.write(raw + b"\n")
    out_stream.flush()


def run_stdio_server(in_stream: BinaryIO | None = None, out_stream: BinaryIO | None = None) -> int:
    """Run the stdio MCP JSON-RPC loop until EOF."""
    src = in_stream or sys.stdin.buffer
    dst = out_stream or sys.stdout.buffer

    while True:
        try:
            msg, framing = _read_message(src)
        except json.JSONDecodeError as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            _write_message(dst, err_resp, "line")
            continue
        except Exception as exc:
            print(f"[human-voice mcp] read error: {exc}", file=sys.stderr)
            return 1

        if msg is None:
            return 0
        if not isinstance(msg, dict):
            _write_message(
                dst,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}},
                framing,
            )
            continue

        resp = handle_jsonrpc_message(msg)
        if resp is not None:
            _write_message(dst, resp, framing)


if __name__ == "__main__":
    raise SystemExit(run_stdio_server())
