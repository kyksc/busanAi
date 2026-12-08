import pytest
import llm
from llm import AnalyzedInput

PREDICT_KEYS = {"dong", "category", "city", "score", "diffFromAvg", "positives", "negatives"}


def chat(api, message, history=None):
    body = {"message": message}
    if history is not None:
        body["history"] = history
    return api.post("/chat", json=body)


# ---------- 의도별 분기 ----------

def test_predict_uses_flash_answer(api, gemini):
    gemini.responses = [
        AnalyzedInput(intent="predict", dongs=["전포1동"], category="커피숍"),
        "전포1동 카페는 8.7점이에요. 반경 300m 안 카페 110곳으로 경쟁이 치열한 편이에요.",
    ]
    res = chat(api, "전포1동 커피숍 어때?")
    assert res.status_code == 200
    body = res.json()
    assert body["intent"] == "predict"
    assert set(body["prediction"]) == PREDICT_KEYS
    assert body["prediction"]["category"] == "카페"
    assert body["prediction"]["score"] == 8.7
    assert body["reply"].startswith("전포1동 카페는 8.7점")  # 요인 문장 속 숫자(110)는 근거 있는 숫자
    assert [c["model"] for c in gemini.calls] == ["fake-lite", "fake-main"]


def test_answer_prompt_hides_fake_fields(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"), "좋아요."]
    chat(api, "전포1동 카페")
    answer_prompt = gemini.calls[1]["contents"]
    assert '"value"' not in answer_prompt  # SHAP 값은 LLM 에 주지 않음
    assert "반경 300m 안 카페 110곳" in answer_prompt


def test_answer_with_made_up_number_falls_back_to_template(api, gemini):
    gemini.responses = [
        AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"),
        "생존 확률은 73%예요.",  # 73 은 도구 결과에 없는 숫자
    ]
    body = chat(api, "전포1동 카페").json()
    assert "73" not in body["reply"]
    assert "8.7점" in body["reply"]


def test_franchise_slot(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페", franchise=True), "좋아요."]
    assert chat(api, "전포1동에 프랜차이즈 카페").json()["prediction"]["score"] == 7.7


def test_compare(api, gemini):
    gemini.responses = [
        AnalyzedInput(intent="compare", dongs=["전포1동", "부전2동"], category="카페"),
        *[RuntimeError("main down")] * 3, *[RuntimeError("lite down")] * 3,
    ]
    body = chat(api, "전포1동이랑 부전2동 카페 비교해줘").json()
    assert body["intent"] == "compare"
    assert [p["dong"] for p in body["comparison"]] == ["전포1동", "부전2동"]
    assert "prediction" not in body
    assert body["reply"].startswith("카페 기준 비교 결과: 부전2동 91.3점, 전포1동 8.7점")


def test_answer_falls_back_to_lite_when_main_is_down(api, gemini):
    from google.genai import errors
    overloaded = errors.ServerError(503, {"error": {"code": 503, "message": "overloaded", "status": "UNAVAILABLE"}})
    gemini.responses = [
        AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"),
        overloaded,
        "전포1동 카페는 8.7점이에요.",
    ]
    assert chat(api, "전포1동 카페").json()["reply"] == "전포1동 카페는 8.7점이에요."
    # 503(과부하)이면 Flash 를 다시 보내지 않고 바로 Flash-Lite 로 (예전엔 Flash 3번 → 4~10초 버림)
    assert [c["model"] for c in gemini.calls] == ["fake-lite", "fake-main", "fake-lite"]


def test_same_question_uses_cached_answer(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"), "전포1동 카페는 8.7점이에요."]
    first = chat(api, "전포1동 카페 어때요").json()["reply"]
    second = chat(api, "전포1동 카페 어때요").json()["reply"]
    assert first == second == "전포1동 카페는 8.7점이에요."
    assert len(gemini.calls) == 2  # 두 번째는 분석·답변 모두 기억한 결과 (Gemini 안 부름)


def test_compare_answer_may_use_score_gap(api, gemini):
    gemini.responses = [
        AnalyzedInput(intent="compare", dongs=["전포1동", "부전2동"], category="카페"),
        "부전2동이 91.3점으로 전포1동보다 82.6점 높아요.",  # 91.3 - 8.7 = 82.6 은 근거 있는 숫자
    ]
    assert chat(api, "전포1동 부전2동 카페 비교").json()["reply"].startswith("부전2동이 91.3점")


def test_predict_with_two_dongs_becomes_compare(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동", "부전2동"], category="카페"), "비교했어요."]
    assert chat(api, "전포1동 부전2동 카페").json()["intent"] == "compare"


def test_compare_with_one_dong_asks_for_more(api, gemini):
    gemini.responses = [AnalyzedInput(intent="compare", dongs=["전포1동"], category="카페")]
    body = chat(api, "전포1동이랑 비교해줘").json()
    assert "comparison" not in body
    assert "하나 더" in body["reply"]


def test_fact_query_and_policy_are_not_ready_yet(api, gemini):
    gemini.responses = [AnalyzedInput(intent="fact_query"), AnalyzedInput(intent="policy")]
    assert "준비 중" in chat(api, "전포동 카페 몇 개야?").json()["reply"]
    assert "준비 중" in chat(api, "창업 지원금 있어?").json()["reply"]


def test_chitchat(api, gemini):
    gemini.responses = [AnalyzedInput(intent="chitchat")]
    body = chat(api, "안녕").json()
    assert body["intent"] == "chitchat" and "prediction" not in body


def test_brand_notice(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페", mentions_brand=True), "좋아요."]
    assert "특정 브랜드" in chat(api, "전포1동에 스타벅스 내면 어때?").json()["reply"]


# ---------- 슬롯 되묻기 ----------

def test_ambiguous_dong_asks_back(api, gemini):
    # 구가 다른 동명이동은 다른 동네라 되묻는다 (해운대구 송정동 / 강서구 법정동 송정동 = 행정동 녹산동)
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["송정동"], category="카페")]
    body = chat(api, "송정동 카페").json()
    assert "해운대구 송정동" in body["reply"] and "강서구 녹산동" in body["reply"]
    assert "prediction" not in body and "comparison" not in body
    assert len(gemini.calls) == 1  # 답변 모델은 부르지 않는다


# ---------- 법정동 → 소속 행정동 전부 ----------

GEMINI_DOWN = [RuntimeError("main down")] * 3 + [RuntimeError("lite down")] * 3


def test_legal_dong_answers_every_admin_dong(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["대연동"], category="미용실"), *GEMINI_DOWN]
    body = chat(api, "대연동 미용실").json()
    assert body["intent"] == "compare"
    assert "prediction" not in body
    assert [p["dong"] for p in body["comparison"]] == ["대연1동", "대연3동", "대연4동", "대연5동"]
    assert body["noDataDongs"] == ["대연6동"]  # 점수 없는 동도 빼지 않는다
    assert body["reply"].startswith("'대연동'은(는) 행정동 5곳(대연1동, 대연3동, 대연4동, 대연5동, 대연6동)으로 나뉘어 있어")
    assert ("미용실 기준 비교 결과: 대연4동 72.1점, 대연1동 60.2점, 대연3동 45.5점, 대연5동 33.3점. "
            "대연4동의 점수가 가장 높습니다. 데이터 부족(자리 5곳 미만): 대연6동.") in body["reply"]


def test_legal_dong_is_not_cut_to_top_few(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["연산동"], category="치킨"), *GEMINI_DOWN]
    body = chat(api, "연산동 치킨").json()
    assert [p["dong"] for p in body["comparison"]] == [f"연산{i}동" for i in (1, 2, 3, 4, 5, 6, 8, 9)]
    assert body["noDataDongs"] == []
    for i in (1, 2, 3, 4, 5, 6, 8, 9):
        assert f"연산{i}동" in body["reply"]


def test_legal_dong_answer_prompt_lists_no_data_dongs(api, gemini):
    answer = "대연4동 72.1점, 대연1동 60.2점, 대연3동 45.5점, 대연5동 33.3점이고, 대연6동은 데이터 부족(자리 5곳 미만)이에요."
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["대연동"], category="미용실"), answer]
    body = chat(api, "대연동 미용실 어때?").json()
    assert body["reply"].endswith(answer)  # 동을 전부 말했고 숫자도 근거 있음 → Gemini 답변 그대로
    prompt = gemini.calls[1]["contents"]
    assert '"noData": ["대연6동"]' in prompt
    assert "하나도 빼지 말고" in prompt


