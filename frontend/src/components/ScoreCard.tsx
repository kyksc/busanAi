import type { PredictResponse } from '../types/api'

export default function ScoreCard({ prediction }: { prediction: PredictResponse }) {
  const { dong, category, score, diffFromAvg } = prediction
  const sign = diffFromAvg >= 0 ? '+' : ''

  return (
    <div className="panel p-5">
      <p className="text-sm text-sub">
        {dong} · {category}
      </p>
      <p className="mt-1 text-4xl font-bold tracking-[-0.04em] text-fg tabular-nums">{score}점</p>
      <p className={`mt-1 text-sm ${diffFromAvg >= 0 ? 'text-good' : 'text-bad'}`}>
        부산 {category} 평균 대비 {sign}
        {diffFromAvg}
      </p>
    </div>
  )
}
