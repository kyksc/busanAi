import { useEffect, useRef, useState } from 'react'
import { geocodeDong, loadKakaoMaps } from '../lib/kakaoMaps'
import type { PredictResponse } from '../types/api'

// 부산시청 — 동 위치를 못 찾았을 때의 기본 중심
const BUSAN = { lat: 35.1796, lng: 129.0756 }

type Status = 'loading' | 'ready' | 'notFound' | 'error'

// PRD 1.4: 주변 점포 지도. 지금은 분석한 동을 중심으로 보여 주고,
// 점포 좌표 API가 정해지면 이 지도 위에 마커를 더한다.
export default function MapPanel({ prediction }: { prediction: PredictResponse }) {
  const { dong } = prediction
  const boxRef = useRef<HTMLDivElement>(null)
  const [status, setStatus] = useState<Status>('loading')
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    let observer: ResizeObserver | undefined

    loadKakaoMaps()
      .then(async (kakao) => {
        const box = boxRef.current
        if (cancelled || !box) return
        const { maps } = kakao

        const map = new maps.Map(box, { center: new maps.LatLng(BUSAN.lat, BUSAN.lng), level: 6 })
        map.addControl(new maps.ZoomControl(), maps.ControlPosition.RIGHT)
        // 페이지 전환·창 크기 변화로 상자 크기가 바뀌면 지도를 다시 맞춘다
        observer = new ResizeObserver(() => map.relayout())
        observer.observe(box)

        const center = await geocodeDong(kakao, dong)
        if (cancelled) return
        if (!center) return setStatus('notFound')

        map.setCenter(center)
        const label = document.createElement('div')
        label.className = 'map-label'
        label.textContent = dong
        new maps.CustomOverlay({ position: center, content: label, yAnchor: 1.4, map })
        setStatus('ready')
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setError(err instanceof Error ? err.message : '지도를 불러오지 못했습니다.')
        setStatus('error')
      })

    return () => {
      cancelled = true
      observer?.disconnect()
    }
  }, [dong])

  return (
    <div className="panel flex min-h-80 flex-col p-5">
      <h2 className="mb-3 font-dm-mono text-[11px] tracking-[.08em] text-fg uppercase">주변 지도</h2>
      <div className="relative min-h-72 flex-1 overflow-hidden rounded-2xl border border-line">
        <div ref={boxRef} className="absolute inset-0" />
        {status !== 'ready' && (
          <div
            className={`absolute inset-x-3 bottom-3 rounded-xl border border-line bg-bg/80 px-3 py-2 text-xs ${
              status === 'error' ? 'text-bad' : 'text-sub'
            }`}
          >
            {status === 'loading' && `${dong} 위치를 찾는 중…`}
            {status === 'notFound' && `'${dong}' 위치를 찾지 못해 부산 중심을 보여 줍니다.`}
            {status === 'error' && error}
          </div>
        )}
      </div>
    </div>
  )
}