def test_legal_dong_answer_missing_a_dong_falls_back_to_template(api, gemini):
    gemini.responses = [
        AnalyzedInput(intent="predict", dongs=["대연동"], category="미용실"),
        "대연4동이 72.1점으로 가장 높아요.",  # 나머지 동을 빠뜨림
    ]
    reply = chat(api, "대연동 미용실").json()["reply"]
    assert "미용실 기준 비교 결과" in reply and "대연6동" in reply


def test_single_dong_answer_need_not_repeat_dong_name(api, gemini):
    # 동이 하나면 이름을 다시 말하지 않아도 된다 (빠진 동 검사는 2곳 이상일 때만)
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"), "8.7점이에요."]
    assert chat(api, "전포1동 카페").json()["reply"] == "8.7점이에요."


def test_compare_keeps_dongs_with_score_when_one_has_no_data(api, gemini):
    gemini.responses = [AnalyzedInput(intent="compare", dongs=["전포1동", "남포동"], category="카페"), *GEMINI_DOWN]
    body = chat(api, "전포1동이랑 남포동 카페 비교").json()
    assert [p["dong"] for p in body["comparison"]] == ["전포1동"]
    assert body["noDataDongs"] == ["남포동"]
    assert "전포1동 카페의 점수는 8.7점" in body["reply"] and "데이터 부족(자리 5곳 미만): 남포동" in body["reply"]


def test_every_dong_without_data(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["서면"], category="치킨집")]
    body = chat(api, "서면 치킨집").json()
    assert body["reply"].startswith("'서면'은(는) 행정동 2곳(부전1동, 부전2동)에 걸쳐 있어 모두 분석했어요.")
    assert "부전1동, 부전2동 모두 치킨 자리가 너무 적어서(5곳 미만)" in body["reply"]
    assert body["noDataDongs"] == ["부전1동", "부전2동"]
    assert "comparison" not in body
    assert len(gemini.calls) == 1


def test_alias_reply_says_which_dongs(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["흰여울마을"], category="카페"), *GEMINI_DOWN]
    body = chat(api, "흰여울마을 카페 어때").json()
    # 샘플 점수표에 영선2동 카페가 없어 데이터 부족 답변 — 그래도 어느 동 기준인지 먼저 말한다
    assert body["reply"].startswith("'흰여울마을'은(는) 영선2동 기준으로 분석했어요.")
    assert "영선2동에는 카페 자리가 너무 적어서" in body["reply"]

    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전리단길"], category="카페"), *GEMINI_DOWN]
    body = chat(api, "전리단길 카페 어때").json()
    assert body["reply"].startswith("'전리단길'은(는) 행정동 2곳(전포1동, 전포2동)에 걸쳐 있어 모두 분석했어요.")
    assert body["intent"] == "compare"


