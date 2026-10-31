"""T_tuned_all 모델(동민님 38업종 학습, 피처 39개)로 (동, 업종, 브랜드) 예측 -> 프론트 PredictResponse 형태.
서비스에 내는 업종은 기존 4개다. 38업종 모델이 기존 4업종에서 더 낫다(val AUC 0.6814 vs T_tuned 0.6782).

데이터팀 저장소(scripts/, data/)를 BUSANAI_DATA_ROOT로 가리켜서 쓴다 (기본 C:/busanAi).
처음 호출할 때 점포 스냅샷과 통계를 읽느라 30초쯤 걸리므로 서버 시작 때 warmup()을 부른다.

점수 = 같은 업종의 부산 전체 동 중에서 이 동의 폐업 확률 중앙값이 얼마나 낮은지 (0~100, 높을수록 안전).
기준 분포는 build_service_ref.py가 만든 service_ref.json (개인 가게, 브랜드 없음).
브랜드를 고르면 같은 브랜드로 연 경우끼리 비교하는 기준표를 따로 만들어 쓴다 (service_ref_brand.json).
이유는 격자 전체에 대한 TreeSHAP 평균이고, 부호를 뒤집어 양수 = 생존 쪽으로 돌려준다.
"""
import bisect
import json
import os
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

DATA_ROOT = Path(os.getenv("BUSANAI_DATA_ROOT", "C:/busanAi"))
VERSION = os.getenv("BUSANAI_VERSION", "T_tuned_all")
VERSIONS_DIR = DATA_ROOT / "data" / "processed" / "versions"
MODEL_REF_PATH = Path(__file__).resolve().parent / "model_ref.json"  # build_model_ref.py가 만든다: 백분위 기준 분포, 업종별 중앙값
# 2020~2024 관측으로 학습한 최종본. 시험(2024->2025)까지 학습에 쓰였으므로 이 모델의 AUC는 잴 수 없다. "models"로 바꾸면 2020~2022 학습본
MODEL_SET = os.getenv("BUSANAI_MODEL_SET", "models_all_years")
PERIOD = os.getenv("BUSANAI_PERIOD", "202512")  # 서비스 기준 시점. 검증 때만 202412(학습 test 스플릿)로 바꾼다
INDUSTRIES = ["카페", "치킨", "편의점", "미용실"]
REF_PATH = Path(__file__).resolve().parent / "service_ref.json"
TOP_K = 3

sys.path.insert(0, str(DATA_ROOT / "scripts"))

# 사용자 말 -> 모델 업종
CATEGORY_ALIASES = {
    "카페": "카페", "커피": "카페", "커피숍": "카페", "커피전문점": "카페",
    "치킨": "치킨", "치킨집": "치킨", "치킨전문점": "치킨", "통닭": "치킨",
    "편의점": "편의점",
    "미용실": "미용실", "미용": "미용실", "헤어샵": "미용실", "헤어": "미용실", "머리": "미용실",
}

# 사용자가 흔히 부르는 지명 -> 법정동 (행정동이 아닌 이름만)
DONG_ALIASES = {"서면": "부전동", "전포": "전포동", "남포": "남포동", "해운대": "우동", "광안리": "광안동", "경성대": "대연동"}

# 이유 목록에서 빼는 피처: 사용자가 정한 값, 기본값, 업종 전체가 같은 값을 갖는 업종경기(동네 이유가 되지 않음), 단위가 불확실한 값
NOT_SHOWN = {"업종", "구", "행정동명", "인허가_영업연수", "인허가_시설면적", "프랜차이즈여부", "브랜드_매칭", "브랜드_면적당매출",
             "업종경기_수준", "업종경기_모멘텀", "업종경기_전년비", "업종경기_변동성",
             "동점포증감률", "업종점포증감률"}  # 추세 2개: 모델 안에서는 가게 수 감소가 생존 쪽으로 읽혀 직관과 반대라 이유로 보여 주지 않는다

def _pct(v):
    return f"{v:.1%}"


