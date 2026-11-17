// 백엔드(FastAPI)와의 응답 계약. PRD 5장 F1~F3 기준 초안이며,
// 필드가 바뀌면 C(백엔드) 담당과 함께 이 파일을 먼저 고친다.

/** SHAP 기여도 요인 1개 (F2) */
export interface ShapFactor {
  feature: string // 피처 키 (model/features.json 기준)
  label: string // 사람이 읽는 설명. 예: "역 접근성 (서면역 280m)"
  value: number // SHAP 값. 양수 = 생존에 유리
}

/** POST /predict 응답 (F1 + F2) */
export interface PredictResponse {
  dong: string
  category: string
  score: number // 0~100
  diffFromAvg: number // 업종 평균 대비 점수 차
  positives: ShapFactor[] // 최대 3개
  negatives: ShapFactor[] // 최대 3개
  /** 별칭('해리단길', '남포')으로 물었을 때만: 지도를 맞출 범위. 고리 목록, 각 고리는 [위도, 경도] 목록.
   *  골목 구역이면 구역 다각형, 동 점수로 답한 별칭이면 연결된 행정동 경계. 일반 동 검색은 없다 */
  outline?: [number, number][][]
}

export type Role = 'user' | 'assistant'

export interface ChatMessage {
  role: Role
  content: string
}

/** POST /chat 요청 — 대화 이력은 최근 3턴만 보낸다 (F3) */
export interface ChatRequest {
  message: string
  history: ChatMessage[]
}

/** POST /chat 응답. 예측 의도일 때만 prediction 이 채워진다 */
export interface ChatResponse {
  reply: string
  prediction?: PredictResponse
}

/** POST /explain 요청 — 조건 분석 페이지에서 고른 조건. category 는 점수표 업종명 그대로 (38개 모두 가능) */
export interface ExplainRequest {
  dong: string // 행정동 (예: 전포1동)
  category: string
  franchise: boolean
}

/** POST /explain 응답. prediction 은 /predict·채팅과 같은 점수, reply 는 AI 설명 (10~20초 걸릴 수 있음) */
export interface ExplainResponse {
  prediction: PredictResponse
  reply: string
}
