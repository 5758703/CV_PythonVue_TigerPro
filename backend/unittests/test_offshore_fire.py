# -*- coding: utf-8 -*-
"""Unit & integration tests for the Offshore Platform 3-Zone Fire/Smoke Monitoring module."""
import numpy as np

from services import offshore_fire as svc


def test_local_assets_staged():
    data = svc.list_assets()
    assert len(data["models"]) == 6
    assert all(m["exists"] for m in data["models"]), "All 6 local fire/smoke models must exist"
    assert len(data["videos"]) == 6
    assert all(v["exists"] for v in data["videos"]), "All 6 local offshore test videos must exist"
    assert data["benchmark"] is not None
    assert "exp1_benchmark" in data["benchmark"]


def test_zone1_degradation_and_clahe():
    img = np.full((120, 160, 3), 80, dtype=np.uint8)
    img[30:90, 50:110] = (30, 120, 240)  # bright fire-like patch
    fog = svc.degrade_sea_fog(img, beta=0.8)
    assert fog.shape == img.shape
    assert float(fog.mean()) > float(img.mean())  # airlight raises mean brightness
    blur = svc.degrade_oil_blur(img, sigma=3.0)
    assert svc.assess_optical_quality(blur)["sharpness"] < svc.assess_optical_quality(img)["sharpness"]
    low = svc.degrade_low_light(img, gamma=2.6)
    assert float(low.mean()) < float(img.mean())
    enh, ms = svc.enhance_clahe_lab(fog)
    assert enh.shape == img.shape and ms >= 0.0


def test_zone2_cw_cusum_survives_intermittent_drop():
    # Under sea-fog intermittent miss: [0.85, 0.85, 0.10 (dropped), 0.85]
    # Binary N=3 resets at frame 3 and does NOT trigger; CW-CUSUM accumulates and triggers!
    cusum = svc.CwCusumEngine(threshold_h=5.5, cooldown_sec=30.0)
    binary = svc.BinaryNFrameEngine(n_confirm=3, conf_op=0.35, cooldown_sec=30.0)
    seq = [0.85, 0.85, 0.10, 0.85]
    c_hits, b_hits = 0, 0
    for i, c in enumerate(seq):
        if cusum.update(c, i * 0.2)["triggered"]:
            c_hits += 1
        if binary.update(c, i * 0.2)["triggered"]:
            b_hits += 1
    assert c_hits == 1
    assert b_hits == 0


def test_zone2_dynamic_persistence_filter():
    # Static glare (area barely changes) should be rejected after 2+ pairs
    f_static = svc.DynamicPersistenceFilter(area_pulse_min=0.04)
    for _ in range(4):
        res_s = f_static.update((0.050, 0.50, 0.50))
    assert res_s["dynamicPassed"] is False

    # Growing/pulsating fire should pass
    f_fire = svc.DynamicPersistenceFilter(area_pulse_min=0.04)
    for area in (0.040, 0.048, 0.056, 0.065):
        res_f = f_fire.update((area, 0.50, 0.50))
    assert res_f["dynamicPassed"] is True


def test_end_to_end_three_zone_pipeline():
    res = svc.run_three_zone_analysis(
        video_key="pos_fire_02",
        model_code="F4",
        fog_beta=0.8,
        clahe_mode="auto",
        cusum_h=5.5,
        binary_n=3,
        max_frames=12,
    )
    assert res["summary"]["processedFrames"] >= 10
    assert len(res["pipelineSteps"]) == 5
    assert res["summary"]["cusumAlarms"] >= 1
    assert res["summary"]["telemetryPackets"] >= 1
    assert res["summary"]["estimatedKbps"] >= 0.0


def test_blueprint_registered_in_routes():
    from routes import all_blueprints

    names = [bp.name for bp in all_blueprints]
    assert "offshore_fire" in names