# 피처 -> 화면 문장 (값은 격자 중앙값)
LABELS = {
    "반경300m_동종업종수": lambda v, ind: f"반경 300m 안 {ind} {v:,.0f}곳",
    "반경300m_전체점포수": lambda v, ind: f"반경 300m 안 가게 {v:,.0f}곳",
    "반경300m_밀도": lambda v, ind: f"반경 300m 안 가게 중 {ind} 비율 {_pct(v)}",
    "최근접역거리": lambda v, ind: f"가장 가까운 역까지 {v:,.0f}m",
    "역이용객수": lambda v, ind: f"가까운 역 이용객 연 {v / 1e4:,.0f}만 명",
    "대로변여부": lambda v, ind: "대로변 위치" if v >= 0.5 else "대로변이 아님",
    "동총인구": lambda v, ind: f"동 인구 {v:,.0f}명",
    "20대비율": lambda v, ind: f"동 20대 비율 {_pct(v)}",
    "30-40대비율": lambda v, ind: f"동 30~40대 비율 {_pct(v)}",
    "동점포증감률": lambda v, ind: f"동네 가게 수 1년 새 {v:+.1%}",
    "업종점포증감률": lambda v, ind: f"동네 {ind} 수 1년 새 {v:+.1%}",
    "인허가_영업연수": lambda v, ind: f"영업 {v:.1f}년째" if v >= 1 else "영업 1년 미만",
    "인허가_시설면적": lambda v, ind: f"가게 면적 {v:,.0f}㎡",
    "브랜드_가맹점수": lambda v, ind: f"브랜드 전국 가맹점 {v:,.0f}곳",
    "브랜드_폐점률": lambda v, ind: f"브랜드 연간 폐점률 {_pct(v)}",
    "브랜드_신규개점률": lambda v, ind: f"브랜드 신규 개점률 {_pct(v)}",
    "브랜드_명의변경률": lambda v, ind: f"브랜드 명의변경률 {_pct(v)}",
    "브랜드_평균매출": lambda v, ind: f"브랜드 가맹점 평균 매출 연 {v / 1e5:,.1f}억 원",
    "브랜드_창업비용": lambda v, ind: f"브랜드 창업 비용 {v / 10:,.0f}만 원",
    "브랜드_부산점포수": lambda v, ind: f"브랜드 부산 가맹점 {v:,.0f}곳",
    "브랜드_부산비중": lambda v, ind: f"브랜드 중 부산 비중 {_pct(v)}",
    "브랜드_직영비율": lambda v, ind: f"브랜드 직영 비율 {_pct(v)}",
}


class ServiceError(ValueError):
    """사용자에게 그대로 보여줄 수 있는 입력 오류."""


def _load_models():
    import xgboost as xgb
    out = []
    for path in sorted((VERSIONS_DIR / VERSION / MODEL_SET).glob("xgb_s*.json")):
        m = xgb.XGBClassifier(enable_categorical=True, tree_method="hist")
        m.load_model(path)
        out.append(m)
    return out


RANK_SRC = {"시설면적_업종내백분위": "인허가_시설면적", "영업연수_업종내백분위": "인허가_영업연수", "동종업종수_업종내백분위": "반경300m_동종업종수"}
# SHAP 기여는 파생 피처의 몫을 원래 피처에 합쳐서 보여 준다 (화면에는 원래 피처 문장만 있다)
SHAP_MERGE = {"시설면적_업종내백분위": "인허가_시설면적", "영업연수_업종내백분위": "인허가_영업연수",
              "동종업종수_업종내백분위": "반경300m_동종업종수", "동종업종비중": "반경300m_밀도"}


def _rank_pct(arr, value):
    """값이 기준 분포에서 차지하는 백분위 (pandas rank(pct=True)와 같은 평균 순위). arr은 정렬된 numpy 배열."""
    if value is None or pd.isna(value) or len(arr) == 0:
        return np.nan
    less = np.searchsorted(arr, value, side="left")
    equal = np.searchsorted(arr, value, side="right") - less
    return (less + (equal + 1) / 2) / len(arr)


