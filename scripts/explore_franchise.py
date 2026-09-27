"""
프랜차이즈 판별 피처 설계를 위한 상호명 분포 탐색 (판정 로직 없음, 관찰만).

목적: is_franchise 판별 방식을 정하기 전에 아래 6개 질문에 숫자로 답한다.
  A. 업종별 규모와 `지점명` 컬럼 채움률 (= 공짜 정답 후보가 얼마나 되나)
  B. 상호명 빈도 분포 (= 빈도 상위가 정말 프랜차이즈인가)
  C. "같은 상호 N개 이상" 임계값별 커버리지 (= 자동 판정의 N을 어디에 둘 것인가)
  D. 지점명 유무 × 빈도>=N 교차표 (= 자동 판정의 정밀도/재현율 실측)
  E. 정규화(공백·특수문자·대소문자) 효과 (= 표기 변형이 실제로 몇 건을 가르나)
  F. 부분일치 오탐 후보 (= "스타벅스앞분식" 류가 실제로 존재하나)
  G. 업종 교차 충돌 (= "GS25 / GS칼텍스" 류가 실제로 존재하나)

사용:
  python3 scripts/explore_franchise.py                      # 기본: 라벨셋(2022-12)
  python3 scripts/explore_franchise.py --source raw         # 원본(2026-06, 지점명 보유)
  python3 scripts/explore_franchise.py --source raw --n 5
"""
import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATHS = {
    "labeled": ROOT / "data" / "processed" / "sangga_labeled_202212_202312.csv",
    "raw": ROOT / "data" / "raw" / "소상공인시장진흥공단_상가(상권)정보_부산_202606.csv",
}
TARGET_SUB = ["카페", "편의점", "미용실", "치킨"]
THRESHOLDS = [2, 3, 5, 10, 20, 50, 100]

# 정규화: 공백/특수문자 제거 + 대문자화. 한글↔영문 표기 변형은 여기서 처리하지 않는다
# (그건 사전의 몫 — E에서 "정규화만으로는 안 묶이는 것"이 무엇인지 보려는 목적)
NON_ALNUM_KO = re.compile(r"[^0-9A-Za-z가-힣]")


def normalize(name: str) -> str:
    return NON_ALNUM_KO.sub("", (name or "")).upper()


def load(path: Path, sub_filter=None):
    if not path.exists():
        sys.exit(f"[중단] 파일 없음: {path}")
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if sub_filter and r.get("상권업종소분류명") not in sub_filter:
                continue
            rows.append(r)
    return rows


def head(title):
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


def section_A(rows, has_branch):
    head("A. 업종별 규모 / `지점명` 채움률")
    by_sub = defaultdict(lambda: [0, 0])
    for r in rows:
        s = by_sub[r["상권업종소분류명"]]
        s[0] += 1
        if has_branch and (r.get("지점명") or "").strip():
            s[1] += 1
    print(f"{'업종':<10}{'점포수':>10}{'지점명 보유':>12}{'비율':>8}")
    for sub in TARGET_SUB:
        n, b = by_sub.get(sub, [0, 0])
        rate = f"{b/n:.1%}" if n and has_branch else "-"
        print(f"{sub:<10}{n:>10,}{(b if has_branch else 0):>12,}{rate:>8}")
    if not has_branch:
        print("\n  ※ 이 파일에는 `지점명` 컬럼이 없다 (--source raw 로 확인할 것)")


def section_B(rows, topn=25):
    head(f"B. 업종별 상호명 빈도 상위 {topn} (정규화 후)")
    by_sub = defaultdict(Counter)
    for r in rows:
        by_sub[r["상권업종소분류명"]][normalize(r["상호명"])] += 1
    for sub in TARGET_SUB:
        c = by_sub.get(sub)
        if not c:
            continue
        total = sum(c.values())
        print(f"\n--- {sub} (고유 상호 {len(c):,} / 점포 {total:,}) ---")
        for name, cnt in c.most_common(topn):
            print(f"  {cnt:>5,}  {name}")


def section_C(rows):
    head("C. '같은 상호 N개 이상' 임계값별 커버리지")
    by_sub = defaultdict(Counter)
    for r in rows:
        by_sub[r["상권업종소분류명"]][normalize(r["상호명"])] += 1
    print(f"{'업종':<8}{'N':>5}{'해당 상호수':>12}{'해당 점포수':>12}{'점포 비율':>10}")
    for sub in TARGET_SUB:
        c = by_sub.get(sub)
        if not c:
            continue
        total = sum(c.values())
        for n in THRESHOLDS:
            names = [k for k, v in c.items() if v >= n]
            shops = sum(c[k] for k in names)
            print(f"{sub:<8}{n:>5}{len(names):>12,}{shops:>12,}{shops/total:>9.1%}")
        print()


