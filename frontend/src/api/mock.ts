import type { ChatRequest, ChatResponse } from '../types/api'

// PRD 1.4 사용 예시를 그대로 옮긴 더미 응답
export async function mockChat(req: ChatRequest): Promise<ChatResponse> {
  await new Promise((r) => setTimeout(r, 600))

  return {
    reply: `"${req.message}"에 대한 더미 응답입니다. 전포동 카페의 생존 점수는 68점으로, 부산 카페 평균보다 7점 높습니다.`,
    prediction: {
      dong: '전포동',
      category: '카페',
      score: 68,
      survivalProb: 0.81,
      diffFromAvg: 7,
      positives: [
        { feature: 'station_dist', label: '역 접근성 (서면역 280m)', value: 0.12 },
        { feature: 'age20_ratio', label: '20대 비율 높음 (상위 15%)', value: 0.08 },
      ],
      negatives: [
        { feature: 'same_cat_300m', label: '반경 300m 내 카페 42곳 (과밀)', value: -0.15 },
      ],
    },
  }
}
