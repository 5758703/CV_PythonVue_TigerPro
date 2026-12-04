# -*- coding: utf-8 -*-
"""Offshore Platform 3-Zone Fire/Smoke Monitoring API (/api/ai/offshore-fire)."""
from __future__ import annotations

from flask import Blueprint, jsonify, request, send_file

from security import permission_required
from services import offshore_fire as engine

offshore_fire_bp = Blueprint("offshore_fire", __name__, url_prefix="/api/ai/offshore-fire")


def _as_float(val, default: float) -> float:
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _as_int(val, default: int) -> int:
    if val is None or val == "":
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _as_bool(val, default: bool = True) -> bool:
    if val is None or val == "":
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("1", "true", "yes", "on")


@offshore_fire_bp.get("/assets")
@permission_required("ai:model:query")
def assets():
    """List local models (F1-F6), staged offshore test videos, risk presets & benchmark."""
    return jsonify(code=0, message="ok", data=engine.list_assets())


@offshore_fire_bp.get("/video/<video_key>")
@permission_required("ai:model:query")
def stream_video(video_key: str):
    """Serve a staged local test video for frontend playback."""
    try:
        vpath = engine.resolve_video_path(video_key)
    except engine.OffshoreFireError as exc:
        return jsonify(code=404, message=str(exc)), 404
    return send_file(str(vpath), mimetype="video/mp4", conditional=True)


@offshore_fire_bp.post("/preview-degradation")
@permission_required("ai:model:query")
def preview_degradation():
    """Instant single-frame comparison: Clean vs Degraded vs LAB-CLAHE Enhanced."""
    body = request.get_json(silent=True) or {}
    video_key = (body.get("videoKey") or "pos_factory_fire").strip()
    model_code = (body.get("modelCode") or "F4").strip()
    try:
        data = engine.preview_degradation(
            video_key=video_key,
            model_code=model_code,
            frame_ratio=_as_float(body.get("frameRatio"), 0.35),
            fog_beta=_as_float(body.get("fogBeta"), 0.8),
            blur_sigma=_as_float(body.get("blurSigma"), 0.0),
            low_gamma=_as_float(body.get("lowGamma"), 1.0),
            conf_op=_as_float(body.get("confOp"), 0.35),
        )
    except engine.OffshoreFireError as exc:
        return jsonify(code=400, message=str(exc), data=None), 400
    except Exception as exc:  # noqa: BLE001
        return jsonify(code=500, message=f"退化预览失败: {exc}", data=None), 500
    return jsonify(code=0, message="ok", data=data)


@offshore_fire_bp.post("/analyze")
@permission_required("ai:model:query")
def analyze():
    """Run the full 3-zone hierarchical offshore fire monitoring pipeline."""
    if request.content_type and "multipart/form-data" in request.content_type:
        src = request.form
        up = request.files.get("file")
        video_bytes = up.read() if up and up.filename else None
        video_filename = up.filename if up and up.filename else None
    else:
        src = request.get_json(silent=True) or {}
        video_bytes = None
        video_filename = None

    video_key = (src.get("videoKey") or "").strip() or None
    model_code = (src.get("modelCode") or "F4").strip()
    clahe_mode = (src.get("claheMode") or "auto").strip().lower()
    if clahe_mode not in ("auto", "always", "off"):
        clahe_mode = "auto"

    try:
        data = engine.run_three_zone_analysis(
            video_key=video_key,
            video_bytes=video_bytes,
            video_filename=video_filename,
            model_code=model_code,
            fog_beta=_as_float(src.get("fogBeta"), 0.0),
            blur_sigma=_as_float(src.get("blurSigma"), 0.0),
            low_gamma=_as_float(src.get("lowGamma"), 1.0),
            clahe_mode=clahe_mode,
            cusum_h=_as_float(src.get("cusumH"), 5.5),
            binary_n=_as_int(src.get("binaryN"), 3),
            cooldown_sec=_as_float(src.get("cooldownSec"), 30.0),
            conf_op=_as_float(src.get("confOp"), 0.35),
            enable_dynamic_filter=_as_bool(src.get("enableDynamicFilter"), True),
            area_pulse_min=_as_float(src.get("areaPulseMin"), 0.04),
            sample_fps=_as_float(src.get("sampleFps"), 5.0),
            max_frames=min(120, max(10, _as_int(src.get("maxFrames"), 40))),
        )
    except engine.OffshoreFireError as exc:
        return jsonify(code=400, message=str(exc), data=None), 400
    except Exception as exc:  # noqa: BLE001
        return jsonify(code=500, message=f"三区协同监测分析失败: {exc}", data=None), 500
    return jsonify(code=0, message="分析完成", data=data)


@offshore_fire_bp.post("/feedback")
@permission_required("ai:model:query")
def feedback():
    """Record Zone 3 CCR/ROC operator verification & hard-negative feedback."""
    body = request.get_json(silent=True) or {}
    try:
        entry = engine.record_operator_feedback(
            verdict=(body.get("verdict") or "").strip(),
            model_code=(body.get("modelCode") or "F4").strip(),
            video_name=(body.get("videoName") or "").strip(),
            cusum_h=_as_float(body.get("cusumH"), 5.5),
            note=str(body.get("note") or ""),
            operator=str(body.get("operator") or "CCR值班员"),
        )
    except engine.OffshoreFireError as exc:
        return jsonify(code=400, message=str(exc), data=None), 400
    return jsonify(code=0, message="反馈已入库闭环", data=entry)