@lru_cache(maxsize=1)
def _state():
    import serving_features as sf
    spec = json.loads((VERSIONS_DIR / VERSION / "features.json").read_text(encoding="utf-8"))
    if not MODEL_REF_PATH.exists():
        raise ServiceError("model_ref.json이 없습니다. build_model_ref.py를 먼저 실행하세요.")
    ref = json.loads(MODEL_REF_PATH.read_text(encoding="utf-8"))
    fb = sf.FeatureBuilder(period=PERIOD)
    # 동점포증감률·업종점포증감률의 백분위 기준: 학습 때는 스플릿 안 전체 점포(38업종)였다. 서비스는 T 스냅샷의 같은 업종 점포 전체
    industries = set(spec["industries"])
    trend = {c: [] for c in spec["percentile_by_year"]}
    seen = set()
    for i in range(len(fb.rows)):
        if fb.subcat[i] not in industries or fb.gid[i] in seen:
            continue
        seen.add(fb.gid[i])
        d = fb.dong_of[i][1]
        for c, v in (("동점포증감률", sf._rate(fb.curr_total.get(d, 0), fb.prev_total.get(d, 0))),
                     ("업종점포증감률", sf._rate(fb.curr_industry.get((d, fb.subcat[i]), 0), fb.prev_industry.get((d, fb.subcat[i]), 0)))):
            if v is not None:
                trend[c].append(v)
    fb._percentile_ref = {c: np.sort(np.array(v)) for c, v in trend.items()}
    return {
        "fb": fb, "spec": spec, "models": _load_models(),
        "cats": spec["categories_models_all_years" if MODEL_SET == "models_all_years" else "categories_models"],
        "ind_ref": {ind: {c: np.array(v) for c, v in cols.items()} for ind, cols in ref["ind_ref"].items()},
        "area_median": ref["area_median"], "tenure_median": ref["tenure_median"],
    }


def model_input(grid):
    """격자 피처 DataFrame -> 모델 입력. 추세는 백분위, 파생 4개와 범주형은 학습 때와 같은 방식으로 만든다."""
    s = _state()
    spec, fb = s["spec"], s["fb"]
    X = grid.copy()
    for c in spec["percentile_by_year"]:
        X[c] = [fb.percentile(c, v) for v in X[c]]
    total = pd.to_numeric(X["반경300m_전체점포수"], errors="coerce").replace(0, np.nan)
    X["동종업종비중"] = pd.to_numeric(X["반경300m_동종업종수"], errors="coerce") / total
    for derived, src in RANK_SRC.items():
        X[derived] = [_rank_pct(s["ind_ref"][ind][src], v) for ind, v in zip(X["업종"], pd.to_numeric(X[src], errors="coerce"))]
    for c in spec["features"]:
        if c in spec["categorical"]:
            X[c] = pd.Categorical(X[c].astype(str), categories=s["cats"][c])
        else:  # 이 모델 학습 데이터에서 통째로 비어 있던 이동·매출 파생 4개, 브랜드를 입력하지 않았을 때의 브랜드 열
            X[c] = pd.to_numeric(X[c], errors="coerce").astype(float) if c in X else np.nan
    return X[spec["features"]]


def predict_risk(X):
    """폐업 확률 (시드 3개 평균). 모델은 1 - survived를 맞힌다."""
    return np.mean([m.predict_proba(X)[:, 1] for m in _state()["models"]], axis=0)


@lru_cache(maxsize=1)
def _ref():
    return json.loads(REF_PATH.read_text(encoding="utf-8")) if REF_PATH.exists() else None


def warmup():
    _state()


def normalize_category(text):
    if not text:
        return None
    return CATEGORY_ALIASES.get(text.replace(" ", ""))


def normalize_dong(text):
    if not text:
        return None
    return DONG_ALIASES.get(text.strip(), text.strip())


def dong_names():
    return sorted(_state()["fb"].names())


def brand_choices(industry):
    return _state()["fb"].brand_choices(industry)


def risk_of_dong(industry, dong, gu=None, brand=None, franchise=False, area=None):
    """(격자 피처, 모델 입력, 격자별 폐업 확률). 기준표 계산과 예측이 같이 쓴다."""
    s = _state()
    fb = s["fb"]
    if area is None:
        area = s["area_median"][industry]
    grid = fb.dong_features(industry, dong, gu=gu, area=area, brand_name=brand, franchise=franchise)
    X = model_input(grid)
    return grid, X, predict_risk(X)


BRAND_REF_PATH = Path(__file__).resolve().parent / "service_ref_brand.json"
BRAND_REF_SAMPLE = 48  # 브랜드 기준표는 동 192곳 중 고르게 48곳으로 만든다 (처음 요청 때 30초쯤, 이후 저장됨)


