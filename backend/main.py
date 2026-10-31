import os
import re
import json
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

import predictor

# ==========================================
# 1. 환경 변수(.env) 및 Gemini AI 설정
# ==========================================
# PC에 설정된 기존 키 무시하고 .env 파일 강제 적용
load_dotenv(override=True)

client = None
gemini_api_key = os.getenv("GEMINI_API_KEY")
if gemini_api_key:
    from google import genai
    client = genai.Client(api_key=gemini_api_key)
    print("Gemini API 연결 준비 완료")
else:
    print("경고: .env 파일에서 GEMINI_API_KEY를 찾을 수 없습니다. 규칙 기반 분석기로 대신합니다.")

lite_model_name = os.getenv("GEMINI_MODEL_LITE", "gemini-3.5-flash-lite")
main_model_name = os.getenv("GEMINI_MODEL_MAIN", "gemini-1.8-flash")


# ==========================================
# 2. FastAPI 서버 객체 생성 및 CORS 설정
# ==========================================
@asynccontextmanager
async def lifespan(app):
    predictor.warmup()  # 점포 스냅샷·통계·모델을 미리 읽는다 (30초쯤)
    yield


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "https://your-vercel-domain.vercel.app"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class HistoryItem(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str
    history: list[HistoryItem] = []  # 프론트가 최근 3턴을 보낸다 (types/api.ts)


class StoreRequest(BaseModel):
    """기존 점포 진단 입력. 좌표는 주소를 위경도로 바꾼 값(카카오 지오코딩) 또는 점포 검색 결과를 쓴다."""
    category: str
    lat: float
    lon: float
    tenure_years: Optional[float] = None  # 영업한 햇수. 인허가 미연결 점포라 모르면 비워 두면 업종 중앙값(estimatedInputs에 표시)
    area: Optional[float] = None  # 시설 면적(㎡). 없으면 업종 중앙값
    brand: Optional[str] = None
    franchise: bool = False
    store_id: Optional[str] = None  # 상가업소번호를 알면 자기 자신을 이웃 점포에서 뺀다


class PredictRequest(BaseModel):
    dong: str
    category: str
    brand: Optional[str] = None  # /brands 목록에서 고른 공정위 브랜드명
    franchise: bool = False


# ==========================================
# 3. LLM 의도 분류 및 슬롯 추출 (F3 로직)
# ==========================================
def analyze_user_input(user_message: str, history=()):
    """Gemini로 의도·동·업종·브랜드를 뽑는다. 키가 없거나 실패하면 규칙 기반으로 대신한다."""
    if client is None:
        return analyze_by_rules(user_message, history)
    context = "\n".join(f"{h.role}: {h.content}" for h in history)
    prompt = f"""
    당신은 부산 상권 분석 AI 'bizu'의 입력 분석기입니다.
    사용자의 메시지를 분석하여 반드시 아래의 JSON 형식으로만 응답하세요.

    [분류 기준]
    - intent: 'predict'(상권 분석 요청) 또는 'chitchat'(잡담, 인사, 의미 없는 말)
    - dong: 부산의 '동' 이름 (예: 전포동, 서면, 해운대 등). 없으면 null
    - category: 업종 이름 (카페, 치킨, 편의점, 미용실 중 하나로 해석 가능한 말). 없으면 null
    - brand: 프랜차이즈 브랜드 이름 (예: 이디야, 설빙). 없으면 null
    - 직전 대화에서 동이나 업종을 이미 말했다면 이어서 해석하세요.

    직전 대화:
    {context or "(없음)"}

    사용자 메시지: "{user_message}"

    JSON 응답 예시:
    {{"intent": "predict", "dong": "서면", "category": "치킨집", "brand": null}}
    {{"intent": "chitchat", "dong": null, "category": null, "brand": null}}
    """
    try:
        response = client.models.generate_content(model=lite_model_name, contents=prompt)
        result_text = response.text.strip()
        if result_text.startswith("```json"):
            result_text = result_text[7:-3]
        elif result_text.startswith("```"):
            result_text = result_text[3:-3]
        return json.loads(result_text)
    except Exception as e:
        print("Gemini 분석 에러:", e)
        return analyze_by_rules(user_message, history)


def analyze_by_rules(message: str, history=()):
    """키워드 규칙. 현재 메시지에 없으면 직전 사용자 메시지에서 이어받는다."""
    texts = [message] + [h.content for h in reversed(history) if h.role == "user"]
    names = predictor.dong_names()
    aliases = list(predictor.DONG_ALIASES)
    dong = category = None
    for t in texts:
        compact = t.replace(" ", "")
        if category is None:
            category = next((c for c in sorted(predictor.CATEGORY_ALIASES, key=len, reverse=True) if c in compact), None)
        if dong is None:
            dong = next((n for n in sorted(names, key=len, reverse=True) if n in compact), None) \
                or next((a for a in aliases if a in compact), None)
    brand = None
    if category:
        # 브랜드: 말 속 단어가 공정위 이름(괄호 앞)의 앞부분이면 그 브랜드 (이디야 -> 이디야커피). 가맹점 많은 순
        skip = set(predictor.CATEGORY_ALIASES) | set(names) | set(aliases)
        words = [w for w in re.split(r"\s+", message) if len(w) >= 2 and w not in skip]
        for c in predictor.brand_choices(predictor.normalize_category(category)):
            base = re.sub(r"\(.*?\)", "", c).replace(" ", "")
            if any(base.startswith(w) or (len(base) >= 3 and base[:3] in w) for w in words):
                brand = c
                break
    intent = "predict" if (dong or category) else "chitchat"
    return {"intent": intent, "dong": dong, "category": category, "brand": brand}


def match_brand(category: str, text: Optional[str]):
    """사용자가 말한 브랜드를 공정위 브랜드 목록에서 찾는다. 못 찾으면 None."""
    if not text:
        return None
    key = text.replace(" ", "")
    choices = predictor.brand_choices(category)
    exact = [c for c in choices if c.replace(" ", "") == key]
    near = [c for c in choices if key in c.replace(" ", "")]
    return (exact or near or [None])[0]  # 목록은 가맹점 수 많은 순


# ==========================================
# 4. API 엔드포인트
# ==========================================
@app.get("/dongs")
async def dongs():
    return {"dongs": predictor.dong_names()}


@app.get("/brands")
async def brands(category: str):
    industry = predictor.normalize_category(category)
    if industry is None:
        raise HTTPException(status_code=422, detail="지원 업종: 카페, 치킨, 편의점, 미용실")
    return {"category": industry, "brands": predictor.brand_choices(industry)}


@app.post("/predict")
async def predict_endpoint(request: PredictRequest):
    industry = predictor.normalize_category(request.category)
    if industry is None:
        raise HTTPException(status_code=422, detail="지원 업종: 카페, 치킨, 편의점, 미용실")
    brand = match_brand(industry, request.brand)
    if request.brand and brand is None:
        raise HTTPException(status_code=422, detail="공정위 브랜드 목록에 없는 이름입니다. /brands 목록에서 골라 주세요.")
    try:
        return predictor.predict_dong_list(industry, predictor.normalize_dong(request.dong), brand=brand,
                                           franchise=request.franchise or bool(brand))
    except predictor.ServiceError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/predict/store")
async def predict_store_endpoint(request: StoreRequest):
    """기존 점포 위험 진단 (주력). 점포 하나의 좌표·영업연수·면적으로 1회 추론한다."""
    industry = predictor.normalize_category(request.category)
    if industry is None:
        raise HTTPException(status_code=422, detail="지원 업종: 카페, 치킨, 편의점, 미용실")
    brand = match_brand(industry, request.brand)
    if request.brand and brand is None:
        raise HTTPException(status_code=422, detail="공정위 브랜드 목록에 없는 이름입니다. /brands 목록에서 골라 주세요.")
    try:
        return predictor.predict_store(industry, request.lat, request.lon, request.tenure_years, area=request.area, brand=brand,
                                       franchise=request.franchise or bool(brand), exclude_id=request.store_id)
    except predictor.ServiceError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/chat")
async def chat_with_ai(request: ChatRequest):
    analyzed = analyze_user_input(request.message, request.history)
    intent = analyzed.get("intent")
    dong = predictor.normalize_dong(analyzed.get("dong"))
    category = predictor.normalize_category(analyzed.get("category"))
    print(f"[분석] 원본({analyzed.get('dong')} {analyzed.get('category')} {analyzed.get('brand')}) -> 정규화({dong} {category})")

    if intent == "chitchat":
        return {"reply": "안녕하세요! 저는 부산 상권 분석 AI 'bizu'입니다. 분석하고 싶은 동네와 업종을 말씀해주세요!\n(예: 서면 카페, 전포동 미용실)"}

    if not dong and not category:
        return {"reply": "어느 동네의 어떤 업종을 분석해드릴까요? (예: 부전동 카페)"}
    if not category:
        if analyzed.get("category"):
            return {"reply": f"'{analyzed['category']}'은(는) 아직 지원하지 않아요. 카페, 치킨, 편의점, 미용실 중에서 골라 주세요."}
        return {"reply": f"'{dong}'의 어떤 업종 상권을 분석해드릴까요? (카페, 치킨, 편의점, 미용실)"}
    if not dong:
        return {"reply": f"'{category}' 창업을 생각하시는군요! 어느 동네를 분석해드릴까요?"}

    brand = match_brand(category, analyzed.get("brand"))
    notice = ""
    if analyzed.get("brand") and brand is None:
        notice = f"\n('{analyzed['brand']}'은(는) 공정위 브랜드 목록에서 찾지 못해 개인 가게로 계산했어요.)"
    try:
        prediction = predictor.predict_dong_list(category, dong, brand=brand, franchise=bool(brand))
    except predictor.ServiceError as e:
        return {"reply": str(e)}
    where = f"{dong} {category}" + (f" ({brand})" if brand else "")
    by_admin = prediction.get("byAdminDong") or []
    if len(by_admin) > 1:
        listing = ", ".join(f"{a['dong']} {a['score']:.0f}점" for a in by_admin)
        where_text = f"{where}은(는) 행정동이 {len(by_admin)}개로 나뉘어 점수가 달라요: {listing}. 아래는 점포가 가장 많은 {prediction['dong']} 기준입니다."
    else:
        where_text = f"{where}의 생존 점수를 확인해보세요!"
    return {
        "reply": f"분석이 완료되었습니다. {where_text}{notice}",
        "prediction": prediction,
    }
