// 답변 모프 애니메이션의 타이밍 원본.
// K 하나로 JS 타이머(ms())와 CSS(--k 변수, chat.css의 calc(... * var(--k)))를 동시에 조절한다.
export const K = 1.3

/** 타임라인 (초, K 곱하기 전). 값을 바꾸면 chat.css의 같은 이름 주석도 함께 맞출 것 */
export const T = {
  caption2: 1.0, // 캡션 2 교체
  caption3: 2.0, // 캡션 3 교체
  expandAt: 2.9, // 막대 → 카드 펼침 시작
  contentDelay: 0.27, // 펼침 시작 후 내용 페이드인 + 카운트업 시작
  count: 1.3, // 점수 카운트업 길이
} as const

export const CAPTIONS = ['질문을 이해하고 있어요', '주변 상권을 살펴보는 중', '점수를 계산하는 중']

/** 타임라인 초 → K가 반영된 밀리초 */
export const ms = (sec: number) => sec * K * 1000

export function prefersReducedMotion() {
  return typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}
