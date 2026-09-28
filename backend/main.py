from fastapi import FastAPI
import os
from dotenv import load_dotenv
import google.generativeai as genai


load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")


genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel('gemini-3.8-flash')

app = FastAPI()

@app.get("/")
def read_root():
    return {"message": "Busan AI Project - Backend is running!"}

@app.get("/api/analyze")
def analyze_location(region: str, budget: int):
    
    score = 85 
    
    
    prompt = f"우리는 부산의 '{region}' 지역에 {budget}원의 예산으로 창업을 하려고 합니다. AI가 분석한 상권 점수는 100점 만점에 {score}점입니다. 이 상권에 대해 창업자에게 도움이 될 만한 분석 결과를 한국어로 자연스럽게 2~3문장으로 설명해주세요."
    
   
    response = model.generate_content(prompt)
    
   
    return {
        "region": region,
        "score": score,
        "reason": response.text
    }