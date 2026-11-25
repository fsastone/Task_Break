from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.api.server import create_app
from app.core.scheduler import SchedulerEngine
from app.core.tray import ensure_tray_icon
from app.models.block import CognitiveMode, TimeBlock
from app.models.schedule import DailySchedule
from app.storage.json_store import JsonStore


def _make_test_env(tmp_path: Path, fixed_now: datetime):
    store = JsonStore(data_dir=tmp_path)
    notifier = MagicMock()
    overlay = MagicMock()
    current_time = [fixed_now]
    scheduler = SchedulerEngine(
        store=store,
        notifier=notifier,
        overlay=overlay,
        now_fn=lambda: current_time[0],
    )
    app = create_app(store=store, scheduler=scheduler, sync_autostart=False)
    client = TestClient(app)
    return store, scheduler, notifier, overlay, current_time, client


def test_global_vs_override_break_and_alarm_block(tmp_path: Path):
    _, _, _, _, _, client = _make_test_env(
        tmp_path, datetime(2026, 11, 24, 8, 0, 0)
    )

    # 60m block inheriting global default break (5m -> 55 work + 5 break)
    res = client.post(
        "/api/schedules/2026-11-24/blocks",
        json={
            "title": "上午：核心開發",
            "mode": "flow",
            "color": "#3B82F6",
            "start_minute": 540,
            "duration_minutes": 60,
            "break_override_minutes": None,
        },
    )
    assert res.status_code == 200
    blk = res.json()["blocks"][0]
    assert blk["resolved"]["uses_global_break"] is True
    assert blk["resolved"]["effective_work_minutes"] == 55
    assert blk["resolved"]["effective_break_minutes"] == 5

    # Override single block break to 1m -> 59 work + 1 break
    res = client.patch(
        f"/api/schedules/2026-11-24/blocks/{blk['id']}",
        json={"break_override_minutes": 1},
    )
    assert res.status_code == 200
    blk = res.json()["blocks"][0]
    assert blk["resolved"]["uses_global_break"] is False
    assert blk["resolved"]["effective_work_minutes"] == 59
    assert blk["resolved"]["effective_break_minutes"] == 1

    # Clear override -> returns to global default
    res = client.patch(
        f"/api/schedules/2026-11-24/blocks/{blk['id']}",
        json={"clear_break_override": True},
    )
    assert res.status_code == 200
    blk = res.json()["blocks"][0]
    assert blk["resolved"]["uses_global_break"] is True
    assert blk["resolved"]["effective_work_minutes"] == 55

    # Alarm block at 16:00 (960m), 5 minutes, 0 break
    res = client.post(
        "/api/schedules/2026-11-24/blocks",
        json={
            "title": "定時提醒",
            "mode": "alarm",
            "color": "#F43F5E",
            "start_minute": 960,
            "duration_minutes": 5,
            "notes": "補充水分",
        },
    )
    assert res.status_code == 200
    alarm_blk = res.json()["blocks"][1]
    assert alarm_blk["resolved"]["is_alarm"] is True
    assert alarm_blk["resolved"]["effective_break_minutes"] == 0
    assert alarm_blk["notes"] == "補充水分"

    # Inserting a block onto 09:30 smoothly ripples the bumped 09:00-10:00 block to 10:00-11:00
    res_ripple = client.post(
        "/api/schedules/2026-11-24/blocks",
        json={
            "title": "插隊短衝刺",
            "mode": "sprint",
            "color": "#F59E0B",
            "start_minute": 570,
            "duration_minutes": 30,
        },
    )
    assert res_ripple.status_code == 200
    by_title = {b["title"]: b for b in res_ripple.json()["blocks"]}
    assert by_title["插隊短衝刺"]["start_minute"] == 570
    assert by_title["上午：核心開發"]["start_minute"] == 600
    # Alarm at 16:00 stays untouched
    assert by_title["定時提醒"]["start_minute"] == 960


