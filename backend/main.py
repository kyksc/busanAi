import os
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import auth
import llm
from llm import ChatMessage
from normalize import GU_CITIES, PLACES, SUPPORTED_CATEGORIES, label_dongs, normalize_category, resolve_dong
import predictor
from predictor import (COMMON_SENSE_DIRECTION, factor_level, load_area_scores,  # noqa: F401 (테스트에서 main.* 로 씀)
                       predict_survival, reads_against_common_sense)

from quick_parse import quick_analyze  # noqa: E402

QUICK_PARSE = True  # 간단한 질문은 Gemini 분석 생략 (테스트는 가짜 Gemini 응답 순서를 위해 끈다: tests/conftest.py)
MAX_COMPARE_DONGS = 3  # 사용자가 직접 나열한 동네는 3곳까지 ('대연동' 처럼 법정동을 펼친 행정동 수는 세지 않는다)

GREETING = ("안녕하세요! 저는 부산·서울 상권 분석 AI 'bizu'입니다. 분석하고 싶은 동네와 업종을 말씀해주세요! 😊\n"
            "(예: 서면 치킨집 어때?, 서울 역삼동 카페)")
# 점수는 도시마다 따로 매긴 순위라 부산 점수와 서울 점수는 직접 비교할 수 없다 (두 도시 동이 같이 나올 때 붙인다)
MIXED_CITY_NOTICE = "점수는 같은 도시 안에서 동끼리 비교한 순위라, 부산 점수와 서울 점수는 서로 직접 비교할 수 없어요."
MIXED_CITY_NOTICE_RISK = "폐업 위험 배수·등급은 각 도시의 같은 업종 평균을 기준으로 매겨서, 부산과 서울은 서로 직접 비교할 수 없어요."
# PRD 9장 브랜드 문구. LLM 이 아니라 서버가 고정 문구로 붙인다 (면책 문구는 프론트 결과 화면에 있음)
BRAND_NOTICE = (
    "개별 브랜드(특정 프랜차이즈 상호)별 차이는 예측하지 않아요. "
    "프랜차이즈 여부만 반영하며, 특정 브랜드의 생존 가능성은 평가하지 않습니다."
)

# ==========================================
# 1. FastAPI 서버 객체 생성 및 CORS 설정
# ==========================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    load_area_scores()
    yield

app = FastAPI(lifespan=lifespan)

# 배포 도메인은 .env 의 FRONTEND_ORIGINS 에 콤마로 구분해 추가한다
allowed_origins = os.getenv("FRONTEND_ORIGINS", "http://localhost:5173").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in allowed_origins if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==========================================
# 2. 요청/응답 스키마 — frontend/src/types/api.ts 와 맞춘다
# ==========================================
class ShapFactor(BaseModel):
    feature: str
    label: str
    value: float

class PredictResponse(BaseModel):
    dong: str           # 부산 '전포1동' / 서울 '서울 강남구 신사동' (서울은 같은 이름이 여러 구에 있어 도시·구를 붙인다)
    category: str
    city: str | None = None  # '부산' / '서울'. 프론트 지도·표시용 (점수표가 없을 때 더미 점수는 없음)
    score: float        # 예전 화면 호환용 동 순위 0~100 (높을수록 안전). 답변은 아래 배수·등급으로 한다
    diffFromAvg: float   # score − 같은 도시·업종 동 평균 score (호환용)
    positives: list[ShapFactor]
    negatives: list[ShapFactor]
    # 새 점수 공식 (model/t_bc3h_all, 2026-11-26). 예전 점수표면 없음
    closureRisk: float | None = None   # 1년 안 폐업 위험 (0~1). 자리가 적으면 업종 평균 쪽으로 당긴 값
    industryAvg: float | None = None   # 같은 도시·업종 평균 폐업 위험
    ratio: float | None = None         # closureRisk ÷ industryAvg. 1보다 작으면 업종 평균보다 덜 위험
    grade: str | None = None           # 폐업 위험 등급: 매우 낮음 / 낮음 / 보통 / 높음 / 매우 높음
    sites: int | None = None           # 점수를 낸 같은 업종 자리 수
    reference: bool | None = None      # 자리 20곳 미만 → 참고용
    livePop: int | None = None         # 생활인구 일평균 (2024, 점수에는 안 섞음)
    livePopLevel: str | None = None    # 생활인구 수준: 많음 / 보통 / 적음
    # 별칭으로 물었을 때만: 지도를 맞출 범위 [[ [위도, 경도], ... ], ...] (골목 구역 또는 연결된 행정동 경계). 일반 동 검색은 없음
    outline: list[list[list[float]]] | None = None

