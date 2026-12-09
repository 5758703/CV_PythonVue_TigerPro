# -*- coding: utf-8 -*-
"""MOSS-Live 1.0/1.1 Full-Duplex Realtime Audio/Video & Tool-Calling Integration Service.

Connects Tiger AI Platform (CV_PyhonVue_Tigerpro) to wss://api.mosi.cn/v1/realtime:
  - Server-side API Key authentication (never leaks MOSS_API_KEY to the browser)
  - Custom foreground sync & async_query / async_effect tool calling wired directly to
    local platform services (Offshore Fire 3-Zone Monitoring, Local Model Catalog, CCR Feedback)
  - Live WebSocket handshake / protocol diagnostic & automated audio test harness
  - Full-duplex browser <-> backend <-> MOSS-Live bidirectional proxy
"""
from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import websockets

from config import Config

BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPORT_JSON = BACKEND_ROOT / "uploads" / "moss_live" / "live_test_report.json"

DEFAULT_VOICES = [
    {"id": "6c3152b1-1d4f-4e49-ade3-09f447712fec", "name": "暖暖（女声·默认）", "gender": "female"},
    {"id": "6cc93520-3207-4f7a-bca9-2d560b9c306b", "name": "沐沐（男声）", "gender": "male"},
]

DEFAULT_PERSONA = {
    "name": "小虎安防官",
    "aliases": ["小虎", "安防助手", "MOSS助手"],
    "prompt": (
        "你是 Tiger AI Platform（海上平台视觉安防系统）的全双工实时语音指挥官。"
        "你性格干练、专业、说话口语化且简明扼要，擅长用大白话向工程师和中控室值班员汇报视觉检测结果。"
        "当用户要求查询海上平台烟火模型、运行海雾退化下的烟火检测或提交中控室复核反馈时，优先调用已注册的平台工具，并在拿到工具结果后第一时间用简洁自然的话播报核心数据。"
    ),
}

DEFAULT_INSTRUCTIONS = (
    "回答尽量控制在 2-4 句话以内，适合实时语音播报；遇到异步耗时的视频检测工具时，先简短告知用户正在后台跑检测，请稍等几秒，期间可以继续聊别的问题。"
)

# Stable tool definitions (order, names, descriptions kept verbatim across sessions per MOSS-Live best practices)
PLATFORM_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "get_offshore_fire_assets",
        "description": "查询海上平台烟火安防模块本地已部署的6个轻量化检测模型（F1-F6）与6段测试视频清单及基准指标",
        "execution_mode": "sync",
        "read_only": True,
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "type": "function",
        "name": "run_offshore_fire_check",
        "description": "对指定海上平台测试视频执行三区协同烟火检测（含海雾退化仿真、LAB-CLAHE增强与CW-CUSUM序贯决策），返回告警次数、首报时间与窄带速率",
        "execution_mode": "async_query",
        "read_only": True,
        "parameters": {
            "type": "object",
            "properties": {
                "video_key": {
                    "type": "string",
                    "description": "测试视频标识，可选 pos_factory_fire（工厂火灾）、pos_fire_01（早期明火）、pos_fire_02（强火焰）、neg_workstation（中控室）、neg_crowd（人群）、neg_outdoor_road（室外强光）",
                },
                "model_code": {
                    "type": "string",
                    "description": "模型编号，可选 F4（推荐YOLO11s-Fire）、F5（低误报YOLO26s-FS）、F6（极速ONNX）、F2、F1、F3",
                },
                "fog_beta": {
                    "type": "number",
                    "description": "海雾散射系数 beta，范围 0.0 到 1.2，0 表示晴朗，0.8 表示浓海雾",
                },
                "clahe_mode": {
                    "type": "string",
                    "description": "LAB-CLAHE 增强门控模式：auto（自动门控）、always（强制开启）、off（关闭）",
                },
            },
            "required": ["video_key"],
        },
    },
    {
        "type": "function",
        "name": "record_offshore_alarm_feedback",
        "description": "记录中控室值班员对海上平台烟火告警的复核结论（确认真实火险或标记误报回灌）并给出CW-CUSUM阈值调整建议",
        "execution_mode": "async_effect",
        "read_only": False,
        "parameters": {
            "type": "object",
            "properties": {
                "verdict": {
                    "type": "string",
                    "description": "复核结论：confirm_fire（确认真实火险）或 false_alarm（标记误报并回灌）",
                },
                "model_code": {"type": "string", "description": "模型编号，如 F4"},
                "video_name": {"type": "string", "description": "告警来源场景或视频名称"},
                "cusum_h": {"type": "number", "description": "当前 CW-CUSUM 阈值 h*，默认 5.5"},
                "note": {"type": "string", "description": "值班员备注"},
            },
            "required": ["verdict"],
        },
    },
    {
        "type": "function",
        "name": "get_platform_overview",
        "description": "查询 Tiger AI Platform 本地模型仓库概览（模型目录总数、海上平台安防状态与近期复核记录数）",
        "execution_mode": "sync",
        "read_only": True,
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
]


