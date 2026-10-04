import { Link, useParams } from 'react-router'
import MapPanel from '../components/MapPanel'
import ScoreCard from '../components/ScoreCard'
import ShapChart from '../components/ShapChart'
import { getHistory } from '../lib/history'

export default function ResultPage() {
  const { id = '' } = useParams()
  const item = getHistory(id)

  if (!item) {
    return (
      <div className="mx-auto max-w-4xl px-[6vw] pt-[8vh] md:px-6">
        <div className="rounded-[22px] border border-dashed border-garden-deep/25 bg-surface p-10 text-center text-[15px] text-sub">
          결과를 찾을 수 없습니다.{' '}
          <Link to="/history" className="text-fg underline decoration-garden-rose underline-offset-4">
            이력으로 돌아가기
          </Link>
        </div>
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-6xl space-y-4 px-[6vw] pt-10 pb-[24vh] md:px-6">
      <div>
        <Link to="/history" className="font-dm-mono text-[11px] tracking-[.08em] text-sub uppercase hover:text-fg">
          ← 이력
        </Link>
        <p className="mt-1 text-sm text-sub">“{item.question}”</p>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <div className="space-y-4">
          <ScoreCard prediction={item.prediction} />
          <ShapChart prediction={item.prediction} />
        </div>
        <MapPanel prediction={item.prediction} />
      </div>
    </div>
  )
}