class PredictRequest(BaseModel):
    dong: str
    category: str
    franchise: bool = False  # PRD F1: 프랜차이즈 여부 (기본 개인 가게)
    # 조건 분석 페이지처럼 도시·구를 이미 아는 경우. 서울은 같은 동 이름이 여러 구에 있어 (신사동) 구까지 주면 되묻지 않는다.
    # dong 에 '서울 강남구 신사동' 처럼 붙여 보내도 같다
    city: Literal["부산", "서울"] | None = None
    gu: str | None = None

    def place_query(self):
        prefix = [w for w in (self.city, self.gu) if w and w not in self.dong.split()]
        return " ".join([*prefix, self.dong])

class ExplainResponse(BaseModel):
    prediction: PredictResponse  # /predict 와 같은 점수·요인
    reply: str                   # 점수 설명 문장 (Gemini, 안 되면 템플릿)

class ChatRequest(BaseModel):
    message: str
    history: list[ChatMessage] = []  # 프론트가 보내는 최근 3턴 (서버에서도 3턴만 사용)

class ChatResponse(BaseModel):
    intent: Literal["predict", "compare", "fact_query", "policy", "chitchat"]
    reply: str
    prediction: PredictResponse | None = None        # 동 1곳을 분석했을 때만 (프론트가 결과 카드로 표시)
    comparison: list[PredictResponse] | None = None  # 동 2곳 이상일 때 점수가 있는 동 전부 (프론트가 동마다 결과 카드로 표시)
    noDataDongs: list[str] | None = None             # 동 2곳 이상일 때 점수가 없는 동 (같은 업종 자리 5곳 미만, '데이터 부족')

# ==========================================
# 3. 슬롯 검증 → 되묻기 문구
# ==========================================
def dong_question(result):
    """동 확정에 실패했을 때 되묻는 문구. 확정됐으면 None.
    legal_group('대연동')은 /chat 에서는 전부 분석하지만, 동 하나만 돌려주는 /predict 에서는 되묻는다."""
    if result.status in ("ambiguous", "legal_group"):
        labels = ", ".join(label_dongs(result.candidates))
        if result.alias and result.status == "ambiguous" and result.city is None:  # '시청역' → 서울 시청역 / 부산 시청역
            return f"'{result.query}'은(는) 부산과 서울에 모두 있어요: {labels}. 어느 도시인지 알려주세요! (예: 부산 {result.query})"
        if result.alias:
            return f"'{result.query}'은(는) {labels}에 걸쳐 있어요. 어느 동을 분석해드릴까요?"
        if result.status == "ambiguous":  # 구·도시가 다른 같은 이름 ('신사동', '중앙동', '송정동')
            return f"'{result.query}'은(는) 여러 곳에 있어요: {labels}. 어느 동을 분석해드릴까요?"
        return f"'{result.query}'은(는) {labels}(으)로 나뉘어 있어요. 어느 동을 분석해드릴까요?"
    if result.status == "district":
        if result.city is None and result.gu:  # '중구' 처럼 두 도시에 다 있는 구
            cities = "·".join(sorted(GU_CITIES[result.gu]))
            return f"'{result.query}'은(는) {cities}에 모두 있어요. 도시와 동 이름으로 알려주세요! (예: 부산 {result.gu} ○○동, 서울 {result.gu} ○○동)"
        examples = ", ".join(PLACES[p]["name"] for p in result.candidates[:3])  # 도시·구는 이미 말했으니 동 이름만
        where = f"'{result.query}'({result.area_label})" if result.area_label not in result.query else f"'{result.query}'"
        return f"{where}에는 여러 동이 있어요. 분석할 동 이름으로 알려주세요! (예: {examples})"
    if result.status == "not_found":
        return f"'{result.query}' 동을 찾지 못했어요. 현재는 부산과 서울 지역만 분석할 수 있어요. 동 이름을 다시 확인해주세요."
    return None

