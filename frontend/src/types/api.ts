// 백엔드(FastAPI)와의 응답 계약. PRD 5장 F1~F3 기준 초안이며,
// 필드가 바뀌면 C(백엔드) 담당과 함께 이 파일을 먼저 고친다.

/** SHAP 기여도 요인 1개 (F2) */
export interface ShapFactor {
  feature: string // 피처 키 (model/features.json 기준)
  label: string // 사람이 읽는 설명. 예: "역 접근성 (서면역 280m)"
  value: number // SHAP 값. 양수 = 생존에 유리
}

/** POST /predict 응답 (F1 + F2) */
export type City = '부산' | '서울'
export type RiskGrade = '매우 낮음' | '낮음' | '보통' | '높음' | '매우 높음'

export interface PredictResponse {
  dong: string // 부산 '전포1동' / 서울 '서울 강남구 신사동' (서울은 같은 동 이름이 여러 구에 있어 도시·구를 붙인다)
  category: string
  city?: City // 그 동이 있는 도시. 점수는 도시 안 순위라 부산·서울 점수끼리는 비교할 수 없다
  score: number // 0~100. 2026-11-26 새 점수 공식부터는 예전 화면 호환용 순위 (보여 줄 값은 아래 ratio·grade)
  diffFromAvg: number // 같은 도시·업종 평균 대비 점수 차 (호환용)
  positives: ShapFactor[] // 최대 3개
  negatives: ShapFactor[] // 최대 3개
  /** 새 점수 공식 (model/t_bc3h_all). 예전 점수표면 없다 */
  closureRisk?: number // 1년 안 폐업 위험 0~1 (자리가 적으면 업종 평균 쪽으로 당긴 값)
  industryAvg?: number // 같은 도시·업종 평균 폐업 위험
  ratio?: number // closureRisk ÷ industryAvg. 1보다 작으면 업종 평균보다 덜 위험
  grade?: RiskGrade // 폐업 위험 등급 (낮을수록 좋다)
  sites?: number // 점수를 낸 같은 업종 자리 수
  reference?: boolean // 자리 20곳 미만 → 참고용
  livePop?: number // 생활인구 일평균 (2024, 점수에는 안 섞음)
  livePopLevel?: '많음' | '보통' | '적음'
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
  comparison?: PredictResponse[] // 동 2곳 이상 ('명지동' → 명지1·2동, 비교 질문): 점수가 있는 동 전부
  noDataDongs?: string[] // 동 2곳 이상일 때 같은 업종 자리가 5곳 미만이라 점수가 없는 동
}

/** POST /explain 요청 — 조건 분석 페이지에서 고른 조건. category 는 점수표 업종명 그대로 (38개 모두 가능) */
export interface ExplainRequest {
  dong: string // 행정동 (예: 전포1동, 신사동)
  category: string
  franchise: boolean
  city?: City // 서울 동이면 '서울' (없으면 부산·서울 중 이름으로 찾고, 겹치면 422)
  gu?: string // 서울은 같은 동 이름이 여러 구에 있어 (신사동: 강남구·관악구) 구를 같이 보낸다
}

/** POST /explain 응답. prediction 은 /predict·채팅과 같은 점수, reply 는 AI 설명 (10~20초 걸릴 수 있음) */
export interface ExplainResponse {
  prediction: PredictResponse
  reply: string
}