# ---------- 별칭 구역 점수 (해리단길 = 우1동 전체가 아니라 해리단길 구역 안 자리만) ----------

def test_alias_area_score_is_used(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["해리단길"], category="카페"), *GEMINI_DOWN]
    body = chat(api, "해리단길 카페 어때").json()
    assert body["prediction"]["dong"] == "해리단길"
    assert body["prediction"]["score"] == 52.8
    assert body["reply"].startswith("'해리단길'은(는) 해리단길 구역 안 카페 자리 53곳으로 분석했어요.")


def _set_dong_score(monkeypatch, dong, score):
    import predictor
    row = {"score": score, "positive_factors": ["부산진구 지역"], "negative_factors": []}
    monkeypatch.setitem(predictor.area_scores, (dong, "카페", False), row)


def test_alias_area_lower_than_dong_explains_why(api, gemini, monkeypatch):
    _set_dong_score(monkeypatch, "우1동", 70.0)
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["해리단길"], category="카페"), *GEMINI_DOWN]
    reply = chat(api, "해리단길 카페").json()["reply"]
    # 이유는 구역 점수표의 실제 감점 요인 문장 (샘플: 반경 300m 안 카페 60곳)
    assert "해리단길 카페 점수(52.8점)는 우1동(70.0점) 전체보다 낮아요. 구역 안 점수를 낮춘 요인: 반경 300m 안 카페 60곳 (상위 3%)." in reply


def test_alias_area_higher_than_dong_explains_why(api, gemini, monkeypatch):
    _set_dong_score(monkeypatch, "우1동", 28.5)
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["해리단길"], category="카페"), *GEMINI_DOWN]
    reply = chat(api, "해리단길 카페").json()["reply"]
    # 샘플 올린 요인 중 '카페 비율 상위 9%'(경쟁이 센데 올림)는 상식과 반대라 빼고, 역 가까움만 남는다
    assert "우1동(28.5점) 전체보다 높아요. 구역 안 점수를 올린 요인: 가장 가까운 역까지 120m (가까운 쪽 상위 10%)." in reply


def test_area_reason_skips_district_wide_factors():
    # '금정구 지역'·'동 20대 비율' 처럼 구역과 동이 같은 값인 요인은 동과 다른 이유가 될 수 없다
    import main
    factors = [{"feature": "구", "label": "금정구 지역", "value": -0.1},
               {"feature": "20대비율", "label": "동 20대 비율 30%", "value": -0.05},
               {"feature": "반경300m_동종업종수", "label": "반경 300m 안 카페 81곳 (상위 5%)", "value": -0.04}]
    assert main.local_reasons(factors) == ["반경 300m 안 카페 81곳 (상위 5%)"]


@pytest.mark.parametrize("feature, label, shap, against", [
    ("역이용객수", "가까운 역 이용객 연 1,352만 명 (상위 13%)", -0.03, True),   # 하리단길: 이용객 많은데 낮춤 → 뺀다
    ("반경300m_동종업종수", "반경 300m 안 카페 55곳 (상위 12%)", 0.02, True),  # 해리단길: 경쟁 많은데 올림 → 뺀다
    ("반경300m_동종업종수", "반경 300m 안 카페 81곳 (상위 5%)", -0.04, False),  # 부리단길: 경쟁 많아 낮춤 → 쓴다
    ("최근접역거리", "가장 가까운 역까지 900m (먼 쪽 상위 20%)", 0.02, True),   # 역에서 먼데 올림 → 뺀다
    ("대로변여부", "대로변이 아님", -0.01, False),
    ("반경300m_전체점포수", "반경 300m 안 가게 640곳 (상위 20%)", -0.02, False),  # 방향 애매 → 그대로
    ("건물_연면적_log", "건물 연면적 1,498㎡ (상위 33%)", -0.02, False),
])
def test_reads_against_common_sense(feature, label, shap, against):
    import main
    assert main.reads_against_common_sense({"feature": feature, "label": label, "value": shap}) is against


def test_area_reason_skips_building_factors():
    import main
    factors = [{"feature": "건물_연면적_log", "label": "건물 연면적 1,498㎡ (상위 33%)", "value": -0.02},
               {"feature": "반경300m_의원수", "label": "반경 300m 안 의원 2곳 (하위 18%)", "value": -0.01}]
    assert main.local_reasons(factors) == ["반경 300m 안 의원 2곳 (하위 18%)"]


def test_card_and_gemini_drop_factors_against_common_sense(api, gemini, monkeypatch):
    # 동 점수 답변에도 공통: '역 이용객 상위 13%' 가 낮춘 요인이면 카드에서 빠지고 Gemini 입력에도 없다
    import predictor
    row = {"score": 60.0, "positive": [{"feature": "반경300m_동종업종수", "value": 90, "shap": 0.03, "text": "반경 300m 안 카페 90곳 (상위 3%)"},
                                       {"feature": "최근접역거리", "value": 100, "shap": 0.02, "text": "가장 가까운 역까지 100m (가까운 쪽 상위 5%)"}],
           "negative": [{"feature": "역이용객수", "value": 1e7, "shap": -0.04, "text": "가까운 역 이용객 연 1,000만 명 (상위 13%)"}],
           "positive_factors": [], "negative_factors": []}
    monkeypatch.setitem(predictor.area_scores, ("전포2동", "카페", False), row)
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포2동"], category="카페"), "전포2동 카페는 60.0점이에요."]
    body = chat(api, "전포2동 카페").json()
    assert [f["label"] for f in body["prediction"]["positives"]] == ["가장 가까운 역까지 100m (가까운 쪽 상위 5%)"]
    assert body["prediction"]["negatives"] == []  # 0개여도 빈 목록으로 내려간다
    assert "역 이용객" not in gemini.calls[1]["contents"] and "카페 90곳" not in gemini.calls[1]["contents"]


