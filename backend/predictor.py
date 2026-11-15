import json
from pathlib import Path

# ==========================================
# 동 × 업종 점수표 로드 (서버 시작 시 1회)
# ==========================================
# 모델 담당이 만든 model/area_scores.json (feature/model-training 브랜치, v3).
# (구, 행정동, 업종, 프랜차이즈) → 점수(업종 안 동 백분위 0~100) + 요인 문장 상위 3개.
# 실행 위치(CWD)와 무관하게 repo 루트의 model/ 폴더를 가리킨다
MODEL_DIR = Path(__file__).resolve().parent.parent / "model"
AREA_SCORES_PATH = MODEL_DIR / "area_scores.json"
# 골목형 별칭 구역(해리단길 등) 점수표 — scripts/build_alias_scores.py. 구역 모양·자리 수는 alias_areas.geojson
ALIAS_SCORES_PATH = MODEL_DIR / "alias_scores.json"
ALIAS_AREAS_PATH = Path(__file__).resolve().parent / "data" / "alias_areas.geojson"

area_scores = {}       # (행정동, 업종, 프랜차이즈) → row
category_average = {}  # (업종, 프랜차이즈) → 점수 평균 (diffFromAvg 계산용)
model_version = None

def load_area_scores(path: Path | None = None):
    global area_scores, category_average, model_version
    path = path or AREA_SCORES_PATH
    if not path.exists():
        area_scores, category_average, model_version = {}, {}, None
        print(f"⚠️ 경고: {path} 가 없습니다. (더미 점수로 대체됩니다)")
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    area_scores = {(r["행정동"], r["업종"], r["프랜차이즈"]): r for r in data["rows"]}
    totals = {}
    for (_, category, franchise), r in area_scores.items():
        totals.setdefault((category, franchise), []).append(r["score"])
    category_average = {k: sum(v) / len(v) for k, v in totals.items()}
    model_version = data.get("model_version")
    print(f"✅ 점수표 로드 완료! (모델 {model_version}, {len(area_scores)}행)")
    load_alias_scores()

# ==========================================
# 별칭 구역 점수 ('해리단길' 은 우1동 전체가 아니라 해리단길 구역 안 가게 자리만으로 매긴 점수)
# ==========================================
alias_scores = {}       # (구역, 업종, 프랜차이즈) → row
alias_area_of = {}      # 별칭 → 구역 ('전리단길' → '전포카페거리')
alias_site_counts = {}  # (구역, 업종) → 구역 안 자리 수 (점수가 없을 때 '표본이 적어' 안내용)
alias_min_sites = 10

def load_alias_scores(path: Path | None = None, areas_path: Path | None = None):
    global alias_scores, alias_area_of, alias_site_counts, alias_min_sites
    path, areas_path = path or ALIAS_SCORES_PATH, areas_path or ALIAS_AREAS_PATH
    alias_scores, alias_area_of, alias_site_counts = {}, {}, {}
    if not path.exists() or not areas_path.exists():
        print(f"⚠️ 별칭 구역 점수표 없음 ({path.name}) — 별칭은 동 점수로 답합니다")
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("model_version") != model_version:  # 모델이 바뀌었는데 구역 점수표를 다시 안 만든 경우 섞지 않는다
        print(f"⚠️ 별칭 구역 점수표 모델({data.get('model_version')})이 동 점수표({model_version})와 달라 쓰지 않습니다. "
              "scripts/build_alias_scores.py 를 다시 실행하세요")
        return
    alias_scores = {(r["구역"], r["업종"], r["프랜차이즈"]): r for r in data["rows"]}
    alias_min_sites = data.get("min_sites", alias_min_sites)
    for f in json.loads(areas_path.read_text(encoding="utf-8"))["features"]:
        p = f["properties"]
        for name in [p["name"], *p["aliases"]]:
            alias_area_of[name] = p["name"]
        for category, n in p["sites_by_category"].items():
            alias_site_counts[(p["name"], category)] = n
    print(f"✅ 별칭 구역 점수표 로드 완료! (구역 {len(set(alias_area_of.values()))}곳, {len(alias_scores)}행)")

def alias_area(alias_key: str | None):
    """별칭 → 구역 이름. 구역 점수 대상이 아닌 별칭('서면', '광리단길')은 None."""
    return alias_area_of.get(alias_key) if alias_key else None

def alias_sites(area: str, category: str):
    return alias_site_counts.get((area, category), 0)

