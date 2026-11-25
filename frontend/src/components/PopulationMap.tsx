import { useEffect, useRef, useState } from 'react'
import { enableSmoothWheelZoom, loadKakaoMaps, type Kakao, type KakaoMap, type KakaoOverlay } from '../lib/kakaoMaps'
import { DONGS, MAX_VISIT, formatCount, slotLabel, type DongFlow, type Slot } from '../lib/population'
import MapZoom from './MapZoom'

const BUSAN = { lat: 35.1696, lng: 129.0756 } // 처음 지도 중심. 곧바로 동 전체가 들어오게 맞춘다
const MAX_DOT = 40 // 가장 붐비는 동의 원 지름(px). 더 키우면 도심 원이 서로 가린다
const MIN_DOT = 7 // 이보다 작으면 보기 어렵다
const FIT_PADDING = 56 // 지도 가장자리가 흐려지는 폭(.map-feather)을 피한다
const FOCUS_LEVEL = 6 // 검색한 동으로 이동할 때 확대할 단계 (동 주변이 보이는 정도)

/** 지름이 아니라 면적이 인구에 비례하도록 제곱근을 쓴다 */
const dotSize =(visit: number) => Math.max(MIN_DOT, MAX_DOT * Math.sqrt(visit / MAX_VISIT))

interface Dot {
  dong: DongFlow
  el: HTMLButtonElement
  overlay: KakaoOverlay
}

interface Props {
  slot: Slot
  gu: string | null // null이면 부산 전체
  selected: string
  onSelect: (name: string) => void
  focus: MapFocus | null // 바뀔 때마다 그 동으로 지도를 옮긴다
  className?: string
}

/** 지도를 옮길 동. 같은 동을 다시 검색해도 이동하도록 id를 매번 새로 준다 */
export interface MapFocus {
  dong: DongFlow
  id: number
}

