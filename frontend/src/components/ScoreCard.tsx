import type { PredictResponse } from '../types/api'

export default function ScoreCard({ prediction }: { prediction: PredictResponse }) {
  const { dong, category, score, diffFromAvg } = prediction
  const sign = diffFromAvg >= 0 ? '+' : ''

  return (
    <div className="panel p-5">
      <p className="font-dm-mono text-[11px] tracking-[.06em] text-sub uppercase">
        {dong} · {category}
      </p>
      <p className="mt-2 flex items-baseline gap-1 text-fg">
        <span className="font-display text-5xl leading-none font-semibold tracking-[-0.03em] tabular-nums">{score}</span>
        <span className="text-lg font-semibold text-sub">점</span>
      </p>
      <p className={`mt-2 text-sm ${diffFromAvg >= 0 ? 'text-good' : 'text-bad'}`}>
        부산 {category} 평균 대비 {sign}
        {diffFromAvg}
      </p>
    </div>
  )
}
