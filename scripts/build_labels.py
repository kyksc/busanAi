"""
부산 상가업소정보 스냅샷 쌍을 비교해 생존/폐업 라벨을 만든다.

PRD 8.1 연도 기준 분할에 맞춰 생성한다:
  학습(추가): 2020-12 -> 2021-12, 2021-12 -> 2022-12  (코로나 기간이라 폐업 양상이 다를 수 있음)
  학습: 2022-12 관측 -> 2023-12 생존
  검증: 2023-12 관측 -> 2024-12 생존
  테스트: 2024-12 관측 -> 2025-12 생존

1차 판정: 기준시점 상가업소번호가 비교시점에도 있으면 생존, 없으면 폐업.

2차 보정 (PRD 7.2 "부재 != 폐업"): 번호가 사라진 점포 중 같은 가게가 새 번호로 다시 등록된 경우를
생존으로 되돌린다. 2022->2023 실측에서 4업종 "폐업"의 약 22%가 같은 자리·같은 상호로 번호만
바뀐 경우였다. 비교시점에 새로 생긴 번호(기준시점에 없던 번호) 중 반경 50m 안에서 다음 중 하나면
같은 가게로 본다:
  - 정규화 상호 유사도 >= 0.8                    (수작업 검수 100건 중 98건 정확)
  - 한쪽 상호가 다른 쪽의 접두어이고, 도로명주소와 업종 대분류가 같음
    ("컴포즈" -> "컴포즈커피", "60계" -> "60계부산" 같은 표기 변경)
이미 있던 번호와는 비교하지 않는다. 옆 건물의 같은 브랜드 다른 지점이 폐업 점포를 "살려내는"
오매칭을 막기 위해서다.

3차 보정 (원본 발행 공백): 202212->202312 쌍에서 "폐업" 27,980건 중 4,867건(17.4%)이 상호·행정동·
업종이 완전히 같은 채로 상가업소번호 그대로 202412에 재등장한다. 다른 쌍(202012->202112 등)은
같은 방식으로 확인해도 0~1%만 재등장해 202312 원본 발행분 자체가 일부 누락됐던 것으로 보인다
(202312 전체 행수 152,326건은 앞뒤 분기 160,678/161,440건보다 5% 적다). 비교시점에 없어진 번호가
그다음 분기(비교시점+1) 원본에 그대로(같은 번호로) 다시 나타나면 발행 공백으로 보고 생존으로
되돌린다. 2차 보정과 달리 상호 유사도가 아니라 번호 자체가 같아야 하므로 오매칭 여지가 없다.

4차 보정 (같은 스냅샷 안 중복 등록): 한 가게가 번호 여러 개로 동시에 올라 있는 경우가 스냅샷마다
4업종 140~190쌍 있다 ("지에스25화명"/"GS25화명", "지에스25중동"/"지에스25중동(상품권)"). 한쪽 등록만
정리되면 가짜 폐업이 된다 (2022-12·2023-12 중복쌍의 38~41%가 "하나만 폐업"). 반경 10m, 같은 소분류,
핵심 상호("상품권"·끝의 "점"을 뗀 정규화 상호)가 완전히 같으면 같은 가게로 묶는다.
"동의대"/"동의대공대점"처럼 같은 건물의 다른 지점일 수 있는 접두 일치는 묶지 않는다. 둘 다 층정보가
있고 층이 다르면("더카페" 3층/7층) 다른 가게로 본다. 2023-12 4업종 묶음 20개 검수 결과 모두 같은 가게.
소분류가 달라도 같은 중분류면 묶는다 (원래 번호는 "슈퍼마켓", 새 번호는 "편의점"으로 올라온
`지에스25반여점` 같은 경우). 대표는 4업종 번호를 우선하고, 생존 여부는 묶음 전체에서 하나라도
생존이면 생존이다.
묶음은 대표 1건만 남기고(라벨이 가장 좋은 것 -> 기준시점 이전부터 있던 것 순), 묶음 중 하나라도
생존이면 생존이다. 대표에 `라벨보정`이 없던 경우 "중복등록"으로 표시한다.

5차 보정 (지연 재등록): 비교시점에는 사라졌고 2차 보정으로도 안 이어졌는데, 그다음 스냅샷(비교시점+1)에서 같은 자리·같은 상호가
새 번호로 다시 나타나는 경우가 있다 (2023->2024 쌍 167개, 2024->2025 쌍 322개). 기준·비교 시점 어디에도 없던 번호만 후보로 하고
2차 보정과 같은 규칙(반경 50m, 상호 유사도 0.8 이상 또는 접두어+같은 도로명주소·대분류)으로 이어서 생존으로 되돌린다. 라벨보정은 "지연재등록".
(2024->2025 쌍은 2026-06 스냅샷이 마지막이라 더 늦은 재등록은 잡지 못한다.)

입력: data/raw/상가(상권)정보_부산_{기준시점}.csv, {비교시점+1}.csv
출력: data/processed/sangga_labeled_{기준시점}_{비교시점}.csv
      survived, 라벨보정(비어 있음 | ID재등록 | 발행공백 | 지연재등록 | 중복등록), 매칭상가업소번호, 매칭거리m,
      중복등록수(묶음 크기, 중복 없으면 1)
"""
import csv
import os
import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
CITY = os.environ.get("CITY", "부산")  # 서울이면 data/processed_seoul 에 쓴다
QUARTERLY = bool(os.environ.get("QUARTERLY"))  # 분기 코호트 모드 (QUARTERLY=1)
_SUF = ("" if CITY == "부산" else "_seoul") + ("_q" if QUARTERLY else "")
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / ("processed" + _SUF)
OUT_DIR.mkdir(parents=True, exist_ok=True)