class MossLiveError(RuntimeError):
    """Domain error for MOSS-Live integration."""


def get_api_key() -> str:
    return (os.getenv("MOSS_API_KEY") or getattr(Config, "MOSS_API_KEY", "") or "").strip()


def get_ws_url(model: str | None = None, user: str | None = None) -> str:
    base = (os.getenv("MOSS_LIVE_WS_URL") or getattr(Config, "MOSS_LIVE_WS_URL", "wss://api.mosi.cn/v1/realtime")).strip()
    mdl = (model or os.getenv("MOSS_LIVE_MODEL") or getattr(Config, "MOSS_LIVE_MODEL", "moss-live-1.0")).strip()
    params = {"model": mdl}
    if user:
        params["user"] = user
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}{urlencode(params)}"


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 10:
        return "***"
    return f"{key[:6]}...{key[-4:]}"


def get_config_status() -> dict[str, Any]:
    key = get_api_key()
    saved_report = None
    if REPORT_JSON.exists():
        try:
            saved_report = json.loads(REPORT_JSON.read_text(encoding="utf-8"))
        except Exception:
            saved_report = None
    return {
        "configured": bool(key),
        "apiKeyMasked": mask_key(key),
        "model": os.getenv("MOSS_LIVE_MODEL") or getattr(Config, "MOSS_LIVE_MODEL", "moss-live-1.0"),
        "wsUrl": os.getenv("MOSS_LIVE_WS_URL") or getattr(Config, "MOSS_LIVE_WS_URL", "wss://api.mosi.cn/v1/realtime"),
        "voices": DEFAULT_VOICES,
        "persona": DEFAULT_PERSONA,
        "instructions": DEFAULT_INSTRUCTIONS,
        "tools": PLATFORM_TOOLS,
        "savedReport": saved_report,
    }


