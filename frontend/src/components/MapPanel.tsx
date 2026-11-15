import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { geocodeDong, loadKakaoMaps, searchPlacesNear, type KakaoMap, type KakaoPlace } from '../lib/kakaoMaps'
import { EASE } from '../lib/transitions'
import type { PredictResponse } from '../types/api'

// 부산시청 — 동 위치를 못 찾았을 때의 기본 중심
const BUSAN = { lat: 35.1796, lng: 129.0756 }
const RADIUS = 1000 // 점포를 찾는 반경(m)
const OUTLINE_PAD = 48 // 별칭 범위에 지도를 맞출 때 가장자리 여백(px)

/** 별칭 범위의 중심과, 중심에서 가장 먼 꼭짓점까지 거리(m) — 주변 점포 검색 반경으로 쓴다 (200m~3km) */
function outlineCenter(outline: [number, number][][]) {
  const pts = outline.flat()
  const lats = pts.map((p) => p[0])
  const lngs = pts.map((p) => p[1])
  const lat = (Math.min(...lats) + Math.max(...lats)) / 2
  const lng = (Math.min(...lngs) + Math.max(...lngs)) / 2
  const kx = 111320 * Math.cos((lat * Math.PI) / 180)
  const far = Math.max(...pts.map(([a, b]) => Math.hypot((b - lng) * kx, (a - lat) * 110540)))
  return { lat, lng, radius: Math.min(3000, Math.max(200, Math.round(far / 50) * 50)) }
}

type Status = 'loading' | 'searching' | 'ready' | 'notFound' | 'error'