RAW_NAME_TEMPLATE = "상가(상권)정보_" + CITY + "_{period}.csv"

PAIRS = [
    ("202012", "202112"),  # 학습(추가): 2020 관측 -> 2021 생존
    ("202112", "202212"),  # 학습(추가): 2021 관측 -> 2022 생존
    ("202212", "202312"),  # 학습: 2022 관측 -> 2023 생존
    ("202312", "202412"),  # 검증: 2023 관측 -> 2024 생존
    ("202412", "202512"),  # 테스트: 2024 관측 -> 2025 생존
]

# 기준시점 직전 스냅샷. 4차 보정에서 중복 묶음 대표를 고를 때만 쓴다 (오래 있던 번호 우선).
PREV_PERIOD = {
    "202012": "201912",
    "202112": "202012",
    "202212": "202112",
    "202312": "202212",
    "202412": "202312",
}

# 비교시점 바로 다음 분기. 3차 보정(발행 공백 확인)에서만 쓴다.
AFTER_COMPARE = {
    "202112": "202212",
    "202212": "202312",
    "202312": "202412",
    "202412": "202512",
    "202512": "202606",
}

# 분기 코호트: 관측 T마다 1년 뒤(T+4분기)를 비교시점으로 한다. 파일은 data/raw의 분기 스냅샷 (2025-09 분기 파일은 202510으로 저장됨).
QUARTER_FILES = ["201912", "202003", "202006", "202009", "202012", "202103", "202106", "202109", "202112", "202203", "202206",
                 "202209", "202212", "202303", "202306", "202309", "202312", "202403", "202406", "202409", "202412", "202503",
                 "202506", "202510", "202512", "202603", "202606"]
# 학습 코호트는 비교시점이 검증 관측(2023-12) 이전인 것만 (라벨 구간이 검증과 겹치지 않게). T-1년 스냅샷이 필요해 2020-12부터.
QUARTER_TRAIN_T = ["202012", "202103", "202106", "202109", "202112", "202203", "202206", "202209", "202212"]
QUARTER_VAL_T = ["202312"]
# 확장 코호트(EXTENDED=1): 2024-06 관측까지 학습 후보, 2025-06 관측(비교 2026-06, 마지막 스냅샷)은 가장 최근 평가용.
# 2026-06 다음 스냅샷은 없어서 이 코호트는 발행공백(3차)·지연재등록(5차) 보정을 못 한다 (폐업률이 조금 높게 나온다).
QUARTER_EXT_T = ["202012", "202103", "202106", "202109", "202112", "202203", "202206", "202209", "202212",
                 "202303", "202306", "202309", "202312", "202403", "202406", "202506"]