SIMILAR_GAP = 5  # 구역 점수와 동 점수 차이가 이보다 작으면 '비슷' 으로 보고 이유를 붙이지 않는다
# 구·동 단위 피처는 구역과 그 동이 같은 값이라 '왜 동과 다른지' 의 이유가 될 수 없다 → 이유에서 뺀다
# (남는 건 반경 300m 가게 수·밀도, 역, 건물, 병의원처럼 자리마다 다른 피처)
AREA_WIDE_FEATURES = {"구", "동총인구", "20대비율", "30-40대비율", "1인가구비율", "세대당인구", "동점포증감률", "업종점포증감률"}

def local_reasons(factors: list[dict], k: int = 2):
    labels = [f["label"] for f in factors
              if f["feature"].rstrip("_") not in AREA_WIDE_FEATURES and not f["feature"].startswith(("factor_", "건물_"))
              and not reads_against_common_sense(f)]  # 건물 크기·연식 등은 골목과 동의 차이를 설명하는 이유로 약하다 (사용자 결정)
    return labels[:k]

def area_vs_dong_note(area_pred: dict, dongs: list[str], franchise: bool):
    """구역 점수가 소속 동 점수와 다를 때 이유 한 문장. 근거는 구역 점수표의 실제 요인 문장만 쓴다 (지어내지 않음).
    낮으면 구역의 감점 요인, 높으면 가점 요인 중 자리마다 다르고 상식과 반대로 읽히지 않는 요인 상위 2개.
    동 점수가 없거나, 차이가 작거나, 남는 요인이 없으면 None (이유 없이 '낮아요' 만 말하지 않는다)."""
    area, category, score = area_pred["dong"], area_pred["category"], area_pred["score"]
    dong_scores = [(d, p["score"]) for d in dongs if (p := predict_survival(d, category, franchise))]
    lower = [(d, s) for d, s in dong_scores if s - score >= SIMILAR_GAP]   # 구역이 더 낮은 동
    higher = [(d, s) for d, s in dong_scores if score - s >= SIMILAR_GAP]  # 구역이 더 높은 동
    if not lower and not higher:
        return None
    named = lambda pairs: "·".join(f"{d}({s}점)" for d, s in pairs)
    parts, reasons = [], []
    if higher:
        parts.append(f"{named(higher)}보다 높고" if lower else f"{named(higher)} 전체보다 높아요.")
        if labels := local_reasons(area_pred["positives"]):
            reasons.append("점수를 올린 요인: " + ", ".join(labels))
    if lower:
        parts.append(f"{named(lower)}보다 낮아요." if higher else f"{named(lower)} 전체보다 낮아요.")
        if labels := local_reasons(area_pred["negatives"]):
            reasons.append("점수를 낮춘 요인: " + ", ".join(labels))
    if not reasons:
        return None
    return f"{area} {category} 점수({score}점)는 {' '.join(parts)} 구역 안 {'; '.join(reasons)}."

def compare_needs_more(intent, raw_dongs, dongs):
    if len(raw_dongs) == 1:
        return ChatResponse(intent=intent, reply=f"'{raw_dongs[0]}'와(과) 비교할 동네를 하나 더 알려주세요!")
    return ChatResponse(intent=intent, reply=f"말씀하신 곳이 모두 {dongs[0]}(으)로 확인돼요. 비교할 다른 동네를 알려주세요!")

def service_categories():
    """채팅·/predict·/explain 이 받는 업종 = 점수표 업종(T_bc3h_seoul 38개). 점수표가 없거나 작은 테스트 표여도 기존 4업종은 받는다"""
    return predictor.table_categories() | set(SUPPORTED_CATEGORIES)

CATEGORY_EXAMPLES = "카페, 치킨, 편의점, 미용실, 백반/한정식, 요리 주점, 김밥/만두/분식"

def unsupported_category_reply(category: str):
    return (f"죄송해요, '{category}'은(는) 아직 분석할 수 없어요. 지금은 {len(service_categories())}개 업종"
            f"({CATEGORY_EXAMPLES} 등)을 분석할 수 있어요.")

