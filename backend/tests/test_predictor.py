import pytest

import predictor
from conftest import SAMPLE_SCORES, SAMPLE_SEOUL_SCORES


@pytest.fixture(autouse=True)
def sample_scores():
    # 서울도 작은 샘플 (실제 서울 점수표를 테스트마다 읽으면 한 번에 수십 초 → 전체 4분)
    predictor.load_area_scores(SAMPLE_SCORES, SAMPLE_SEOUL_SCORES)
    yield
    predictor.load_area_scores(SAMPLE_SCORES.with_name("없는파일.json"))


def assert_frontend_contract(p):
    # frontend/src/api/validate.ts 의 parsePrediction 이 검사하는 것과 같은 조건
    for key in ("dong", "category"):
        assert isinstance(p[key], str)
    for key in ("score", "diffFromAvg"):
        assert isinstance(p[key], (int, float))
    factors = p["positives"] + p["negatives"]
    for f in factors:
        assert isinstance(f["feature"], str) and isinstance(f["label"], str) and isinstance(f["value"], (int, float))
    assert len({f["feature"] for f in factors}) == len(factors)  # 프론트가 feature 를 React key 로 사용
    assert all(f["value"] > 0 for f in p["positives"]) and all(f["value"] < 0 for f in p["negatives"])


def test_real_row():
    p = predictor.predict_survival("전포1동", "카페")
    assert_frontend_contract(p)
    assert p["score"] == 8.7
    assert "survivalProb" not in p  # 프론트 계약에서 빠짐
    assert p["positives"][0]["label"] == "동네 카페 수 1년 새 +0.0% (하위 36%)"
    assert [f["feature"] for f in p["negatives"]] == ["반경300m_동종업종수", "30-40대비율", "20대비율"]


def test_diff_from_category_average():
    # 샘플의 개인 카페 평균 = (8.7 + 91.3) / 2 = 50
    assert predictor.predict_survival("전포1동", "카페")["diffFromAvg"] == -41.3
    assert predictor.predict_survival("부전2동", "카페")["diffFromAvg"] == 41.3


def test_franchise_row():
    p = predictor.predict_survival("전포1동", "카페", franchise=True)
    assert p["score"] == 7.7
    assert p["positives"][1]["feature"] == "구"


def test_uses_shap_value_when_present():
    p = predictor.predict_survival("부전2동", "카페")
    assert p["positives"][0]["value"] == 0.21
    assert p["negatives"] == [{"feature": "반경300m_동종업종수", "label": "반경 300m 안 카페 87곳 (상위 4%)", "value": -0.08}]
    # shap -0.0 요인은 빠진다 (프론트가 0 이상을 '유리'로 그리므로)


def test_no_data_returns_none():
    assert predictor.predict_survival("남포동", "카페") is None


@pytest.mark.parametrize("text, feature", [
    ("반경 300m 안 가게 중 카페 비율 9.6% (상위 9%)", "반경300m_밀도"),
    ("반경 300m 안 가게 1,204곳 (상위 8%)", "반경300m_전체점포수"),
    ("반경 300m 안 치킨 12곳 (하위 30%)", "반경300m_동종업종수"),
    ("가까운 역 이용객 연 4,455만 명 (상위 1%)", "역이용객수"),
    ("가장 가까운 역까지 120m (가까운 쪽 상위 5%)", "최근접역거리"),
    ("대로변이 아님", "대로변여부"),
    ("동 인구 12,202명 (하위 27%)", "동총인구"),
    ("동네 가게 수 1년 새 +7.2% (상위 34%)", "동점포증감률"),
    ("동네 미용실 수 1년 새 -4.3% (하위 20%)", "업종점포증감률"),
    ("해운대구 지역", "구"),
    ("개인 가게", "프랜차이즈여부"),
])
def test_feature_of(text, feature):
    assert predictor.feature_of(text) == feature


def test_dummy_when_no_file():
    predictor.load_area_scores(SAMPLE_SCORES.with_name("없는파일.json"))
    assert_frontend_contract(predictor.predict_survival("남포동", "카페"))
