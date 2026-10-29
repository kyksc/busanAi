"""
프랜차이즈 여부 피처 (PRD 7.3.1 (5) 4단 파이프라인).

외부 브랜드 목록은 쓰지 않고 상가정보 원본만으로 판별한다.

누수 규칙: 사전은 T 시점과 그 이전 스냅샷에서만 만든다. 이후 시점 사전을 쓰면
그 사이 사라진 브랜드가 "개인"으로 오분류되고, 그 오분류가 폐업 라벨과 상관된다 (7.3.1 (6)-2).

0) 전처리  공백/특수문자 정규화 + 한글<->영문 별칭 치환 + "업소명없음" 제외
1) 시드    지점명이 채워진 행. T와 그 이전 2년 스냅샷에서 모아 점포(상가업소번호) 단위로 중복 제거.
           2023-12처럼 지점명이 유독 비어 있는 분기가 있어서 한 분기만으로는 시드가 모자라다.
2) 사전    업종별로 따로 만든다 (카페 브랜드 조각이 치킨집에 걸리는 것을 막는다).
           - 시드 상호명의 접두사 중 MIN_GROUP_SIZE개 이상 점포가 공유하는 것
           - 조각 접두사 제거: 한 글자 더 늘린 접두사가 지지 점포의 80% 이상을 차지하면
             그 짧은 접두사는 여러 브랜드가 섞인 조각이다 (예: "비에" 대신 "비에이치씨")
           - 일반명사 블랙리스트 제외 ("카페", "커피", "헤어" 등)
3) 적용    같은 업종 행에 최장 접두 일치(startswith) -> is_franchise
4) 검증    업종별 100건 샘플(franchise_review_sample_*.csv)을 사람이 채점한다.
           채점된 파일이 있으면 채점 결과를 보존하고, 새 판정 기준 정확도를 출력한다.
"""
import csv
import random
from collections import Counter, defaultdict
import os
from pathlib import Path

from build_labels import PAIRS, normalize_name
_SUF = ("" if os.environ.get("CITY", "부산") == "부산" else "_seoul") + ("_q" if os.environ.get("QUARTERLY") else "")

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
INTERIM_DIR = Path(__file__).resolve().parent.parent / "data" / ("interim" + _SUF)

CITY = os.environ.get("CITY", "부산")
RAW_NAME_TEMPLATE = "상가(상권)정보_" + CITY + "_{period}.csv"
TARGET_SUBCATEGORIES = {"카페", "편의점", "미용실", "치킨"}

SEED_PERIODS = {
    "202012": ["201912", "202012"],  # 2018-12 원본은 받지 않아 1년치만
    "202112": ["201912", "202012", "202112"],
    "202212": ["202012", "202112", "202212"],
    "202312": ["202112", "202212", "202312"],
    "202412": ["202212", "202312", "202412"],
}

if os.environ.get("QUARTERLY"):
    from build_labels import PAIRS as _P, PREV_PERIOD as _PV, QUARTER_FILES as _QF
    _i = {p: k for k, p in enumerate(_QF)}
    SEED_PERIODS = {t: [_QF[max(_i[t] - 8, 0)], _PV[t], t] for t, _ in _P}  # 브랜드 사전은 2년 전, 1년 전, 관측 시점 스냅샷

MIN_GROUP_SIZE = 3  # 2022-12 채점 샘플 기준으로 정한 값 (PRD 11.5 팀 결정 필요)
MIN_PREFIX_LEN = 2
MAX_PREFIX_LEN = 8
FRAGMENT_RATIO = 0.8

# 일반명사·지명 블랙리스트 (수동 유지). 2022-12 채점에서 오탐 원인으로 확인된 것 포함.
BLACKLIST = {
    "옛날통닭", "머리사랑", "남성컷트",
    "카페", "커피", "디저트", "헤어", "미용", "미용실", "살롱", "뷰티",
    "치킨", "통닭", "옛날", "닭강정", "숯불", "두마리",
    "편의점", "마트", "슈퍼", "부산", "제이", "더", "뉴",
}

REVIEW_FIELDS = ["상가업소번호", "상호명", "지점명", "상권업종소분류명", "is_franchise", "수작업_정답(1/0)", "채점근거"]

def load_target_rows(period):
    """스냅샷에서 4업종 행만, 정규화된 상호명과 함께 로드한다."""
    path = RAW_DIR / RAW_NAME_TEMPLATE.format(period=period)
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row["상권업종소분류명"] not in TARGET_SUBCATEGORIES:
                continue
            if row["상호명"].strip() in ("", "업소명없음"):
                continue
            row["_norm_name"] = normalize_name(row["상호명"])
            rows.append(row)
    return rows


def collect_seeds(periods):
    """업종별로 지점명이 채워진 점포의 정규화 상호명을 모은다 (점포 단위 중복 제거)."""
    seeds = defaultdict(dict)
    for period in periods:
        for row in load_target_rows(period):
            if row["지점명"].strip():
                seeds[row["상권업종소분류명"]].setdefault(row["상가업소번호"], row["_norm_name"])
    return {industry: list(by_id.values()) for industry, by_id in seeds.items()}


