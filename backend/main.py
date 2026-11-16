import os
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import auth
import llm
from llm import ChatMessage
from normalize import SUPPORTED_CATEGORIES, label_dongs, normalize_category, resolve_dong
import predictor
from predictor import load_area_scores, predict_survival

MAX_COMPARE_DONGS = 3  # compare 는 동 2~3개

GREETING = "안녕하세요! 저는 부산 상권 분석 AI 'bizu'입니다. 분석하고 싶은 동네와 업종을 말씀해주세요! 😊\n(예: 서면 치킨집 어때?)"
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
    dong: str
    category: str
    score: float        # 업종 안 동 백분위 0~100 (model/area_scores.json)
    diffFromAvg: float   # 같은 업종 동 평균 점수 대비 차
    positives: list[ShapFactor]
    negatives: list[ShapFactor]

class PredictRequest(BaseModel):
    dong: str
    category: str
    franchise: bool = False  # PRD F1: 프랜차이즈 여부 (기본 개인 가게)

class ExplainResponse(BaseModel):
    prediction: PredictResponse  # /predict 와 같은 점수·요인
    reply: str                   # 점수 설명 문장 (Gemini, 안 되면 템플릿)

class ChatRequest(BaseModel):
    message: str
    history: list[ChatMessage] = []  # 프론트가 보내는 최근 3턴 (서버에서도 3턴만 사용)

class ChatResponse(BaseModel):
    intent: Literal["predict", "compare", "fact_query", "policy", "chitchat"]
    reply: str
    prediction: PredictResponse | None = None        # predict 일 때만 (프론트가 결과 카드로 표시)
    comparison: list[PredictResponse] | None = None  # compare 일 때 동 2~3개 (프론트 미사용, reply 에 비교 내용 포함)

# ==========================================
# 3. 슬롯 검증 → 되묻기 문구
# ==========================================
def dong_question(result):
    """동 확정에 실패했을 때 되묻는 문구. 확정됐으면 None."""
    if result.status == "ambiguous":
        return f"'{result.query}'은(는) {', '.join(label_dongs(result.candidates))}(으)로 나뉘어 있어요. 어느 동을 분석해드릴까요?"
    if result.status == "district":
        return f"'{result.query}'({result.gu})에는 여러 동이 있어요. 분석할 동 이름으로 알려주세요! (예: {', '.join(result.candidates[:3])})"
    if result.status == "not_found":
        return f"부산에서 '{result.query}' 동을 찾지 못했어요. 현재는 부산 지역만 분석할 수 있어요. 동 이름을 다시 확인해주세요."
    return None

def unsupported_category_reply(category: str):
    return f"죄송해요, '{category}'은(는) 아직 분석할 수 없어요. 현재는 {', '.join(SUPPORTED_CATEGORIES)} 4개 업종만 분석할 수 있어요."

def no_data_reply(dong: str, category: str):
    return f"{dong}에는 {category} 자리가 너무 적어서(5곳 미만) 점수를 매기기 어려워요. 가까운 다른 동이나 다른 업종으로 알려주세요."

def template_answer(predictions: list[dict]):
    # Gemini 답변 생성이 불가할 때 쓰는 기본 답변. 도구 결과 숫자만 사용한다
    if len(predictions) == 1:
        p = predictions[0]
        diff = p["diffFromAvg"]
        vs = "와 비슷합니다" if abs(diff) < 1 else f"보다 {abs(diff)}점 {'높습니다' if diff > 0 else '낮습니다'}"
        return f"{p['dong']} {p['category']}의 점수는 {p['score']}점으로, 같은 업종 동네 평균{vs}."
    ranked = sorted(predictions, key=lambda p: -p["score"])
    scores = ", ".join(f"{p['dong']} {p['score']}점" for p in ranked)
    return f"{ranked[0]['category']} 기준 비교 결과: {scores}. {ranked[0]['dong']}의 점수가 가장 높습니다."

# ==========================================
# 4. API 엔드포인트
# ==========================================
@app.get("/health")
def health():
    return {
        "status": "ok",
        "llm": llm.is_ready(),
        "scores": predictor.model_version,  # None 이면 점수표 없음 → 더미 점수
        "auth": auth.is_enabled(),           # False 면 로그인 없이 누구나 호출 가능 (로컬 개발용)
    }

def checked_prediction(request: PredictRequest, categories=SUPPORTED_CATEGORIES):
    """동·업종을 확정해 점수를 찾는다. 모호하거나 지원하지 않으면 422, 그 동에 자리가 적으면 404."""
    # 점수표 업종명 그대로 오면 정규화하지 않는다 (normalize_category 가 '요리 주점' 의 띄어쓰기를 지운다)
    category = request.category if request.category in categories else normalize_category(request.category)
    if category not in categories:
        detail = (unsupported_category_reply(request.category) if categories is SUPPORTED_CATEGORIES
                  else f"'{request.category}'은(는) 점수표에 없는 업종이에요.")
        raise HTTPException(status_code=422, detail=detail)
    result = resolve_dong(request.dong)
    if result is None or result.status != "ok":
        detail = dong_question(result) if result else "동 이름을 입력해주세요."
        raise HTTPException(status_code=422, detail=detail)
    prediction = predict_survival(result.dong, category, request.franchise)
    if prediction is None:
        raise HTTPException(status_code=404, detail=no_data_reply(result.dong, category))
    return prediction

