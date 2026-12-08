"""生成的志愿是否「像人填的」：志愿序号越大，学校只能越稳。

两层判据：
1. 结构判据（主）：志愿顺序按学校固有强弱单调不增——这是「分层抽样」要保证的东西；
2. 经验判据（辅）：用投档后的实际录取线再做一次交叉验证，只作回归护栏，
   因为同一档内的学校录取线本就接近，用它判断先后有噪声。
"""

from collections import defaultdict

import pytest

from app.engine import AdmissionEngine
from app.generator import generate_dataset

SEED = 7
CANDIDATES = 800


@pytest.fixture(scope="module")
def generated():
    ds, strength = generate_dataset(
        seed=SEED,
        middle_count=60,
        high_count=24,
        candidate_count=CANDIDATES,
        g1=712,
        delta=40,
        city_line=492,
        auto_g1=False,
        return_strength=True,
    )
    return ds, strength, AdmissionEngine(ds).run_all()


def _wishes(ds, batch: int = 3) -> dict[int, dict[int, int]]:
    out: dict[int, dict[int, int]] = defaultdict(dict)
    for v in ds.volunteers:
        if v.batch == batch:
            out[v.candidate_id][v.seq] = v.high_school_id
    return out


def test_wishes_descend_by_school_strength(generated):
    ds, strength, _ = generated
    checked = 0
    descending = 0
    for seqs in _wishes(ds).values():
        ordered = [seqs[s] for s in sorted(seqs)]
        if len(ordered) < 2:
            continue
        checked += 1
        values = [strength[h] for h in ordered]
        if all(a >= b for a, b in zip(values, values[1:])):
            descending += 1

    assert checked > 200, f"样本太小：{checked}"
    ratio = descending / checked
    # 留出一成「不合理填报」的考生，见 generator.SLOPPY_RATIO
    assert ratio >= 0.90, f"只有 {descending}/{checked}（{ratio:.1%}）考生的志愿按强弱递减"


def test_first_wish_aims_high(generated):
    """第一志愿应当明显强于后面的志愿——「冲」的语义。"""
    ds, strength, _ = generated
    gaps = []
    for seqs in _wishes(ds).values():
        ordered = [seqs[s] for s in sorted(seqs)]
        if len(ordered) < 3:
            continue
        gaps.append(strength[ordered[0]] - strength[ordered[-1]])
    assert gaps
    avg = sum(gaps) / len(gaps)
    assert avg > 0.08, f"首尾志愿强弱差平均只有 {avg:.3f}，志愿没有拉开梯度"


def test_cutoff_inversion_is_far_below_random(generated):
    """辅助护栏：用实际录取线计算倒挂率。

    随机抽样时该值约 50%；分层递减后应显著下降。
    同档学校录取线本来就接近，这里只设宽松上限防止回归。
    """
    ds, _, result = generated
    strength_by_plan = defaultdict(list)
    for a in result.admissions:
        strength_by_plan[a.plan_id].append(a)
    cutoff = {}
    for pid, rows in strength_by_plan.items():
        plan = ds.plans[pid]
        if plan.batch == 3:
            cutoff[plan.high_school_id] = min(r.score for r in rows)

    pairs = inverted = 0
    for seqs in _wishes(ds).values():
        ordered = [seqs[s] for s in sorted(seqs)]
        for s1, s2 in zip(ordered, ordered[1:]):
            if s1 in cutoff and s2 in cutoff:
                pairs += 1
                if cutoff[s2] > cutoff[s1]:
                    inverted += 1
    assert pairs > 300
    rate = inverted / pairs
    assert rate < 0.30, f"相邻志愿按录取线倒挂 {rate:.1%}（{inverted}/{pairs}）"


def test_wish_count_within_limits(generated):
    ds, _, _ = generated
    limits = {1: 1, 2: 3, 3: 6, 4: 6}
    for v in ds.volunteers:
        assert 1 <= v.seq <= limits[v.batch], f"志愿序号越界：批次 {v.batch} 第 {v.seq} 志愿"


def test_same_seed_reproduces_wishes():
    def sig(seed):
        ds = generate_dataset(
            seed=seed, middle_count=20, high_count=10, candidate_count=300,
            g1=712, delta=40, city_line=492,
        )
        return sorted((v.candidate_id, v.batch, v.seq, v.high_school_id) for v in ds.volunteers)

    assert sig(2026) == sig(2026), "同一随机种子生成的志愿不一致"


def test_plan_size_responds_to_candidate_count():
    """学位总量应随考生数变化，否则录取线没有意义。"""
    small = generate_dataset(seed=1, middle_count=10, high_count=8, candidate_count=200,
                             g1=712, delta=40, city_line=492)
    big = generate_dataset(seed=1, middle_count=10, high_count=8, candidate_count=2000,
                           g1=712, delta=40, city_line=492)
    small_seats = sum(p.total_plan for p in small.high_schools.values())
    big_seats = sum(p.total_plan for p in big.high_schools.values())
    assert big_seats > small_seats * 5, f"学位未随考生规模扩展：{small_seats} → {big_seats}"