def test_no_reason_left_means_no_sentence(api, gemini, monkeypatch):
    import predictor
    _set_dong_score(monkeypatch, "우1동", 28.5)
    row = dict(predictor.alias_scores[("해리단길", "카페", False)])
    row["positive"] = row["positive"][:1]  # 상식과 반대인 요인만 남김
    monkeypatch.setitem(predictor.alias_scores, ("해리단길", "카페", False), row)
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["해리단길"], category="카페"), *GEMINI_DOWN]
    assert "전체보다" not in chat(api, "해리단길 카페").json()["reply"]


def test_alias_area_similar_to_dong_or_dong_without_score_has_no_reason(api, gemini, monkeypatch):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["해리단길"], category="카페"), *GEMINI_DOWN]
    assert "전체보다" not in chat(api, "해리단길 카페").json()["reply"]  # 샘플에 우1동 카페 점수 없음
    _set_dong_score(monkeypatch, "우1동", 55.0)  # 차이 2.2점 < 5
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["해리단길"], category="카페"), *GEMINI_DOWN]
    assert "전체보다" not in chat(api, "해리단길 카페").json()["reply"]


def test_alias_area_with_few_sites_falls_back_to_dong(api, gemini):
    # 해리단길 구역 안 편의점은 4곳(10곳 미만) → 우1동 점수로 대신 답하고 그 사실을 밝힌다
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["해리단길"], category="편의점"), *GEMINI_DOWN]
    body = chat(api, "해리단길 편의점").json()
    assert body["reply"].startswith("'해리단길' 구역 안 편의점 자리는 4곳뿐이라 표본이 적어 우1동 점수로 답합니다.")


def test_alias_area_and_its_dong_can_be_compared(api, gemini):
    gemini.responses = [AnalyzedInput(intent="compare", dongs=["해리단길", "전포1동"], category="카페"), *GEMINI_DOWN]
    body = chat(api, "해리단길이랑 전포1동 카페 비교").json()
    assert [p["dong"] for p in body["comparison"]] == ["해리단길", "전포1동"]


def test_alias_prediction_carries_map_outline(api, gemini):
    # 별칭으로 물으면 지도를 그 범위에 맞추도록 외곽선을 준다 ([위도, 경도] 고리 목록)
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["해리단길"], category="카페"), *GEMINI_DOWN]
    outline = chat(api, "해리단길 카페").json()["prediction"]["outline"]
    lat, lng = outline[0][0]
    assert 35.16 < lat < 35.17 and 129.15 < lng < 129.17  # 해운대역 위쪽

    # 동 점수로 답한 별칭은 그 동 경계 ('흰여울마을' → 영선2동). 샘플에 영선2동 카페가 없어 전포1동 별칭으로 확인
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"), *GEMINI_DOWN]
    assert "outline" not in chat(api, "전포1동 카페").json()["prediction"]  # 일반 동 검색은 지금처럼 없음


def test_alias_area_with_few_sites_still_maps_the_area(api, gemini, monkeypatch):
    # 흰여울문화마을 구역(사용자가 직접 고친 범위) 안 편의점은 10곳 미만 → 점수는 영선2동, 지도는 구역 범위
    import predictor
    monkeypatch.setitem(predictor.area_scores, ("영선2동", "편의점", False),
                        {"score": 40.0, "positive_factors": ["영도구 지역"], "negative_factors": []})
    monkeypatch.setitem(predictor.category_average, ("부산", "편의점", False), 50.0)
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["흰여울마을"], category="편의점"), *GEMINI_DOWN]
    body = chat(api, "흰여울마을 편의점").json()
    assert body["reply"].startswith("'흰여울마을' 구역 안 편의점 자리는 1곳뿐이라 표본이 적어 영선2동 점수로 답합니다.")
    assert body["prediction"]["dong"] == "영선2동"
    assert body["prediction"]["outline"] == predictor.area_outline("흰여울문화마을")
    assert body["prediction"]["outline"] != predictor.dong_outline(["영선2동"])


def test_predict_endpoint_outline_only_for_alias(api):
    assert "outline" in api.post("/predict", json={"dong": "해리단길", "category": "카페"}).json()
    assert "outline" not in api.post("/predict", json={"dong": "전포1동", "category": "카페"}).json()


def test_dong_outline_for_alias_answered_by_dong():
    import predictor
    rings = predictor.dong_outline(["부전1동", "부전2동"])
    assert rings and all(len(r) > 3 for r in rings)


def test_predict_endpoint_uses_alias_area(api):
    res = api.post("/predict", json={"dong": "해리단길", "category": "카페", "franchise": True})
    assert res.status_code == 200 and res.json()["dong"] == "해리단길" and res.json()["score"] == 47.1


def test_alias_scores_from_another_model_are_ignored(api, tmp_path):
    import predictor
    other = tmp_path / "alias.json"
    other.write_text('{"model_version": "다른모델", "rows": []}', encoding="utf-8")
    predictor.load_alias_scores(other)
    assert predictor.alias_area("해리단길") is None
    predictor.load_alias_scores()