def test_templates_and_settings_mini_size(tmp_path: Path):
    _, _, _, _, _, client = _make_test_env(
        tmp_path, datetime(2026, 11, 24, 8, 0, 0)
    )

    # Fresh install has no pre-seeded personal templates
    assert client.get("/api/templates").json() == []

    # Create a schedule and save it as a user template
    client.post(
        "/api/schedules/2026-11-24/blocks",
        json={
            "title": "範例區塊",
            "mode": "flow",
            "color": "#3B82F6",
            "start_minute": 540,
            "duration_minutes": 60,
        },
    )
    tpl_res = client.post(
        "/api/templates/from-schedule",
        json={
            "name": "標準工作日",
            "description": "測試模板",
            "tags": [],
            "source_date": "2026-11-24",
        },
    )
    assert tpl_res.status_code == 200
    tpl_id = tpl_res.json()["id"]

    apply_res = client.post(
        f"/api/templates/{tpl_id}/apply",
        json={"target_date": "2026-11-25", "replace_existing": True},
    )
    assert apply_res.status_code == 200
    assert len(apply_res.json()["blocks"]) == 1

    # Update mini_window_size in settings
    settings = client.get("/api/settings").json()
    settings["mini_window_size"] = "lg"
    saved = client.put("/api/settings", json=settings)
    assert saved.status_code == 200
    assert saved.json()["mini_window_size"] == "lg"


def test_scheduler_work_break_and_alarm_transitions(tmp_path: Path):
    store, scheduler, notifier, overlay, current_time, client = _make_test_env(
        tmp_path, datetime(2026, 11, 24, 8, 55, 0)
    )

    store.save_schedule(
        DailySchedule(
            date="2026-11-24",
            blocks=[
                TimeBlock(
                    id="b1",
                    title="深度開發",
                    mode=CognitiveMode.FLOW,
                    start_minute=9 * 60,
                    duration_minutes=60,
                ),
                TimeBlock(
                    id="a1",
                    title="定時提醒",
                    mode=CognitiveMode.ALARM,
                    color="#F43F5E",
                    start_minute=16 * 60,
                    duration_minutes=5,
                    notes="下午 4 點會議提醒",
                ),
            ],
        )
    )

    # 08:55 -> idle
    st = scheduler.tick()
    assert st.phase == "idle"
    assert st.next_block is not None and st.next_block.id == "b1"

    # 09:00 -> working
    current_time[0] = datetime(2026, 11, 24, 9, 0, 0)
    st = scheduler.tick()
    assert st.phase == "working"
    assert st.remaining_seconds == 55 * 60
    assert notifier.notify_work_start.call_count == 1

    # 09:55 -> breaking
    current_time[0] = datetime(2026, 11, 24, 9, 55, 0)
    st = scheduler.tick()
    assert st.phase == "breaking"
    assert notifier.notify_break_start.call_count == 1
    assert overlay.show_break_overlay.call_count == 1

    # 16:00 -> alarm triggers once
    current_time[0] = datetime(2026, 11, 24, 16, 0, 0)
    st = scheduler.tick()
    assert st.phase == "alarm"
    assert st.message == "下午 4 點會議提醒"
    assert notifier.notify_alarm.call_count == 1
    assert overlay.show_break_overlay.call_count == 2

    # Manual break & pause toggle
    mb_res = client.post("/api/runtime/manual-break", json={"duration_minutes": 3})
    assert mb_res.status_code == 200
    assert mb_res.json()["phase"] == "manual_break"

    cancel_res = client.post("/api/runtime/cancel-break")
    assert cancel_res.status_code == 200

    pause_res = client.post("/api/runtime/pause-toggle")
    assert pause_res.status_code == 200
    assert pause_res.json()["is_paused_today"] is True


def test_presets_include_alarm_and_tray_icon(tmp_path: Path):
    _, _, _, _, _, client = _make_test_env(
        tmp_path, datetime(2026, 11, 24, 12, 0, 0)
    )
    res = client.get("/api/presets")
    assert res.status_code == 200
    presets = res.json()["presets"]
    assert len(presets) == 5
    assert any(p["mode"] == "alarm" for p in presets)
    img = ensure_tray_icon()
    assert img.size == (64, 64)