if QUARTERLY:
    _ix = {p: i for i, p in enumerate(QUARTER_FILES)}
    _ts = QUARTER_EXT_T if os.environ.get("EXTENDED") else QUARTER_TRAIN_T + QUARTER_VAL_T
    PAIRS = [(t, QUARTER_FILES[_ix[t] + 4]) for t in _ts]
    PREV_PERIOD = {t: QUARTER_FILES[_ix[t] - 4] for t, _ in PAIRS}
    AFTER_COMPARE = {c: (QUARTER_FILES[_ix[c] + 1] if _ix[c] + 1 < len(QUARTER_FILES) else None) for _, c in PAIRS}

KEEP_COLUMNS = [
    "상가업소번호", "상호명", "지점명",
    "상권업종대분류명", "상권업종중분류명", "상권업종소분류명",
    "시군구명", "행정동명", "법정동명",
    "도로명주소", "경도", "위도",
]
LABEL_COLUMNS = ["survived", "라벨보정", "매칭상가업소번호", "매칭거리m", "중복등록수"]

MATCH_RADIUS_M = 50
NAME_SIMILARITY = 0.8
DUPLICATE_RADIUS_M = 10
TARGET_SUBCATEGORIES = {"카페", "편의점", "미용실", "치킨"}  # filter_industries.py와 같아야 한다

_transformer = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)

# PRD 7.3.1 (4)에서 확인된 한글<->영문 표기 4건
ALIAS_MAP = {
    "CU": "씨유",
    "GS25": "지에스25",
    "BBQ": "비비큐",
    "BHC": "비에이치씨",
}
_SPECIAL_CHARS_RE = re.compile(r"[^0-9A-Z가-힣一-鿿]")
_DUP_SUFFIX_RE = re.compile(r"(상품권|점)$")


def normalize_name(raw_name):
    # 원본에 전각 문자가 섞여 있음 ("GS２５초량일신")
    name = unicodedata.normalize("NFKC", raw_name).strip().upper()
    for eng, kor in ALIAS_MAP.items():
        name = name.replace(eng, kor)
    return _SPECIAL_CHARS_RE.sub("", name)


def duplicate_key(raw_name):
    name = normalize_name(raw_name)
    return _DUP_SUFFIX_RE.sub("", _DUP_SUFFIX_RE.sub("", name))