// PRD 1.4: 주변 점포 지도. 분석한 동을 중심으로 반경 1km 원을 그리고,
// 그 안의 같은 업종 점포(카카오 장소 검색)를 핀으로 찍는다. 핀을 누르면 아래에 점포 카드가 뜬다.
// 별칭('해리단길', '남포')으로 물어 prediction.outline 이 있으면: 카카오 위치 검색 없이 그 범위(골목 구역·동 경계)를
// 옅게 그리고 지도를 범위에 딱 맞춘다. 점포 검색 중심도 범위 중심. ('하리단길' 은 카카오에 장소가 없어 검색하면 못 찾는다)
// 다른 결과로 바뀌면 부모가 key를 바꿔 새로 마운트한다 (상태를 처음부터 다시 시작하도록).
export default function MapPanel({ prediction, className = '' }: { prediction: PredictResponse; className?: string }) {
  const { dong, category } = prediction
  const outlineJson = JSON.stringify(prediction.outline ?? null) // 효과 의존성 (배열은 매번 새 객체라 문자열로 비교)
  const area = useMemo(() => {
    const outline = JSON.parse(outlineJson) as [number, number][][] | null
    return outline?.length ? { outline, ...outlineCenter(outline) } : null
  }, [outlineJson])
  const radius = area?.radius ?? RADIUS
  const boxRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<KakaoMap | null>(null) // 확대·축소 버튼이 쓴다
  const [status, setStatus] = useState<Status>('loading')
  const [error, setError] = useState('')
  const [count, setCount] = useState<{ shown: number; total: number } | null>(null)
  const [selected, setSelected] = useState<KakaoPlace | null>(null)

  useEffect(() => {
    let cancelled = false
    let observer: ResizeObserver | undefined
    const box = boxRef.current

    loadKakaoMaps()
      .then(async (kakao) => {
        if (cancelled || !box) return
        const { maps } = kakao

        const map = new maps.Map(box, { center: new maps.LatLng(BUSAN.lat, BUSAN.lng), level: 6 })
        mapRef.current = map
        // 페이지 전환·창 크기 변화로 상자 크기가 바뀌면 지도를 다시 맞춘다
        observer = new ResizeObserver(() => map.relayout())
        observer.observe(box)

        let center
        if (area) {
          // 별칭 범위: 고리마다 따로 그린다 (카카오 Polygon 은 두 번째 고리부터 구멍으로 그리므로)
          const bounds = new maps.LatLngBounds()
          for (const ring of area.outline) {
            const path = ring.map(([lat, lng]) => new maps.LatLng(lat, lng))
            path.forEach((p) => bounds.extend(p))
            new maps.Polygon({
              path,
              strokeWeight: 2,
              strokeColor: '#0e3429',
              strokeOpacity: 0.55,
              strokeStyle: 'shortdash',
              fillColor: '#f4c744',
              fillOpacity: 0.14,
              map,
            })
          }
          map.setBounds(bounds, OUTLINE_PAD, OUTLINE_PAD, OUTLINE_PAD, OUTLINE_PAD)
          center = new maps.LatLng(area.lat, area.lng)
        } else {
          center = await geocodeDong(kakao, dong)
          if (cancelled) return
          if (!center) return setStatus('notFound')

          // 검색 반경 원. 지도는 이 원이 꽉 차게 맞춘다
          const circle = new maps.Circle({
            center,
            radius: RADIUS,
            strokeWeight: 1.5,
            strokeColor: '#0e3429',
            strokeOpacity: 0.45,
            strokeStyle: 'shortdash',
            fillColor: '#f4c744',
            fillOpacity: 0.08,
            map,
          })
          map.setBounds(circle.getBounds())
        }

        const label = document.createElement('div')
        label.className = 'map-label'
        label.textContent = dong
        new maps.CustomOverlay({ position: center, content: label, yAnchor: 0.5, zIndex: 3, map })

        setStatus('searching')
        const { places, total } = await searchPlacesNear(kakao, category, center, radius)
        if (cancelled) return

        // 핀: 이름은 textContent로만 넣는다 (장소 이름에 HTML이 섞여도 안전하게)
        let active: HTMLElement | undefined
        places.forEach((place, i) => {
          const pin = document.createElement('button')
          pin.type = 'button'
          pin.className = 'map-pin'
          pin.style.setProperty('--i', String(i))
          pin.setAttribute('aria-label', place.place_name)
          pin.addEventListener('click', () => {
            active?.classList.remove('is-active')
            active = pin
            pin.classList.add('is-active')
            setSelected(place)
          })
          new maps.CustomOverlay({
            position: new maps.LatLng(Number(place.y), Number(place.x)),
            content: pin,
            yAnchor: 1,
            zIndex: 2,
            clickable: true, // 핀 클릭이 지도 클릭(선택 해제)으로 번지지 않게
            map,
          })
        })
        // 지도 빈 곳을 누르면 선택 해제
        maps.event.addListener(map, 'click', () => {
          active?.classList.remove('is-active')
          active = undefined
          setSelected(null)
        })

        setCount({ shown: places.length, total })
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
      mapRef.current = null
      if (box) box.innerHTML = '' // StrictMode에서 효과가 다시 돌 때 같은 상자에 지도가 겹쳐 그려지지 않게 비운다
    }
  }, [dong, category, area, radius])

  return (
    // 테두리 없이 지도 가장자리가 종이 배경으로 녹아든다 (index.css .map-feather).
    // 카드·버튼은 마스크 밖(형제 요소)에 두어 흐려지지 않는다
    <section className={`relative ${className}`} aria-label={`${dong} 주변 ${category} 지도`}>
      <div ref={boxRef} className="map-feather absolute inset-0" />

      {/* 확대·축소: 카카오 기본 컨트롤은 가장자리에 붙어 흐려지므로 안쪽에 직접 둔다 */}
      <div className="absolute top-7 right-7 z-10 flex flex-col overflow-hidden rounded-full border border-line bg-garden-cream/90 shadow-[0_8px_24px_-12px_rgba(14,52,41,.35)] backdrop-blur-md">
        {[
          { label: '확대', text: '+', delta: -1 },
          { label: '축소', text: '−', delta: 1 },
        ].map((b) => (
          <button
            key={b.label}
            type="button"
            aria-label={`지도 ${b.label}`}
            onClick={() => {
              const map = mapRef.current
              if (map) map.setLevel(map.getLevel() + b.delta, { animate: true })
            }}
            className="size-9 font-dm-mono text-[16px] leading-none text-fg transition-colors first:border-b first:border-line hover:bg-garden-deep hover:text-garden-cream"
          >
            {b.text}
          </button>
        ))}
      </div>

      {/* 왼쪽 위: 무엇을 보고 있는지 + 범례 */}
      <div className="pointer-events-none absolute top-7 left-7 z-10 max-w-[calc(100%-7rem)] rounded-2xl border border-line bg-garden-cream/90 px-4 py-3 shadow-[0_8px_24px_-12px_rgba(14,52,41,.35)] backdrop-blur-md">
        <p className="font-dm-mono text-[10px] tracking-[.1em] text-sub uppercase">
          Around {dong} · {area ? `${radius.toLocaleString('ko-KR')}m` : '1km'}
        </p>
        <p className="mt-1 font-display text-[22px] leading-tight font-semibold text-fg">
          {category}{' '}
          <span className="tabular-nums">{count ? count.total.toLocaleString('ko-KR') : '—'}</span>곳
        </p>
        {count && count.total > count.shown && (
          <p className="mt-0.5 text-[12px] text-sub">가까운 {count.shown}곳을 지도에 표시했어요</p>
        )}
        <div className="mt-2 flex items-center gap-4 font-dm-mono text-[10px] tracking-[.06em] text-sub">
          <span className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-full border-2 border-garden-cream bg-garden-rose shadow-[0_0_0_1px_rgba(14,52,41,.3)]" />
            {category}
          </span>
          <span className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-full border border-dashed border-garden-deep/60 bg-garden-sun/20" />
            {area ? `${dong} 범위` : '반경 1km'}
          </span>
        </div>
      </div>

      {/* 아래: 고른 점포 카드 */}
      <AnimatePresence>
        {selected && (
          <motion.div
            key={selected.id}
            className="absolute inset-x-7 bottom-10 z-10 rounded-2xl border border-line bg-garden-cream/95 p-4 shadow-[0_12px_32px_-14px_rgba(14,52,41,.45)] backdrop-blur-md sm:right-auto sm:w-[320px]"
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 8, transition: { duration: 0.15 } }}
            transition={{ duration: 0.35, ease: EASE }}
          >
            <p className="font-dm-mono text-[10px] tracking-[.08em] text-sub uppercase">
              {selected.category_name.split(' > ').at(-1)}
              {selected.distance && ` · ${Number(selected.distance).toLocaleString('ko-KR')}m`}
            </p>
            <p className="mt-1 text-[16px] font-semibold text-fg">{selected.place_name}</p>
            <p className="mt-0.5 text-[13px] text-sub">{selected.road_address_name || selected.address_name}</p>
            <a
              href={selected.place_url}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-3 inline-block font-dm-mono text-[11px] tracking-[.06em] text-fg uppercase underline decoration-garden-rose underline-offset-4"
            >
              카카오맵에서 보기 ↗
            </a>
          </motion.div>
        )}
      </AnimatePresence>

      {status !== 'ready' && (
        <div
          className={`absolute inset-x-7 bottom-10 z-10 rounded-xl border border-line bg-garden-cream/90 px-3 py-2 text-xs ${
            status === 'error' ? 'text-bad' : 'text-sub'
          }`}
        >
          {status === 'loading' && `${dong} 위치를 찾는 중…`}
          {status === 'searching' && `${dong} 주변 ${category} 점포를 찾는 중…`}
          {status === 'notFound' && `'${dong}' 위치를 찾지 못해 부산 중심을 보여 줍니다.`}
          {status === 'error' && error}
        </div>
      )}
    </section>
  )
}
