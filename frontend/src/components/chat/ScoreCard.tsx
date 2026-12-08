interface Props {
  dong: string
  industry: string
  score: number // 카운트업 중인 표시값
}

export default function ScoreCard({ dong, industry, score }: Props) {
  return (
    <div>
      <p className="font-dm-mono text-[11px] tracking-[.06em] text-sub uppercase">
        {dong} · {industry} 생존 점수
      </p>
      <p className="mt-2 flex items-baseline gap-1 text-fg">
        <span className="font-display text-[64px] leading-none font-semibold tracking-[-0.03em] tabular-nums">{score}</span>
        <span className="text-[20px] font-semibold text-sub">점</span>
      </p>
    </div>
  )
}
