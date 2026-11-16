import llm
from llm import AnalyzedInput

PREDICT_KEYS = {"dong", "category", "score", "diffFromAvg", "positives", "negatives"}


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
        overloaded, overloaded, overloaded,
        "전포1동 카페는 8.7점이에요.",
    ]
    assert chat(api, "전포1동 카페").json()["reply"] == "전포1동 카페는 8.7점이에요."
    assert [c["model"] for c in gemini.calls] == ["fake-lite"] + ["fake-main"] * 3 + ["fake-lite"]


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
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["서면"], category="치킨집")]
    body = chat(api, "서면 치킨집").json()
    assert "부전1동" in body["reply"] and "부전2동" in body["reply"]
    assert "prediction" not in body


def test_district_asks_back(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["해운대"], category="카페")]
    assert "여러 동" in chat(api, "해운대 카페").json()["reply"]


def test_outside_busan(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["강남역"], category="카페")]
    assert "부산에서" in chat(api, "강남역 카페").json()["reply"]


def test_unsupported_category(api, gemini):
    gemini.responses = [AnalyzedInput(intent="predict", dongs=["전포1동"], category="한식")]
    assert "4개 업종" in chat(api, "전포1동 한식당").json()["reply"]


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
    assert api.post("/predict", json={"dong": "서면", "category": "카페"}).status_code == 422
    assert api.post("/predict", json={"dong": "전포1동", "category": "한식"}).status_code == 422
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
    # 조건 분석 페이지는 점수표의 업종을 전부 보여 준다. 채팅·/predict 는 4개 업종만
    gemini.responses = ["좋아요."]
    res = api.post("/explain", json={"dong": "전포1동", "category": "요리 주점"})
    assert res.status_code == 200
    assert res.json()["prediction"]["category"] == "요리 주점"  # 띄어쓰기가 지워지지 않는다
    assert api.post("/predict", json={"dong": "전포1동", "category": "요리 주점"}).status_code == 422


def test_explain_rejects_bad_input(api, gemini):
    assert api.post("/explain", json={"dong": "서면", "category": "카페"}).status_code == 422
    res = api.post("/explain", json={"dong": "전포1동", "category": "한식"})
    assert res.status_code == 422 and "점수표에 없는 업종" in res.json()["detail"]
    assert api.post("/explain", json={"dong": "남포동", "category": "카페"}).status_code == 404
    assert gemini.calls == []  # 입력이 틀리면 Gemini 를 부르지 않는다


def test_health(api):
    body = api.get("/health").json()
    assert body["status"] == "ok"
    assert body["scores"] == "v3-test"
