"""간단한 질문은 Gemini 없이 바로 푼다 ('전포1동 카페 어때?', '강남역 치킨집', '전포1동이랑 부전2동 카페 비교').

왜: /chat 시간은 거의 전부 Gemini 두 번(질문 분석 + 답변)이다. 2026-12-07 측정: 질문 분석(Flash-Lite)만 1.3~6.5초,
무료 등급은 분당 호출 수가 적어 한 사람이 연달아 물어도 429 가 난다. 분석을 건너뛰면 호출이 1번으로 줄어 빠르고 한도도 덜 쓴다.

틀리게 푸는 것보다 Gemini 로 넘기는 게 낫다 → 아주 좁게만 받는다:
  - 메시지의 모든 낱말이 [동 이름 / 업종 / 정해 둔 말(어때·차리면·비교 …)] 중 하나일 때만
  - 동 1곳 이상 + 업종 1개 정확히. 숫자·'몇 개'·'폐업률' 같은 통계 질문, 프랜차이즈·브랜드, 모르는 낱말이 하나라도 있으면 None
  - 이전 대화가 있어도 동·업종을 다 말한 질문은 그 자체로 풀린다 ('hi' 다음 '서울 역삼동 카페'). 다만 사용자가 앞에서
    프랜차이즈·브랜드를 말했으면 그 뜻이 이어지므로 Gemini 로 (2026-12-08 배포 후: 인사 한 번 뒤 질문이 Gemini 분석 8초 초과로 503)
돌려주는 값은 llm.AnalyzedInput 과 같아서 /chat 의 나머지 흐름은 그대로다.
"""
import re

from llm import AnalyzedInput
from normalize import normalize_category, resolve_dong

# 분석 결과에 영향이 없는 말 (창업·전망을 묻는 말, 조사·어미). 이 밖의 낱말이 있으면 Gemini 로 넘긴다
PREDICT_WORDS = {
    "어때", "어때요", "어떄", "어떨까", "어떨까요", "어떤가요", "어떻게", "괜찮아", "괜찮을까", "괜찮을까요", "괜찮나요",
    "차리면", "차리려고", "차리고", "차릴까", "내면", "내려고", "열면", "하면", "할까", "할까요", "하려는데",
    "창업", "창업은", "창업하면", "전망", "전망은", "분석", "분석해줘", "분석해", "분석좀", "좀", "알려줘", "알려주세요",
    "봐줘", "점수", "점수는", "위험", "위험도", "어떤지", "싶어", "싶어요", "하고", "해줘", "해", "근처", "근처에", "앞", "앞에",
}
COMPARE_WORDS = {"비교", "비교해줘", "비교해", "비교해주세요", "vs", "중에", "중", "어디가", "나아", "나아요", "나을까", "좋을까", "어디"}
# 동 이름 뒤에 붙는 조사 ('전포1동이랑', '서면에') — 떼어 봐서 동으로 풀리면 동으로 본다
PARTICLES = ("이랑", "랑", "하고", "에서", "와", "과", "에", "은", "는", "이", "가", "을", "를", "도")
PLACE_PREFIXES = {"서울", "부산", "서울시", "부산시", "서울특별시", "부산광역시"}
# 하나라도 있으면 Gemini 로 (통계 질문·프랜차이즈·브랜드·정책 등은 분석이 필요)
#   '한식'·'술집'·'고깃집'·'양식' 처럼 여러 업종을 묶은 말도 Gemini 가 목록에서 고르게 둔다
BLOCK = re.compile(r"\d+\s*(개|곳|명|%|년|월)|몇|개수|폐업률|순위|제일|가장|얼마|평균|프랜차이즈|가맹|브랜드|지원|대출|정책|안녕|고마"
                   r"|한식|술집|고깃집|고기집|양식|주점|음식점|식당|가게")
# 이전 사용자 말에 있으면 다음 질문에도 이어지는 조건 ('프랜차이즈로 할 거예요' → '서면 카페는?')
CARRY_OVER = re.compile(r"프랜차이즈|가맹|브랜드|체인")


def _words(message: str):
    text = re.sub(r"[?!.,~…·]+", " ", message)
    return [w for w in text.split() if w]


def _resolves(text: str):
    result = resolve_dong(text)
    return result is not None and result.status not in ("not_found", "district")

def _as_dong(word: str):
    if _resolves(word):
        return word
    # 조사를 뗀 말은 동·읍·면·역으로 끝나거나 별칭일 때만 ('전포1동이랑' → 전포1동, '서면에' → 서면).
    # '대학가' → '대학' 처럼 떼고 나서 '대학동' 으로 풀리는 우연은 받지 않는다 (2026-12-07 평가 #12)
    for p in PARTICLES:
        cand = word[: -len(p)]
        if word.endswith(p) and len(cand) >= 2 and (cand.endswith(("동", "읍", "면", "역")) or _is_alias(cand)) and _resolves(cand):
            return cand
    return None

def _is_alias(text: str):
    from normalize import DONG_ALIASES
    return text.replace("·", "").upper() in DONG_ALIASES


def quick_analyze(message: str, history: list, categories) -> AnalyzedInput | None:
    """Gemini 없이 풀 수 있으면 AnalyzedInput, 아니면 None (→ llm.analyze_user_input)."""
    if _history_carries_over(history) or len(message) > 40 or BLOCK.search(message):
        return None
    dongs, category, compare = [], None, False
    words = _words(message)
    prefixes = PLACE_PREFIXES | _gu_words()
    i = 0
    while i < len(words):
        w = words[i]
        # '서울 강남구 신사동'·'강남구 신사동' 처럼 도시·구가 앞에 붙은 동: 세 낱말, 두 낱말 순서로 이어 붙여 먼저 본다
        if w in prefixes:
            joined = None
            for n in (3, 2):
                if i + n <= len(words) and (dong := _as_dong(" ".join(words[i:i + n]))):
                    joined = (dong, n)
                    break
            if joined is None:
                return None  # '해운대구' 만 말함 등 → Gemini
            dongs.append(joined[0])
            i += joined[1]
            continue
        lw = w.lower()
        if lw in PREDICT_WORDS:
            pass
        elif lw in COMPARE_WORDS:
            compare = True
        elif (cat := normalize_category(w, categories)) in categories:
            if category and category != cat:
                return None  # 업종이 두 개 → 분석 필요
            category = cat
        elif (dong := _as_dong(w)) is not None:
            dongs.append(dong)
        else:
            return None  # 모르는 낱말 → Gemini
        i += 1
    if not dongs or not category:
        return None
    intent = "compare" if compare or len(dongs) >= 2 else "predict"
    return AnalyzedInput(intent=intent, dongs=dongs, category=category)


def _history_carries_over(history: list):
    """이전 사용자 말 중 다음 질문에 이어지는 조건(프랜차이즈·브랜드)이 있으면 True. 이력은 ChatMessage 또는 dict."""
    for m in history or []:
        role = getattr(m, "role", None) or (m.get("role") if isinstance(m, dict) else None)
        content = getattr(m, "content", None) or (m.get("content") if isinstance(m, dict) else "") or ""
        if role == "user" and CARRY_OVER.search(content):
            return True
    return False


def _gu_words():
    from normalize import GU_CITIES
    return set(GU_CITIES)
