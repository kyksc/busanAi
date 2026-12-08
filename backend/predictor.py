import json
from pathlib import Path

# ==========================================
# 동 × 업종 점수표 로드 (서버 시작 시 1회)
# ==========================================
# 모델 담당(동민님)이 만든 점수표. 2026-11-26 부터 전체 연도 모델 T_bc3h_all + 새 점수 공식 (model/t_bc3h_all/)
#   (구, 행정동, 업종, 프랜차이즈) → 폐업위험·업종평균·배수·등급·자리 수·참고용·생활인구 + 요인 문장 상위 3개
#   폐업위험 = (자리 수 × 동 평균 예측 폐업률 + 20 × 업종 평균) ÷ (자리 수 + 20)  ← 자리가 적으면 업종 평균 쪽으로 당긴다
#   배수 = 폐업위험 ÷ 업종 평균 (1보다 작으면 업종 평균보다 덜 위험), 등급 경계 0.8 / 0.95 / 1.05 / 1.2
#   score(0~100 동 순위)는 예전 화면 호환용으로만 남아 있다. 답변은 배수·등급으로 한다
# 실행 위치(CWD)와 무관하게 repo 루트의 model/ 폴더를 가리킨다
MODEL_DIR = Path(__file__).resolve().parent.parent / "model"
SCORE_DIR = MODEL_DIR / "t_bc3h_all"
AREA_SCORES_PATH = SCORE_DIR / "busan" / "area_scores.json"
# 서울 점수표 (구는 도시 이름을 뗀 값). 업종 평균이 도시마다 달라 부산·서울 배수는 각자 자기 도시 평균 대비다
SEOUL_SCORES_PATH = SCORE_DIR / "seoul" / "area_scores.json"
# 골목형 별칭 구역(해리단길 등) 점수표 — 동민님 스크립트가 동 점수표와 같이 만든다. 구역 모양·자리 수는 alias_areas.geojson
ALIAS_SCORES_PATH = SCORE_DIR / "alias_scores.json"
ALIAS_AREAS_PATH = Path(__file__).resolve().parent / "data" / "alias_areas.geojson"
# 행정동 경계 (vuski/admdongkor 2026-07, 부산 206동, 약 5m 단순화 — data/raw/busan_dong_boundary/busan_dong.geojson 복사본)
DONG_BOUNDARY_PATH = Path(__file__).resolve().parent / "data" / "busan_dong_boundary.geojson"

area_scores = {}       # (행정동 id, 업종, 프랜차이즈) → row. id 는 normalize 와 같다: 부산 '전포1동', 서울 '서울 강남구 신사동'
category_average = {}  # (도시, 업종, 프랜차이즈) → 점수 평균 (diffFromAvg 계산용, 도시마다 따로)
model_version = None   # 부산 점수표 모델 버전 (/health)
seoul_loaded = False

def city_of(place: str):
    return "서울" if place.startswith("서울 ") else "부산"

def load_area_scores(path: Path | None = None, seoul_path: Path | None = None):
    global area_scores, category_average, model_version, seoul_loaded
    path, seoul_path = path or AREA_SCORES_PATH, seoul_path or SEOUL_SCORES_PATH
    if not path.exists():
        area_scores, category_average, model_version, seoul_loaded = {}, {}, None, False
        print(f"⚠️ 경고: {path} 가 없습니다. (더미 점수로 대체됩니다)")
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    area_scores = {(r["행정동"], r["업종"], r["프랜차이즈"]): r for r in data["rows"]}
    model_version = data.get("model_version")
    seoul_loaded = seoul_path.exists()
    if seoul_loaded:
        seoul = json.loads(seoul_path.read_text(encoding="utf-8"))
        for r in seoul["rows"]:
            gu = r["구"].removeprefix("서울 ")  # 예전 점수표처럼 '서울 중구' 로 와도 같은 id
            area_scores[(f"서울 {gu} {r['행정동']}", r["업종"], r["프랜차이즈"])] = r
    else:
        print(f"⚠️ 서울 점수표 없음 ({seoul_path}) — 서울 동은 데이터 부족으로 답합니다")
    totals = {}
    for (place, category, franchise), r in area_scores.items():
        totals.setdefault((city_of(place), category, franchise), []).append(r["score"])
    category_average = {k: sum(v) / len(v) for k, v in totals.items()}
    print(f"✅ 점수표 로드 완료! (모델 {model_version}, {len(area_scores)}행, 서울 {'포함' if seoul_loaded else '없음'})")
    load_alias_scores()

# ==========================================
# 별칭 구역 점수 ('해리단길' 은 우1동 전체가 아니라 해리단길 구역 안 가게 자리만으로 매긴 점수)
# ==========================================
alias_scores = {}       # (구역, 업종, 프랜차이즈) → row
alias_area_of = {}      # 별칭 → 구역 ('전리단길' → '전포카페거리')
alias_site_counts = {}  # (구역, 업종) → 구역 안 자리 수 (점수가 없을 때 '표본이 적어' 안내용)
alias_min_sites = 10
alias_outlines = {}  # 구역 → 지도용 외곽선 [[ [위도, 경도], ... ], ...]