def test_mixed_legal_and_admin_dongs_are_all_expanded(api, gemini):
    # 법정동을 펼친 행정동은 3곳 제한에 세지 않는다 (사용자가 말한 동네는 3곳)
    gemini.responses = [AnalyzedInput(intent="compare", dongs=["대연동", "전포1동", "부전2동"], category="카페"), *GEMINI_DOWN]
    body = chat(api, "대연동, 전포1동, 부전2동 카페 비교").json()
    # 샘플 점수표의 대연동은 미용실만 있어 카페는 5곳 모두 데이터 부족 → 그래도 전부 결과에 남는다
    assert [p["dong"] for p in body["comparison"]] == ["전포1동", "부전2동"]
    assert body["noDataDongs"] == ["대연1동", "대연3동", "대연4동", "대연5동", "대연6동"]
    assert "최대" not in body["reply"]


def test_more_than_three_named_dongs_are_still_cut(api, gemini):
    gemini.responses = [AnalyzedInput(intent="compare", dongs=["전포1동", "부전2동", "남포동", "대연동"], category="카페"), *GEMINI_DOWN]
    body = chat(api, "전포1동 부전2동 남포동 대연동 카페").json()
    assert "최대 3곳" in body["reply"]
    assert "대연1동" not in body["reply"]


def test_compare_with_one_legal_dong_is_enough(api, gemini):
    gemini.responses = [AnalyzedInput(intent="compare", dongs=["대연동"], category="미용실"), *GEMINI_DOWN]
    body = chat(api, "대연동 안에서 미용실 비교해줘").json()
    assert "하나 더" not in body["reply"]
    assert len(body["comparison"]) == 4


def test_legal_dong_without_category_asks_category(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["대연동"])]
    assert chat(api, "대연동 어때?").json()["reply"].startswith("'대연동'의 어떤 업종")


def test_district_asks_back(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["해운대"], category="카페")]
    assert "여러 동" in chat(api, "해운대 카페").json()["reply"]


def test_outside_busan(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["판교"], category="카페")]
    assert "부산과 서울 지역만" in chat(api, "판교 카페").json()["reply"]


def test_unsupported_category(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="꽃집")]
    reply = chat(api, "전포1동 꽃집").json()["reply"]
    assert "'꽃집'은(는) 아직 분석할 수 없어요" in reply and "개 업종" in reply


def test_chat_accepts_any_score_table_category(api, gemini):
    # 2026-11-25 부터 채팅도 점수표 업종 전부. '술집' → '요리 주점' (샘플 점수표에 있는 업종)
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="술집"), *GEMINI_DOWN]
    body = chat(api, "전포1동 술집").json()
    assert body["prediction"]["category"] == "요리 주점"


def test_chat_passes_category_list_to_question_parser(api, gemini):
    gemini.responses = [AnalyzedInput(intent="chitchat")]
    chat(api, "안녕")
    assert "[업종 목록]" in gemini.calls[0]["contents"] and "요리 주점" in gemini.calls[0]["contents"]


def test_missing_slots(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"]), AnalyzedInput(intent="predict", category="카페")]
    assert "어떤 업종" in chat(api, "전포1동 어때?").json()["reply"]
    assert "어느 동네" in chat(api, "카페 하고 싶어").json()["reply"]


def test_no_data_for_dong_and_category(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["남포동"], category="카페")]
    body = chat(api, "남포동 카페").json()
    assert "prediction" not in body
    assert "5곳 미만" in body["reply"]


# ---------- 이력·재시도·오류 ----------

def test_history_is_optional_and_trimmed_to_3_turns(api, gemini):
    gemini.responses = [AnalyzedInput(intent="chitchat"), AnalyzedInput(intent="chitchat")]
    assert chat(api, "안녕").status_code == 200

    history = [{"role": "user", "content": f"msg{i:02d}"} for i in range(10)]
    chat(api, "안녕", history)
    prompt = gemini.calls[-1]["contents"]
    assert "msg04" in prompt and "msg09" in prompt and "msg03" not in prompt


def test_retry_twice_then_succeed(api, gemini):
    gemini.responses = [RuntimeError("x"), RuntimeError("x"), AnalyzedInput(intent="chitchat")]
    assert chat(api, "안녕").status_code == 200
    assert len(gemini.calls) == 3


def test_rate_limit_does_not_retry(api, gemini):
    from google.genai import errors
    quota = errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    gemini.responses = [quota, AnalyzedInput(intent="chitchat")]
    assert chat(api, "안녕").status_code == 503
    assert len(gemini.calls) == 1  # 한도 초과면 바로 포기 (재시도는 한도만 더 쓴다)


def test_all_retries_fail_returns_503(api, gemini):
    gemini.responses = [RuntimeError("x")] * 3
    assert chat(api, "안녕").status_code == 503


def test_not_configured_returns_503(api, monkeypatch):
    monkeypatch.setattr(llm, "client", None)
    assert chat(api, "안녕").status_code == 503


# ---------- /predict · /health ----------

def test_predict_endpoint(api):
    res = api.post("/predict", json={"dong": "전포1동", "category": "커피숍"})
    assert res.status_code == 200
    assert set(res.json()) == PREDICT_KEYS


def test_predict_endpoint_franchise(api):
    res = api.post("/predict", json={"dong": "전포1동", "category": "카페", "franchise": True})
    assert res.json()["score"] == 7.7