def execute_platform_tool(name: str, raw_arguments: str | dict[str, Any]) -> dict[str, Any]:
    """Execute one of the registered Tiger AI Platform tools and return JSON-serializable result."""
    if isinstance(raw_arguments, str):
        try:
            args = json.loads(raw_arguments) if raw_arguments.strip() else {}
        except json.JSONDecodeError:
            args = {}
    elif isinstance(raw_arguments, dict):
        args = raw_arguments
    else:
        args = {}

    t0 = time.perf_counter()
    from services import offshore_fire as of_svc

    if name == "get_offshore_fire_assets":
        assets = of_svc.list_assets()
        bm = (assets.get("benchmark") or {}).get("exp1_benchmark") or {}
        res = {
            "models": [
                {
                    "code": m["code"],
                    "name": m["name"],
                    "format": m["format"],
                    "ready": m["exists"],
                    "f1": round(bm[m["code"]]["f1"] * 100, 1) if m["code"] in bm else None,
                    "fpr": round(bm[m["code"]]["fpr"] * 100, 1) if m["code"] in bm else None,
                    "latency_ms": bm[m["code"]]["median_ms"] if m["code"] in bm else None,
                }
                for m in assets["models"]
            ],
            "videos": [
                {"key": v["key"], "name": v["name"], "category": v["category"], "ready": v["exists"]}
                for v in assets["videos"]
            ],
        }
    elif name == "run_offshore_fire_check":
        video_key = str(args.get("video_key") or "pos_factory_fire")
        model_code = str(args.get("model_code") or "F4")
        fog_beta = float(args.get("fog_beta") if args.get("fog_beta") is not None else 0.8)
        clahe_mode = str(args.get("clahe_mode") or "auto")
        out = of_svc.run_three_zone_analysis(
            video_key=video_key,
            model_code=model_code,
            fog_beta=fog_beta,
            clahe_mode=clahe_mode,
            max_frames=12,
        )
        res = {
            "summary": out["summary"],
            "conclusion": (
                f"检测到 {out['summary']['cusumAlarms']} 次 CW-CUSUM 火险告警（首报 {out['summary']['firstCusumSec']} 秒），"
                f"对比传统二值3帧触发 {out['summary']['binaryAlarms']} 次，纯CPU中位推理 {out['summary']['medianInferMs']} 毫秒，"
                f"海事VSAT窄带回传速率 {out['summary']['estimatedKbps']} kbps（预算20 kbps以内）。"
            ),
        }
        return {
            "tool": name,
            "arguments": args,
            "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
            "result": res,
            "uiSync": out,
        }
    elif name == "record_offshore_alarm_feedback":
        entry = of_svc.record_operator_feedback(
            verdict=str(args.get("verdict") or "confirm_fire"),
            model_code=str(args.get("model_code") or "F4"),
            video_name=str(args.get("video_name") or "海上平台实时语音复核"),
            cusum_h=float(args.get("cusum_h") if args.get("cusum_h") is not None else 5.5),
            note=str(args.get("note") or "由 MOSS-Live 语音指挥官提交"),
            operator="MOSS-Live语音指挥官",
        )
        res = {"saved": True, "entry": entry}
    elif name == "get_platform_overview":
        models_dir = BACKEND_ROOT / "uploads" / "models"
        n_dirs = len([p for p in models_dir.iterdir() if p.is_dir()]) if models_dir.exists() else 0
        fb = of_svc.list_feedback(limit=50)
        res = {
            "platform": "Tiger AI Platform (CV_PyhonVue_Tigerpro)",
            "localModelRepos": n_dirs,
            "offshoreFireModelsReady": 6,
            "offshoreTestVideosReady": 6,
            "recentFeedbackCount": len(fb),
        }
    else:
        res = {"error": f"未知工具: {name}"}

    return {
        "tool": name,
        "arguments": args,
        "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
        "result": res,
    }