def test_finish_early_method_b_cascade_and_alarm_anchor(tmp_path: Path):
    store, scheduler, notifier, overlay, current_time, client = _make_test_env(
        tmp_path, datetime(2026, 11, 24, 9, 40, 0)
    )
    # 09:00-10:00 (55+5), 10:00-10:05 ALARM (fixed!), 10:05-11:05 (contiguous), 14:00-15:00 (afternoon anchor)
    store.save_schedule(
        DailySchedule(
            date="2026-11-24",
            blocks=[
                TimeBlock(
                    id="b1",
                    title="任務一",
                    mode=CognitiveMode.FLOW,
                    start_minute=9 * 60,
                    duration_minutes=60,
                ),
                TimeBlock(
                    id="alarm1",
                    title="喝水提醒",
                    mode=CognitiveMode.ALARM,
                    color="#F43F5E",
                    start_minute=10 * 60,
                    duration_minutes=5,
                ),
                TimeBlock(
                    id="b2",
                    title="任務二",
                    mode=CognitiveMode.FLOW,
                    start_minute=10 * 60 + 5,
                    duration_minutes=60,
                ),
                TimeBlock(
                    id="b3",
                    title="下午任務",
                    mode=CognitiveMode.FLOW,
                    start_minute=14 * 60,
                    duration_minutes=60,
                ),
            ],
        )
    )

    # At 09:40 (elapsed 40m), trigger Method B on b1
    res = client.post("/api/schedules/2026-11-24/blocks/b1/finish-early", json={})
    assert res.status_code == 200
    blocks = {b["id"]: b for b in res.json()["blocks"]}

    # b1 truncated to 40m work + 5m break = 45m (09:00-09:45), immediately breaking at 09:40!
    assert blocks["b1"]["duration_minutes"] == 45
    assert blocks["b1"]["resolved"]["effective_work_minutes"] == 40
    assert blocks["b1"]["resolved"]["effective_break_minutes"] == 5
    assert scheduler.get_status().phase == "breaking"

    # alarm1 MUST stay untouched at 10:00 (600m)
    assert blocks["alarm1"]["start_minute"] == 600
    # b2 wanted to pull to 09:50, but 09:50-10:50 would collide with alarm1 (10:00-10:05),
    # so it safely stays at 10:05 (605m) without touching the alarm!
    assert blocks["b2"]["start_minute"] == 605
    # b3 (afternoon, gap > 30m) MUST stay untouched at 14:00 (840m)
    assert blocks["b3"]["start_minute"] == 840


def test_finish_early_method_a_pull_afternoon_block(tmp_path: Path):
    store, scheduler, _, _, _, client = _make_test_env(
        tmp_path, datetime(2026, 11, 24, 9, 40, 0)
    )
    store.save_schedule(
        DailySchedule(
            date="2026-11-24",
            blocks=[
                TimeBlock(
                    id="b1",
                    title="上午任務",
                    mode=CognitiveMode.FLOW,
                    start_minute=9 * 60,
                    duration_minutes=60,
                ),
                TimeBlock(
                    id="b_pm",
                    title="下午被提前的任務",
                    mode=CognitiveMode.SPRINT,
                    start_minute=14 * 60,
                    duration_minutes=30,
                ),
            ],
        )
    )

    # Method A: drag b_pm onto active b1 at 09:40
    res = client.post(
        "/api/schedules/2026-11-24/blocks/b1/finish-early",
        json={"pull_block_id": "b_pm"},
    )
    assert res.status_code == 200
    blocks = {b["id"]: b for b in res.json()["blocks"]}

    # b1 becomes 09:00-09:45 (40m work + 5m break) and starts breaking now
    assert blocks["b1"]["duration_minutes"] == 45
    assert scheduler.get_status().phase == "breaking"
    # b_pm is pulled directly to 09:45 (585m), seamlessly aligned right after b1's break!
    assert blocks["b_pm"]["start_minute"] == 585


