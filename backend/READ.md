# 🚀 BusanAI 백엔드 - Gemini API 연동 (LLM Chat Feature)

이 프로젝트는 **FastAPI**와 **Google Gemini API**를 활용하여 사용자가 입력한 예산과 지역 정보를 바탕으로 최적의 상권 및 상가 입지를 분석하고 추천해 주는 백엔드 서버입니다.

## 🛠 기술 스택 (Tech Stack)
- Python 3.x
- FastAPI
- Uvicorn (ASGI Server)
- Google Generative AI (Gemini API)
- Pydantic
- python-dotenv

---

## ⚙️ 실행 방법 (Getting Started)

다른 팀원들이 이 브랜치(`feature/llm-chat`)를 Pull 받은 후, 로컬 환경에서 서버를 실행하는 방법입니다.

### 1. 가상환경 생성 및 활성화
`backend` 폴더로 이동한 후, 가상환경(`.venv`)을 생성하고 활성화합니다.

**Windows (Git Bash / MINGW64 기준):**
```bash
cd backend
python -m venv .venv
source .venv/Scripts/activate