# ==========================================
# 요인 문장 → 피처 키 (model/predict.py 의 FEATURE_TEXT 문장 형식을 거꾸로 읽는다)
# ==========================================
# 위에서부터 먼저 맞는 규칙을 쓴다 (예: '반경 300m 안 가게 중' 이 '반경 300m 안 가게' 보다 먼저)
FEATURE_PREFIXES = [
    ("반경 300m 안 가게 중", "반경300m_밀도"),
    ("반경 300m 안 가게 ", "반경300m_전체점포수"),
    ("반경 300m 안 ", "반경300m_동종업종수"),
    ("가장 가까운 역까지", "최근접역거리"),
    ("가까운 역 이용객", "역이용객수"),
    ("대로변", "대로변여부"),
    ("동 인구", "동총인구"),
    ("동 20대 비율", "20대비율"),
    ("동 30~40대 비율", "30-40대비율"),
    ("동네 가게 수", "동점포증감률"),
    ("동네 ", "업종점포증감률"),  # '동네 카페 수 1년 새 …'
    ("프랜차이즈 가게", "프랜차이즈여부"),
    ("개인 가게", "프랜차이즈여부"),
    ("가게 면적", "인허가_시설면적"),
]

def feature_of(text: str):
    for prefix, feature in FEATURE_PREFIXES:
        if text.startswith(prefix):
            return feature
    if text.endswith(" 지역"):
        return "구"
    return None

# 점수표 row 의 positive/negative = [{feature, value, shap, text}] (PR #3 부터, predict() 와 같은 형식).
#   예전 점수표처럼 positive_factors 문장만 있으면 순위만 나타내는 임시 값(±0.03, ±0.02, ±0.01)을 쓴다.
RANK_PLACEHOLDER = [0.03, 0.02, 0.01]

def to_factors(items: list, sign: int, used: set):
    factors = []
    for i, item in enumerate(items[:3]):
        text = item["text"] if isinstance(item, dict) else item
        if isinstance(item, dict) and item.get("shap") is not None:
            value = float(item["shap"])
            if value * sign <= 0:  # 반올림으로 0(-0.0 포함)이 된 요인: 기여가 없고, 프론트는 0 이상을 '유리'로 그린다
                continue
        else:
            value = sign * RANK_PLACEHOLDER[i]
        feature = (item.get("feature") if isinstance(item, dict) else None) or feature_of(text) or f"factor_{i}"
        while feature in used:  # 프론트가 feature 를 React key 로 쓰므로 응답 안에서 겹치지 않게
            feature += "_"
        used.add(feature)
        factors.append({"feature": feature, "label": text, "value": value})
    return factors

# ==========================================
# 생존 예측 (F1 + F2)
# ==========================================
def predict_survival(dong: str, category: str, franchise: bool = False):
    """frontend/src/types/api.ts 의 PredictResponse 구조로 돌려준다.
    dong 은 확정된 행정동. 점수표에 없는 (동, 업종) 이면 None (그 동에 같은 업종 자리가 5곳 미만 = 데이터 부족)."""
    if not area_scores:
        return dummy_prediction(dong, category)

    row = area_scores.get((dong, category, franchise))
    if row is None:
        return None

    score = round(float(row["score"]), 1)
    used = set()
    return {
        "dong": dong,
        "category": category,
        "score": score,
        "diffFromAvg": round(score - category_average[(category, franchise)], 1),
        "positives": to_factors(row.get("positive") or row["positive_factors"], +1, used),
        "negatives": to_factors(row.get("negative") or row["negative_factors"], -1, used),
    }

def predict_alias(area: str, category: str, franchise: bool = False):
    """구역 점수 (predict_survival 과 같은 구조, dong 자리에 구역 이름). 구역 안 같은 업종 자리가 적으면(10곳 미만) None."""
    row = alias_scores.get((area, category, franchise))
    if row is None or not category_average:
        return None
    score = round(float(row["score"]), 1)
    used = set()
    return {
        "dong": area,
        "category": category,
        "score": score,
        "diffFromAvg": round(score - category_average[(category, franchise)], 1),  # 동 점수와 같은 잣대라 동 평균과 비교
        "positives": to_factors(row.get("positive") or row["positive_factors"], +1, used),
        "negatives": to_factors(row.get("negative") or row["negative_factors"], -1, used),
    }

def dummy_prediction(dong: str, category: str):
    # 점수표 파일이 없을 때 (model/ 이 아직 develop 에 머지되지 않은 로컬 환경 등)
    return {
        "dong": dong,
        "category": category,
        "score": 68,
        "diffFromAvg": 5,
        "positives": [
            {"feature": "최근접역거리", "label": "역 접근성 우수 (더미)", "value": 0.12}
        ],
        "negatives": [
            {"feature": "반경300m_동종업종수", "label": f"반경 300m 내 {category} 과밀 (더미)", "value": -0.15}
        ],
    }