def build_brand_dictionary(seed_names):
    prefix_counts = Counter()
    for name in seed_names:
        for length in range(MIN_PREFIX_LEN, min(len(name), MAX_PREFIX_LEN) + 1):
            prefix_counts[name[:length]] += 1

    longest_extension = defaultdict(int)
    for prefix, count in prefix_counts.items():
        if len(prefix) > MIN_PREFIX_LEN:
            parent = prefix[:-1]
            longest_extension[parent] = max(longest_extension[parent], count)

    return {
        p for p, c in prefix_counts.items()
        if c >= MIN_GROUP_SIZE
        and longest_extension[p] < FRAGMENT_RATIO * c
        and p not in BLACKLIST
    }


def apply_dictionary(rows, dictionaries):
    sorted_dicts = {ind: sorted(d, key=len, reverse=True) for ind, d in dictionaries.items()}
    for row in rows:
        prefixes = sorted_dicts.get(row["상권업종소분류명"], [])
        name = row["_norm_name"]
        row["is_franchise"] = 1 if any(name.startswith(p) for p in prefixes) else 0


def update_review_sample(rows, out_path, sample_size=100, seed=42):
    """검수 샘플을 만들거나, 이미 있으면 채점 결과는 두고 is_franchise만 새 판정으로 갱신한다."""
    by_id = {r["상가업소번호"]: r for r in rows}
    if out_path.exists():
        with open(out_path, encoding="utf-8-sig", newline="") as f:
            review = list(csv.DictReader(f))
        for r in review:
            r["is_franchise"] = by_id[r["상가업소번호"]]["is_franchise"] if r["상가업소번호"] in by_id else 0
    else:
        rng = random.Random(seed)
        review = []
        for industry in sorted(TARGET_SUBCATEGORIES):
            pool = [r for r in rows if r["상권업종소분류명"] == industry]
            for row in rng.sample(pool, min(sample_size, len(pool))):
                review.append({
                    "상가업소번호": row["상가업소번호"], "상호명": row["상호명"], "지점명": row["지점명"],
                    "상권업종소분류명": industry, "is_franchise": row["is_franchise"],
                })
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=REVIEW_FIELDS, extrasaction="ignore", restval="")
        writer.writeheader()
        writer.writerows(review)
    return review


def report_accuracy(review):
    graded = [r for r in review if str(r.get("수작업_정답(1/0)", "")).strip() in ("0", "1")]
    if not graded:
        print("  검수 샘플 미채점 (사람이 수작업_정답 칸을 채워야 함)")
        return
    for industry in sorted(TARGET_SUBCATEGORIES):
        sub = [r for r in graded if r["상권업종소분류명"] == industry]
        correct = sum(1 for r in sub if int(r["is_franchise"]) == int(r["수작업_정답(1/0)"]))
        verdict = "통과" if correct / len(sub) >= 0.9 else "미달(PRD 13장: 90% 미만이면 피처 제외)"
        print(f"    채점 정확도 {industry}: {correct}/{len(sub)} ({correct/len(sub):.0%}) {verdict}")


def build_pair(base_period, compare_period):
    rows = load_target_rows(base_period)
    seeds = collect_seeds(SEED_PERIODS[base_period])
    dictionaries = {ind: build_brand_dictionary(seeds.get(ind, [])) for ind in TARGET_SUBCATEGORIES}
    apply_dictionary(rows, dictionaries)
    is_franchise_by_id = {r["상가업소번호"]: r["is_franchise"] for r in rows}

    spatial_path = INTERIM_DIR / f"sangga_4industries_spatial_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_final_{base_period}_{compare_period}.csv"

    with open(spatial_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames + ["is_franchise"]
        out_rows = list(reader)

    for row in out_rows:
        # 상호명이 비어 사전 적용 대상에서 빠진 행은 개인으로 처리한다.
        row["is_franchise"] = is_franchise_by_id.get(row["상가업소번호"], 0)

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(out_rows)

    review_path = INTERIM_DIR / f"franchise_review_sample_{base_period}.csv"
    review = update_review_sample(rows, review_path)

    seed_total = sum(len(v) for v in seeds.values())
    dict_total = sum(len(d) for d in dictionaries.values())
    print(f"[{base_period} -> {compare_period}] 시드 {seed_total}개 점포({'+'.join(SEED_PERIODS[base_period])}), 업종별 사전 합계 {dict_total}개")
    total_by_industry = Counter(r["상권업종소분류명"] for r in out_rows)
    fr_by_industry = Counter(r["상권업종소분류명"] for r in out_rows if r["is_franchise"] == 1)
    for industry in sorted(TARGET_SUBCATEGORIES):
        n, total = fr_by_industry[industry], total_by_industry[industry]
        print(f"    {industry}: 프랜차이즈 {n}/{total} ({n/total:.1%}), 사전 {len(dictionaries[industry])}개")
    report_accuracy(review)
    print()


def main():
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period)


if __name__ == "__main__":
    main()