def _brand_ref(industry, brand, franchise):
    """브랜드(또는 프랜차이즈 일반)로 열었을 때의 동별 폐업 확률 중앙값. 개인 가게 기준표와 섞으면 프랜차이즈 몫이
    점수를 지배하므로(브랜드 통계가 폐업 확률을 크게 움직인다) 같은 조건끼리 비교한다."""
    key = f"{industry}|{brand or '프랜차이즈'}"
    cache = json.loads(BRAND_REF_PATH.read_text(encoding="utf-8")) if BRAND_REF_PATH.exists() else {}
    if key not in cache:
        names = sorted(_ref()[industry])
        step = max(1, len(names) // BRAND_REF_SAMPLE)
        out = {}
        for name in names[::step]:
            gu, dong = name.split(" ", 1)
            _, _, risk = risk_of_dong(industry, dong, gu=gu, brand=brand, franchise=franchise)
            out[name] = float(np.median(risk))
        cache[key] = out
        BRAND_REF_PATH.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return cache[key]


def _score(industry, median_risk, brand=None, franchise=False):
    """이 동보다 폐업 확률이 높은 동의 비율 x 100 (같은 브랜드 조건끼리)."""
    if brand or franchise:
        ref = _brand_ref(industry, brand, franchise)
    else:
        ref = (_ref() or {}).get(industry)
    if not ref:
        return None
    values = sorted(ref.values())
    return round(100 * (len(values) - bisect.bisect_right(values, median_risk)) / len(values), 1)


def _reasons(industry, grid, X, show_extra=()):
    """격자 평균 TreeSHAP. 모델 출력이 폐업 확률이라 부호를 뒤집어 양수 = 생존 쪽."""
    import xgboost as xgb
    s = _state()
    feats = s["spec"]["features"]
    dm = xgb.DMatrix(X[feats], enable_categorical=True)  # feats는 모델 피처 전체. 합치기는 아래에서
    contrib = np.mean([m.get_booster().predict(dm, pred_contribs=True)[:, :-1] for m in s["models"]], axis=0)
    mean_contrib = -contrib.mean(axis=0)
    merged = dict(zip(feats, mean_contrib))
    for derived, src in SHAP_MERGE.items():
        if derived in merged and src in merged:
            merged[src] += merged.pop(derived)
    feats, mean_contrib = list(merged), list(merged.values())
    brand_matched = grid["브랜드_매칭"].median() >= 0.5
    rows = []
    for f, c in zip(feats, mean_contrib):
        if (f in NOT_SHOWN and f not in show_extra) or f not in LABELS:
            continue
        if f.startswith("브랜드_") and f != "브랜드_매칭" and not brand_matched:
            continue
        v = grid[f].astype(float).median()
        if np.isnan(v):
            continue
        rows.append({"feature": f, "label": LABELS[f](float(v), industry), "value": round(float(c), 4)})
    pos = sorted((r for r in rows if r["value"] > 0), key=lambda r: -r["value"])[:TOP_K]
    neg = sorted((r for r in rows if r["value"] < 0), key=lambda r: r["value"])[:TOP_K]
    return pos, neg


def predict(industry, dong, gu=None, brand=None, franchise=False, area=None):
    """프론트 PredictResponse 형태의 dict."""
    if industry not in INDUSTRIES:
        raise ServiceError(f"지원 업종은 {', '.join(INDUSTRIES)} 입니다.")
    try:
        grid, X, risk = risk_of_dong(industry, dong, gu=gu, brand=brand, franchise=franchise, area=area)
    except KeyError as e:
        raise ServiceError(f"'{dong}'을(를) 부산 동 목록에서 찾지 못했어요.") from e
    except ValueError as e:
        raise ServiceError(str(e)) from e
    median = float(np.median(risk))
    score = _score(industry, median, brand, franchise)
    if score is None:
        raise ServiceError("점수 기준표(service_ref.json)가 없습니다. build_service_ref.py를 먼저 실행하세요.")
    pos, neg = _reasons(industry, grid, X)
    return {
        "dong": dong, "category": industry,
        "score": score,
        "survivalProb": round(1 - median, 3),  # 보정되지 않은 모델 확률. 화면에 쓰지 않는다
        "diffFromAvg": round(score - 50, 1),  # 점수가 업종 내 백분위라 업종 평균 점수는 50
        "positives": pos, "negatives": neg,
    }


# ---------------------------------------------------------------------------------------------------
# 동 탐색 모드(보조): 법정동("대연동")이 여러 행정동으로 나뉘면 행정동별로 따로 점수를 낸다
# ---------------------------------------------------------------------------------------------------
def admin_dongs(name, gu=None):
    """입력 이름 -> [(구, 행정동명, 점포 수)]. 이름이 행정동이면 그 행정동 하나, 법정동이면 소속 행정동 전부."""
    fb = _state()["fb"]
    count = {}
    for (g, hd), (_, ld) in zip(fb.dong_of, fb.legal_of):
        if gu is not None and g != gu:
            continue
        if name in (hd, ld):
            count[(g, hd)] = count.get((g, hd), 0) + 1
    exact = {k: v for k, v in count.items() if k[1] == name}
    chosen = exact or count
    if not chosen:
        raise ServiceError(f"'{name}'을(를) 부산 동 목록에서 찾지 못했어요.")
    if exact and len({k[0] for k in exact}) > 1:
        raise ServiceError(f"'{name}'은(는) 여러 구에 있어요: {', '.join(sorted({k[0] for k in exact}))}")
    return sorted(((g, hd, n) for (g, hd), n in chosen.items()), key=lambda t: -t[2])


def predict_dong_list(industry, dong, brand=None, franchise=False, area=None):
    """동 탐색: 대표 행정동(점포가 가장 많은 곳)의 PredictResponse에 행정동별 점수 목록(byAdminDong)을 붙인다."""
    areas = admin_dongs(dong)
    results = []
    for g, hd, n in areas:
        r = predict(industry, hd, gu=g, brand=brand, franchise=franchise, area=area)
        results.append((g, hd, n, r))
    main = results[0][3]
    main["dong"] = results[0][1]
    main["byAdminDong"] = [{"gu": g, "dong": hd, "score": r["score"], "stores": n} for g, hd, n, r in results]
    return main


# ---------------------------------------------------------------------------------------------------
# 점포 지정 모드(주력, 기존 점포 진단): 한 점포의 좌표·영업연수·면적으로 1회 추론한다
# ---------------------------------------------------------------------------------------------------
STORE_REF_PATH = Path(__file__).resolve().parent / "store_ref.json"


@lru_cache(maxsize=1)
def _store_ref():
    return json.loads(STORE_REF_PATH.read_text(encoding="utf-8")) if STORE_REF_PATH.exists() else None


def predict_store(industry, lat, lon, tenure_years=None, area=None, brand=None, franchise=False, exclude_id=None):
    """기존 점포 진단. 점수 = 같은 업종 기존 점포(2024-12 연결 점포)의 폐업 확률 분포에서 이 점포보다 위험한 점포의 비율."""
    if industry not in INDUSTRIES:
        raise ServiceError(f"지원 업종은 {', '.join(INDUSTRIES)} 입니다.")
    s = _state()
    fb = s["fb"]
    ref = (_store_ref() or {}).get(industry)
    if not ref:
        raise ServiceError("점포 점수 기준표(store_ref.json)가 없습니다. build_store_ref.py를 먼저 실행하세요.")
    feat = fb.features_at(industry, lat=lat, lon=lon, area=area if area is not None else s["area_median"][industry],
                          brand_name=brand, franchise=franchise, exclude_id=exclude_id)
    estimated = []  # 입력이 없어 업종 중앙값으로 채운 값. 영업연수 0을 넣으면 새 가게 분포로 빠져 점수가 왜곡된다
    if tenure_years is None:
        tenure_years = s["tenure_median"][industry]
        estimated.append("영업연수")
    if area is None:
        estimated.append("시설면적")
    feat["인허가_영업연수"] = float(tenure_years)
    grid = pd.DataFrame([feat])
    X = model_input(grid)
    risk = float(predict_risk(X)[0])
    score = round(100 * (len(ref) - bisect.bisect_right(ref, risk)) / len(ref), 1)
    pos, neg = _reasons(industry, grid, X, show_extra=("인허가_영업연수", "인허가_시설면적"))
    return {
        "dong": feat["행정동명"], "category": industry, "score": score,
        "survivalProb": round(1 - risk, 3), "diffFromAvg": round(score - 50, 1),
        "positives": pos, "negatives": neg, "gu": feat["구"],
        "estimatedInputs": estimated,  # 비어 있지 않으면 화면에 "개업 연도·면적을 입력하면 더 정확해집니다" 안내
    }