def no_data_reply(dong: str, category: str):
    return f"{dong}에는 {category} 자리가 너무 적어서(5곳 미만) 점수를 매기기 어려워요. 가까운 다른 동이나 다른 업종으로 알려주세요."

def all_no_data_reply(dongs: list[str], category: str):
    if len(dongs) == 1:
        return no_data_reply(dongs[0], category)
    return f"{', '.join(dongs)} 모두 {category} 자리가 너무 적어서(5곳 미만) 점수를 매기기 어려워요. 가까운 다른 동이나 다른 업종으로 알려주세요."

def risk_line(p: dict):
    # '전포1동 카페: 1년 안 폐업 위험이 같은 업종 평균의 1.08배로 보통 등급이에요. (자리 12곳뿐이라 참고용)'
    note = f" 자리가 {p['sites']}곳뿐이라 참고용으로 봐 주세요." if p.get("reference") else ""
    return f"{p['dong']} {p['category']}: 1년 안 폐업 위험이 같은 업종 평균의 {p['ratio']}배로 '{p['grade']}' 등급이에요.{note}"

def risk_template_answer(predictions: list[dict], missing: str):
    """새 점수 공식(배수·등급)으로 쓰는 기본 답변. 동마다 한 줄, 여러 동이면 위험이 낮은 순서도 밝힌다 (도시가 섞이면 도시별로)."""
    lines = "\n".join(risk_line(p) for p in predictions)
    if len(predictions) == 1:
        return lines + missing
    by_city = {}
    for p in predictions:
        by_city.setdefault(p.get("city", "부산"), []).append(p)
    order = []
    for city, ps in by_city.items():
        ranked = sorted(ps, key=lambda p: p["ratio"])
        prefix = f"{city}: " if len(by_city) > 1 else ""
        order.append(prefix + " < ".join(f"{p['dong']}({p['ratio']}배)" for p in ranked))
    head = (f"{predictions[0]['category']} 폐업 위험 (같은 업종 평균 대비 배수, 낮을수록 덜 위험"
            f"{', 도시마다 자기 도시 평균 대비' if len(by_city) > 1 else ''}): {' / '.join(order)}.")
    return f"{head}{missing}\n\n{lines}"

def template_answer(predictions: list[dict], no_data: list[str] = (), force_risk: bool = False):
    # Gemini 답변 생성이 불가할 때 쓰는 기본 답변. 도구 결과 숫자만 사용하고, 동 개수와 상관없이 전부 나열한다
    missing = f" 데이터 부족(자리 5곳 미만): {', '.join(no_data)}." if no_data else ""
    if llm.uses_risk_answers(predictions, force_risk):  # ANSWER_STYLE=risk 이거나 /explain 일 때 배수·등급 (기본은 점수, 채팅 카드와 같게)
        return risk_template_answer(predictions, missing)

    def one(p):  # 동 1곳 답변과 같은 문장 — 여러 동이면 동마다 이 문장을 한 줄씩 붙인다
        diff = p["diffFromAvg"]
        vs = "와 비슷합니다" if abs(diff) < 1 else f"보다 {abs(diff)}점 {'높습니다' if diff > 0 else '낮습니다'}"
        note = f" 다만 자리가 {p['sites']}곳뿐이라 참고용으로 봐 주세요." if p.get("reference") else ""
        return f"{p['dong']} {p['category']}의 점수는 {p['score']}점으로, 같은 업종 동네 평균{vs}.{note}"

    if len(predictions) == 1:
        return one(predictions[0]) + missing
    details = "\n\n" + "\n".join(one(p) for p in predictions)
    cities = list(dict.fromkeys(p.get("city", "부산") for p in predictions))
    if len(cities) > 1:  # 부산·서울이 섞이면 도시별로 따로 순위 (도시끼리는 비교할 수 없는 점수)
        parts = []
        for city in cities:
            ranked = sorted((p for p in predictions if p.get("city", "부산") == city), key=lambda p: -p["score"])
            parts.append(f"{city} " + ", ".join(f"{p['dong']} {p['score']}점" for p in ranked))
        return f"{predictions[0]['category']} 점수 (도시마다 따로 매긴 순위): {' / '.join(parts)}.{missing}{details}"
    ranked = sorted(predictions, key=lambda p: -p["score"])
    scores = ", ".join(f"{p['dong']} {p['score']}점" for p in ranked)
    return f"{ranked[0]['category']} 기준 비교 결과: {scores}. {ranked[0]['dong']}의 점수가 가장 높습니다.{missing}{details}"

