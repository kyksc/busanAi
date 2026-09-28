import { motion } from 'motion/react'
import { Link, useSearchParams } from 'react-router'
import ScoreCard from '../components/ScoreCard'
import { getHistory, type HistoryItem } from '../lib/history'
import { rise, stagger } from '../lib/transitions'

export default function ComparePage() {
  const [params] = useSearchParams()
  const items = (params.get('ids') ?? '')
    .split(',')
    .map((id) => getHistory(id))
    .filter((h): h is HistoryItem => h !== undefined)
    .slice(0, 3)

  if (items.length < 2) {
    return (
      <div className="mx-auto max-w-4xl p-4">
        <h1 className="text-xl font-bold text-fg">비교하기</h1>
        <div className="mt-4 rounded-[22px] border border-dashed border-line p-8 text-center text-sm text-sub">
          비교할 결과가 없습니다.{' '}
          <Link to="/history" className="text-accent underline underline-offset-4">
            이력에서 2~3개를 선택하세요.
          </Link>
        </div>
      </div>
    )
  }

  const best = Math.max(...items.map((h) => h.prediction.score))

  return (
    <div className="mx-auto max-w-6xl p-4">
      <h1 className="mb-4 text-xl font-bold text-fg">비교하기</h1>
      <motion.div
        className={`grid gap-4 ${items.length === 3 ? 'md:grid-cols-3' : 'md:grid-cols-2'}`}
        variants={stagger(0.1)}
        initial="hidden"
        animate="show"
      >
        {items.map((h) => (
          <motion.div key={h.id} className="space-y-3" variants={rise}>
            <div className={h.prediction.score === best ? 'rounded-[22px] ring-1 ring-accent/60' : ''}>
              <ScoreCard prediction={h.prediction} />
            </div>
            <FactorList title="긍정 요인" factors={h.prediction.positives} tone="text-good" />
            <FactorList title="부정 요인" factors={h.prediction.negatives} tone="text-bad" />
            <Link to={`/result/${h.id}`} className="block text-center text-sm text-accent underline underline-offset-4">
              세부 분석 보기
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
      <h2 className={`mb-2 text-sm font-semibold ${tone}`}>{title}</h2>
      {factors.length === 0 ? (
        <p className="text-sm text-sub">없음</p>
      ) : (
        <ul className="space-y-1 text-sm text-fg">
          {factors.map((f) => (
            <li key={f.feature}>{f.label}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
