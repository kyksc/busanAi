import pytest

from quick_parse import quick_analyze

CATEGORIES = {"카페", "편의점", "미용실", "치킨", "요리 주점", "백반/한정식"}


@pytest.mark.parametrize("message, intent, dongs, category", [
    ("전포1동 카페 어때?", "predict", ["전포1동"], "카페"),
    ("서면 치킨집 차리면 괜찮을까", "predict", ["서면"], "치킨"),
    ("전포동에 카페 차리면 괜찮을까?", "predict", ["전포동"], "카페"),           # 조사 '에'
    ("전포1동이랑 부전2동 카페 비교해줘", "compare", ["전포1동", "부전2동"], "카페"),  # 조사 '이랑'
    ("강남역 카페", "predict", ["강남역"], "카페"),
    ("서울 강남구 신사동 카페", "predict", ["서울 강남구 신사동"], "카페"),       # 도시·구가 붙은 동
    ("동래구 온천동 치킨 어때", "predict", ["동래구 온천동"], "치킨"),
    ("센텀 헤어샵 괜찮아?", "predict", ["센텀"], "미용실"),                     # 별칭·일상어
])
def test_simple_questions_skip_gemini(message, intent, dongs, category):
    q = quick_analyze(message, [], CATEGORIES)
    assert (q.intent, q.dongs, q.category, q.franchise, q.mentions_brand) == (intent, dongs, category, False, False)


@pytest.mark.parametrize("message", [
    "전포동 카페 몇 개야?",            # 통계 질문
    "전포1동 스타벅스 어때",           # 모르는 낱말(브랜드)
    "프랜차이즈 카페 전포1동",         # 프랜차이즈
    "카페 하고 싶어",                  # 동 없음
    "전포1동 어때?",                   # 업종 없음
    "해운대 카페",                     # 구 이름만 → 되묻기는 Gemini 경로로
    "장전동 대학가 앞에 카페 차리고 싶어요",  # '대학가' → '대학동' 으로 우연히 풀리면 안 됨
    "전포동 한식당 어때",              # 여러 업종을 묶은 말
    "전포1동 카페 편의점 어때",        # 업종 두 개
    "안녕",
])
def test_unclear_questions_go_to_gemini(message):
    assert quick_analyze(message, [], CATEGORIES) is None


def test_full_question_after_chat_skips_gemini():
    # 인사 뒤에 동·업종을 다 말한 질문은 이전 대화와 상관없이 풀린다 (2026-12-08 배포 후 503 사례)
    history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "안녕하세요! 저는 bizu 입니다."}]
    result = quick_analyze("서울 역삼동 카페", history, CATEGORIES)
    assert result is not None and result.intent == "predict" and result.category == "카페"


def test_follow_up_without_dong_or_category_goes_to_gemini():
    history = [{"role": "user", "content": "서면 치킨"}]
    assert quick_analyze("부전2동은?", history, CATEGORIES) is None
    assert quick_analyze("카페는?", history, CATEGORIES) is None


@pytest.mark.parametrize("earlier", ["프랜차이즈로 차릴 거예요", "가맹점으로 할까 해요", "브랜드 카페 생각 중"])
def test_franchise_said_earlier_goes_to_gemini(earlier):
    # 앞에서 말한 프랜차이즈 조건이 이어져야 하므로 개인 가게로 바로 풀지 않는다
    history = [{"role": "user", "content": earlier}, {"role": "assistant", "content": "어느 동네인가요?"}]
    assert quick_analyze("전포1동 카페", history, CATEGORIES) is None


def test_history_as_chat_messages():
    from llm import ChatMessage
    assert quick_analyze("전포1동 카페", [ChatMessage(role="user", content="hi")], CATEGORIES) is not None
    assert quick_analyze("전포1동 카페", [ChatMessage(role="user", content="프랜차이즈")], CATEGORIES) is None


def test_chat_with_quick_parse_calls_gemini_once(api, gemini, monkeypatch):
    import main
    monkeypatch.setattr(main, "QUICK_PARSE", True)
    gemini.responses = ["전포1동 카페는 8.7점이에요."]
    body = api.post("/chat", json={"message": "전포1동 카페 어때?"}).json()
    assert body["reply"] == "전포1동 카페는 8.7점이에요." and body["prediction"]["score"] == 8.7
    assert [c["model"] for c in gemini.calls] == ["fake-main"]  # 분석(Flash-Lite) 없이 답변 1번
