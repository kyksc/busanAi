# frontend

React + Vite + TypeScript + TailwindCSS + Recharts (PRD 14장)

## 실행

```bash
cd frontend
npm install
cp .env.example .env   # 처음 한 번
npm run dev            # http://localhost:5173
```

- `VITE_USE_MOCK=true` (기본값): 백엔드 없이 `src/api/mock.ts` 더미 응답으로 동작
- `VITE_USE_MOCK=false`: `/api/*` → `http://localhost:8000` (FastAPI)로 프록시

## 구조

```
src/
  api/client.ts      백엔드 호출 (mock 스위치 포함)
  api/mock.ts        더미 응답
  types/api.ts       백엔드 응답 계약 — 바뀌면 백엔드 담당과 같이 수정
  lib/history.ts     분석 이력 (백엔드 이력 API 전까지 localStorage)
  components/        Layout(헤더·네비), ChatPanel, ScoreCard, ShapChart, MapPanel
  pages/             라우트별 화면
  main.tsx           라우터 정의
```

## 라우트

| 경로 | 화면 |
|---|---|
| `/` | 홈 (서비스 소개, 진입) |
| `/chat` | 메인 채팅 — 예측 결과가 나오면 이력에 자동 저장 |
| `/history` | 과거 이력 — 2~3개 체크 후 비교 |
| `/compare?ids=a,b,c` | 비교하기 |
| `/result/:id` | 세부 디테일 (그래프 + 지도) |

## 명령어

| 명령 | 설명 |
|---|---|
| `npm run dev` | 개발 서버 |
| `npm run build` | 타입 체크 + 프로덕션 빌드 (`dist/`) |
| `npm run lint` | oxlint |

## 배포 (Vercel)

- Vercel 프로젝트 설정에서 **Root Directory = `frontend`** (Framework Preset: Vite)
- `vercel.json`: SPA 폴백. `/result` 같은 경로로 새로고침·직접 접속해도 `index.html`을 내려준다.
  실제 파일(`/assets/*` 등)은 Vercel이 먼저 찾아 주므로 영향 없음.
- 환경변수: `VITE_USE_MOCK=false`, `VITE_API_BASE_URL=<배포된 FastAPI 주소>`
  (배포 환경에는 vite proxy가 없으므로 `/api`로 두면 안 된다)
