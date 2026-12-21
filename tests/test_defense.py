from contextlib import closing

from app.db import connect
from app.engine import AdmissionEngine
from app.generator import generate_dataset, generate_preset
from app.validation import validate_dataset
from scripts.defense import prepare


def test_random_preset_uses_rank_and_has_competitive_seats():
    for seed in (2026, 2027):
        dataset = generate_preset("medium", seed)
        scores = sorted((person.score for person in dataset.candidates.values()), reverse=True)
        assert dataset.params.g1 == scores[299]
        assert len({(person.score, person.tie_seq) for person in dataset.candidates.values()}) == 3000
        assert sum(plan.initial_quota for plan in dataset.plans.values()) == 1500
        result = AdmissionEngine(dataset).run_all()
        assert 0.45 <= len(result.admissions) / len(scores) <= 0.50


def test_custom_rank_rounds_up_and_supports_override():
    settings = dict(seed=11, middle_count=5, high_count=4, candidate_count=101)
    dataset = generate_dataset(**settings)
    scores = sorted((person.score for person in dataset.candidates.values()), reverse=True)
    assert dataset.params.g1 == scores[10]
    assert generate_dataset(**settings, g1=701).params.g1 == 701
    assert generate_dataset(**settings, g1=701, auto_g1=True).params.g1 == scores[10]
    assert generate_dataset(**settings, city_line=750).params.g1 == 750


def test_sparse_custom_data_keeps_unified_plan():
    dataset = generate_dataset(middle_count=3, high_count=10, candidate_count=12)
    assert not [issue for issue in validate_dataset(dataset) if issue.level == "error"]
    assert all(school.total_plan == 1 for school in dataset.high_schools.values())


def test_rank_ties_and_default_run_parameters(client):
    generated = client.post("/api/dataset/generate", json={"preset": "medium"}).json()
    meta = client.get("/api/meta").json()
    rank = meta["score_rank"]
    assert rank["above"] < rank["rank"] == 300 <= rank["above"] + rank["tied"]
    assert rank["score"] == meta["defaults"]["g1"] == generated["params"]["g1"]
    run = client.post("/api/runs", json={}).json()
    assert run["g1"] == rank["score"]
    assert client.get(f"/api/runs/{run['id']}/compare-previous").status_code == 409


def test_comparison_checks_individual_results_and_filters_rules(small_client, completed_run):
    def compare(run_id):
        return small_client.get(f"/api/runs/{run_id}/compare-previous").json()

    def finish(params):
        run = small_client.post("/api/runs", json=params).json()
        assert small_client.post(f"/api/runs/{run['id']}/execute-all").status_code == 200
        return run["id"]

    assert compare(completed_run)["matches"] is None
    assert compare(finish({"g1": 721}))["matches"] is None
    repeated = finish({})
    result = compare(repeated)
    assert result["previous"]["id"] == completed_run
    assert result["matches"] and all(result["checks"].values())
    with closing(connect(small_client.app.state.db_path)) as conn:
        conn.execute("UPDATE run_candidate_summary SET final_reason_code='DIFFERENT' "
                     "WHERE run_id=? AND candidate_id=1", (repeated,))
        conn.commit()
    changed = compare(repeated)
    assert not changed["matches"]
    assert not changed["checks"]["run_candidate_summary"]


def test_demo_reopens_without_overwriting(tmp_path):
    path = prepare(tmp_path, "small", 2026)
    assert prepare(tmp_path, "small", 2026) == path
    with closing(connect(path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM sim_runs").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM run_admissions").fetchone()[0] == 16
