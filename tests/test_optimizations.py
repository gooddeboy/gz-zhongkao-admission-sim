"""性能与查询行为回归测试。"""

import hashlib

import app.db as db_module


def _create_run(client, trace_level="full"):
    res = client.post(
        "/api/runs",
        json={"g1": 720, "delta": 40, "city_line": 600, "trace_level": trace_level},
    )
    assert res.status_code == 200, res.text
    return res.json()


def test_execute_all_loads_dataset_once(small_client, monkeypatch):
    run = _create_run(small_client)
    calls = 0
    original = db_module.load_run_dataset

    def counted_load(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(db_module, "load_run_dataset", counted_load)

    res = small_client.post(f"/api/runs/{run['id']}/execute-all")
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "completed"
    assert calls == 1


def test_execute_all_can_resume_after_stepwise_batches(small_client):
    run = _create_run(small_client)
    for _ in range(2):
        res = small_client.post(f"/api/runs/{run['id']}/execute-next")
        assert res.status_code == 200, res.text

    res = small_client.post(f"/api/runs/{run['id']}/execute-all")
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["status"] == "completed"
    assert data["current_batch"] == 4
    progress = small_client.get(f"/api/runs/{run['id']}/progress").json()
    assert len(progress["batches"]) == 4
    assert small_client.get(f"/api/runs/{run['id']}/verify").json()["ok"] is True


def test_compute_stats_does_not_reload_full_dataset(completed_run, small_client, monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("统计接口不应重新加载完整数据集")

    monkeypatch.setattr(db_module, "load_dataset", boom)
    res = small_client.get(f"/api/runs/{completed_run}/stats")
    assert res.status_code == 200, res.text
    assert res.json()["summary"]["admitted_candidates"] == 16


def test_historical_stats_do_not_include_candidates_added_later(completed_run, small_client):
    unlock = small_client.post("/api/dataset/unlock", json={"confirm": True})
    assert unlock.status_code == 200, unlock.text
    created = small_client.post(
        "/api/candidates",
        json={
            "candidate_no": "C99",
            "name": "后来新增考生",
            "middle_school_id": 1,
            "score": 700,
            "tie_seq": 99,
        },
    )
    assert created.status_code == 200, created.text

    stats = small_client.get(f"/api/runs/{completed_run}/stats").json()
    assert stats["summary"]["total_candidates"] == 17
    assert stats["summary"]["admitted_candidates"] == 16
    assert stats["summary"]["unadmitted_candidates"] == 1


def test_events_returns_latest_batch_in_chronological_order(completed_run, small_client):
    all_events = small_client.get(f"/api/runs/{completed_run}/events?limit=2000").json()
    latest = small_client.get(f"/api/runs/{completed_run}/events?limit=5").json()
    assert len(all_events) > 5
    assert [e["id"] for e in latest] == [e["id"] for e in all_events[-5:]]
    assert [e["id"] for e in latest] == sorted(e["id"] for e in latest)


def test_plan_balances_page_only_uses_its_own_admissions(completed_run, small_client):
    full = small_client.get(f"/api/runs/{completed_run}/plans?size=500").json()
    assert full["total"] > 1
    by_plan = {p["plan_id"]: p for p in full["items"]}
    probe = small_client.get(f"/api/runs/{completed_run}/plans?size=3").json()
    for page in range(1, probe["pages"] + 1):
        res = small_client.get(
            f"/api/runs/{completed_run}/plans?page={page}&size=3"
        ).json()
        for item in res["items"]:
            expected = by_plan[item["plan_id"]]
            assert item["min_score"] == expected["min_score"]
            assert item["last_admitted"] == expected["last_admitted"]


def test_historical_run_views_survive_current_data_changes(
    completed_run, small_client
):
    """新数据版本修改或新增输入后，历史运行仍从自己的快照解释结果。"""
    assert small_client.post("/api/dataset/unlock", json={"confirm": True}).status_code == 200

    candidate = small_client.get("/api/candidates/7").json()
    candidate["score"] = 500
    candidate["tie_seq"] = 99
    assert small_client.put("/api/candidates/7", json=candidate).status_code == 200

    created = small_client.post(
        "/api/candidates",
        json={
            "candidate_no": "C99",
            "name": "后来新增考生",
            "middle_school_id": 1,
            "score": 700,
            "tie_seq": 98,
        },
    )
    assert created.status_code == 200

    result = small_client.get(f"/api/runs/{completed_run}/candidate/7").json()
    assert result["candidate"]["score"] == 679
    assert result["admission"]["score"] == 679
    assert all(v["high_school_code"] != "G99" for v in result["volunteers"])

    verify = small_client.get(f"/api/runs/{completed_run}/verify").json()
    assert verify["ok"] is True

    stats = small_client.get(f"/api/runs/{completed_run}/stats").json()
    assert stats["summary"]["total_candidates"] == 17
    assert stats["summary"]["admitted_candidates"] == 16

    export = small_client.get(f"/api/runs/{completed_run}/export/candidates")
    assert export.status_code == 200
    assert b"C99" not in export.content


def test_tampered_snapshot_is_rejected(completed_run, small_client):
    run = small_client.get(f"/api/runs/{completed_run}").json()
    path = db_module.Path(run["snapshot_path"])
    original = path.read_bytes()
    try:
        path.write_bytes(original[:-1] + bytes([original[-1] ^ 0xFF]))
        res = small_client.get(f"/api/runs/{completed_run}/verify")
        assert res.status_code == 400
        assert res.json()["code"] == "VALUE_ERROR"
        assert "完整性" in res.json()["detail"] or "快照" in res.json()["detail"]
    finally:
        path.write_bytes(original)