def find_duplicate_groups(rows):
    """같은 스냅샷 안 중복 등록 묶음 -> [행 인덱스 리스트] (2건 이상인 묶음만)."""
    keys = [duplicate_key(r["상호명"]) for r in rows]
    parent = list(range(len(rows)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, j in cKDTree(to_xy(rows)).query_pairs(r=DUPLICATE_RADIUS_M):
        fi, fj = rows[i].get("층정보", "").strip(), rows[j].get("층정보", "").strip()
        if fi and fj and fi != fj:
            continue  # "더카페"(3층)/"더카페"(7층): 같은 건물 다른 가게
        # 소분류가 달라도 같은 중분류면 같은 가게 ("지에스25반여점" 편의점/슈퍼마켓, 미용실/네일숍).
        # 중분류가 다르면 같은 건물의 다른 가게로 본다.
        if keys[i] and keys[i] == keys[j] and rows[i]["상권업종중분류명"] == rows[j]["상권업종중분류명"]:
            parent[root(i)] = root(j)
    groups = defaultdict(list)
    for i in range(len(rows)):
        groups[root(i)].append(i)
    return [g for g in groups.values() if len(g) > 1]


def duplicate_group_ids(rows):
    """행마다 중복 묶음 id (중복 없으면 자기 번호). 이웃 점포 수를 셀 때 한 가게를 한 번만 세는 데 쓴다."""
    gid = [r["상가업소번호"] for r in rows]
    for group in find_duplicate_groups(rows):
        head = min(rows[i]["상가업소번호"] for i in group)
        for i in group:
            gid[i] = head
    return gid


def load_rows(period):
    path = RAW_DIR / RAW_NAME_TEMPLATE.format(period=period)
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def to_xy(rows):
    xs, ys = _transformer.transform([float(r["경도"]) for r in rows], [float(r["위도"]) for r in rows])
    return np.column_stack([xs, ys])


def is_same_store(closed, candidate):
    n0, n1 = normalize_name(closed["상호명"]), normalize_name(candidate["상호명"])
    if not n0 or not n1:
        return False
    if SequenceMatcher(None, n0, n1).ratio() >= NAME_SIMILARITY:
        return True
    short, long_ = sorted([n0, n1], key=len)
    return (
        len(short) >= 2
        and long_.startswith(short)
        and closed["도로명주소"] == candidate["도로명주소"]
        and closed["상권업종대분류명"] == candidate["상권업종대분류명"]
    )


def find_reregistered(closed_rows, new_rows):
    """폐업으로 보이는 점포 -> (새 번호 점포, 거리m). 같은 가게 후보가 여럿이면 가장 가까운 것."""
    if not closed_rows or not new_rows:
        return {}
    new_xy = to_xy(new_rows)
    tree = cKDTree(new_xy)
    closed_xy = to_xy(closed_rows)
    matches = {}
    for row, point, neighbors in zip(closed_rows, closed_xy, tree.query_ball_point(closed_xy, MATCH_RADIUS_M)):
        best = None
        for j in neighbors:
            if is_same_store(row, new_rows[j]):
                dist = float(np.hypot(*(point - new_xy[j])))
                if best is None or dist < best[1]:
                    best = (new_rows[j], dist)
        if best:
            matches[row["상가업소번호"]] = best
    return matches


def load_ids(period):
    path = RAW_DIR / RAW_NAME_TEMPLATE.format(period=period)
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {row["상가업소번호"] for row in csv.DictReader(f)}


def build_pair(base_period, compare_period):
    base_rows = load_rows(base_period)
    compare_rows = load_rows(compare_period)
    base_ids = {r["상가업소번호"] for r in base_rows}
    compare_ids = {r["상가업소번호"] for r in compare_rows}

    closed_rows = [r for r in base_rows if r["상가업소번호"] not in compare_ids]
    new_rows = [r for r in compare_rows if r["상가업소번호"] not in base_ids]
    reregistered = find_reregistered(closed_rows, new_rows)

    after_period = AFTER_COMPARE[compare_period]
    after_rows = load_rows(after_period) if after_period else []
    after_ids = {r["상가업소번호"] for r in after_rows}
    gap_filled = {
        r["상가업소번호"] for r in closed_rows
        if r["상가업소번호"] not in reregistered and r["상가업소번호"] in after_ids
    }
    # 5차 보정: 그다음 스냅샷에서 새 번호로 다시 나타난 점포 (기준·비교 시점 어디에도 없던 번호만 후보)
    remaining = [r for r in closed_rows if r["상가업소번호"] not in reregistered and r["상가업소번호"] not in gap_filled]
    new_after = [r for r in after_rows if r["상가업소번호"] not in base_ids and r["상가업소번호"] not in compare_ids]
    late_reregistered = find_reregistered(remaining, new_after)

    out_rows = []
    for row in base_rows:
        out_row = {col: row.get(col, "") for col in KEEP_COLUMNS}
        sid = row["상가업소번호"]
        if sid in compare_ids:
            out_row.update(survived=1, 라벨보정="", 매칭상가업소번호="", 매칭거리m="")
        elif sid in reregistered:
            match, dist = reregistered[sid]
            out_row.update(survived=1, 라벨보정="ID재등록",
                           매칭상가업소번호=match["상가업소번호"], 매칭거리m=f"{dist:.0f}")
        elif sid in gap_filled:
            out_row.update(survived=1, 라벨보정="발행공백", 매칭상가업소번호=sid, 매칭거리m="0")
        elif sid in late_reregistered:
            match, dist = late_reregistered[sid]
            out_row.update(survived=1, 라벨보정="지연재등록",
                           매칭상가업소번호=match["상가업소번호"], 매칭거리m=f"{dist:.0f}")
        else:
            out_row.update(survived=0, 라벨보정="", 매칭상가업소번호="", 매칭거리m="")
        out_row["중복등록수"] = 1
        out_rows.append(out_row)

    # 4차 보정: 중복 등록 묶음은 대표 1건만 남긴다
    prev_ids = load_ids(PREV_PERIOD[base_period])
    dropped = set()
    revived = 0
    for group in find_duplicate_groups(base_rows):
        members = [out_rows[i] for i in group]
        # 대표는 4업종 번호를 우선한다 (대표가 "슈퍼마켓"이면 4업종 필터에서 점포가 통째로 사라진다).
        rep = max(members, key=lambda r: (r["상권업종소분류명"] in TARGET_SUBCATEGORIES, r["survived"],
                                          r["라벨보정"] == "", r["상가업소번호"] in prev_ids, r["상가업소번호"]))
        group_survived = max(m["survived"] for m in members)
        if group_survived and any(m["survived"] == 0 for m in members):
            revived += sum(1 for m in members if m["survived"] == 0)
        if rep["survived"] != group_survived or not rep["라벨보정"]:
            rep["survived"] = group_survived
            rep["라벨보정"] = rep["라벨보정"] or "중복등록"
        rep["중복등록수"] = len(group)
        dropped.update(id(m) for m in members if m is not rep)
    out_rows = [r for r in out_rows if id(r) not in dropped]

    out_path = OUT_DIR / f"sangga_labeled_{base_period}_{compare_period}.csv"
    cat_total = defaultdict(int)
    cat_closed = defaultdict(int)
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=KEEP_COLUMNS + LABEL_COLUMNS)
        writer.writeheader()
        writer.writerows(out_rows)
    for out_row in out_rows:
        cat = out_row["상권업종대분류명"]
        cat_total[cat] += 1
        cat_closed[cat] += 1 - out_row["survived"]

    total = len(out_rows)
    closed = sum(cat_closed.values())
    print(f"[{base_period} -> {compare_period}] 총 {total}건 라벨링 완료 -> {out_path}")
    print(f"  번호 소멸 {len(closed_rows)}건 중 ID재등록으로 생존 보정 {len(reregistered)}건 "
          f"({len(reregistered)/len(closed_rows):.1%}), {after_period} 재등장(발행공백)으로 생존 보정 "
          f"{len(gap_filled)}건 ({len(gap_filled)/len(closed_rows):.1%}), 지연 재등록으로 생존 보정 {len(late_reregistered)}건 "
          f"({len(late_reregistered)/len(closed_rows):.1%})")
    print(f"  중복 등록 {len(dropped)}건 제거 (원본 {len(base_rows)}건), 그중 짝이 살아 있어 가짜 폐업이던 것 {revived}건")
    print(f"  최종 생존 {total - closed}건 ({(total - closed)/total:.1%}) / 폐업 {closed}건 ({closed/total:.1%})")
    rates = sorted(
        ((cat, cat_closed[cat] / cat_total[cat], cat_total[cat]) for cat in cat_total if cat_total[cat] >= 500),
        key=lambda x: -x[1],
    )
    print("  [업종대분류별 폐업률 상위 5]")
    for cat, rate, n in rates[:5]:
        print(f"    {cat}: {rate:.1%} (표본 {n}건)")
    print()


def main():
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period)


if __name__ == "__main__":
    main()
