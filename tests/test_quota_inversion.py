"""名额分配 vs 统招 的最低录取分倒挂统计（任务书七·检查问题 5）。"""


def test_quota_inversion_endpoint_returns_rows(completed_run, small_client):
    res = small_client.get(f"/api/runs/{completed_run}/quota-inversion")
    assert res.status_code == 200, res.text
    data = res.json()

    assert data["count"] >= 2
    rows = {(r["high_school_code"], r["middle_school_code"]): r for r in data["rows"]}

    # 小数据集人工推演：G02 分给 M01 的名额最低分 700（C05），
    # G02 第三批统招最低分 640（C08）→ 倒挂 60 分。
    hit = rows[("G02", "M01")]
    assert hit["quota_min_score"] == 700
    assert hit["unified_min_score"] == 640
    assert hit["diff"] == 60

    # G02→M02 名额最低分 710（C10）→ 倒挂 70 分，是最大的一笔
    assert data["max_diff"] == 70
    assert data["rows"][0]["high_school_code"] == "G02"
    assert data["rows"][0]["middle_school_code"] == "M02"


def test_inverted_count_only_positive(completed_run, small_client):
    data = small_client.get(f"/api/runs/{completed_run}/quota-inversion").json()
    positives = [r for r in data["rows"] if r["diff"] > 0]
    assert data["inverted"] == len(positives)
    # 倒挂行必须排在前面，且按差值降序
    diffs = [r["diff"] for r in data["rows"]]
    assert diffs == sorted(diffs, reverse=True)


def test_rows_skip_plans_without_admissions(completed_run, small_client):
    """没有录取记录的名额计划无法算最低分，不应产生噪音行。"""
    data = small_client.get(f"/api/runs/{completed_run}/quota-inversion").json()
    for r in data["rows"]:
        assert r["quota_min_score"] is not None
        assert r["unified_min_score"] is not None