def test_finish_early_at_minute_zero_huge_shift_and_zero_break(tmp_path: Path):
    # Edge case 1: finish immediately at 09:00:15 (0 minutes elapsed, huge 55m shift)
    store, scheduler, _, _, _, client = _make_test_env(
        tmp_path, datetime(2026, 11, 24, 9, 0, 15)
    )
    store.save_schedule(
        DailySchedule(
            date="2026-11-24",
            blocks=[
                TimeBlock(
                    id="b1",
                    title="上午第一塊",
                    mode=CognitiveMode.FLOW,
                    start_minute=9 * 60,
                    duration_minutes=60,
                ),
                TimeBlock(
                    id="b2",
                    title="上午第二塊",
                    mode=CognitiveMode.FLOW,
                    start_minute=10 * 60,
                    duration_minutes=60,
                ),
                TimeBlock(
                    id="b3",
                    title="上午第三塊",
                    mode=CognitiveMode.FLOW,
                    start_minute=11 * 60,
                    duration_minutes=60,
                ),
            ],
        )
    )

    res = client.post("/api/schedules/2026-11-24/blocks/b1/finish-early", json={})
    assert res.status_code == 200
    blocks = {b["id"]: b for b in res.json()["blocks"]}
    # b1 becomes 09:00-09:05 (0m work + 5m break) and enters breaking IMMEDIATELY at 09:00:15
    assert blocks["b1"]["duration_minutes"] == 5
    assert blocks["b1"]["resolved"]["effective_work_minutes"] == 0
    assert blocks["b1"]["resolved"]["effective_break_minutes"] == 5
    assert scheduler.get_status().phase == "breaking"
    # b2 & b3 cascade smoothly by 55m with zero overlap
    assert blocks["b2"]["start_minute"] == 9 * 60 + 5
    assert blocks["b3"]["start_minute"] == 10 * 60 + 5

    # Edge case 2: 0-break block finished immediately at start minute -> immediately idle/completed
    store.save_schedule(
        DailySchedule(
            date="2026-11-24",
            blocks=[
                TimeBlock(
                    id="z1",
                    title="無休息短塊",
                    mode=CognitiveMode.CUSTOM,
                    start_minute=9 * 60,
                    duration_minutes=30,
                    break_override_minutes=0,
                )
            ],
        )
    )
    res2 = client.post("/api/schedules/2026-11-24/blocks/z1/finish-early", json={})
    assert res2.status_code == 200
    assert scheduler.get_status().phase == "idle"


def test_finish_early_method_a_ripples_bumped_block(tmp_path: Path):
    store, _, _, _, _, client = _make_test_env(
        tmp_path, datetime(2026, 11, 24, 9, 40, 0)
    )
    store.save_schedule(
        DailySchedule(
            date="2026-11-24",
            blocks=[
                TimeBlock(
                    id="b1",
                    title="進行中任務",
                    mode=CognitiveMode.FLOW,
                    start_minute=9 * 60,
                    duration_minutes=60,
                ),
                TimeBlock(
                    id="b2",
                    title="原本第二順位",
                    mode=CognitiveMode.FLOW,
                    start_minute=10 * 60,
                    duration_minutes=60,
                ),
                TimeBlock(
                    id="b_pm",
                    title="下午插隊任務",
                    mode=CognitiveMode.FLOW,
                    start_minute=14 * 60,
                    duration_minutes=60,
                ),
            ],
        )
    )

    res = client.post(
        "/api/schedules/2026-11-24/blocks/b1/finish-early",
        json={"pull_block_id": "b_pm"},
    )
    assert res.status_code == 200
    blocks = {b["id"]: b for b in res.json()["blocks"]}
    # b1 -> 09:00-09:45; b_pm -> 09:45-10:45; b2 ripples safely to 10:45-11:45!
    assert blocks["b1"]["duration_minutes"] == 45
    assert blocks["b_pm"]["start_minute"] == 9 * 60 + 45
    assert blocks["b2"]["start_minute"] == 10 * 60 + 45


def test_drag_onto_non_active_block_ripples_chain_and_keeps_alarm(tmp_path: Path):
    store, _, _, _, _, client = _make_test_env(
        tmp_path, datetime(2026, 11, 24, 8, 0, 0)
    )
    store.save_schedule(
        DailySchedule(
            date="2026-11-24",
            blocks=[
                TimeBlock(
                    id="b1",
                    title="區塊一",
                    mode=CognitiveMode.FLOW,
                    start_minute=9 * 60,
                    duration_minutes=60,
                ),
                TimeBlock(
                    id="b2",
                    title="區塊二",
                    mode=CognitiveMode.FLOW,
                    start_minute=10 * 60,
                    duration_minutes=60,
                ),
                TimeBlock(
                    id="a1",
                    title="固定鬧鐘",
                    mode=CognitiveMode.ALARM,
                    color="#F43F5E",
                    start_minute=11 * 60,
                    duration_minutes=5,
                ),
                TimeBlock(
                    id="b3",
                    title="下午區塊",
                    mode=CognitiveMode.SPRINT,
                    start_minute=14 * 60,
                    duration_minutes=30,
                ),
            ],
        )
    )

    # Drag b3 (30m) directly onto b1 (09:00) -> b3 takes 09:00-09:30, b1->09:30-10:30,
    # b2 wants 10:30-11:30 which hits alarm a1 (11:00-11:05) -> safely skips alarm to 11:05-12:05!
    res = client.patch(
        "/api/schedules/2026-11-24/blocks/b3",
        json={"start_minute": 9 * 60},
    )
    assert res.status_code == 200
    blocks = {b["id"]: b for b in res.json()["blocks"]}
    assert blocks["b3"]["start_minute"] == 9 * 60
    assert blocks["b1"]["start_minute"] == 9 * 60 + 30
    assert blocks["a1"]["start_minute"] == 11 * 60  # Alarm untouched!
    assert blocks["b2"]["start_minute"] == 11 * 60 + 5


