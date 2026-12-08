"""
is_franchise 파생 컬럼 생성 (PRD 7.3.1 (5) 판별 파이프라인 구현).

핵심 원칙 — 누수 차단:
  브랜드 사전은 **입력 스냅샷 자체**에서 생성한다. 미래 스냅샷(2026-06)으로 만든
  사전을 과거(2022-12)에 적용하면, 그 사이 사라진 브랜드가 사전에 없어
  "개인 점포"로 오분류되고 그 오분류가 폐업 라벨과 상관된다 (PRD 8.1 위반).

파이프라인:
  0) 정규화 + 한글↔영문 별칭 + `업소명없음` 제외
  1) 업종별 접두사 트라이 집계
  2) 브랜드 판정: 점포수 >= MIN_SHOPS  AND  (변형 상호 >= MIN_VARIANTS OR 정확일치 >= MIN_EXACT)
     - 짧은 접두사부터 검사하되, 자식 접두사가 거의 전부를 차지하면(분기 없음) 보류하고 더 깊이 내려간다
     - 이미 채택된 브랜드의 하위 접두사는 건너뛴다
     - 일반명사 블랙리스트 제외 (수동 유지 — 이 스크립트 출력으로 갱신)
  3) 적용: startswith(접두 일치). contains 금지 (PRD 7.3.1 (4))

사용:
  python3 scripts/build_franchise.py --source labeled   # 2022-12 라벨셋 (학습용)
  python3 scripts/build_franchise.py --source raw       # 2026-06 원본 (지점명 보유 → 알고리즘 검증용)
"""
import argparse
import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATHS = {
    "labeled": ROOT / "data" / "processed" / "sangga_labeled_202212_202312.csv",
    "raw": ROOT / "data" / "raw" / "소상공인시장진흥공단_상가(상권)정보_부산_202606.csv",
}
OUT_DIR = ROOT / "data" / "interim"
TARGET_SUB = ["카페", "편의점", "미용실", "치킨"]

MIN_SHOPS = 5       # 브랜드군 최소 점포수
MIN_VARIANTS = 3    # 브랜드군 최소 변형 상호 종수
MIN_EXACT = 5       # 변형이 없어도 같은 이름이 이만큼 있으면 브랜드 (예: 스타벅스)
MIN_LEN = 2         # 브랜드 접두사 최소 길이
ANCHOR_LEN = 4      # 이 길이 미만의 접두사는 정확일치 앵커(>=MIN_EXACT)가 있어야 브랜드로 인정
MAX_LEN = 12
BRANCH_RATIO = 0.8  # 자식 접두사가 이 비율 이상을 차지하면 분기점이 아님 → 더 깊이

NON_ALNUM_KO = re.compile(r"[^0-9A-Za-z가-힣]")
MISSING = {"업소명없음", "상호명없음", ""}

# 한글↔영문 표기 통일. 정규화 후 '문자열 시작'에서만 치환하고,
# 뒤에 라틴 문자가 이어지면 건너뛴다 (CU ⊂ CUCINA 같은 오치환 방지)
ALIASES = [
    ("GS25", "지에스25"), ("CU", "씨유"), ("BBQ", "비비큐"), ("BHC", "비에이치씨"),
    ("7ELEVEN", "세븐일레븐"), ("EMART24", "이마트24"), ("PARISBAGUETTE", "파리바게뜨"),
]

# 일반명사·업종어 — 브랜드로 채택하면 안 되는 접두사 (수동 유지)
BLACKLIST = {
    # 업종 일반어
    "카페", "커피", "커피숍", "헤어", "헤어샵", "헤어살롱", "미용실", "미용", "이용원",
    "치킨", "통닭", "편의점", "살롱", "뷰티", "스튜디오", "디저트",
    # 빈도는 높으나 프랜차이즈가 아닌 관용 상호 (PRD 7.3.1 (4))
    "옛날통닭", "머리사랑", "남성컷트", "정미용실", "수정미용실", "새마을", "행복한",
    "국제통닭", "가마솥", "원조", "본가", "할매", "엄마손",
}


