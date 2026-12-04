# -*- coding: utf-8 -*-
"""Offshore Platform 3-Zone Hierarchical Fire/Smoke Visual Safety Monitoring Service.

Implements the complete methodology from the SCI-grade offshore platform paper:
  - Zone 1 (Ex-d Hazardous Area): Video ingestion + Koschmieder sea-fog / PSF oil-film blur /
    Gamma low-light physical degradation simulation & optical quality assessment.
  - Zone 2 (Explosion-Proof Edge Node, Pure CPU): Degradation-gated LAB-CLAHE restoration +
    6 heterogeneous local YOLO fire/smoke detectors (F1-F6) + Risk-Calibrated Confidence-Weighted
    CUSUM (CW-CUSUM) vs Binary N-Frame comparison + Spatio-Temporal Dynamic Persistence Filter.
  - Zone 3 (CCR / ROC Narrowband Telemetry Loop): Compact event-only VSAT packet generation
    (<20 kbps) + operator verification & hard-negative feedback persistence.
"""
from __future__ import annotations

import base64
import json
import math
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np

BACKEND_ROOT = Path(__file__).resolve().parent.parent
UPLOADS_DIR = BACKEND_ROOT / "uploads"
MODELS_ROOT = UPLOADS_DIR / "models"
OFFSHORE_DIR = UPLOADS_DIR / "offshore_fire"
VIDEOS_ROOT = OFFSHORE_DIR / "videos"
BENCHMARK_JSON = OFFSHORE_DIR / "benchmark_results.json"
FEEDBACK_JSON = OFFSHORE_DIR / "feedback_log.json"

FIRE_KEYWORDS = ("fire", "smoke", "flame")

# Default Laplace-smoothed 10-bin log-likelihood ratio table calibrated on F4 (YOLO11s-Fire)
DEFAULT_LLR_BINS = [
    -2.823, -0.620, -0.645, 0.117, 1.902,
    1.811, 2.308, 2.505, 2.350, 3.529,
]

OFFSHORE_MODELS: list[dict[str, Any]] = [
    {
        "code": "F4",
        "name": "YOLO11s-Fire",
        "label": "F4 · YOLO11s-Fire（推荐高精度）",
        "format": "PyTorch",
        "domain": "专用烟火",
        "relPath": "leeyunjai-yolo11-firedetect/firedetect-11s.pt",
        "recommended": True,
        "notes": "基准综合最优（F1=90.5%，AUC=0.9683，纯CPU约4.8帧/s），配合LAB-CLAHE可完全恢复海雾召回率。",
    },
    {
        "code": "F5",
        "name": "YOLO26s-FS",
        "label": "F5 · YOLO26s-FS（低误报均衡）",
        "format": "PyTorch",
        "domain": "专用烟火",
        "relPath": "SalahALHaismawi-yolov26-fire-detection/best.pt",
        "recommended": True,
        "notes": "负样本误报率极低（0.8%，纯CPU约5.5帧/s），对海雾与暗光具备天然鲁棒性。",
    },
    {
        "code": "F6",
        "name": "YOLO11n-Multi",
        "label": "F6 · YOLO11n-Multi（极速ONNX/零误报）",
        "format": "ONNX",
        "domain": "88类多任务",
        "relPath": "sec-fire-collision-yolo11/collision_fire_yolo11.onnx",
        "recommended": False,
        "notes": "纯CPU中位时延仅82.5ms（12.1帧/s）且零误报，适合低算力防爆盒子多路并发初筛。",
    },
    {
        "code": "F2",
        "name": "YOLOv8n-ONNX",
        "label": "F2 · YOLOv8n-ONNX（轻量通用）",
        "format": "ONNX",
        "domain": "通用烟火",
        "relPath": "sec-fire-yolov8n/fire_smoke_yolov8n.onnx",
        "recommended": False,
        "notes": "ONNX轻量部署（8.7帧/s，误报率1.6%），可作为低算力基线对照。",
    },
    {
        "code": "F1",
        "name": "YOLOv8n-FS",
        "label": "F1 · YOLOv8n-FS（高误报反例）",
        "format": "PyTorch",
        "domain": "通用烟火",
        "relPath": "rabahdev-fire-smoke-yolov8n/best.pt",
        "recommended": False,
        "notes": "人群/暖色衣物场景误报高达20.9%，用于演示未做本地负样本验收的风险。",
    },
    {
        "code": "F3",
        "name": "YOLOv10n-Forest",
        "label": "F3 · YOLOv10n-Forest（跨域森林火反例）",
        "format": "PyTorch",
        "domain": "森林火(跨域)",
        "relPath": "touati-kamel-yolov10n-forest-fire-detection/best.pt",
        "recommended": False,
        "notes": "跨领域森林火权重，在近景工业烟火上召回率0%，用于演示域漂移失效。",
    },
]

