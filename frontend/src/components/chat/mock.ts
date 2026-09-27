// API 연결 전까지 쓰는 목업 답변. 질문 내용과 상관없이 같은 결과를 돌려준다.
export interface Answer {
  dong: string
  industry: string
  score: number
  reasons: [label: string, delta: number][]
}

export const MOCK_ANSWER: Answer = {
  dong: '전포동',
  industry: '카페',
  score: 68,
  reasons: [
    ['20대가 많은 동네예요', 12],
    ['서면역까지 걸어서 6분', 9],
    ['주변에 카페가 23곳 있어요', -15],
    ['최근 2년간 카페가 줄고 있어요', -7],
  ],
}