def test_predict_endpoint_rejects_bad_input(api):
    res = api.post("/predict", json={"dong": "서면", "category": "카페"})
    assert res.status_code == 422 and "걸쳐 있어요" in res.json()["detail"]
    res = api.post("/predict", json={"dong": "대연동", "category": "카페"})  # /predict 는 동 하나만 돌려주므로 되묻는다
    assert res.status_code == 422 and "대연1동" in res.json()["detail"]
    assert api.post("/predict", json={"dong": "전포1동", "category": "꽃집"}).status_code == 422
    assert api.post("/predict", json={"dong": "남포동", "category": "카페"}).status_code == 404


# ---------- /explain (조건 분석 페이지) ----------

def test_explain_skips_question_parsing(api, gemini):
    gemini.responses = ["전포1동 카페는 8.7점이에요."]
    res = api.post("/explain", json={"dong": "전포1동", "category": "커피숍"})
    assert res.status_code == 200
    body = res.json()
    assert set(body["prediction"]) == PREDICT_KEYS
    assert body["prediction"]["score"] == 8.7
    assert body["reply"] == "전포1동 카페는 8.7점이에요."
    assert [c["model"] for c in gemini.calls] == ["fake-main"]  # Flash-Lite 질문 해석 없음
    assert "개인 카페" in gemini.calls[0]["contents"]


def test_explain_franchise(api, gemini):
    gemini.responses = ["좋아요."]
    body = api.post("/explain", json={"dong": "전포1동", "category": "카페", "franchise": True}).json()
    assert body["prediction"]["score"] == 7.7
    assert "프랜차이즈 카페" in gemini.calls[0]["contents"]


def test_explain_without_gemini_uses_template(api, monkeypatch):
    monkeypatch.setattr(llm, "client", None)
    res = api.post("/explain", json={"dong": "전포1동", "category": "카페"})
    assert res.status_code == 200  # /chat 과 달리 503 이 아님
    assert res.json()["reply"].startswith("전포1동 카페의 점수는 8.7점")


def test_explain_with_made_up_number_falls_back_to_template(api, gemini):
    gemini.responses = ["생존 확률은 73%예요."]
    reply = api.post("/explain", json={"dong": "전포1동", "category": "카페"}).json()["reply"]
    assert "73" not in reply and "8.7점" in reply


def test_explain_accepts_every_category_in_score_table(api, gemini):
    # 조건 분석 페이지·채팅·/predict 모두 점수표의 업종을 전부 받는다
    gemini.responses = ["좋아요."]
    res = api.post("/explain", json={"dong": "전포1동", "category": "요리 주점"})
    assert res.status_code == 200
    assert res.json()["prediction"]["category"] == "요리 주점"  # 띄어쓰기가 지워지지 않는다
    assert api.post("/predict", json={"dong": "전포1동", "category": "요리 주점"}).status_code == 200
    assert api.post("/predict", json={"dong": "전포1동", "category": "요리주점"}).json()["category"] == "요리 주점"


def test_explain_rejects_bad_input(api, gemini):
    assert api.post("/explain", json={"dong": "서면", "category": "카페"}).status_code == 422
    res = api.post("/explain", json={"dong": "전포1동", "category": "꽃집"})
    assert res.status_code == 422 and "분석할 수 없어요" in res.json()["detail"]
    assert api.post("/explain", json={"dong": "남포동", "category": "카페"}).status_code == 404
    assert gemini.calls == []  # 입력이 틀리면 Gemini 를 부르지 않는다


def test_health(api):
    body = api.get("/health").json()
    assert body["status"] == "ok"
    assert body["scores"] == "v3-test"


# ---------- 서울 (점수표 tests/fixtures/seoul_scores_sample.json) ----------

GEMINI_DOWN_ALL = [RuntimeError("main down")] * 3 + [RuntimeError("lite down")] * 3


def test_seoul_dong_with_district(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["서울 강남구 신사동"], category="카페"), *GEMINI_DOWN_ALL]
    body = chat(api, "서울 강남구 신사동 카페 어때?").json()
    p = body["prediction"]
    assert (p["dong"], p["city"], p["score"]) == ("서울 강남구 신사동", "서울", 70.0)
    assert p["diffFromAvg"] == 20.0  # 서울 카페(개인) 평균 50 = (70 + 30 + 55.5 + 44.4) / 4 → 49.975, 부산 점수와 섞지 않는다
    assert body["reply"].startswith("서울 강남구 신사동 카페의 점수는 70.0점")


def test_seoul_same_name_in_two_districts_asks_back(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["신사동"], category="카페")]
    body = chat(api, "신사동 카페").json()
    assert "서울 강남구 신사동" in body["reply"] and "서울 관악구 신사동" in body["reply"]
    assert "prediction" not in body
    assert len(gemini.calls) == 1


def test_busan_and_seoul_same_name_asks_city(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["중앙동"], category="카페")]
    reply = chat(api, "중앙동 카페").json()["reply"]
    assert "부산 중구 중앙동" in reply and "서울 관악구 중앙동" in reply


def test_seoul_legal_dong_expands(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["역삼동"], category="카페"), *GEMINI_DOWN_ALL]
    body = chat(api, "역삼동 카페").json()
    assert [p["dong"] for p in body["comparison"]] == ["서울 강남구 역삼1동"]
    assert body["noDataDongs"] == ["서울 강남구 역삼2동"]


def test_busan_and_seoul_compare_is_split_by_city(api, gemini):
    gemini.responses = [AnalyzedInput(intent="compare", dongs=["전포1동", "서울 강남구 신사동"], category="카페"), *GEMINI_DOWN_ALL]
    body = chat(api, "전포1동이랑 서울 강남구 신사동 카페 비교").json()
    assert {p["city"] for p in body["comparison"]} == {"부산", "서울"}
    assert "도시마다 따로 매긴 순위" in body["reply"] and "가장 높습니다" not in body["reply"]
    assert "직접 비교할 수 없어요" in body["reply"]