async def _async_test_connection(
    model: str | None = None,
    voice_id: str | None = None,
    enable_tools: bool = True,
    negotiate_video: bool = True,
) -> dict[str, Any]:
    api_key = get_api_key()
    if not api_key:
        raise MossLiveError("未配置 MOSS_API_KEY，请在 backend/.env 中设置")

    url = get_ws_url(model=model)
    headers = {"Authorization": f"Bearer {api_key}"}
    steps: list[dict[str, Any]] = []
    t_all = time.perf_counter()

    async with websockets.connect(url, additional_headers=headers, open_timeout=15, close_timeout=5, ping_interval=None) as ws:
        t_hs = round((time.perf_counter() - t_all) * 1000.0, 1)
        steps.append({"step": "ws_handshake", "ok": True, "ms": t_hs, "detail": url})

        async def recv_until(target_actions: set[str], timeout: float = 12.0) -> dict[str, Any]:
            deadline = time.perf_counter() + timeout
            while True:
                rem = deadline - time.perf_counter()
                if rem <= 0:
                    raise TimeoutError(f"等待事件 {target_actions} 超时")
                raw = await asyncio.wait_for(ws.recv(), timeout=rem)
                if isinstance(raw, bytes):
                    continue
                msg = json.loads(raw)
                act = msg.get("action") or msg.get("type")
                if act in target_actions or act == "error":
                    return msg

        # 1. attach_session
        t0 = time.perf_counter()
        await ws.send(json.dumps({"action": "attach_session", "session_id": None}))
        ev_att = await recv_until({"session_attached"})
        session_id = (ev_att.get("data") or {}).get("session_id")
        steps.append({
            "step": "attach_session",
            "ok": ev_att.get("action") == "session_attached" and bool(session_id),
            "ms": round((time.perf_counter() - t0) * 1000.0, 1),
            "sessionId": session_id,
        })

        # 2. session.update (persona + instructions + 4 platform tools)
        t0 = time.perf_counter()
        upd_payload: dict[str, Any] = {
            "action": "session.update",
            "session": {
                "persona": DEFAULT_PERSONA,
                "instructions": DEFAULT_INSTRUCTIONS,
            },
        }
        if enable_tools:
            upd_payload["session"]["tools"] = PLATFORM_TOOLS
        await ws.send(json.dumps(upd_payload, ensure_ascii=False))
        ev_upd = await recv_until({"session.updated"})
        upd_err = (ev_upd.get("data") or {}).get("error", "")
        steps.append({
            "step": "session.update",
            "ok": ev_upd.get("action") == "session.updated" and not upd_err,
            "ms": round((time.perf_counter() - t0) * 1000.0, 1),
            "toolsCount": len(PLATFORM_TOOLS) if enable_tools else 0,
            "error": upd_err,
        })

        # 3. change_voice
        vid = voice_id or DEFAULT_VOICES[0]["id"]
        t0 = time.perf_counter()
        await ws.send(json.dumps({"action": "change_voice", "voice_name": vid}))
        ev_v = await recv_until({"voice_changed"})
        steps.append({
            "step": "change_voice",
            "ok": ev_v.get("action") == "voice_changed",
            "ms": round((time.perf_counter() - t0) * 1000.0, 1),
            "voiceId": vid,
        })

        # 4. media.mode + media.configure (video codec negotiation)
        if negotiate_video:
            t0 = time.perf_counter()
            await ws.send(json.dumps({"action": "media.mode", "binary_protocol": "tagged-v1"}))
            await ws.send(json.dumps({
                "action": "media.configure",
                "profile": "standard",
                "video": {"stream": {"codecs": ["vp8", "h264"]}},
            }))
            ev_m = await recv_until({"media.configured"})
            mdata = ev_m.get("data") or {}
            vcodec = ((mdata.get("video") or {}).get("stream") or {}).get("codec")
            steps.append({
                "step": "media.configure",
                "ok": ev_m.get("action") == "media.configured" and not mdata.get("error"),
                "ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "negotiatedCodec": vcodec,
                "error": mdata.get("error", ""),
            })

    return {
        "ok": all(s["ok"] for s in steps),
        "model": model or os.getenv("MOSS_LIVE_MODEL") or "moss-live-1.0",
        "totalMs": round((time.perf_counter() - t_all) * 1000.0, 1),
        "steps": steps,
    }


def test_realtime_connection(
    model: str | None = None,
    voice_id: str | None = None,
    enable_tools: bool = True,
    negotiate_video: bool = True,
) -> dict[str, Any]:
    return asyncio.run(_async_test_connection(model, voice_id, enable_tools, negotiate_video))