# ==========================================
# 4. API 엔드포인트
# ==========================================
@app.get("/health")
def health():
    return {
        "status": "ok",
        "llm": llm.is_ready(),
        "scores": predictor.model_version,  # None 이면 점수표 없음 → 더미 점수
        "seoul": predictor.seoul_loaded,     # 서울 점수표를 읽었는지 (False 면 서울 동은 데이터 부족으로 답함)
        "auth": auth.is_enabled(),           # False 면 로그인 없이 누구나 호출 가능 (로컬 개발용)
    }

def checked_prediction(request: PredictRequest):
    """동·업종을 확정해 점수를 찾는다. 모호하거나 지원하지 않으면 422, 그 동에 자리가 적으면 404."""
    categories = service_categories()
    category = normalize_category(request.category, categories)  # '요리주점'·'고깃집' → 점수표 이름
    if category not in categories:
        raise HTTPException(status_code=422, detail=unsupported_category_reply(request.category))
    result = resolve_dong(request.place_query())
    area = predictor.alias_area(result.alias_key) if result else None
    if area and (prediction := predictor.predict_alias(area, category, request.franchise)):
        return {**prediction, "outline": predictor.area_outline(area)}  # '해리단길' → 해리단길 구역 점수 (자리가 적으면 아래 동 기준)
    if result is None or result.status != "ok":
        detail = dong_question(result) if result else "동 이름을 입력해주세요."
        raise HTTPException(status_code=422, detail=detail)
    prediction = predict_survival(result.dong, category, request.franchise)
    if prediction is None:
        raise HTTPException(status_code=404, detail=no_data_reply(result.dong, category))
    if result.alias:  # '남포' 처럼 별칭으로 물었으면 그 동 경계(골목 구역이 있으면 구역)에 지도를 맞춘다
        prediction = {**prediction, "outline": predictor.area_outline(area) if area else predictor.dong_outline([result.dong])}
    return prediction

# /predict · /explain · /chat 은 로그인한 사용자만 (Authorization: Bearer <Supabase access_token>). 없거나 틀리면 401
@app.post("/predict", response_model=PredictResponse, response_model_exclude_none=True, dependencies=[Depends(auth.require_user)])
def predict(request: PredictRequest):
    return checked_prediction(request)

# 조건 분석 페이지(/simulator)용. 고른 조건을 그대로 받으므로 질문 해석(Flash-Lite)을 건너뛰고 답변 모델만 부른다.
# 그 페이지가 점수표의 업종 전부(38개)를 보여 주므로 4개로 막지 않는다. Gemini 가 안 되면 503 대신 템플릿 답변
# 조건 분석 카드가 배수·등급을 보여 주므로 답변도 ANSWER_STYLE 과 상관없이 배수·등급으로 한다 (점수표에 배수가 없으면 점수로)
@app.post("/explain", response_model=ExplainResponse, response_model_exclude_none=True, dependencies=[Depends(auth.require_user)])
def explain(request: PredictRequest):
    prediction = checked_prediction(request)
    shop = "프랜차이즈" if request.franchise else "개인"
    question = f"{prediction['dong']} {shop} {prediction['category']} 창업 전망을 알려 주세요."
    reply = (llm.generate_answer(question, [prediction], request.franchise, force_risk=True)
             or template_answer([prediction], force_risk=True))
    return ExplainResponse(prediction=prediction, reply=reply)

