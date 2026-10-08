import os
import json
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

# [요청 5 반영] 신규 구글 공식 패키지 적용
from google import genai 

# ==========================================
# 1. 환경 변수(.env) 및 Gemini AI 설정
# ==========================================
# [요청 4 반영] PC에 설정된 기존 키 무시하고 .env 파일 강제 적용
load_dotenv(override=True)

gemini_api_key = os.getenv("GEMINI_API_KEY")
if gemini_api_key:
    # [요청 5 반영] 신규 SDK 클라이언트 초기화 방식
    client = genai.Client(api_key=gemini_api_key)
    print("✅ Gemini API 연결 준비 완료!")
else:
    print("⚠️ 경고: .env 파일에서 GEMINI_API_KEY를 찾을 수 없습니다.")

# [요청 2 반영] 최신 모델명으로 업데이트
lite_model_name = os.getenv("GEMINI_MODEL_LITE", "gemini-3.5-flash-lite")
main_model_name = os.getenv("GEMINI_MODEL_MAIN", "gemini-1.8-flash")

# ==========================================
# 2. FastAPI 서버 객체 생성 및 CORS 설정
# ==========================================
app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "https://your-vercel-domain.vercel.app"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ChatRequest(BaseModel):
    message: str

# ==========================================
# 3. 데이터 정규화 모듈 (요청 3 반영)
# ==========================================
def normalize_dong(dong: str):
    if not dong: return None
    # 사용자가 흔히 부르는 명칭을 법정동/행정동으로 매핑
    mapping = {
        "서면": "부전동",
        "전포": "전포동",
        "남포": "남포동",
        "해운대": "우동", # 대표 동으로 임시 설정
    }
    return mapping.get(dong, dong) # 매핑에 없으면 원본 그대로 반환

def normalize_category(category: str):
    if not category: return None
    # 일상어를 PRD 기준 4개 주요 업종으로 매핑
    mapping = {
        "치킨집": "치킨전문점",
        "통닭": "치킨전문점",
        "치킨": "치킨전문점",
        "커피숍": "카페",
        "커피": "카페",
        "식당": "한식",
        "밥집": "한식",
        "편의점": "편의점"
    }
    return mapping.get(category, category)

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
    - category: 업종 이름 (예: 카페, 치킨, 식당 등). 없으면 null

    사용자 메시지: "{user_message}"

    JSON 응답 예시:
    {{"intent": "predict", "dong": "서면", "category": "치킨집"}}
    {{"intent": "chitchat", "dong": null, "category": null}}
    """
    try:
        # [요청 5 반영] 신규 SDK API 호출 방식
        response = client.models.generate_content(
            model=lite_model_name,
            contents=prompt
        )
        result_text = response.text.strip()
        
        if result_text.startswith("```json"):
            result_text = result_text[7:-3]
        elif result_text.startswith("```"):
            result_text = result_text[3:-3]
            
        return json.loads(result_text)
    except Exception as e:
        print("Gemini 분석 에러:", e)
        return {"intent": "chitchat", "dong": None, "category": None}

# ==========================================
# 5. API 엔드포인트 (/chat)
# ==========================================
@app.post("/chat")
async def chat_with_ai(request: ChatRequest):
    analyzed_data = analyze_user_input(request.message)
    intent = analyzed_data.get("intent")
    raw_dong = analyzed_data.get("dong")
    raw_category = analyzed_data.get("category")
    
    # [요청 3 반영] 추출된 단어를 정규화
    dong = normalize_dong(raw_dong)
    category = normalize_category(raw_category)
    
    print(f"🧐 [AI 분석] 원본({raw_dong} {raw_category}) ➡️ 정규화({dong} {category})")
    
    if intent == "chitchat":
        return {"reply": "안녕하세요! 저는 부산 상권 분석 AI 'bizu'입니다. 분석하고 싶은 동네와 업종을 말씀해주세요! 😊\n(예: 서면 치킨집 어때?)"}
        
    if intent == "predict":
        if not dong and not category:
            return {"reply": "어느 동네의 어떤 업종을 분석해드릴까요? (예: 부전동 치킨전문점)"}
        if not dong:
            return {"reply": f"'{category}' 창업을 생각하시는군요! 어느 동네를 분석해드릴까요?"}
        if not category:
            return {"reply": f"'{dong}'의 어떤 업종 상권을 분석해드릴까요?"}
            
        # [요청 1 반영] 이전 단계에서 완성한 프론트엔드 맞춤형 구조 (prediction 객체 유지)
        return {
            "reply": f"분석이 완료되었습니다. {dong} {category}의 생존 점수를 확인해보세요!",
            "prediction": {
                "dong": dong,
                "category": category,
                "score": 68,
                "survivalProb": 0.68,
                "diffFromAvg": 5,
                "positives": [
                    { "feature": "station_dist", "label": "역 접근성 (서면역 280m)", "value": 0.12 }
                ],
                "negatives": [
                    { "feature": "cafe_density", "label": f"반경 300m 내 {category} 42곳 (과밀)", "value": -0.15 }
                ]
            }
        }