# /predict · /explain · /chat 은 로그인한 사용자만 (Authorization: Bearer <Supabase access_token>). 없거나 틀리면 401
@app.post("/predict", response_model=PredictResponse, dependencies=[Depends(auth.require_user)])
def predict(request: PredictRequest):
    return checked_prediction(request)

# 조건 분석 페이지(/simulator)용. 고른 조건을 그대로 받으므로 질문 해석(Flash-Lite)을 건너뛰고 답변 모델만 부른다.
# 그 페이지가 점수표의 업종 전부(38개)를 보여 주므로 4개로 막지 않는다. Gemini 가 안 되면 503 대신 템플릿 답변
@app.post("/explain", response_model=ExplainResponse, dependencies=[Depends(auth.require_user)])
def explain(request: PredictRequest):
    prediction = checked_prediction(request, predictor.table_categories() or SUPPORTED_CATEGORIES)
    shop = "프랜차이즈" if request.franchise else "개인"
    question = f"{prediction['dong']} {shop} {prediction['category']} 창업 전망을 알려 주세요."
    reply = llm.generate_answer(question, [prediction], request.franchise) or template_answer([prediction])
    return ExplainResponse(prediction=prediction, reply=reply)

# Gemini 호출이 동기 함수라서 async 가 아닌 def 로 둔다 (FastAPI 가 스레드풀에서 실행 → 이벤트 루프 블로킹 방지)
@app.post("/chat", response_model=ChatResponse, response_model_exclude_none=True, dependencies=[Depends(auth.require_user)])
def chat_with_ai(request: ChatRequest):
    if not llm.is_ready():
        raise HTTPException(status_code=503, detail="AI 서버 설정이 완료되지 않았습니다. (.env 확인 필요)")

    analyzed = llm.analyze_user_input(request.message, request.history)
    if analyzed is None:
        raise HTTPException(status_code=503, detail="AI 분석 서버가 일시적으로 응답하지 않습니다. 잠시 후 다시 시도해주세요.")

    intent = analyzed.intent
    category = normalize_category(analyzed.category)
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
    elif intent == "compare" and len(raw_dongs) == 1:
        return ChatResponse(intent=intent, reply=f"'{raw_dongs[0]}'와(과) 비교할 동네를 하나 더 알려주세요!")

    if not raw_dongs and not category:
        return ChatResponse(intent=intent, reply="어느 동네의 어떤 업종을 분석해드릴까요? (예: 전포1동 카페)")
    if category and category not in SUPPORTED_CATEGORIES:
        return ChatResponse(intent=intent, reply=unsupported_category_reply(category))
    if not raw_dongs:
        return ChatResponse(intent=intent, reply=f"'{category}' 창업을 생각하시는군요! 어느 동네를 분석해드릴까요?")

    notes = []
    if len(raw_dongs) > MAX_COMPARE_DONGS:
        notes.append(f"비교는 최대 {MAX_COMPARE_DONGS}곳까지 가능해서 앞의 {MAX_COMPARE_DONGS}곳만 분석했어요.")
        raw_dongs = raw_dongs[:MAX_COMPARE_DONGS]

    dongs = []
    for raw in raw_dongs:
        result = resolve_dong(raw)
        question = dong_question(result)
        if question:
            return ChatResponse(intent=intent, reply=question)
        if result.dong not in dongs:
            dongs.append(result.dong)

    if not category:
        return ChatResponse(intent=intent, reply=f"'{', '.join(dongs)}'의 어떤 업종 상권을 분석해드릴까요? ({', '.join(SUPPORTED_CATEGORIES)})")
    if intent == "compare" and len(dongs) < 2:
        return ChatResponse(intent=intent, reply=f"말씀하신 곳이 모두 {dongs[0]}(으)로 확인돼요. 비교할 다른 동네를 알려주세요!")

    predictions = []
    for dong in dongs:
        prediction = predict_survival(dong, category, analyzed.franchise)
        if prediction is None:
            return ChatResponse(intent=intent, reply=no_data_reply(dong, category))
        predictions.append(prediction)

    answer = llm.generate_answer(request.message, predictions, analyzed.franchise) or template_answer(predictions)
    if analyzed.mentions_brand:
        notes.append(BRAND_NOTICE)
    reply = "\n\n".join([answer, *notes])

    if intent == "compare":
        return ChatResponse(intent=intent, reply=reply, comparison=predictions)
    return ChatResponse(intent=intent, reply=reply, prediction=predictions[0])