def test_midnight_24_00_overflow_guard(tmp_path: Path):
    store, _, _, _, _, client = _make_test_env(
        tmp_path, datetime(2026, 11, 24, 22, 0, 0)
    )
    # Existing block: 23:00-24:00 (1380..1440)
    store.save_schedule(
        DailySchedule(
            date="2026-11-24",
            blocks=[
                TimeBlock(
                    id="late1",
                    title="深夜收尾",
                    mode=CognitiveMode.FLOW,
                    start_minute=23 * 60,
                    duration_minutes=60,
                )
            ],
        )
    )

    # Try inserting a 30m block at 23:10 (1390..1420) -> rippling late1 would exceed 24:00!
    res = client.post(
        "/api/schedules/2026-11-24/blocks",
        json={
            "title": "臨時插入",
            "mode": "sprint",
            "color": "#F59E0B",
            "start_minute": 23 * 60 + 10,
            "duration_minutes": 30,
        },
    )
    assert res.status_code == 409
    assert "24:00" in res.json()["detail"]

    # Original schedule must remain 100% intact (atomic rollback, zero corruption)
    after = client.get("/api/schedules/2026-11-24").json()["blocks"]
    assert len(after) == 1
    assert after[0]["id"] == "late1"
    assert after[0]["start_minute"] == 23 * 60
    assert after[0]["duration_minutes"] == 60


def test_tail_trim_at_60_percent_and_delete_when_break_exceeds_work(tmp_path: Path):
    store, _, _, _, _, client = _make_test_env(
        tmp_path, datetime(2026, 11, 24, 8, 0, 0)
    )
    # Case 1: 90m block (80m work + 10m break) covered at minute 80 (88.9% >= 60%) by an alarm
    store.save_schedule(
        DailySchedule(
            date="2026-11-24",
            blocks=[
                TimeBlock(
                    id="deep1",
                    title="深度專案",
                    mode=CognitiveMode.DEEP,
                    start_minute=9 * 60,
                    duration_minutes=90,
                    break_override_minutes=10,
                )
            ],
        )
    )
    res = client.post(
        "/api/schedules/2026-11-24/blocks",
        json={
            "title": "定時提醒",
            "mode": "alarm",
            "color": "#F43F5E",
            "start_minute": 9 * 60 + 80,  # 10:20
            "duration_minutes": 5,
        },
    )
    assert res.status_code == 200
    by_title = {b["title"]: b for b in res.json()["blocks"]}
    assert by_title["深度專案"]["duration_minutes"] == 80
    assert by_title["深度專案"]["resolved"]["effective_work_minutes"] == 70
    assert by_title["深度專案"]["resolved"]["effective_break_minutes"] == 10
    assert by_title["定時提醒"]["start_minute"] == 9 * 60 + 80

    # Case 2: 20m block (10m work + 10m break) covered at minute 15 (75% >= 60%)
    # Remaining work (5m) < break (10m) -> block is directly deleted!
    store.save_schedule(
        DailySchedule(
            date="2026-11-24",
            blocks=[
                TimeBlock(
                    id="short1",
                    title="短區塊",
                    mode=CognitiveMode.CUSTOM,
                    start_minute=14 * 60,
                    duration_minutes=20,
                    break_override_minutes=10,
                )
            ],
        )
    )
    res2 = client.post(
        "/api/schedules/2026-11-24/blocks",
        json={
            "title": "新任務",
            "mode": "sprint",
            "color": "#F59E0B",
            "start_minute": 14 * 60 + 15,
            "duration_minutes": 30,
        },
    )
    assert res2.status_code == 200
    titles = [b["title"] for b in res2.json()["blocks"]]
    assert "短區塊" not in titles
    assert titles == ["新任務"]