def load_alias_scores(path: Path | None = None, areas_path: Path | None = None):
    global alias_scores, alias_area_of, alias_site_counts, alias_min_sites, alias_outlines
    path, areas_path = path or ALIAS_SCORES_PATH, areas_path or ALIAS_AREAS_PATH
    alias_scores, alias_area_of, alias_site_counts, alias_outlines = {}, {}, {}, {}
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
        alias_outlines[p["name"]] = outer_rings(f["geometry"])
    print(f"✅ 별칭 구역 점수표 로드 완료! (구역 {len(set(alias_area_of.values()))}곳, {len(alias_scores)}행)")

# ==========================================
# 지도 외곽선 — 별칭으로 물었을 때 결과 화면 지도를 그 범위에 맞추고 옅게 그린다 (일반 동 검색에는 붙이지 않는다)
# ==========================================
def outer_rings(geometry: dict):
    """GeoJSON Polygon/MultiPolygon → 바깥 고리 목록 [[ [위도, 경도], ... ], ...] (구멍은 지도 범위와 무관해 뺀다)."""
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    return [[[round(lat, 5), round(lng, 5)] for lng, lat in poly[0]] for poly in polygons]

_dong_outlines = None

def dong_outline(dongs: list[str]):
    """행정동들의 경계를 합친 외곽선 (서면 → 부전1·2동). 경계 파일이 없으면 None."""
    global _dong_outlines
    if _dong_outlines is None:
        _dong_outlines = {}
        if DONG_BOUNDARY_PATH.exists():
            for f in json.loads(DONG_BOUNDARY_PATH.read_text(encoding="utf-8"))["features"]:
                _dong_outlines.setdefault(f["properties"]["dong"], []).extend(outer_rings(f["geometry"]))
    rings = [ring for d in dongs for ring in _dong_outlines.get(d, [])]
    return rings or None

def area_outline(area: str):
    return alias_outlines.get(area)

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

# 요인마다 '상식적으로 좋은 방향' (+1: 값이 클수록 좋아 보임, -1: 클수록 나빠 보임). 없는 피처는 방향이 애매 → 그대로 쓴다.
# 상식과 반대로 작용한 요인(좋아 보이는 값이 '낮춘 요인', 나빠 보이는 값이 '올린 요인')은 응답에서 뺀다
# (결과 카드 요인 목록·Gemini 입력·골목 이유 문장 모두 이 목록을 쓴다. 2026-11-15 사용자 결정).
# 모델이 틀린 게 아니라 다른 요인과 얽혀서 생긴 결과지만(예: 역 이용객이 많은 곳은 같은 업종 가게도 많다), 문장만 보면 오해를 부른다
COMMON_SENSE_DIRECTION = {
    "역이용객수": +1,           # 이용객 많음 = 손님 많음
    "최근접역거리": -1,         # 역에서 멀수록 불리
    "대로변여부": +1,           # 대로변 = 눈에 잘 띔
    "반경300m_동종업종수": -1,  # 같은 업종 가게 많음 = 경쟁
    "반경300m_밀도": -1,        # 주변 가게 중 같은 업종 비율 높음 = 경쟁 (카페거리처럼 모여서 손님을 끄는 면도 있지만 경쟁 쪽으로 본다)
    "동총인구": +1,
    "이동_대_인구비": +1, "업종관련_점포당이동량": +1,  # 유동인구 많음
    "동업종_점포당일매출": +1, "동업종_매출_대_인구": +1,  # 업종 매출 많음
}
# 방향을 정하지 않은(애매해서 그대로 두는) 피처: 반경300m_전체점포수(상권이 큼 vs 경쟁), 건물_*(연면적·층수·연식 등),
#   반경300m_의원수·반경1km_병원병상수·최근접_종합병원거리(생활상권 신호 vs 상권 성격과 무관), 20대·30~40대 비율(업종마다 다름)

def factor_level(factor: dict):
    """요인 문장의 백분위로 값이 큰 쪽(+1)인지 작은 쪽(-1)인지. '(상위 12%)' → +1, '(하위 18%)' → -1,
    거리 문장은 '(먼 쪽 상위 …)' → +1, '(가까운 쪽 상위 …)' → -1. 대로변은 문장으로. 알 수 없으면 None."""
    label = factor["label"]
    for marker, level in (("(먼 쪽 상위", +1), ("(가까운 쪽 상위", -1), ("(상위", +1), ("(하위", -1)):
        if marker in label:
            return level
    if label == "대로변 위치":
        return +1
    if label == "대로변이 아님":
        return -1
    return None