def proxy_browser_ws(
    client_ws: Any,
    model: str | None = None,
    voice_id: str | None = None,
    enable_tools: bool = True,
    persona_prompt: str | None = None,
) -> None:
    """Bridge a Flask-Sock browser WebSocket to wss://api.mosi.cn/v1/realtime with live tool execution."""
    api_key = get_api_key()
    if not api_key:
        client_ws.send(json.dumps({"action": "proxy.error", "data": {"message": "服务端未配置 MOSS_API_KEY"}}))
        return

    url = get_ws_url(model=model)
    headers = {"Authorization": f"Bearer {api_key}"}

    async def _run_bridge() -> None:
        handled_calls: set[str] = set()
        pending_create_calls: set[str] = set()

        async with websockets.connect(url, additional_headers=headers, open_timeout=15, close_timeout=5, ping_interval=None) as upstream:
            loop = asyncio.get_running_loop()
            send_queue: asyncio.Queue[str | bytes | None] = asyncio.Queue()

            def _browser_reader() -> None:
                try:
                    while True:
                        msg = client_ws.receive()
                        if msg is None:
                            break
                        loop.call_soon_threadsafe(send_queue.put_nowait, msg)
                except Exception:
                    pass
                finally:
                    loop.call_soon_threadsafe(send_queue.put_nowait, None)

            reader_thread = threading.Thread(target=_browser_reader, daemon=True)
            reader_thread.start()

            async def _upstream_sender() -> None:
                while True:
                    item = await send_queue.get()
                    if item is None:
                        break
                    await upstream.send(item)

            async def _execute_tool_async(call_id: str, name: str, arguments: str) -> None:
                try:
                    client_ws.send(json.dumps({
                        "action": "proxy.tool.started",
                        "data": {"call_id": call_id, "name": name, "arguments": arguments},
                    }, ensure_ascii=False))
                except Exception:
                    pass
                out = await asyncio.to_thread(execute_platform_tool, name, arguments)
                pending_create_calls.add(call_id)
                await upstream.send(json.dumps({
                    "action": "conversation.item.create",
                    "item": {
                        "type": "function_call_output",
                        "call_id": call_id,
                        "output": json.dumps(out["result"], ensure_ascii=False),
                    },
                }, ensure_ascii=False))
                try:
                    client_ws.send(json.dumps({
                        "action": "proxy.tool.completed",
                        "data": {"call_id": call_id, **out},
                    }, ensure_ascii=False))
                except Exception:
                    pass

            async def _upstream_receiver() -> None:
                async for msg in upstream:
                    if isinstance(msg, bytes):
                        client_ws.send(msg)
                        continue
                    try:
                        parsed = json.loads(msg)
                    except Exception:
                        client_ws.send(msg)
                        continue

                    act = parsed.get("action")
                    data = parsed.get("data") or {}

                    # Auto-bootstrap session.update + voice right after session_attached
                    if act == "session_attached":
                        persona = dict(DEFAULT_PERSONA)
                        if persona_prompt:
                            persona["prompt"] = persona_prompt
                        upd = {
                            "action": "session.update",
                            "session": {
                                "persona": persona,
                                "instructions": DEFAULT_INSTRUCTIONS,
                                "tools": PLATFORM_TOOLS if enable_tools else [],
                            },
                        }
                        await upstream.send(json.dumps(upd, ensure_ascii=False))
                        if voice_id:
                            await upstream.send(json.dumps({"action": "change_voice", "voice_name": voice_id}))

                    # Intercept tool calls and run locally without blocking audio
                    if act == "response.function_call_arguments.done":
                        cid = data.get("call_id")
                        if cid and cid not in handled_calls:
                            handled_calls.add(cid)
                            asyncio.create_task(_execute_tool_async(cid, data.get("name", ""), data.get("arguments", "{}")))

                    elif act == "conversation.item.created":
                        item = data.get("item") or {}
                        cid = item.get("call_id")
                        if cid and cid in pending_create_calls:
                            pending_create_calls.discard(cid)
                            await upstream.send(json.dumps({
                                "action": "response.create",
                                "response": {"call_ids": [cid]},
                            }))

                    client_ws.send(msg)

            sender_task = asyncio.create_task(_upstream_sender())
            recv_task = asyncio.create_task(_upstream_receiver())
            done, pending = await asyncio.wait({sender_task, recv_task}, return_when=asyncio.FIRST_COMPLETED)
            for p in pending:
                p.cancel()

    try:
        asyncio.run(_run_bridge())
    except Exception as exc:  # noqa: BLE001
        try:
            client_ws.send(json.dumps({"action": "proxy.error", "data": {"message": str(exc)}}, ensure_ascii=False))
        except Exception:
            pass