// 동마다 원 하나를 올린 지도. 원은 처음에 한 번만 만들고, 시간대·구·선택이 바뀌면 크기와 표시만 고친다.
export default function PopulationMap({ slot, gu, selected, onSelect, focus, className = '' }: Props) {
  const boxRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<KakaoMap | null>(null)
  const kakaoRef = useRef<Kakao | null>(null)
  const dotsRef = useRef<Dot[]>([])
  const onSelectRef = useRef(onSelect)
  const [ready, setReady] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    onSelectRef.current = onSelect
  }, [onSelect])

  useEffect(() => {
    let cancelled = false
    let observer: ResizeObserver | undefined
    let disableWheelZoom: (() => void) | undefined
    const box = boxRef.current

    loadKakaoMaps()
      .then((kakao) => {
        if (cancelled || !box) return
        const { maps } = kakao
        const map = new maps.Map(box, { center: new maps.LatLng(BUSAN.lat, BUSAN.lng), level: 9 })
        mapRef.current = map
        kakaoRef.current = kakao
        observer = new ResizeObserver(() => map.relayout())
        observer.observe(box)
        disableWheelZoom = enableSmoothWheelZoom(kakao, map, box)

        dotsRef.current = DONGS.map((dong) => {
          // 크기가 변해도 중심이 틀어지지 않도록 크기 0인 자리 표시자에 원을 띄운다
          const anchor = document.createElement('div')
          const el = document.createElement('button')
          el.type = 'button'
          el.className = 'flow-dot'
          anchor.append(el)
          const overlay = new maps.CustomOverlay({
            position: new maps.LatLng(dong.lat, dong.lng),
            content: anchor,
            zIndex: 2,
            clickable: true,
            map,
          })
          el.addEventListener('click', () => onSelectRef.current(dong.name))
          // 말풍선이 옆 원에 가리지 않게 위로 올린다
          for (const type of ['mouseenter', 'focus']) el.addEventListener(type, () => overlay.setZIndex(5))
          for (const type of ['mouseleave', 'blur']) {
            el.addEventListener(type, () => overlay.setZIndex(el.classList.contains('is-active') ? 4 : 2))
          }
          return { dong, el, overlay }
        })
        setReady(true)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : '지도를 불러오지 못했습니다.')
      })

    return () => {
      cancelled = true
      observer?.disconnect()
      disableWheelZoom?.()
      mapRef.current = null
      dotsRef.current = []
      setReady(false)
      if (box) box.innerHTML = '' // StrictMode에서 같은 상자에 지도가 겹쳐 그려지지 않게 비운다
    }
  }, [])

  // 시간대·구가 바뀌면 원 크기와 표시 여부를 고친다
  useEffect(() => {
    if (!ready) return
    for (const { dong, el } of dotsRef.current) {
      const visit = dong.visit[slot]
      const text = `${dong.name} ${slotLabel(slot)} ${formatCount(visit)}명`
      el.style.setProperty('--size', `${dotSize(visit)}px`)
      el.setAttribute('data-tip', text)
      el.setAttribute('aria-label', text)
      el.toggleAttribute('hidden', gu !== null && dong.gu !== gu)
    }
  }, [ready, slot, gu])

  // 고른 구(없으면 부산 전체)가 꽉 차게 맞춘다
  useEffect(() => {
    const map = mapRef.current
    const kakao = kakaoRef.current
    if (!ready || !map || !kakao) return
    const { maps } = kakao
    const bounds = new maps.LatLngBounds()
    for (const { dong } of dotsRef.current) {
      if (gu === null || dong.gu === gu) bounds.extend(new maps.LatLng(dong.lat, dong.lng))
    }
    map.setBounds(bounds, FIT_PADDING, FIT_PADDING, FIT_PADDING, FIT_PADDING)
  }, [ready, gu])

  // 위의 구 맞춤보다 뒤에 둔다: 검색으로 구 필터가 풀려도 검색한 동 위치가 이긴다
  useEffect(() => {
    const map = mapRef.current
    const kakao = kakaoRef.current
    if (!ready || !map || !kakao || !focus) return
    if (map.getLevel() > FOCUS_LEVEL) map.setLevel(FOCUS_LEVEL)
    map.panTo(new kakao.maps.LatLng(focus.dong.lat, focus.dong.lng))
  }, [ready, focus])

  useEffect(() => {
    if (!ready) return
    for (const { dong, el, overlay } of dotsRef.current) {
      const active = dong.name === selected
      el.classList.toggle('is-active', active)
      el.setAttribute('aria-pressed', String(active))
      overlay.setZIndex(active ? 4 : 2)
    }
  }, [ready, selected])

  return (
    <section className={`relative ${className}`} aria-label={`부산 행정동별 ${slotLabel(slot)} 방문 인구 지도`}>
      <div ref={boxRef} className="map-feather absolute inset-0" />
      <MapZoom mapRef={mapRef} />

      <div className="pointer-events-none absolute top-7 left-7 z-10 rounded-2xl border border-line bg-garden-cream/90 px-4 py-3 shadow-[0_8px_24px_-12px_rgba(14,52,41,.35)] backdrop-blur-md">
        <p className="font-dm-mono text-[10px] tracking-[.1em] text-sub uppercase">{slotLabel(slot)} 방문 인구</p>
        <div className="mt-2 flex items-end gap-3 font-dm-mono text-[10px] text-sub">
          {[5000, 25000].map((n) => (
            <span key={n} className="flex items-center gap-1.5">
              <span className="rounded-full bg-garden-leaf/60" style={{ width: dotSize(n), height: dotSize(n) }} />
              {formatCount(n)}명
            </span>
          ))}
        </div>
      </div>

      {error && (
        <div className="absolute inset-x-7 bottom-10 z-10 rounded-xl border border-line bg-garden-cream/90 px-3 py-2 text-xs text-bad">
          {error}
        </div>
      )}
    </section>
  )
}