OFFSHORE_VIDEOS: list[dict[str, Any]] = [
    {
        "key": "pos_factory_fire",
        "name": "工业装置火灾与浓烟（正样本）",
        "filename": "工厂火灾.mp4",
        "category": "positive",
        "scene": "工艺甲板/厂区起火与浓烟扩散",
    },
    {
        "key": "pos_fire_01",
        "name": "早期明火与烟羽（正样本）",
        "filename": "烟火01.mp4",
        "category": "positive",
        "scene": "局部明火起燃与初期烟雾",
    },
    {
        "key": "pos_fire_02",
        "name": "强火焰动态燃烧（正样本）",
        "filename": "烟火02.mp4",
        "category": "positive",
        "scene": "高亮度火焰剧烈脉动场景",
    },
    {
        "key": "neg_workstation",
        "name": "中控室值班工位（负样本干扰）",
        "filename": "人员离岗测试视频01.mp4",
        "category": "negative",
        "scene": "室内照明与屏幕反光无火险场景",
    },
    {
        "key": "neg_crowd",
        "name": "人员密集作业区（负样本干扰）",
        "filename": "人群01.mp4",
        "category": "negative",
        "scene": "暖色衣物与人员密集运动干扰",
    },
    {
        "key": "neg_outdoor_road",
        "name": "室外强光与车流反光（负样本干扰）",
        "filename": "行人和车辆视频.mp4",
        "category": "negative",
        "scene": "强日照反光与红橙警示标识干扰",
    },
]

_MODEL_CACHE: dict[str, tuple[Any, set[int]]] = {}
_CACHE_LOCK = threading.Lock()


class OffshoreFireError(RuntimeError):
    """Domain error for offshore fire monitoring."""


def _model_entry(code: str) -> dict[str, Any]:
    for m in OFFSHORE_MODELS:
        if m["code"].upper() == (code or "").upper():
            return m
    raise OffshoreFireError(f"未知的烟火模型编号: {code}")


def _video_entry(key: str) -> dict[str, Any]:
    for v in OFFSHORE_VIDEOS:
        if v["key"] == key:
            return v
    raise OffshoreFireError(f"未知的测试视频标识: {key}")


def resolve_model_path(code: str) -> Path:
    entry = _model_entry(code)
    p = (MODELS_ROOT / entry["relPath"]).resolve()
    if not p.exists():
        raise OffshoreFireError(f"本地模型权重不存在: {entry['relPath']}")
    return p


def resolve_video_path(key: str) -> Path:
    entry = _video_entry(key)
    p = (VIDEOS_ROOT / entry["filename"]).resolve()
    if p.exists():
        return p
    # Fallback to docs/test_data/video if not staged yet
    fallback = (BACKEND_ROOT.parent / "docs" / "test_data" / "video" / entry["filename"]).resolve()
    if fallback.exists():
        return fallback
    raise OffshoreFireError(f"本地测试视频不存在: {entry['filename']}")


def _fire_class_ids(names_dict: dict[int, str]) -> set[int]:
    ids: set[int] = set()
    for i, name in names_dict.items():
        low = str(name).lower()
        if any(kw in low for kw in FIRE_KEYWORDS) and "hydrant" not in low:
            ids.add(int(i))
    return ids


def _load_yolo_model(code: str) -> tuple[Any, set[int]]:
    key = code.upper()
    with _CACHE_LOCK:
        if key in _MODEL_CACHE:
            return _MODEL_CACHE[key]
    wpath = resolve_model_path(key)
    from ultralytics import YOLO

    model = YOLO(str(wpath), task="detect")
    fids = _fire_class_ids(model.names)
    with _CACHE_LOCK:
        # Keep at most 3 models in memory to bound RAM on CPU servers
        if len(_MODEL_CACHE) >= 3:
            oldest = next(iter(_MODEL_CACHE))
            _MODEL_CACHE.pop(oldest, None)
        _MODEL_CACHE[key] = (model, fids)
    return model, fids