# Gemini 호출이 동기 함수라서 async 가 아닌 def 로 둔다 (FastAPI 가 스레드풀에서 실행 → 이벤트 루프 블로킹 방지)
@app.post("/chat", response_model=ChatResponse, response_model_exclude_none=True, dependencies=[Depends(auth.require_user)])
def chat_with_ai(request: ChatRequest):
    if not llm.is_ready():
        raise HTTPException(status_code=503, detail="AI 서버 설정이 완료되지 않았습니다. (.env 확인 필요)")

    # 간단한 질문('전포1동 카페 어때?')은 Gemini 분석 없이 바로 푼다 → 호출 1번 줄어 1~6초 빨라지고 무료 한도도 덜 씀 (quick_parse.py)
    analyzed = ((QUICK_PARSE and quick_analyze(request.message, request.history, service_categories()))
                or llm.analyze_user_input(request.message, request.history, sorted(service_categories())))
    if analyzed is None:
        raise HTTPException(status_code=503, detail="AI 분석 서버가 일시적으로 응답하지 않습니다. 잠시 후 다시 시도해주세요.")

    intent = analyzed.intent
    category = normalize_category(analyzed.category, service_categories())
    print(f"🧐 [AI 분석] {intent} | 원본({analyzed.dongs} {analyzed.category}) ➡️ 업종({category}) 프랜차이즈({analyzed.franchise})")

    if intent == "chitchat":
        return ChatResponse(intent=intent, reply=GREETING)
    if intent == "fact_query":
        # TODO: F4 Text-to-SQL (/query) — Supabase 적재 후 연결 (docs/data/supabase_schema.sql)
        return ChatResponse(intent=intent, reply="점포 수·폐업률 같은 통계 질문 기능은 준비 중이에요. 지금은 동네와 업종을 알려주시면 점수를 분석해드릴 수 있어요!")
    if intent == "policy":
        # F5 RAG 정책검색은 P3 (PRD 5장)
        return ChatResponse(intent=intent, reply="창업 지원 정책 안내 기능은 준비 중이에요. 지금은 동네와 업종을 알려주시면 점수를 분석해드릴 수 있어요!")

    # predict / compare — 동 개수로 최종 판단
    raw_dongs = [d for d in analyzed.dongs if d and d.strip()]
    if len(raw_dongs) >= 2:
        intent = "compare"

    if not raw_dongs and not category:
        return ChatResponse(intent=intent, reply="어느 동네의 어떤 업종을 분석해드릴까요? (예: 전포1동 카페)")
    if category and category not in service_categories():
        return ChatResponse(intent=intent, reply=unsupported_category_reply(category))
    if not raw_dongs:
        return ChatResponse(intent=intent, reply=f"'{category}' 창업을 생각하시는군요! 어느 동네를 분석해드릴까요?")

    notes = []
    if len(raw_dongs) > MAX_COMPARE_DONGS:
        notes.append(f"비교는 최대 {MAX_COMPARE_DONGS}곳까지 가능해서 앞의 {MAX_COMPARE_DONGS}곳만 분석했어요.")
        raw_dongs = raw_dongs[:MAX_COMPARE_DONGS]

    resolved = []
    for raw in raw_dongs:
        result = resolve_dong(raw)
        if not result.dongs:  # 구가 다른 동명이동('송정동')·구 이름·부산 밖 → 되묻기
            return ChatResponse(intent=intent, reply=dong_question(result))
        resolved.append(result)
    dongs = list(dict.fromkeys(d for r in resolved for d in r.dongs))

    if not category:
        if intent == "compare" and len(dongs) < 2 and not any(predictor.alias_area(r.alias_key) for r in resolved):
            return compare_needs_more(intent, raw_dongs, dongs)
        return ChatResponse(intent=intent, reply=f"'{', '.join(raw_dongs)}'의 어떤 업종 상권을 분석해드릴까요? (예: {CATEGORY_EXAMPLES})")

    # 분석 대상 = 별칭 구역(구역 점수가 있을 때) 또는 행정동. 말한 순서대로, 겹치면 한 번만
    targets, groups = [], []  # targets: ("area" | "dong", 이름)
    outlines = {}  # 별칭에서 온 대상 → 지도 외곽선 (결과 화면 지도를 그 범위에 맞춘다)
    for result in resolved:
        area = predictor.alias_area(result.alias_key) if result.alias else None
        if area and predictor.predict_alias(area, category, analyzed.franchise):
            outlines[("area", area)] = predictor.area_outline(area)
            # '해리단길' → 우1동 전체가 아니라 해리단길 구역 안 가게 자리만으로 매긴 점수
            groups.append(f"'{result.query}'은(는) {area} 구역 안 {category} 자리 {predictor.alias_sites(area, category)}곳으로 분석했어요.")
            if note := area_vs_dong_note(predictor.predict_alias(area, category, analyzed.franchise), result.dongs, analyzed.franchise):
                groups.append(note)  # 골목 점수가 동 전체와 왜 다른지 (구역 요인 근거)
            targets.append(("area", area))
            continue
        if area and predictor.alias_sites(area, category) < predictor.alias_min_sites:  # 구역은 있지만 그 업종 자리가 적다 → 동 점수로 대신
            groups.append(f"'{result.query}' 구역 안 {category} 자리는 {predictor.alias_sites(area, category)}곳뿐이라 표본이 적어 "
                          f"{', '.join(result.dongs)} 점수로 답합니다.")
        elif result.alias:  # 구역 점수 대상이 아닌 지명 별칭 ('서면' → 부전1·2동) — 점수는 행정동 단위라 기준 동을 밝힌다
            where = f"{result.dongs[0]} 기준으로" if len(result.dongs) == 1 else f"행정동 {len(result.dongs)}곳({', '.join(result.dongs)})에 걸쳐 있어 모두"
            groups.append(f"'{result.query}'은(는) {where} 분석했어요.")
        elif result.status == "legal_group":  # '대연동' → 소속 행정동 전부 (상위 몇 개만 고르지 않는다)
            groups.append(f"'{result.query}'은(는) 행정동 {len(result.dongs)}곳({', '.join(result.dongs)})으로 나뉘어 있어 모두 분석했어요.")
        elif result.status == "ok" and PLACES.get(result.dong, {}).get("name") not in result.query.replace(" ", ""):
            # 법정동 이름으로 물었는데 이름이 다른 행정동 하나로 풀린 경우 ('용두동' → 용신동) — 다른 동을 답하는 것처럼 보이지 않게
            groups.append(f"'{result.query}'은(는) 행정동 {result.dong}에 속해 있어 {result.dong} 기준으로 분석했어요.")
        targets += [("dong", d) for d in result.dongs]
        if result.alias:  # '남포' → 남포동 경계. 골목 구역이 있는데 자리가 부족해 동 점수로 답할 때도 지도는 구역 범위
            for d in result.dongs:     # ('흰여울마을' 편의점 → 점수는 영선2동, 지도는 흰여울문화마을 구역)
                use_area = area and len(result.dongs) == 1
                outlines.setdefault(("dong", d), predictor.area_outline(area) if use_area else predictor.dong_outline([d]))
    targets = list(dict.fromkeys(targets))
    dongs = [name for _, name in targets]  # 답변·데이터 부족 목록에 쓰는 이름 (구역 이름 포함)

    if intent == "compare" and len(targets) < 2:
        return compare_needs_more(intent, raw_dongs, dongs)
    if len(targets) >= 2:
        intent = "compare"

    # 점수가 없는 동(같은 업종 자리 5곳 미만)은 빼지 않고 '데이터 부족'으로 따로 모은다. 나머지 동은 정상으로 답한다
    predictions, no_data = [], []
    for kind, name in targets:
        if kind == "area":
            prediction = predictor.predict_alias(name, category, analyzed.franchise)
        else:
            prediction = predict_survival(name, category, analyzed.franchise)
        if prediction is None:
            no_data.append(name)
        else:
            if outlines.get((kind, name)):
                prediction = {**prediction, "outline": outlines[(kind, name)]}
            predictions.append(prediction)

    many = len(dongs) >= 2
    if not predictions:
        reply = "\n\n".join([*groups, all_no_data_reply(dongs, category)])  # '해리단길' 처럼 물었으면 어느 동 기준인지 먼저 밝힌다
        return ChatResponse(intent=intent, reply=reply, noDataDongs=no_data if many else None)

    answer = (llm.generate_answer(request.message, predictions, analyzed.franchise, no_data)
              or template_answer(predictions, no_data))
    if len({p.get("city", "부산") for p in predictions}) > 1:
        notes.append(MIXED_CITY_NOTICE_RISK if llm.uses_risk_answers(predictions) else MIXED_CITY_NOTICE)
    if analyzed.mentions_brand:
        notes.append(BRAND_NOTICE)
    reply = "\n\n".join([*groups, answer, *notes])

    if many:
        return ChatResponse(intent=intent, reply=reply, comparison=predictions, noDataDongs=no_data)
    return ChatResponse(intent=intent, reply=reply, prediction=predictions[0])
