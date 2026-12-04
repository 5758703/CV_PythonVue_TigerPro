# -*- coding: utf-8 -*-
"""MOSS-Live Realtime Audio/Video API & WebSocket Proxy (/api/ai/moss-live)."""
from __future__ import annotations

from flask import Blueprint, jsonify, request
from flask_sock import Sock

from security import permission_required
from services import moss_live as engine

moss_live_bp = Blueprint("moss_live", __name__, url_prefix="/api/ai/moss-live")
_sock = Sock()


@moss_live_bp.get("/config")
@permission_required("ai:model:query")
def get_config():
    """Return MOSS-Live configuration status (masked API key), voices, tools, and saved test report."""
    return jsonify(code=0, message="ok", data=engine.get_config_status())


@moss_live_bp.post("/test-connection")
@permission_required("ai:model:query")
def test_connection():
    """Run live handshake + attach_session + session.update(tools) + change_voice + media.configure diagnostic."""
    body = request.get_json(silent=True) or {}
    try:
        res = engine.test_realtime_connection(
            model=(body.get("model") or "").strip() or None,
            voice_id=(body.get("voiceId") or "").strip() or None,
            enable_tools=bool(body.get("enableTools", True)),
            negotiate_video=bool(body.get("negotiateVideo", True)),
        )
    except engine.MossLiveError as exc:
        return jsonify(code=400, message=str(exc), data=None), 400
    except Exception as exc:  # noqa: BLE001
        return jsonify(code=502, message=f"MOSS-Live 实时连通性体检失败: {exc}", data=None), 502
    return jsonify(code=0, message="ok", data=res)


@moss_live_bp.post("/tool-test")
@permission_required("ai:model:query")
def tool_test():
    """Directly test one of the registered platform tools locally."""
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    if not name:
        return jsonify(code=400, message="缺少工具名称 name"), 400
    res = engine.execute_platform_tool(name, body.get("arguments") or {})
    return jsonify(code=0, message="ok", data=res)


def init_moss_live_ws(app) -> None:
    """Attach full-duplex WebSocket proxy /api/ai/moss-live/ws to the Flask app."""
    _sock.init_app(app)

    @_sock.route("/api/ai/moss-live/ws")
    def moss_live_ws(ws):
        model = (request.args.get("model") or "").strip() or None
        voice_id = (request.args.get("voiceId") or "").strip() or None
        enable_tools = (request.args.get("enableTools") or "1").strip().lower() in ("1", "true", "yes")
        persona_prompt = (request.args.get("personaPrompt") or "").strip() or None
        engine.proxy_browser_ws(
            ws,
            model=model,
            voice_id=voice_id,
            enable_tools=enable_tools,
            persona_prompt=persona_prompt,
        )
