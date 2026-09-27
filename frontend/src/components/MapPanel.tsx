import type { PredictResponse } from '../types/api'

// PRD 1.4: 주변 점포 지도. 행정동 경계·점포 좌표 API가 정해지면 react-simple-maps로 교체한다.
export default function MapPanel({ prediction }: { prediction: PredictResponse }) {
  return (
    <div className="flex min-h-80 flex-col panel p-5">
      <h2 className="mb-2 text-sm font-semibold text-fg">주변 점포 지도</h2>
      <div className="flex flex-1 items-center justify-center rounded-2xl border border-dashed border-line text-sm text-sub">
        {prediction.dong} 지도 (준비 중)
      </div>
    </div>
  )
}