# ---------------------------------------------------------------------------
# Zone 1: Maritime Physical Optical Degradation & Quality Gate
# ---------------------------------------------------------------------------
def degrade_sea_fog(img: np.ndarray, beta: float, airlight: float = 218.0) -> np.ndarray:
    """Koschmieder atmospheric scattering sea-fog model with horizon depth proxy."""
    if beta <= 1e-6:
        return img.copy()
    h = img.shape[0]
    y = np.linspace(1.0, 0.4, h, dtype=np.float32)[:, None, None]
    t = np.exp(-float(beta) * y)
    out = img.astype(np.float32) * t + float(airlight) * (1.0 - t)
    return np.clip(out, 0, 255).astype(np.uint8)


def degrade_oil_blur(img: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian PSF blur modeling salt-spray film, oil fouling, and platform vibration."""
    if sigma <= 1e-6:
        return img.copy()
    k = max(3, int(round(float(sigma) * 6)) | 1)
    return cv2.GaussianBlur(img, (k, k), sigmaX=float(sigma), sigmaY=float(sigma))


def degrade_low_light(img: np.ndarray, gamma: float) -> np.ndarray:
    """Nonlinear gamma exposure attenuation modeling offshore night-shift illumination."""
    if abs(float(gamma) - 1.0) <= 1e-6:
        return img.copy()
    table = np.array([((i / 255.0) ** float(gamma)) * 255.0 for i in range(256)], dtype=np.uint8)
    return cv2.LUT(img, table)


def apply_maritime_degradation(
    img: np.ndarray,
    fog_beta: float = 0.0,
    blur_sigma: float = 0.0,
    low_gamma: float = 1.0,
) -> np.ndarray:
    out = img.copy()
    if fog_beta > 0:
        out = degrade_sea_fog(out, fog_beta)
    if blur_sigma > 0:
        out = degrade_oil_blur(out, blur_sigma)
    if abs(low_gamma - 1.0) > 1e-6:
        out = degrade_low_light(out, low_gamma)
    return out


def assess_optical_quality(img: np.ndarray) -> dict[str, Any]:
    """Compute lightweight CPU optical quality indicators for degradation gating."""
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l_ch = lab[:, :, 0]
    contrast = float(np.std(l_ch))
    mean_luma = float(np.mean(l_ch))
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    low_contrast = contrast < 48.0
    low_light = mean_luma < 75.0
    lens_fouled = sharpness < 45.0
    return {
        "contrast": round(contrast, 2),
        "meanLuma": round(mean_luma, 2),
        "sharpness": round(sharpness, 2),
        "needsClahe": bool(low_contrast or low_light),
        "lensFouled": bool(lens_fouled),
    }


def enhance_clahe_lab(img: np.ndarray, clip_limit: float = 2.5) -> tuple[np.ndarray, float]:
    """Lightweight LAB-space luminance CLAHE preserving fire chromaticity."""
    t0 = time.perf_counter()
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=float(clip_limit), tileGridSize=(8, 8))
    l2 = clahe.apply(l_ch)
    out = cv2.cvtColor(cv2.merge((l2, a_ch, b_ch)), cv2.COLOR_LAB2BGR)
    ms = (time.perf_counter() - t0) * 1000.0
    return out, round(ms, 2)


# ---------------------------------------------------------------------------
# Zone 2: CW-CUSUM, Binary N-Frame, and Dynamic Persistence Filter
# ---------------------------------------------------------------------------
class CwCusumEngine:
    """Risk-Calibrated Confidence-Weighted CUSUM sequential decision engine."""

    def __init__(
        self,
        threshold_h: float = 5.5,
        cooldown_sec: float = 30.0,
        llr_bins: list[float] | None = None,
    ) -> None:
        self.threshold_h = float(threshold_h)
        self.cooldown_sec = float(cooldown_sec)
        self.llr_bins = list(llr_bins or DEFAULT_LLR_BINS)
        self.S = 0.0
        self.last_fire_time = -1e9

    def llr(self, conf: float) -> float:
        c = max(0.0, min(1.0, float(conf)))
        idx = min(int(c * len(self.llr_bins)), len(self.llr_bins) - 1)
        return float(self.llr_bins[idx])

    def update(self, conf: float, timestamp_sec: float) -> dict[str, Any]:
        inc = self.llr(conf)
        self.S = max(0.0, self.S + inc)
        ready = (self.S >= self.threshold_h) and ((timestamp_sec - self.last_fire_time) >= self.cooldown_sec)
        s_snapshot = round(self.S, 3)
        if ready:
            self.last_fire_time = float(timestamp_sec)
            self.S = 0.0
        return {"llr": round(inc, 3), "cusumS": s_snapshot, "triggered": bool(ready)}


class BinaryNFrameEngine:
    """Traditional hard-threshold consecutive N-frame confirmation baseline."""

    def __init__(self, n_confirm: int = 3, conf_op: float = 0.35, cooldown_sec: float = 30.0) -> None:
        self.n_confirm = max(1, int(n_confirm))
        self.conf_op = float(conf_op)
        self.cooldown_sec = float(cooldown_sec)
        self.streak = 0
        self.last_fire_time = -1e9

    def update(self, conf: float, timestamp_sec: float) -> dict[str, Any]:
        if conf >= self.conf_op:
            self.streak += 1
        else:
            self.streak = 0
        ready = (self.streak >= self.n_confirm) and ((timestamp_sec - self.last_fire_time) >= self.cooldown_sec)
        streak_snap = self.streak
        if ready:
            self.last_fire_time = float(timestamp_sec)
            self.streak = 0
        return {"streak": streak_snap, "triggered": bool(ready)}


class DynamicPersistenceFilter:
    """Spatio-temporal area-pulsation & centroid-displacement filter against static glare."""

    def __init__(self, area_pulse_min: float = 0.04, window: int = 6) -> None:
        self.area_pulse_min = float(area_pulse_min)
        self.window = max(2, int(window))
        self.prev_box: tuple[float, float, float] | None = None
        self.pulses: list[float] = []
        self.disps: list[float] = []

    def update(self, box_norm: tuple[float, float, float] | None) -> dict[str, Any]:
        pulse = 0.0
        disp = 0.0
        if box_norm is not None and self.prev_box is not None and self.prev_box[0] > 1e-5:
            pulse = abs(box_norm[0] - self.prev_box[0]) / self.prev_box[0]
            disp = math.hypot(box_norm[1] - self.prev_box[1], box_norm[2] - self.prev_box[2])
            self.pulses.append(pulse)
            self.disps.append(disp)
            if len(self.pulses) > self.window:
                self.pulses.pop(0)
                self.disps.pop(0)
        if box_norm is not None:
            self.prev_box = box_norm
        med_pulse = float(np.median(self.pulses)) if self.pulses else pulse
        # Pass if enough dynamic area pulsation (or too few samples yet to reject)
        passed = (len(self.pulses) < 2) or (med_pulse >= self.area_pulse_min)
        return {
            "areaPulse": round(pulse, 4),
            "medianPulse": round(med_pulse, 4),
            "centroidDisp": round(disp, 5),
            "dynamicPassed": bool(passed),
        }


def _encode_jpg_b64(img: np.ndarray, max_width: int = 480, quality: int = 72) -> tuple[str, int]:
    h, w = img.shape[:2]
    if w > max_width:
        nh = max(1, int(round(h * (max_width / float(w)))))
        resized = cv2.resize(img, (max_width, nh))
    else:
        resized = img
    ok, buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        return "", 0
    raw = buf.tobytes()
    return "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii"), len(raw)


def _draw_boxes(img: np.ndarray, detections: list[dict[str, Any]], banner: str = "") -> np.ndarray:
    vis = img.copy()
    for d in detections:
        x1, y1, x2, y2 = [int(round(v)) for v in d["bbox"]]
        color = (0, 69, 255) if "fire" in d["label"].lower() else (235, 165, 30)
        cv2.rectangle(vis, (x1, y1), (x2, y2), color, 2)
        txt = f"{d['label']} {d['conf']:.2f}"
        cv2.putText(vis, txt, (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2, cv2.LINE_AA)
    if banner:
        cv2.rectangle(vis, (0, 0), (vis.shape[1], 28), (15, 23, 42), -1)
        cv2.putText(vis, banner, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
    return vis


def detect_fire_frame(
    model: Any,
    fire_ids: set[int],
    frame: np.ndarray,
    conf_op: float = 0.35,
    imgsz: int = 640,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    res = model.predict(frame, conf=0.05, iou=0.5, imgsz=imgsz, device="cpu", verbose=False)[0]
    ms = (time.perf_counter() - t0) * 1000.0
    h, w = frame.shape[:2]
    max_conf = 0.0
    top_box_norm: tuple[float, float, float] | None = None
    dets: list[dict[str, Any]] = []
    if res.boxes is not None and len(res.boxes) > 0:
        clss = res.boxes.cls.cpu().numpy().astype(int)
        confs = res.boxes.conf.cpu().numpy()
        xyxy = res.boxes.xyxy.cpu().numpy()
        for c, s, b in zip(clss, confs, xyxy):
            if int(c) in fire_ids:
                sf = float(s)
                if sf >= conf_op:
                    dets.append({
                        "label": str(model.names[int(c)]),
                        "conf": round(sf, 4),
                        "bbox": [round(float(v), 1) for v in b.tolist()],
                    })
                if sf > max_conf:
                    max_conf = sf
                    area = max(0.0, (b[2] - b[0]) * (b[3] - b[1])) / float(w * h)
                    cx = 0.5 * (b[0] + b[2]) / float(w)
                    cy = 0.5 * (b[1] + b[3]) / float(h)
                    top_box_norm = (float(area), float(cx), float(cy))
    return {
        "maxConf": round(max_conf, 4),
        "topBoxNorm": top_box_norm,
        "detections": dets,
        "inferMs": round(ms, 2),
    }


def _load_llr_bins() -> list[float]:
    if BENCHMARK_JSON.exists():
        try:
            data = json.loads(BENCHMARK_JSON.read_text(encoding="utf-8"))
            bins = data.get("exp3_decision", {}).get("llr_bins")
            if isinstance(bins, list) and len(bins) == 10:
                return [float(x) for x in bins]
        except Exception:
            pass
    return list(DEFAULT_LLR_BINS)


# ---------------------------------------------------------------------------
# Public API Facade
# ---------------------------------------------------------------------------
def list_assets() -> dict[str, Any]:
    """Return local models (F1-F6), staged test videos, and paper benchmark summary."""
    models_out = []
    for m in OFFSHORE_MODELS:
        p = MODELS_ROOT / m["relPath"]
        models_out.append({
            **m,
            "exists": p.exists(),
            "localPath": str(p),
            "sizeMB": round(p.stat().st_size / 1e6, 2) if p.exists() else 0.0,
        })

    videos_out = []
    for v in OFFSHORE_VIDEOS:
        p = VIDEOS_ROOT / v["filename"]
        exists = p.exists()
        frames = 0
        fps = 0.0
        res_str = ""
        if exists:
            cap = cv2.VideoCapture(str(p))
            frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            fps = round(float(cap.get(cv2.CAP_PROP_FPS) or 30.0), 1)
            res_str = f"{int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))}x{int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))}"
            cap.release()
        videos_out.append({
            **v,
            "exists": exists,
            "localPath": str(p),
            "sizeMB": round(p.stat().st_size / 1e6, 2) if exists else 0.0,
            "frames": frames,
            "fps": fps,
            "resolution": res_str,
        })

    benchmark = None
    if BENCHMARK_JSON.exists():
        try:
            benchmark = json.loads(BENCHMARK_JSON.read_text(encoding="utf-8"))
        except Exception:
            benchmark = None

    return {
        "models": models_out,
        "videos": videos_out,
        "benchmark": benchmark,
        "feedbackHistory": list_feedback(limit=20),
        "riskPresets": [
            {"id": "zone1_critical", "name": "Zone 1 高危区（井口/分离器/压缩机房）", "cusumH": 4.5, "binaryN": 2, "cooldownSec": 20},
            {"id": "zone1_balanced", "name": "Zone 1 标准推荐（平衡误报与时延）", "cusumH": 5.5, "binaryN": 3, "cooldownSec": 30},
            {"id": "zone2_deck", "name": "Zone 2 甲板通道/外围（严控误报）", "cusumH": 7.0, "binaryN": 4, "cooldownSec": 45},
        ],
    }


def preview_degradation(
    video_key: str,
    model_code: str = "F4",
    frame_ratio: float = 0.35,
    fog_beta: float = 0.8,
    blur_sigma: float = 0.0,
    low_gamma: float = 1.0,
    conf_op: float = 0.35,
) -> dict[str, Any]:
    """Instant single-frame comparison: Clean vs Degraded vs LAB-CLAHE Enhanced."""
    vpath = resolve_video_path(video_key)
    cap = cv2.VideoCapture(str(vpath))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    idx = max(0, min(total - 1, int(total * max(0.0, min(0.95, float(frame_ratio))))))
    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
    ok, clean = cap.read()
    cap.release()
    if not ok or clean is None:
        raise OffshoreFireError("无法读取视频样本帧")

    degraded = apply_maritime_degradation(clean, fog_beta=fog_beta, blur_sigma=blur_sigma, low_gamma=low_gamma)
    quality = assess_optical_quality(degraded)
    enhanced, clahe_ms = enhance_clahe_lab(degraded)

    model, fids = _load_yolo_model(model_code)
    d_clean = detect_fire_frame(model, fids, clean, conf_op=conf_op)
    d_deg = detect_fire_frame(model, fids, degraded, conf_op=conf_op)
    d_enh = detect_fire_frame(model, fids, enhanced, conf_op=conf_op)

    b64_clean, _ = _encode_jpg_b64(_draw_boxes(clean, d_clean["detections"], f"Clean | conf={d_clean['maxConf']:.2f}"), 460)
    b64_deg, _ = _encode_jpg_b64(_draw_boxes(degraded, d_deg["detections"], f"Degraded | conf={d_deg['maxConf']:.2f}"), 460)
    b64_enh, _ = _encode_jpg_b64(_draw_boxes(enhanced, d_enh["detections"], f"CLAHE ({clahe_ms:.1f}ms) | conf={d_enh['maxConf']:.2f}"), 460)

    return {
        "videoKey": video_key,
        "modelCode": model_code,
        "frameIndex": idx,
        "quality": quality,
        "claheMs": clahe_ms,
        "clean": {"image": b64_clean, "maxConf": d_clean["maxConf"], "count": len(d_clean["detections"]), "inferMs": d_clean["inferMs"]},
        "degraded": {"image": b64_deg, "maxConf": d_deg["maxConf"], "count": len(d_deg["detections"]), "inferMs": d_deg["inferMs"]},
        "enhanced": {"image": b64_enh, "maxConf": d_enh["maxConf"], "count": len(d_enh["detections"]), "inferMs": d_enh["inferMs"]},
    }


def run_three_zone_analysis(
    video_key: str | None = None,
    video_bytes: bytes | None = None,
    video_filename: str | None = None,
    model_code: str = "F4",
    fog_beta: float = 0.0,
    blur_sigma: float = 0.0,
    low_gamma: float = 1.0,
    clahe_mode: str = "auto",
    cusum_h: float = 5.5,
    binary_n: int = 3,
    cooldown_sec: float = 30.0,
    conf_op: float = 0.35,
    enable_dynamic_filter: bool = True,
    area_pulse_min: float = 0.04,
    sample_fps: float = 5.0,
    max_frames: int = 45,
) -> dict[str, Any]:
    """Execute the full 3-zone hierarchical offshore fire monitoring pipeline end-to-end."""
    t_wall0 = time.perf_counter()
    tmp_path: Path | None = None
    try:
        if video_bytes:
            OFFSHORE_DIR.mkdir(parents=True, exist_ok=True)
            tmp_path = OFFSHORE_DIR / f"_upload_{int(time.time() * 1000)}.mp4"
            tmp_path.write_bytes(video_bytes)
            src_path = tmp_path
            src_name = video_filename or "uploaded_video.mp4"
            src_category = "uploaded"
        else:
            if not video_key:
                raise OffshoreFireError("请选择本地测试视频或上传视频文件")
            ventry = _video_entry(video_key)
            src_path = resolve_video_path(video_key)
            src_name = ventry["name"]
            src_category = ventry["category"]

        model, fids = _load_yolo_model(model_code)
        cusum = CwCusumEngine(threshold_h=cusum_h, cooldown_sec=cooldown_sec, llr_bins=_load_llr_bins())
        binary = BinaryNFrameEngine(n_confirm=binary_n, conf_op=conf_op, cooldown_sec=cooldown_sec)
        dyn_filter = DynamicPersistenceFilter(area_pulse_min=area_pulse_min)

        cap = cv2.VideoCapture(str(src_path))
        native_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        stride = max(1, int(round(native_fps / max(1.0, float(sample_fps)))))

        timeline: list[dict[str, Any]] = []
        telemetry_packets: list[dict[str, Any]] = []
        infer_ms_list: list[float] = []
        clahe_ms_list: list[float] = []
        clahe_hits = 0
        fouled_frames = 0
        cusum_alarms = 0
        binary_alarms = 0
        dynamic_suppressed = 0
        first_cusum_sec: float | None = None
        first_binary_sec: float | None = None
        total_tx_bytes = 0
        sample_compare: dict[str, str] | None = None

        raw_idx = 0
        processed = 0
        while processed < max_frames:
            ok, frm = cap.read()
            if not ok:
                break
            if raw_idx % stride != 0:
                raw_idx += 1
                continue

            ts = round(raw_idx / native_fps, 2)
            # Zone 1: Maritime physical optical degradation + quality gate
            deg_frm = apply_maritime_degradation(frm, fog_beta=fog_beta, blur_sigma=blur_sigma, low_gamma=low_gamma)
            qual = assess_optical_quality(deg_frm)
            if qual["lensFouled"]:
                fouled_frames += 1

            # Zone 2a: Degradation-gated LAB-CLAHE
            use_clahe = (clahe_mode == "always") or (clahe_mode == "auto" and qual["needsClahe"])
            if use_clahe:
                proc_frm, cms = enhance_clahe_lab(deg_frm)
                clahe_hits += 1
                clahe_ms_list.append(cms)
            else:
                proc_frm, cms = deg_frm, 0.0

            # Zone 2b: Lightweight edge detection
            det = detect_fire_frame(model, fids, proc_frm, conf_op=conf_op)
            infer_ms_list.append(det["inferMs"])

            # Capture mid-stream visual comparison strip (Clean / Degraded / Processed)
            if sample_compare is None and processed == min(8, max_frames // 3):
                c_b64, _ = _encode_jpg_b64(frm, 360, 70)
                d_b64, _ = _encode_jpg_b64(deg_frm, 360, 70)
                p_b64, _ = _encode_jpg_b64(_draw_boxes(proc_frm, det["detections"], f"conf={det['maxConf']:.2f}"), 360, 70)
                sample_compare = {"clean": c_b64, "degraded": d_b64, "processed": p_b64, "frameIdx": raw_idx}

            # Zone 2c: CW-CUSUM vs Binary N-Frame + Dynamic Persistence Filter
            c_res = cusum.update(det["maxConf"], ts)
            b_res = binary.update(det["maxConf"], ts)
            d_res = dyn_filter.update(det["topBoxNorm"])

            cusum_final = c_res["triggered"]
            if cusum_final and enable_dynamic_filter and not d_res["dynamicPassed"]:
                cusum_final = False
                dynamic_suppressed += 1

            if cusum_final:
                cusum_alarms += 1
                if first_cusum_sec is None:
                    first_cusum_sec = ts
                # Zone 3: Narrowband VSAT event packet (metadata + compact 320px JPEG)
                vis = _draw_boxes(proc_frm, det["detections"], f"CW-CUSUM ALARM t={ts:.1f}s S={c_res['cusumS']}")
                ev_b64, img_bytes = _encode_jpg_b64(vis, max_width=320, quality=65)
                meta = {
                    "packetId": f"PKT-{len(telemetry_packets) + 1:02d}",
                    "timestampSec": ts,
                    "frameIdx": raw_idx,
                    "modelCode": model_code,
                    "maxConf": det["maxConf"],
                    "cusumS": c_res["cusumS"],
                    "areaPulse": d_res["medianPulse"],
                    "claheTriggered": use_clahe,
                    "detCount": len(det["detections"]),
                }
                meta_bytes = len(json.dumps(meta, ensure_ascii=False).encode("utf-8"))
                pkt_bytes = meta_bytes + img_bytes
                total_tx_bytes += pkt_bytes
                telemetry_packets.append({
                    **meta,
                    "payloadKB": round(pkt_bytes / 1024.0, 2),
                    "evidenceImage": ev_b64,
                })

            if b_res["triggered"]:
                binary_alarms += 1
                if first_binary_sec is None:
                    first_binary_sec = ts

            timeline.append({
                "step": processed + 1,
                "frameIdx": raw_idx,
                "timeSec": ts,
                "maxConf": det["maxConf"],
                "detCount": len(det["detections"]),
                "llr": c_res["llr"],
                "cusumS": c_res["cusumS"],
                "binaryStreak": b_res["streak"],
                "cusumAlarm": cusum_final,
                "binaryAlarm": b_res["triggered"],
                "contrast": qual["contrast"],
                "sharpness": qual["sharpness"],
                "claheTriggered": use_clahe,
                "areaPulse": d_res["areaPulse"],
                "dynamicPassed": d_res["dynamicPassed"],
                "inferMs": det["inferMs"],
            })

            processed += 1
            raw_idx += 1

        cap.release()
        duration_sec = max(0.2, (timeline[-1]["timeSec"] if timeline else 0.2) + (1.0 / max(1.0, sample_fps)))
        # Average narrowband bitrate in kbps over the analyzed video duration
        estimated_kbps = round((total_tx_bytes * 8.0) / 1000.0 / duration_sec, 2)
        med_infer = round(float(np.median(infer_ms_list)), 1) if infer_ms_list else 0.0
        med_clahe = round(float(np.median(clahe_ms_list)), 1) if clahe_ms_list else 0.0

        pipeline_steps = [
            {
                "zone": "Zone 1 · 防爆危险区",
                "step": "1. 防爆视频接入与物理退化仿真",
                "status": "done",
                "detail": f"抽样 {processed} 帧（{sample_fps:.0f}帧/s，覆盖 {duration_sec:.1f}s）；海雾β={fog_beta} / 模糊σ={blur_sigma} / 低照度γ={low_gamma}",
            },
            {
                "zone": "Zone 2 · 防爆边缘节点",
                "step": "2. 光学质量门控与LAB-CLAHE增强",
                "status": "warning" if fouled_frames > processed * 0.5 else "done",
                "detail": f"CLAHE按需触发 {clahe_hits}/{processed} 帧（中位耗时 {med_clahe} ms）；镜面模糊预警帧 {fouled_frames} 帧",
            },
            {
                "zone": "Zone 2 · 防爆边缘节点",
                "step": "3. 纯CPU轻量化烟火推理",
                "status": "done",
                "detail": f"模型 {model_code}（{_model_entry(model_code)['name']}），中位推理 {med_infer} ms（{round(1000.0/max(med_infer,1.0), 1)} 帧/s）",
            },
            {
                "zone": "Zone 2 · 防爆边缘节点",
                "step": "4. CW-CUSUM 序贯决策与动态过滤",
                "status": "alarm" if cusum_alarms > 0 else "done",
                "detail": f"CW-CUSUM(h={cusum_h})触发 {cusum_alarms} 次（首报 {first_cusum_sec if first_cusum_sec is not None else '—'}s）vs 二值N={binary_n}触发 {binary_alarms} 次（首报 {first_binary_sec if first_binary_sec is not None else '—'}s）；动态过滤抑制 {dynamic_suppressed} 次",
            },
            {
                "zone": "Zone 3 · CCR/ROC闭环",
                "step": "5. 海事VSAT窄带事件回传",
                "status": "done",
                "detail": f"仅回传 {len(telemetry_packets)} 个证据包（共 {round(total_tx_bytes/1024.0, 1)} KB），折算窄带速率 {estimated_kbps} kbps（VSAT上限 20 kbps）",
            },
        ]

        return {
            "summary": {
                "videoName": src_name,
                "videoCategory": src_category,
                "modelCode": model_code,
                "modelName": _model_entry(model_code)["name"],
                "processedFrames": processed,
                "durationSec": round(duration_sec, 1),
                "medianInferMs": med_infer,
                "effectiveFps": round(1000.0 / max(med_infer, 1.0), 2),
                "medianClaheMs": med_clahe,
                "claheTriggeredFrames": clahe_hits,
                "fouledFrames": fouled_frames,
                "cusumAlarms": cusum_alarms,
                "binaryAlarms": binary_alarms,
                "dynamicSuppressed": dynamic_suppressed,
                "firstCusumSec": first_cusum_sec,
                "firstBinarySec": first_binary_sec,
                "telemetryPackets": len(telemetry_packets),
                "totalTxKB": round(total_tx_bytes / 1024.0, 2),
                "estimatedKbps": estimated_kbps,
                "vsatBudgetOk": bool(estimated_kbps <= 20.0),
                "wallSec": round(time.perf_counter() - t_wall0, 2),
            },
            "pipelineSteps": pipeline_steps,
            "sampleCompare": sample_compare,
            "timeline": timeline,
            "telemetry": telemetry_packets,
        }
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def record_operator_feedback(
    verdict: str,
    model_code: str,
    video_name: str,
    cusum_h: float,
    note: str = "",
    operator: str = "CCR值班员",
) -> dict[str, Any]:
    """Zone 3 CCR/ROC operator verification & hard-negative feedback persistence."""
    if verdict not in ("confirm_fire", "false_alarm"):
        raise OffshoreFireError("verdict 必须为 confirm_fire 或 false_alarm")
    OFFSHORE_DIR.mkdir(parents=True, exist_ok=True)
    items = list_feedback(limit=200)
    # Suggest risk-calibrated threshold adjustment
    suggested_h = round(min(9.0, float(cusum_h) + 0.5), 1) if verdict == "false_alarm" else round(float(cusum_h), 1)
    entry = {
        "id": f"FB-{int(time.time() * 1000)}",
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "verdict": verdict,
        "modelCode": model_code,
        "videoName": video_name,
        "cusumH": float(cusum_h),
        "suggestedH": suggested_h,
        "operator": operator,
        "note": note.strip(),
    }
    items.insert(0, entry)
    FEEDBACK_JSON.write_text(json.dumps(items[:200], ensure_ascii=False, indent=2), encoding="utf-8")
    return entry


def list_feedback(limit: int = 20) -> list[dict[str, Any]]:
    if not FEEDBACK_JSON.exists():
        return []
    try:
        items = json.loads(FEEDBACK_JSON.read_text(encoding="utf-8"))
        return items[:limit] if isinstance(items, list) else []
    except Exception:
        return []
