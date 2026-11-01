"""
is_franchise 판별 결과 검증 (PRD 7.3.1 (5) 4단계 "검증" + 13장 리스크 대응).

검증 항목:
  1. 업종별 프랜차이즈 비율이 상식과 맞는가 (편의점 高 / 미용실 低)
  2. 프랜차이즈로 잡힌 상호 상위 30
  3. 개인점포로 잡혔지만 브랜드로 의심되는 것 30 (같은 이름이 2개 이상 존재)
  4. 프랜차이즈 여부 × 폐업 교차표 + 두 비율 차이 검정
     → 차이가 없으면 피처를 넣을 근거가 없다

추가: raw 스냅샷에는 `지점명`이 있으므로 판별 알고리즘 자체의 정밀도/재현율을 실측한다.

사용:
  python3 scripts/validate_franchise.py                 # labeled(2022-12) — 1~4 전부
  python3 scripts/validate_franchise.py --source raw    # raw(2026-06) — 1~3 + 알고리즘 정확도
"""
import argparse
import csv
import math
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET_SUB = ["카페", "편의점", "미용실", "치킨"]


def head(t):
    print(f"\n{'=' * 74}\n{t}\n{'=' * 74}")


def two_prop_z(x1, n1, x2, n2):
    """두 폐업률 차이의 양측 p-value (정규 근사)."""
    if not n1 or not n2:
        return 0.0, 1.0
    p1, p2 = x1 / n1, x2 / n2
    p = (x1 + x2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return 0.0, 1.0
    z = (p1 - p2) / se
    return z, 2 * (1 - 0.5 * (1 + math.erf(abs(z) / math.sqrt(2))))


def check1(rows):
    head("1. 업종별 프랜차이즈 비율 (상식 검증: 편의점 90%+ / 미용실 낮음)")
    agg = defaultdict(lambda: [0, 0])
    for r in rows:
        a = agg[r["상권업종소분류명"]]
        a[0] += 1
        a[1] += int(r["is_franchise"])
    print(f"{'업종':<8}{'점포수':>10}{'프랜차이즈':>12}{'비율':>9}   판정")
    expect = {"편의점": (0.80, 1.00), "치킨": (0.35, 0.75),
              "카페": (0.20, 0.55), "미용실": (0.03, 0.25)}
    for sub in TARGET_SUB:
        n, f = agg.get(sub, [0, 0])
        if not n:
            continue
        rate = f / n
        lo, hi = expect[sub]
        ok = "OK" if lo <= rate <= hi else ("과탐 의심" if rate > hi else "과소 의심")
        print(f"{sub:<8}{n:>10,}{f:>12,}{rate:>8.1%}   {ok} (기대 {lo:.0%}~{hi:.0%})")


def check2(rows, topn=30):
    head(f"2. 프랜차이즈로 잡힌 브랜드 상위 {topn}")
    c = Counter()
    sub_of = {}
    for r in rows:
        if int(r["is_franchise"]):
            c[r["matched_brand"]] += 1
            sub_of[r["matched_brand"]] = r["상권업종소분류명"]
    print(f"{'점포수':>7}  {'업종':<6} 브랜드")
    for b, n in c.most_common(topn):
        print(f"{n:>7,}  {sub_of[b]:<6} {b}")


def check3(rows, topn=30):
    head(f"3. 개인점포로 잡혔으나 브랜드 의심 상위 {topn} (동일 상호 2건 이상)")
    c = Counter()
    sub_of = {}
    branch = Counter()
    for r in rows:
        if not int(r["is_franchise"]):
            k = r["정규화상호명"]
            c[k] += 1
            sub_of[k] = r["상권업종소분류명"]
            if r.get("지점명"):
                branch[k] += 1
    print(f"{'점포수':>7}  {'지점명有':>8}  {'업종':<6} 상호")
    for k, n in c.most_common(topn):
        if n < 2:
            break
        print(f"{n:>7,}  {branch.get(k,0):>8}  {sub_of[k]:<6} {k}")


def check4(rows):
    head("4. 프랜차이즈 여부 × 폐업 교차표")
    have = [r for r in rows if r.get("survived") not in (None, "")]
    if not have:
        print("  survived 컬럼 없음 → labeled 소스로 실행할 것")
        return
    print(f"{'업종':<8}{'구분':<8}{'점포수':>9}{'폐업':>8}{'폐업률':>9}   {'차이(pp)':>9}{'p':>10}")
    for sub in TARGET_SUB + ["__ALL__"]:
        grp = have if sub == "__ALL__" else [r for r in have if r["상권업종소분류명"] == sub]
        if not grp:
            continue
        stat = {}
        for flag in (1, 0):
            g = [r for r in grp if int(r["is_franchise"]) == flag]
            closed = sum(1 for r in g if r["survived"] == "0")
            stat[flag] = (len(g), closed)
        (n1, c1), (n0, c0) = stat[1], stat[0]
        if not n1 or not n0:
            continue
        z, p = two_prop_z(c0, n0, c1, n1)   # 개인 - 프랜차이즈
        diff = (c0 / n0 - c1 / n1) * 100
        label = "전체" if sub == "__ALL__" else sub
        print(f"{label:<8}{'프랜차이즈':<8}{n1:>9,}{c1:>8,}{c1/n1:>8.1%}")
        print(f"{'':<8}{'개인':<8}{n0:>9,}{c0:>8,}{c0/n0:>8.1%}   {diff:>+9.1f}{p:>10.2e}")
    print("\n  차이(pp) = 개인 폐업률 − 프랜차이즈 폐업률. 양수면 프랜차이즈가 더 오래 버틴다.")
    print("  p < 0.05 이면 통계적으로 유의한 차이.")


def check_algo(rows):
    """raw 전용: `지점명`을 근사 정답으로 두고 판별 알고리즘 성능 측정."""
    if not any(r.get("지점명") for r in rows):
        return
    head("보조. 판별 알고리즘 정확도 (`지점명` 보유 = 근사 정답)")
    print(f"{'업종':<8}{'정밀도':>9}{'상한':>8}{'상한대비':>9}{'재현율':>9}")
    for sub in TARGET_SUB:
        g = [r for r in rows if r["상권업종소분류명"] == sub]
        tp = sum(1 for r in g if int(r["is_franchise"]) and r["지점명"])
        fp = sum(1 for r in g if int(r["is_franchise"]) and not r["지점명"])
        fn = sum(1 for r in g if not int(r["is_franchise"]) and r["지점명"])
        prec = tp / (tp + fp) if tp + fp else 0
        rec = tp / (tp + fn) if tp + fn else 0
        # `지점명`이 채워진 행이 전체의 일부뿐이므로 정밀도는 이 값을 넘을 수 없다.
        # 상한 = (해당 업종 지점명 보유 수) / (예측 양성 수)
        pos = tp + fp
        truth = sum(1 for r in g if r["지점명"])
        ceil = min(1.0, truth / pos) if pos else 0
        ratio = prec / ceil if ceil else 0
        print(f"{sub:<8}{prec:>8.1%}{ceil:>8.1%}{ratio:>8.0%}{rec:>10.1%}")
    print("\n  주의: `지점명`은 재현율이 낮은 근사 정답이다(PRD 7.3.1 (3)).")
    print("  정밀도는 과소평가, 재현율은 과대평가될 수 있다.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["labeled", "raw"], default="labeled")
    args = ap.parse_args()
    path = ROOT / "data" / "interim" / f"franchise_flag_{args.source}.csv"
    if not path.exists():
        raise SystemExit(f"[중단] {path} 없음 → build_franchise.py 먼저 실행")
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    print(f"검증 대상: {path.name} ({len(rows):,}건)")
    check1(rows); check2(rows); check3(rows); check4(rows); check_algo(rows)


if __name__ == "__main__":
    main()
