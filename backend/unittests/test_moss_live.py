# -*- coding: utf-8 -*-
"""Unit tests for MOSS-Live integration (config, tools, blueprint registration)."""
from services import moss_live as ml


def test_moss_live_config_and_tools():
    cfg = ml.get_config_status()
    assert cfg["model"]
    assert cfg["wsUrl"].startswith("wss://")
    assert len(cfg["voices"]) >= 2
    assert len(cfg["tools"]) == 4
    modes = {t["name"]: t["execution_mode"] for t in cfg["tools"]}
    assert modes["get_offshore_fire_assets"] == "sync"
    assert modes["run_offshore_fire_check"] == "async_query"
    assert modes["record_offshore_alarm_feedback"] == "async_effect"
    assert modes["get_platform_overview"] == "sync"


def test_moss_live_sync_tools_execute():
    res1 = ml.execute_platform_tool("get_offshore_fire_assets", {})
    assert len(res1["result"]["models"]) == 6
    assert len(res1["result"]["videos"]) == 6

    res2 = ml.execute_platform_tool("get_platform_overview", {})
    assert res2["result"]["offshoreFireModelsReady"] == 6


def test_moss_live_blueprint_registered():
    from routes import all_blueprints

    assert "moss_live" in [bp.name for bp in all_blueprints]
