"""滑档案例的「人工推演结果」对账测试。

纪律：`expect` 由人工按任务书规则推演写入 JSON，系统只用于对账，不得反填。
"""

import json
from pathlib import Path

import pytest

from app.engine import AdmissionEngine, Dataset

CASE_PATH = Path(__file__).resolve().parent.parent / "data" / "cases" / "slip_cases.json"
RAW = json.loads(CASE_PATH.read_text(encoding="utf-8"))
CASES = {c["key"]: c for c in RAW["cases"]}


def _outcome(ds: Dataset, result) -> dict[str, dict]:
    """考生编号 -> 录取批次/高中编号；未录取不出现在结果里。"""
    out: dict[str, dict] = {}
    for a in result.admissions:
        out[ds.candidates[a.candidate_id].candidate_no] = {
            "batch": a.batch,
            "high": ds.high_schools[a.high_school_id].code,
        }
    return out


@pytest.mark.parametrize("key", sorted(CASES))
def test_case_has_manual_expectation(key):
    case = CASES[key]
    assert "expect" in case, f"案例 {key} 缺少人工推演结果 expect"
    assert "derivation" in case, f"案例 {key} 缺少推演过程说明 derivation"
    assert set(case["expect"]) == {"baseline", "adjusted"}


@pytest.mark.parametrize("tag,expected_key", [("baseline", "baseline"), ("adjusted", "adjusted")])
@pytest.mark.parametrize("key", sorted(CASES))
def test_system_matches_manual_expectation(key, tag, expected_key):
    case = CASES[key]
    ds = Dataset.from_dict(case[tag])
    result = AdmissionEngine(ds).run_all()
    got = _outcome(ds, result)

    expected = case["expect"][expected_key]
    # 期望里列出的考生，结果必须完全一致
    for candidate_no, exp in expected.items():
        assert got.get(candidate_no) == exp, (
            f"{key}/{tag}: 考生 {candidate_no} 期望 {exp}，实际 {got.get(candidate_no)}"
        )
    # 期望里没列的考生，必须未录取
    for candidate_no in got:
        assert candidate_no in expected, (
            f"{key}/{tag}: 考生 {candidate_no} 实际被录取，但人工推演里没有他"
        )


@pytest.mark.parametrize("key", sorted(CASES))
def test_adjustment_changes_focus_candidate(key):
    """任务书要求：只改该高分考生的志愿，对比调整前后结果。"""
    case = CASES[key]
    focus = case["focus_candidate_no"]
    base = case["expect"]["baseline"].get(focus)
    adj = case["expect"]["adjusted"].get(focus)
    assert base != adj, f"案例 {key} 的志愿调整没有改变 {focus} 的结果，对照失去意义"
