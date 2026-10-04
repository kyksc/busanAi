import os
import json
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
import google.generativeai as genai

# ==========================================
# 1. 환경 변수(.env) 및 Gemini AI 설정
# ==========================================
load_dotenv()

gemini_api_key = os.getenv("GEMINI_API_KEY")
if gemini_api_key:
    genai.configure(api_key=gemini_api_key)
    print("✅ Gemini API 연결 준비 완료!")
else:
    print("⚠️ 경고: .env 파일에서 GEMINI_API_KEY를 찾을 수 없습니다.")

lite_model_name = os.getenv("GEMINI_MODEL_LITE", "gemini-1.5-flash")
ai_model = genai.GenerativeModel(lite_model_name)

# ==========================================
# 2. FastAPI 서버 객체 생성 및 CORS 설정
# ==========================================
app = FastAPI()  # <--- 아까 이 줄이 지워져서 에러가 났던 것입니다!

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173", 
        "https://your-vercel-domain.vercel.app" 
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==========================================
# 3. 데이터 구조 및 변환 모듈
# ==========================================
class PredictRequest(BaseModel):
    dong: str
    industry: str

class ChatRequest(BaseModel):
    message: str

DONG_MAPPING = {
    "전포동": {"code": "11110", "lat": 35.1531, "lng": 129.0664},
    "서면": {"code": "11120", "lat": 35.1577, "lng": 129.0591},
    "해운대": {"code": "11130", "lat": 35.1631, "lng": 129.1636}
}

def convert_dong_to_features(dong_name: str):
    if dong_name in DONG_MAPPING:
        return DONG_MAPPING[dong_name]
    else:
        return {"error": "해당 동네 데이터를 찾을 수 없습니다.", "code": "00000"}

# ==========================================
# 4. LLM 의도 분류 및 슬롯 추출 (F3 로직)
# ==========================================
def analyze_user_input(user_message: str):
    prompt = f"""
    당신은 부산 상권 분석 AI 'bizu'의 입력 분석기입니다.
    사용자의 메시지를 분석하여 반드시 아래의 JSON 형식으로만 응답하세요.

    [분류 기준]
    - intent: 'predict'(상권 분석 요청) 또는 'chitchat'(잡담, 인사, 의미 없는 말)
    - dong: 부산의 '동' 이름 (예: 전포동, 서면, 해운대 등). 없으면 null
    - industry: 업종 이름 (예: 카페, 치킨, 식당 등). 없으면 null

    사용자 메시지: "{user_message}"

    JSON 응답 예시:
    {{"intent": "predict", "dong": "전포동", "industry": "카페"}}
    {{"intent": "chitchat", "dong": null, "industry": null}}
    """
    try:
        response = ai_model.generate_content(prompt)
        result_text = response.text.strip()
        
        if result_text.startswith("```json"):
            result_text = result_text[7:-3]
        elif result_text.startswith("```"):
            result_text = result_text[3:-3]
            
        return json.loads(result_text)
    except Exception as e:
        print("Gemini 분석 에러:", e)
        return {"intent": "chitchat", "dong": None, "industry": None}

# ==========================================
# 5. API 엔드포인트 (/predict 및 /chat)
# ==========================================

# (구) 더미 UI 테스트용 API
@app.post("/predict")
async def get_prediction(request: PredictRequest):
    ai_features = convert_dong_to_features(request.dong)
    return {
        "status": "success",
        "request_info": {"dong": request.dong, "industry": request.industry, "ai_features": ai_features},
        "score": 68,
        "positive_factors": ["역 접근성 (서면역 280m)", "20대 비율 높음 (상위 15%)"],
        "negative_factors": ["반경 300m 내 카페 42곳 (과밀)", "최근 2년간 카페가 줄고 있어요"]
    }

# (신) 지능형 챗봇 API
@app.post("/chat")
async def chat_with_ai(request: ChatRequest):
    analyzed_data = analyze_user_input(request.message)
    intent = analyzed_data.get("intent")
    dong = analyzed_data.get("dong")
    industry = analyzed_data.get("industry")
    
    print(f"🧐 [AI 분석 결과] 의도: {intent}, 동네: {dong}, 업종: {industry}")
    
    if intent == "chitchat":
        return {"type": "text", "reply": "안녕하세요! 저는 부산 상권 분석 AI 'bizu'입니다. 분석하고 싶은 동네와 업종을 말씀해주세요! 😊\n(예: 전포동에 카페 열면 어때?)"}
        
    if intent == "predict":
        if not dong and not industry:
            return {"type": "text", "reply": "어느 동네의 어떤 업종을 분석해드릴까요? (예: 서면 카페)"}
        if not dong:
            return {"type": "text", "reply": f"'{industry}' 창업을 생각하시는군요! 어느 동네를 분석해드릴까요?"}
        if not industry:
            return {"type": "text", "reply": f"'{dong}'의 어떤 업종 상권을 분석해드릴까요?"}
            
        return {
            "type": "score_card",
            "reply": f"분석이 완료되었습니다. {dong} {industry}의 생존 점수를 확인해보세요!",
            "request_info": {"dong": dong, "industry": industry},
            "score": 68,
            "positive_factors": ["역 접근성 (서면역 280m)", "20대 비율 높음 (상위 15%)"],
            "negative_factors": ["반경 300m 내 카페 42곳 (과밀)", "최근 2년간 카페가 줄고 있어요"]
        }