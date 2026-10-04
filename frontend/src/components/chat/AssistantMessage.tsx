import { motion, type MotionStyle } from 'motion/react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { EASE } from '../../lib/transitions'
import type { Answer } from './mock'
import { CAPTIONS, K, T, ms, prefersReducedMotion } from './motion'
import ReasonList from './ReasonList'
import ScoreCard from './ScoreCard'
import { useCountUp } from './useCountUp'
import './chat.css'

// thinking: 막대 + 캡션 → expanding: 카드로 펼치는 중 → done: 펼침 완료(height auto)
type Phase = 'thinking' | 'expanding' | 'done'

interface Props {
  answer: Answer
  onReveal?: () => void // 막대가 카드로 펼쳐지기 시작할 때 (= 결과가 보이는 순간) 한 번
}

export default function AssistantMessage({ answer, onReveal }: Props) {
  const [reduced] = useState(prefersReducedMotion)
  const [phase, setPhase] = useState<Phase>(reduced ? 'done' : 'thinking')
  const [caption, setCaption] = useState(0)
  const [counting, setCounting] = useState(false)
  const shellRef = useRef<HTMLDivElement>(null)
  const expanded = phase !== 'thinking'

  // 부모가 매 렌더마다 새 함수를 넘겨도 펼침 시점에 한 번만 부르도록 ref로 들고 있는다
  const onRevealRef = useRef(onReveal)
  useLayoutEffect(() => {
    onRevealRef.current = onReveal
  })
  useEffect(() => {
    if (expanded) onRevealRef.current?.()
  }, [expanded])

  const score = useCountUp(answer.score, ms(T.count), counting, reduced)

  // 캡션 교체와 펼침 시작 타이머
  useEffect(() => {
    if (reduced) return
    const ids = [
      setTimeout(() => setCaption(1), ms(T.caption2)),
      setTimeout(() => setCaption(2), ms(T.caption3)),
      setTimeout(() => setPhase('expanding'), ms(T.expandAt)),
    ]
    return () => ids.forEach(clearTimeout)
  }, [reduced])

  // 펼침 시작 후 내용이 나타나는 시점에 카운트업 시작
  useEffect(() => {
    if (!expanded || reduced) return
    const id = setTimeout(() => setCounting(true), ms(T.contentDelay))
    return () => clearTimeout(id)
  }, [expanded, reduced])

  // 막대 → 카드 모프. React가 is-card 클래스를 붙인 직후, 페인트 전에 실행된다.
  useLayoutEffect(() => {
    if (phase !== 'expanding') return
    const el = shellRef.current
    if (!el) return

    // 1) 전환을 끄고 최종(카드) 상태에서 크기를 잰다.
    //    막대 폭(96px)에서 재면 텍스트가 세로로 줄바꿈돼 높이가 몇 배로 부풀려진다.
    el.style.transition = 'none'
    const width = el.offsetWidth
    const height = el.offsetHeight

    // 2) 막대 상태로 되돌리고 강제 리플로우. 없으면 변경이 일괄 처리돼 전환이 안 일어난다.
    el.style.width = '96px'
    el.style.height = '4px'
    el.style.borderRadius = '99px'
    el.style.borderColor = 'transparent'
    void el.offsetHeight

    // 3) 전환을 되살리고 측정한 크기로 펼친다. radius·테두리 색은 클래스 값으로 돌아간다.
    el.style.transition = ''
    el.style.width = `${width}px`
    el.style.height = `${height}px`
    el.style.borderRadius = ''
    el.style.borderColor = ''

    // 4) height 전환이 실제로 끝났을 때만 auto로 풀고, 스크롤은 여기서 한 번만.
    const onEnd = (e: TransitionEvent) => {
      if (e.target !== el || e.propertyName !== 'height') return
      el.removeEventListener('transitionend', onEnd)
      el.style.width = ''
      el.style.height = ''
      el.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
      setPhase('done')
    }
    el.addEventListener('transitionend', onEnd)
    return () => el.removeEventListener('transitionend', onEnd)
  }, [phase])

  return (
    // 막대 등장만 Motion이 맡는다. 막대→카드 모프는 최종 폭 기준 높이 측정이 필요해서 CSS로 유지
    <motion.div
      className="assistant w-full max-w-[560px]"
      data-phase={phase}
      style={{ '--k': K } as MotionStyle}
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, ease: EASE }}
    >
      <div ref={shellRef} className={expanded ? 'morph is-card' : 'morph'} aria-busy={phase !== 'done'}>
        <div className="morph__content">
          <ScoreCard dong={answer.dong} industry={answer.industry} score={score} />
          <ReasonList reasons={answer.reasons} />
        </div>
      </div>

      <div className="caption-row" aria-live="polite">
        {caption > 0 && (
          <span key={caption - 1} className="caption caption-out" aria-hidden>
            {CAPTIONS[caption - 1]}
          </span>
        )}
        <span key={caption} className="caption caption-in">
          {CAPTIONS[caption]}
        </span>
      </div>
    </motion.div>
  )
}
