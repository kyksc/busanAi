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

  const { dong, category } = item.prediction

  return (
    // 지도가 주인공: 넓은 화면에서는 왼쪽을 지도가 채우고, 점수·그래프는 오른쪽 세로 열에 쌓인다
    <div className="mx-auto max-w-[1440px] px-[4vw] pt-6 pb-10 md:px-6">
      <header className="mb-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div>
          <Link to="/history" className="font-dm-mono text-[11px] tracking-[.08em] text-sub uppercase hover:text-fg">
            ← 이력
          </Link>
          <h1 className="mt-2 font-display text-[clamp(30px,5vw,44px)] leading-none font-semibold text-fg">
            {dong} <span className="text-garden-rose italic">{category}</span>
          </h1>
        </div>
        <p className="max-w-[420px] truncate text-sm text-sub">“{item.question}”</p>
      </header>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px]">
        {/* 지도는 화면 높이에 맞추고, 오른쪽 열이 길어 스크롤해도 제자리에 붙어 있다 */}
        <MapPanel
          key={item.id}
          prediction={item.prediction}
          className="h-[62vh] min-h-[420px] lg:sticky lg:top-[85px] lg:h-[calc(100dvh-65px-150px)] lg:min-h-[520px]"
        />
        <aside className="space-y-4">
          <ScoreCard prediction={item.prediction} />
          <ShapChart prediction={item.prediction} />
        </aside>
      </div>

      {/* 면책 문구 (PRD 9장). 점수를 확정 판정으로 받아들이지 않도록 결과 바로 아래에 둔다 */}
      <footer className="mt-10 border-t border-line pt-4 text-[12px] leading-relaxed break-keep text-sub">
        <p>
          <span className="mr-2 font-dm-mono text-[10px] tracking-[.08em] uppercase">Notice</span>
          이 점수는 과거 데이터 기반의 통계적 추정이며, 창업 결정의 유일한 근거가 될 수 없습니다.
        </p>
        <p className="mt-1">
          개별 브랜드(특정 프랜차이즈 상호)별 차이는 예측하지 않으며, 프랜차이즈 여부만 반영합니다.
        </p>
      </footer>
    </div>
  )
}