def reads_against_common_sense(factor: dict):
    direction = COMMON_SENSE_DIRECTION.get(factor["feature"].rstrip("_"))
    level = factor_level(factor)
    if direction is None or level is None:
        return False
    effect = 1 if factor["value"] > 0 else -1  # 올린 요인 +1, 낮춘 요인 -1
    return direction * level != effect

# 점수표 row 의 positive/negative = [{feature, value, shap, text}] (PR #3 부터, predict() 와 같은 형식).
#   예전 점수표처럼 positive_factors 문장만 있으면 순위만 나타내는 임시 값(±0.03, ±0.02, ±0.01)을 쓴다.
RANK_PLACEHOLDER = [0.03, 0.02, 0.01]

def to_factors(items: list, sign: int, used: set):
    factors = []
    for i, item in enumerate(items):
        if len(factors) == 3:
            break
        text = item["text"] if isinstance(item, dict) else item
        if isinstance(item, dict) and item.get("shap") is not None:
            value = float(item["shap"])
            if value * sign <= 0:  # 반올림으로 0(-0.0 포함)이 된 요인: 기여가 없고, 프론트는 0 이상을 '유리'로 그린다
                continue
        else:
            value = sign * RANK_PLACEHOLDER[i]
        feature = (item.get("feature") if isinstance(item, dict) else None) or feature_of(text) or f"factor_{i}"
        if reads_against_common_sense({"feature": feature, "label": text, "value": value}):
            continue  # 예: '역 이용객 상위 13%' 가 점수를 낮춤 → 상식과 반대라 카드·Gemini 에서 뺀다 (모델이 틀린 건 아님)
        while feature in used:  # 프론트가 feature 를 React key 로 쓰므로 응답 안에서 겹치지 않게
            feature += "_"
        used.add(feature)
        factors.append({"feature": feature, "label": text, "value": value})
    return factors

# ==========================================
# 생존 예측 (F1 + F2)
# ==========================================
def table_categories():
    """점수표에 있는 업종 (T_bc3h_seoul 은 38개). 채팅·/predict·/explain 모두 이 업종을 받는다 (main.service_categories). 점수표가 없으면 빈 집합."""
    return {category for _, category, _ in category_average}


def predict_survival(dong: str, category: str, franchise: bool = False):
    """frontend/src/types/api.ts 의 PredictResponse 구조로 돌려준다.
    dong 은 확정된 행정동 id (부산 '전포1동', 서울 '서울 강남구 신사동').
    점수표에 없는 (동, 업종) 이면 None (그 동에 같은 업종 자리가 5곳 미만 = 데이터 부족)."""
    if not area_scores:
        return dummy_prediction(dong, category)

    row = area_scores.get((dong, category, franchise))
    if row is None:
        return None

    city = city_of(dong)
    score = round(float(row["score"]), 1)
    used = set()
    return {
        "dong": dong,
        "category": category,
        "city": city,
        "score": score,
        "diffFromAvg": round(score - category_average[(city, category, franchise)], 1),  # 같은 도시 안 평균
        "positives": to_factors(row.get("positive") or row["positive_factors"], +1, used),
        "negatives": to_factors(row.get("negative") or row["negative_factors"], -1, used),
        **risk_fields(row),
    }

GRADES = ("매우 낮음", "낮음", "보통", "높음", "매우 높음")  # 폐업 위험 등급 (낮을수록 좋다)

def risk_fields(row: dict):
    """새 점수 공식 필드 (T_bc3h_all). 예전 점수표처럼 없으면 빈 dict → 응답에서 빠진다 (score 로 답함)."""
    if row.get("배수") is None:
        return {}
    fields = {
        "closureRisk": round(float(row["폐업위험"]), 4),   # 1년 안 폐업 위험 (자리 적으면 업종 평균 쪽으로 당긴 값)
        "industryAvg": round(float(row["업종평균"]), 4),   # 같은 도시·업종 평균
        "ratio": round(float(row["배수"]), 2),             # 폐업위험 ÷ 업종평균
        "grade": row["등급"],                               # 매우 낮음 / 낮음 / 보통 / 높음 / 매우 높음
        "sites": int(row["sites"]),                         # 점수를 낸 같은 업종 자리 수
        "reference": bool(row.get("참고용")),               # 자리 20곳 미만 → 참고용
    }
    if row.get("생활인구_일평균") is not None:  # 점수에는 섞지 않은 참고 정보 (2024년)
        fields["livePop"] = int(row["생활인구_일평균"])
        fields["livePopLevel"] = row.get("생활인구_수준")
    return fields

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
        "city": "부산",  # 별칭 구역은 부산만
        "score": score,
        "diffFromAvg": round(score - category_average[("부산", category, franchise)], 1),  # 동 점수와 같은 잣대라 동 평균과 비교
        "positives": to_factors(row.get("positive") or row["positive_factors"], +1, used),
        "negatives": to_factors(row.get("negative") or row["negative_factors"], -1, used),
        **risk_fields(row),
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