def test_mixed_city_answer_prompt_forbids_cross_city_compare(api, gemini):
    gemini.responses = [AnalyzedInput(intent="compare", dongs=["전포1동", "서울 강남구 신사동"], category="카페"),
                        "부산 전포1동은 8.7점, 강남구 신사동은 70.0점이에요."]
    body = chat(api, "전포1동이랑 서울 신사동 비교").json()
    prompt = gemini.calls[1]["contents"]
    assert "부산 점수와 서울 점수를 서로 비교하거나" in prompt
    assert body["reply"].startswith("부산 전포1동은 8.7점")  # '강남구 신사동' 으로 줄여 말해도 빠진 동 아님


def test_busan_answers_unchanged(api, gemini):
    # 서울을 붙여도 부산 동 응답은 예전과 같다 (id·점수·평균)
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"), *GEMINI_DOWN_ALL]
    p = chat(api, "전포1동 카페").json()["prediction"]
    assert (p["dong"], p["city"], p["score"]) == ("전포1동", "부산", 8.7)


def test_predict_and_explain_accept_city_and_district(api, gemini):
    res = api.post("/predict", json={"dong": "신사동", "category": "카페", "city": "서울", "gu": "관악구"})
    assert res.status_code == 200 and res.json()["dong"] == "서울 관악구 신사동" and res.json()["score"] == 30.0
    assert api.post("/predict", json={"dong": "신사동", "category": "카페"}).status_code == 422  # 구가 없으면 되묻기
    assert api.post("/predict", json={"dong": "서울 강남구 신사동", "category": "카페", "franchise": True}).json()["score"] == 60.0
    gemini.responses = ["강남구 신사동 카페는 70.0점이에요."]
    body = api.post("/explain", json={"dong": "신사동", "category": "카페", "city": "서울", "gu": "강남구"}).json()
    assert body["prediction"]["city"] == "서울" and body["reply"] == "강남구 신사동 카페는 70.0점이에요."
    assert api.post("/explain", json={"dong": "역삼2동", "category": "카페", "city": "서울", "gu": "강남구"}).status_code == 404


def test_health_reports_seoul(api):
    assert api.get("/health").json()["seoul"] is True


def test_station_alias_answers_every_nearby_dong(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["강남역"], category="카페"), *GEMINI_DOWN_ALL]
    body = chat(api, "강남역 카페 어때?").json()
    assert body["reply"].startswith("'강남역'은(는) 행정동")  # 어느 동 기준인지 먼저 밝힌다
    assert "서울 강남구 역삼1동" in body["reply"] and "서울 서초구 서초2동" in body["reply"]
    assert [p["dong"] for p in body["comparison"]] == ["서울 강남구 역삼1동"]  # 샘플 점수표에는 역삼1동만 있음


def test_station_in_both_cities_asks_city(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["시청역"], category="편의점")]
    reply = chat(api, "시청역 편의점").json()["reply"]
    assert "부산과 서울에 모두 있어요" in reply and "서울 중구 소공동" in reply


# ---------- 새 점수 공식 (배수·등급, model/t_bc3h_all) ----------

import predictor  # noqa: E402

RISK_ROW = {"구": "부산진구", "행정동": "전포1동", "업종": "카페", "프랜차이즈": False, "score": 13.0,
            "폐업위험": 0.1184, "업종평균": 0.1117, "배수": 1.06, "등급": "높음", "sites": 185, "참고용": False,
            "생활인구_일평균": 51234, "생활인구_수준": "많음",
            "positive_factors": ["부산진구 지역"], "negative_factors": ["반경 300m 안 카페 110곳 (상위 1%)"]}


def risk_row(**changes):
    return {**RISK_ROW, **changes}


def test_predict_returns_risk_fields(api, monkeypatch):
    monkeypatch.setitem(predictor.area_scores, ("전포1동", "카페", False), RISK_ROW)
    p = api.post("/predict", json={"dong": "전포1동", "category": "카페"}).json()
    assert (p["ratio"], p["grade"], p["sites"], p["reference"]) == (1.06, "높음", 185, False)
    assert (p["closureRisk"], p["industryAvg"], p["livePop"], p["livePopLevel"]) == (0.1184, 0.1117, 51234, "많음")
    assert p["score"] == 13.0  # 예전 화면 호환용으로 남김


def test_risk_template_answer_uses_ratio_and_grade(api, gemini, monkeypatch):
    monkeypatch.setattr(llm, "RISK_ANSWERS", True)  # ANSWER_STYLE=risk
    monkeypatch.setitem(predictor.area_scores, ("전포1동", "카페", False), RISK_ROW)
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"), *[RuntimeError("x")] * 6]
    reply = chat(api, "전포1동 카페").json()["reply"]
    assert reply.startswith("전포1동 카페: 1년 안 폐업 위험이 같은 업종 평균의 1.06배로 '높음' 등급이에요.")
    assert "점수는" not in reply  # 0~100 점수로 말하지 않는다


def test_risk_template_marks_small_dongs_as_reference(api, gemini, monkeypatch):
    monkeypatch.setattr(llm, "RISK_ANSWERS", True)  # ANSWER_STYLE=risk
    monkeypatch.setitem(predictor.area_scores, ("부전2동", "카페", False),
                        risk_row(행정동="부전2동", 배수=0.91, 등급="낮음", sites=12, 참고용=True))
    monkeypatch.setitem(predictor.area_scores, ("전포1동", "카페", False), RISK_ROW)
    gemini.responses = [AnalyzedInput(intent="compare", dongs=["전포1동", "부전2동"], category="카페"), *[RuntimeError("x")] * 6]
    reply = chat(api, "전포1동 부전2동 카페 비교").json()["reply"]
    assert "부전2동(0.91배) < 전포1동(1.06배)" in reply           # 위험이 낮은 순
    assert "자리가 12곳뿐이라 참고용" in reply


