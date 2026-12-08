import { motion } from 'motion/react'
import { Link, useSearchParams } from 'react-router'
import PageHeading from '../components/garden/PageHeading'
import ScoreCard from '../components/ScoreCard'
import { getHistory, type HistoryItem } from '../lib/history'
import { rise, stagger } from '../lib/transitions'

const WRAP = 'mx-auto max-w-6xl px-[6vw] pt-[8vh] pb-[24vh] md:px-6'

function Heading() {
  return (
    <PageHeading kicker="03 / Side by side" lead="SIDE BY" word="SIDE." accent="text-garden-sky">
      같은 질문, 다른 땅. 어느 자리에서 가장 잘 자랄지 한눈에 견주어 보세요.
    </PageHeading>
  )
}

export default function ComparePage() {
  const [params] = useSearchParams()
  const items = (params.get('ids') ?? '')
    .split(',')
    .map((id) => getHistory(id))
    .filter((h): h is HistoryItem => h !== undefined)
    .slice(0, 3)

  if (items.length < 2) {
    return (
      <div className={WRAP}>
        <Heading />
        <div className="rounded-[22px] border border-dashed border-garden-deep/25 bg-surface p-10 text-center text-[15px] text-sub">
          비교할 결과가 없습니다.{' '}
          <Link to="/history" className="text-fg underline decoration-garden-rose underline-offset-4">
            이력에서 2~3개를 선택하세요.
          </Link>
        </div>
      </div>
    )
  }

  const best = Math.max(...items.map((h) => h.prediction.score))

  return (
    <div className={WRAP}>
      <Heading />
      <motion.div
        className={`grid gap-4 ${items.length === 3 ? 'md:grid-cols-3' : 'md:grid-cols-2'}`}
        variants={stagger(0.1)}
        initial="hidden"
        animate="show"
      >
        {items.map((h) => (
          <motion.div key={h.id} className="space-y-3" variants={rise}>
            {/* 최고 점수 카드: 장미색 테두리 + BEST 꼬리표 */}
            <div className={`relative ${h.prediction.score === best ? 'rounded-[22px] ring-2 ring-garden-rose/70' : ''}`}>
              {h.prediction.score === best && (
                <span className="absolute -top-2.5 right-5 rounded-full bg-garden-rose px-2.5 py-1 font-dm-mono text-[9px] tracking-[.12em] text-garden-cream">
                  BEST
                </span>
              )}
              <ScoreCard prediction={h.prediction} />
            </div>
            <FactorList title="긍정 요인" factors={h.prediction.positives} tone="text-good" />
            <FactorList title="부정 요인" factors={h.prediction.negatives} tone="text-bad" />
            <Link
              to={`/result/${h.id}`}
              className="block rounded-full border border-garden-deep/30 py-3 text-center font-dm-mono text-[11px] tracking-[.08em] text-fg uppercase transition-colors hover:bg-garden-deep hover:text-garden-cream"
            >
              세부 분석 보기 →
            </Link>
          </motion.div>
        ))}
      </motion.div>
    </div>
  )
}

function FactorList({
  title,
  factors,
  tone,
}: {
  title: string
  factors: HistoryItem['prediction']['positives']
  tone: string
}) {
  return (
    <div className="panel p-5">
      <h2 className={`mb-3 font-dm-mono text-[11px] tracking-[.08em] uppercase ${tone}`}>{title}</h2>
      {factors.length === 0 ? (
        <p className="text-sm text-sub">없음</p>
      ) : (
        <ul className="space-y-1.5 text-sm text-fg">
          {factors.map((f) => (
            <li key={f.feature} className="flex gap-2 before:mt-[7px] before:size-1.5 before:shrink-0 before:rounded-full before:bg-current before:opacity-40 before:content-['']">
              {f.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
