import { motion, type MotionStyle } from 'motion/react'
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react'
import { Link } from 'react-router'
import { EASE } from '../../lib/transitions'
import type { PredictResponse } from '../../types/api'
import type { AssistantReply } from './MessageList'
import { CAPTIONS, K, T, ms, prefersReducedMotion } from './motion'
import ReasonList from './ReasonList'
import ScoreCard from './ScoreCard'
import { useCountUp } from './useCountUp'
import './chat.css'

// thinking: 막대 + 캡션 → expanding: 카드로 펼치는 중 → done: 펼침 완료(height auto)
// 막대는 "T.expandAt 경과 && 응답 도착" 둘 다 만족해야 펼친다. 응답이 늦으면 마지막 캡션에서 기다린다.
type Phase = 'thinking' | 'expanding' | 'done'

interface Props {
  reply: AssistantReply
  onReveal?: () => void // 막대가 카드로 펼쳐지기 시작할 때 (= 결과가 보이는 순간) 한 번
}

export default function AssistantMessage({ reply, onReveal }: Props) {
  const [instant] = useState(() => reply.restored === true || prefersReducedMotion()) // 연출 없이 바로 보여 줄 답변인가
  const [timeUp, setTimeUp] = useState(instant) // 최소 연출 시간(T.expandAt)이 지났는가
  const [morphed, setMorphed] = useState(false) // 막대 → 카드 전환이 끝났는가
  const [caption, setCaption] = useState(0)
  const [counting, setCounting] = useState(false)
  const shellRef = useRef<HTMLDivElement>(null)

  const arrived = reply.status !== 'pending'
  const phase: Phase = !(timeUp && arrived) ? 'thinking' : instant || morphed ? 'done' : 'expanding'
  const expanded = phase !== 'thinking'
  const { prediction } = reply

  // 부모가 매 렌더마다 새 함수를 넘겨도 펼침 시점에 한 번만 부르도록 ref로 들고 있는다
  const onRevealRef = useRef(onReveal)
  useLayoutEffect(() => {
    onRevealRef.current = onReveal
  })
  useEffect(() => {
    if (expanded) onRevealRef.current?.()
  }, [expanded])

  // 캡션 교체와 최소 연출 시간 타이머
  useEffect(() => {
    if (instant) return
    const ids = [
      setTimeout(() => setCaption(1), ms(T.caption2)),
      setTimeout(() => setCaption(2), ms(T.caption3)),
      setTimeout(() => setTimeUp(true), ms(T.expandAt)),
    ]
    return () => ids.forEach(clearTimeout)
  }, [instant])

  // 펼침 시작 후 내용이 나타나는 시점에 카운트업 시작
  useEffect(() => {
    if (!expanded || instant) return
    const id = setTimeout(() => setCounting(true), ms(T.contentDelay))
    return () => clearTimeout(id)
  }, [expanded, instant])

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
      setMorphed(true)
    }
    el.addEventListener('transitionend', onEnd)
    return () => el.removeEventListener('transitionend', onEnd)
  }, [phase])

  return (
    // 막대 등장만 Motion이 맡는다. 막대→카드 모프는 최종 폭 기준 높이 측정이 필요해서 CSS로 유지
    <motion.div
      className="assistant w-full max-w-[560px]"
      data-phase={phase}
      data-restored={reply.restored || undefined}
      style={{ '--k': K } as MotionStyle}
      initial={reply.restored ? false : { opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, ease: EASE }}
    >
      <div ref={shellRef} className={expanded ? 'morph is-card' : 'morph'} aria-busy={phase !== 'done'}>
        <div className="morph__content">
          {reply.status === 'error' ? (
            <>
              <p className="font-dm-mono text-[11px] tracking-[.06em] text-bad uppercase">답변을 받지 못했어요</p>
              <p className="mt-2 text-[15px] text-fg">잠시 후 다시 질문해 주세요.</p>
              {reply.error && <p className="mt-1 text-[13px] text-sub">{reply.error}</p>}
            </>
          ) : prediction ? (
            <ResultCard prediction={prediction} historyId={reply.historyId} counting={counting} instant={instant} />
          ) : reply.comparison?.length ? (
            // 동 2곳 이상 ('명지동' → 명지1·2동): 동 1곳일 때와 같은 카드를 동마다 하나씩
            <div className="divide-y divide-line">
              {reply.comparison.map((p, i) => (
                <div key={`${p.dong}-${i}`} className={i === 0 ? 'pb-8' : 'py-8 last:pb-0'}>
                  <ResultCard
                    prediction={p}
                    historyId={reply.comparisonHistoryIds?.[i]}
                    counting={counting}
                    instant={instant}
                  />
                </div>
              ))}
              {reply.noDataDongs?.map((dong) => (
                <div key={dong} className="py-8 last:pb-0">
                  <p className="font-dm-mono text-[11px] tracking-[.06em] text-sub uppercase">
                    {dong} · {reply.comparison![0].category} 생존 점수
                  </p>
                  <p className="mt-2 text-[15px] text-fg">데이터 부족 — 같은 업종 자리가 5곳 미만이라 점수를 매기지 않았어요.</p>
                </div>
              ))}
            </div>
          ) : (
            // 예측이 아닌 답변 (되묻기·안내 등)
            <p className="text-[15px] leading-[1.6] whitespace-pre-wrap text-fg">{reply.reply}</p>
          )}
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

interface ResultCardProps {
  prediction: PredictResponse
  historyId?: string
  counting: boolean
  instant: boolean
}

// 점수 카드 + 근거 목록 + 결과 페이지 링크. 동 1곳 답변과 여러 동 답변이 같은 모양을 쓴다
function ResultCard({ prediction, historyId, counting, instant }: ResultCardProps) {
  const score = useCountUp(prediction.score, ms(T.count), counting, instant)
  return (
    <>
      <ScoreCard dong={prediction.dong} industry={prediction.category} score={score} />
      <ReasonList factors={[...prediction.positives, ...prediction.negatives]} />
      {historyId && (
        <Link
          to={`/result/${historyId}`}
          className="reason mt-5 inline-flex items-center gap-2 rounded-full bg-garden-deep px-5 py-3 font-dm-mono text-[11px] tracking-[.08em] text-garden-cream uppercase"
          // 근거 항목들 다음 순서로 나타난다 (chat.css .reason)
          style={{ '--i': prediction.positives.length + prediction.negatives.length } as CSSProperties}
        >
          지도와 세부 분석 보기 →
        </Link>
      )}
    </>
  )
}