def test_risk_answer_prompt_hides_score_and_allows_ratio(api, gemini, monkeypatch):
    monkeypatch.setattr(llm, "RISK_ANSWERS", True)  # ANSWER_STYLE=risk
    monkeypatch.setitem(predictor.area_scores, ("전포1동", "카페", False), RISK_ROW)
    answer = "전포1동 카페는 업종 평균의 1.06배로 '높음' 등급이에요. 생활인구는 많은 편이에요."
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"), answer]
    body = chat(api, "전포1동 카페").json()
    prompt = gemini.calls[1]["contents"]
    assert '"ratio": 1.06' in prompt and '"grade": "높음"' in prompt and '"livePopLevel": "많음"' in prompt
    assert '"score"' not in prompt and "0.1184" not in prompt  # 호환용 점수·폐업 확률 값은 주지 않는다
    assert body["reply"] == answer


def test_old_score_table_still_answers_with_score(api, gemini):
    # 새 필드가 없는 예전 점수표(테스트 샘플)는 예전처럼 점수로 답한다
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"), *[RuntimeError("x")] * 6]
    body = chat(api, "전포1동 카페").json()
    assert body["reply"].startswith("전포1동 카페의 점수는 8.7점") and "ratio" not in body["prediction"]


def test_default_answers_keep_score_but_mark_reference(api, gemini, monkeypatch):
    # 기본(ANSWER_STYLE=score): 새 점수표라도 채팅 카드처럼 점수로 답하고, 자리 20곳 미만이면 참고용이라고 밝힌다
    monkeypatch.setitem(predictor.area_scores, ("전포1동", "카페", False), risk_row(sites=14, 참고용=True))
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"), *[RuntimeError("x")] * 6]
    reply = chat(api, "전포1동 카페").json()["reply"]
    assert reply.startswith("전포1동 카페의 점수는 13.0점") and "자리가 14곳뿐이라 참고용" in reply
    assert "배" not in reply


def test_default_answer_prompt_has_score_and_reference(api, gemini, monkeypatch):
    monkeypatch.setitem(predictor.area_scores, ("전포1동", "카페", False), risk_row(sites=14, 참고용=True))
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"), "좋아요."]
    chat(api, "전포1동 카페")
    prompt = gemini.calls[1]["contents"]
    assert '"score": 13.0' in prompt and '"reference": true' in prompt and '"ratio"' not in prompt
    assert "참고용" in prompt


# ---------- /explain 은 ANSWER_STYLE 과 상관없이 배수·등급 (조건 분석 카드가 배수·등급을 보여 줌) ----------

def test_explain_answers_with_ratio_even_in_default_style(api, gemini, monkeypatch):
    monkeypatch.setattr(llm, "RISK_ANSWERS", False)  # 기본 ANSWER_STYLE=score
    monkeypatch.setitem(predictor.area_scores, ("전포1동", "카페", False), RISK_ROW)
    answer = "전포1동 카페는 업종 평균의 1.06배로 '높음' 등급이에요."
    gemini.responses = [answer]
    body = api.post("/explain", json={"dong": "전포1동", "category": "카페"}).json()
    prompt = gemini.calls[0]["contents"]
    assert '"ratio": 1.06' in prompt and '"score"' not in prompt
    assert body["reply"] == answer


def test_explain_template_uses_ratio_in_default_style(api, monkeypatch):
    monkeypatch.setattr(llm, "RISK_ANSWERS", False)
    monkeypatch.setattr(llm, "client", None)
    monkeypatch.setitem(predictor.area_scores, ("전포1동", "카페", False), RISK_ROW)
    reply = api.post("/explain", json={"dong": "전포1동", "category": "카페"}).json()["reply"]
    assert reply.startswith("전포1동 카페: 1년 안 폐업 위험이 같은 업종 평균의 1.06배로 '높음' 등급이에요.")


def test_chat_keeps_score_while_explain_uses_ratio(api, gemini, monkeypatch):
    monkeypatch.setattr(llm, "RISK_ANSWERS", False)
    monkeypatch.setitem(predictor.area_scores, ("전포1동", "카페", False), RISK_ROW)
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페"), *[RuntimeError("x")] * 6]
    assert chat(api, "전포1동 카페").json()["reply"].startswith("전포1동 카페의 점수는 13.0점")


def test_legal_name_resolved_to_other_admin_dong_is_explained(api, gemini, monkeypatch):
    # '용두동'(법정동) → 행정동 용신동: 다른 동 이름으로 답하는 이유를 먼저 밝힌다
    monkeypatch.setitem(predictor.area_scores, ("서울 동대문구 용신동", "카페", False),
                        {**RISK_ROW, "구": "동대문구", "행정동": "용신동"})
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["용두동"], category="카페"), *[RuntimeError("x")] * 6]
    reply = chat(api, "용두동 카페").json()["reply"]
    assert reply.startswith("'용두동'은(는) 행정동 서울 동대문구 용신동에 속해 있어")


def test_same_name_admin_dong_has_no_extra_note(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["부산 전포1동"], category="카페"), *[RuntimeError("x")] * 6]
    assert chat(api, "부산 전포1동 카페").json()["reply"].startswith("전포1동 카페의 점수는")