def section_D(rows, n):
    """지점명을 '참값 근사'로 두고 빈도 자동판정의 정밀도/재현율을 실측."""
    head(f"D. 지점명 유무 × '같은 상호 {n}개 이상' 교차표 (업종별)")
    print("  전제: 지점명이 채워져 있으면 프랜차이즈 지점일 가능성이 높다 (근사 정답)")
    by_sub = defaultdict(Counter)
    for r in rows:
        by_sub[r["상권업종소분류명"]][normalize(r["상호명"])] += 1
    for sub in TARGET_SUB:
        c = by_sub.get(sub)
        if not c:
            continue
        freq_set = {k for k, v in c.items() if v >= n}
        tp = fp = fn = tn = 0
        fp_ex, fn_ex = Counter(), Counter()
        for r in rows:
            if r["상권업종소분류명"] != sub:
                continue
            key = normalize(r["상호명"])
            pred = key in freq_set
            truth = bool((r.get("지점명") or "").strip())
            if pred and truth:
                tp += 1
            elif pred and not truth:
                fp += 1
                fp_ex[key] += 1
            elif not pred and truth:
                fn += 1
                fn_ex[key] += 1
            else:
                tn += 1
        prec = tp / (tp + fp) if tp + fp else 0
        rec = tp / (tp + fn) if tp + fn else 0
        print(f"\n--- {sub} ---")
        print(f"  빈도판정 O / 지점명 O : {tp:>6,}   빈도판정 O / 지점명 X : {fp:>6,}")
        print(f"  빈도판정 X / 지점명 O : {fn:>6,}   빈도판정 X / 지점명 X : {tn:>6,}")
        print(f"  정밀도 {prec:.1%} / 재현율 {rec:.1%}")
        print(f"  [빈도 O·지점명 X 상위] {', '.join(k for k,_ in fp_ex.most_common(8))}")
        print(f"  [빈도 X·지점명 O 상위] {', '.join(k for k,_ in fn_ex.most_common(8))}")


def section_E(rows):
    head("E. 정규화(공백·특수문자 제거) 효과")
    raw_c, norm_c = Counter(), Counter()
    variants = defaultdict(set)
    for r in rows:
        nm = (r["상호명"] or "").strip()
        raw_c[nm] += 1
        k = normalize(nm)
        norm_c[k] += 1
        variants[k].add(nm)
    print(f"  정규화 전 고유 상호: {len(raw_c):,}")
    print(f"  정규화 후 고유 상호: {len(norm_c):,}  (감소 {len(raw_c)-len(norm_c):,})")
    merged = sorted(((len(v), k, v) for k, v in variants.items() if len(v) > 1), reverse=True)
    print("\n  [정규화로 병합된 표기 변형 상위 15]")
    for cnt, k, v in merged[:15]:
        print(f"  {cnt:>3}종  {k:<20} ← {', '.join(sorted(v)[:5])}")


def section_F(rows, n, topk=12):
    head(f"F. 부분일치 오탐 후보 ('브랜드명 포함하지만 정확히 같지는 않은' 상호)")
    print(f"  기준 브랜드 = 업종 내 빈도 {n}개 이상 상호")
    by_sub = defaultdict(Counter)
    for r in rows:
        by_sub[r["상권업종소분류명"]][normalize(r["상호명"])] += 1
    for sub in TARGET_SUB:
        c = by_sub.get(sub)
        if not c:
            continue
        brands = sorted([k for k, v in c.items() if v >= n and len(k) >= 2],
                        key=lambda k: -c[k])[:topk]
        print(f"\n--- {sub} ---")
        for b in brands:
            subs = [(k, v) for k, v in c.items() if b in k and k != b]
            if subs:
                subs.sort(key=lambda x: -x[1])
                shown = ", ".join(f"{k}({v})" for k, v in subs[:6])
                print(f"  {b} ({c[b]}) ⊂ {len(subs)}종: {shown}")


def section_G(rows_all, n):
    head(f"G. 업종 교차 충돌 (같은 상호가 서로 다른 소분류에 존재)")
    name_sub = defaultdict(Counter)
    for r in rows_all:
        name_sub[normalize(r["상호명"])][r["상권업종소분류명"]] += 1
    target = set(TARGET_SUB)
    hits = []
    for name, subs in name_sub.items():
        if len(subs) < 2 or not (set(subs) & target):
            continue
        tgt_cnt = sum(v for k, v in subs.items() if k in target)
        if tgt_cnt >= n:
            hits.append((sum(subs.values()), name, subs))
    hits.sort(reverse=True)
    print(f"  4업종에 {n}개 이상 있으면서 타 업종에도 같은 상호가 존재: {len(hits):,}건\n")
    for total, name, subs in hits[:20]:
        inside = ", ".join(f"{k}:{v}" for k, v in subs.most_common() if k in target)
        outside = ", ".join(f"{k}:{v}" for k, v in subs.most_common() if k not in target)
        print(f"  {name:<18} [대상] {inside:<28} [타업종] {outside[:70]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["labeled", "raw"], default="labeled")
    ap.add_argument("--n", type=int, default=5, help="자동 판정 임계값 (D·F·G에서 사용)")
    args = ap.parse_args()

    path = PATHS[args.source]
    print(f"파일: {path.name}  /  임계값 N={args.n}")
    rows_all = load(path)
    has_branch = "지점명" in (rows_all[0] if rows_all else {})
    rows = [r for r in rows_all if r.get("상권업종소분류명") in TARGET_SUB]
    print(f"전체 {len(rows_all):,}건 → 4업종 {len(rows):,}건")

    section_A(rows, has_branch)
    section_B(rows)
    section_C(rows)
    if has_branch:
        section_D(rows, args.n)
    else:
        head("D. 지점명 교차표 — 생략 (`지점명` 컬럼 없음, --source raw 로 실행)")
    section_E(rows)
    section_F(rows, args.n)
    section_G(rows_all, args.n)


if __name__ == "__main__":
    main()
