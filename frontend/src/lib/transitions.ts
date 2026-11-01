import type { Transition, Variants } from 'motion/react'

// 채팅 모프(chat.css)와 같은 곡선. 사이트 전체 움직임의 결을 맞춘다.
export const EASE = [0.22, 1, 0.36, 1] as const

export const smooth: Transition = { duration: 0.5, ease: EASE }

/** 아래에서 살짝 떠오르며 나타나기 */
export const rise: Variants = {
  hidden: { opacity: 0, y: 10 },
  show: { opacity: 1, y: 0, transition: smooth },
}

/** 자식 요소를 순서대로 등장시키는 부모 */
export const stagger = (gap = 0.08, delay = 0): Variants => ({
  hidden: {},
  show: { transition: { staggerChildren: gap, delayChildren: delay } },
})