def normalize(name: str) -> str:
    s = NON_ALNUM_KO.sub("", (name or "")).upper()
    for latin, ko in ALIASES:
        if s.startswith(latin):
            rest = s[len(latin):]
            if not (rest[:1].isascii() and rest[:1].isalpha()):
                s = ko + rest
                break
    return s


def load(path: Path):
    if not path.exists():
        raise SystemExit(f"[중단] 파일 없음: {path}")
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if r.get("상권업종소분류명") in TARGET_SUB]


def build_dictionary(names: Counter):
    """업종 하나의 상호명 Counter -> 채택된 브랜드 접두사 리스트."""
    shops, variants = Counter(), defaultdict(set)
    for name, cnt in names.items():
        for L in range(MIN_LEN, min(len(name), MAX_LEN) + 1):
            p = name[:L]
            shops[p] += cnt
            variants[p].add(name)

    accepted = []
    for p in sorted(shops, key=lambda x: (len(x), -shops[x])):
        if shops[p] < MIN_SHOPS or p in BLACKLIST:
            continue
        if any(p.startswith(a) for a in accepted):
            continue
        # 앵커 조건: 짧은 접두사는 '그 이름 자체로 영업하는 점포'가 충분히 있어야 브랜드로 본다.
        # 이게 없으면 `제이`, `머리`, `살롱드`, `부산` 같은 일반 조각이 브랜드로 잡힌다.
        exact = names.get(p, 0)
        if len(p) < ANCHOR_LEN:
            if exact < MIN_EXACT:
                continue
        elif not (len(variants[p]) >= MIN_VARIANTS or exact >= MIN_EXACT):
            continue
        # 분기 검사: 자식이 거의 전부를 차지하면 아직 브랜드 경계가 아니다
        children = Counter()
        for nm in variants[p]:
            if len(nm) > len(p):
                children[nm[: len(p) + 1]] += names[nm]
        if children and max(children.values()) / shops[p] >= BRANCH_RATIO:
            continue
        accepted.append(p)
    return sorted(accepted, key=len, reverse=True)  # 긴 브랜드 우선 매칭


def classify(rows):
    by_sub = defaultdict(Counter)
    for r in rows:
        key = normalize(r["상호명"])
        if key in MISSING:
            continue
        by_sub[r["상권업종소분류명"]][key] += 1

    brands = {sub: build_dictionary(c) for sub, c in by_sub.items()}

    out = []
    for r in rows:
        key = normalize(r["상호명"])
        matched = ""
        if key not in MISSING:
            for b in brands.get(r["상권업종소분류명"], []):
                if key.startswith(b):
                    matched = b
                    break
        out.append({
            "상가업소번호": r.get("상가업소번호", ""),
            "상호명": r.get("상호명", ""),
            "정규화상호명": key,
            "상권업종소분류명": r["상권업종소분류명"],
            "시군구명": r.get("시군구명", ""),
            "행정동명": r.get("행정동명", ""),
            "지점명": (r.get("지점명") or "").strip(),
            "survived": r.get("survived", ""),
            "is_franchise": 1 if matched else 0,
            "matched_brand": matched,
        })
    return out, brands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["labeled", "raw"], default="labeled")
    args = ap.parse_args()

    rows = load(PATHS[args.source])
    out, brands = classify(rows)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"franchise_flag_{args.source}.csv"
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)

    n = len(out)
    f_cnt = sum(r["is_franchise"] for r in out)
    print(f"입력 {PATHS[args.source].name}")
    print(f"4업종 {n:,}건 → 프랜차이즈 {f_cnt:,}건 ({f_cnt/n:.1%})")
    print(f"브랜드 사전 크기: " + ", ".join(f"{k} {len(v)}개" for k, v in brands.items()))
    print(f"저장: {out_path}")


if __name__ == "__main__":
    main()
