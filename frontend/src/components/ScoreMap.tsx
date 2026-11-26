import { memo, useCallback, useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { loadDongPaths, pathId, type DongPath, type DongPaths } from '../lib/dongPaths'
import { SCORE_STEPS, scoreColor, type City } from '../lib/simulator'

// 행정동 경계를 직접 그린 SVG 지도. 배경 타일 없이 동 경계만 그리고, 동 안을 점수 색으로 칠한다.
// 드래그 = 이동, 휠·버튼 = 확대·축소(커서 기준). 확대하면 동 이름이 나온다.

const MAX_K = 40
const LABEL_K = 3 // 이 배율부터 동 이름을 보인다 (구를 고르면 대개 넘는다)
const FOCUS_K = 5
const FIT_MARGIN = 0.88 // 맞출 때 가장자리 여백
const EMPTY_FILL = 'url(#score-empty)'
const zoomButtons = (cityName: string) => [
  { label: '지도 확대', text: '+', factor: 1.6 },
  { label: '지도 축소', text: '−', factor: 1 / 1.6 },
  { label: `${cityName} 전체 보기`, text: '⤢', factor: 0 }, // 0 = 처음 배율로
]

interface View {
  k: number
  x: number
  y: number
}

// 동은 "구 동" id 로 가리킨다 (같은 동 이름이 여러 구에 있음, lib/dongPaths.ts pathId)
interface Props {
  city: City
  cityName: string
  scores: Map<string, number> // 동 id → 점수. 없는 동은 '자료 부족' 빗금
  title: string // 범례 제목 (예: "카페 · 개인 가게 점수")
  gu: string | null
  selected: string | null // 동 id
  onSelect: (id: string) => void
  focus: { dong: string; seq: number } | null // 바뀔 때마다 그 동으로 옮긴다
  className?: string
  // 아래는 점수가 아닌 값(유동인구 페이지의 생활인구 등)을 칠할 때만 바꾼다. 기본값은 조건 분석 점수
  steps?: readonly { color: string; label: string }[] // 범례. 진한 색(큰 값)부터
  colorOf?: (value: number) => string
  formatValue?: (value: number) => string // 말풍선 값
  emptyLabel?: string // 값이 없는 동 (빗금)
}

export default function ScoreMap({
  city,
  cityName,
  scores,
  title,
  gu,
  selected,
  onSelect,
  focus,
  className = '',
  steps = SCORE_STEPS,
  colorOf = scoreColor,
  formatValue = (v) => `${v.toFixed(1)}점`,
  emptyLabel = '자료 부족',
}: Props) {
  const [paths, setPaths] = useState<DongPaths | null>(null)
  const [error, setError] = useState('')
  const [hover, setHover] = useState<{ id: string; x: number; y: number } | null>(null)
  const [showLabels, setShowLabels] = useState(false)

  const boxRef = useRef<HTMLDivElement>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const gRef = useRef<SVGGElement>(null)
  const view = useRef<View>({ k: 1, x: 0, y: 0 })
  const drag = useRef<{ id: number; x: number; y: number; moved: number } | null>(null)

  useEffect(() => {
    let cancelled = false
    loadDongPaths(city)
      .then((p) => !cancelled && setPaths(p))
      .catch((err: unknown) => !cancelled && setError(err instanceof Error ? err.message : '동 경계를 불러오지 못했습니다.'))
    return () => {
      cancelled = true
    }
  }, [city])

  /** 화면 1px 이 viewBox 몇 단위인지 (확대 전 기준) */
  const unitsPerPx = useCallback(() => {
    const svg = svgRef.current
    return svg ? 1 / svg.getScreenCTM()!.a : 1
  }, [])

  // 변환을 DOM 에 바로 적용한다 (드래그 중 React 렌더를 피한다). animate 면 CSS 전환으로 부드럽게 옮긴다
  const apply = useCallback(
    (animate = false) => {
      const g = gRef.current
      if (!g) return
      const { k, x, y } = view.current
      g.classList.toggle('is-animating', animate)
      g.style.transform = `translate(${x}px, ${y}px) scale(${k})`
      // 글자 크기·외곽선은 화면에서 일정하게 보이도록 배율로 나눈다
      const u = unitsPerPx() / k
      g.style.setProperty('--label-size', `${11 * u}px`)
      g.style.setProperty('--label-halo', `${3 * u}px`)
      setShowLabels(k >= LABEL_K)
    },
    [unitsPerPx],
  )

  /** viewBox 안의 사각형(확대 전 좌표)이 화면에 꽉 차게 */
  const fitTo = useCallback(
    (bx: number, by: number, bw: number, bh: number, animate = true) => {
      if (!paths) return
      const [vx, vy, vw, vh] = paths.viewBox
      const k = Math.min(MAX_K, Math.max(1, Math.min(vw / bw, vh / bh) * FIT_MARGIN))
      view.current = { k, x: vx + vw / 2 - k * (bx + bw / 2), y: vy + vh / 2 - k * (by + bh / 2) }
      apply(animate)
    },
    [paths, apply],
  )

  // 구를 고르면 그 구가, 아니면 도시 전체가 꽉 차게
  useEffect(() => {
    const g = gRef.current
    if (!paths || !g) return
    const els = [...g.querySelectorAll<SVGPathElement>('path.dong-shape')].filter((el) => !gu || el.dataset.gu === gu)
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
    for (const el of els) {
      const b = el.getBBox()
      x0 = Math.min(x0, b.x)
      y0 = Math.min(y0, b.y)
      x1 = Math.max(x1, b.x + b.width)
      y1 = Math.max(y1, b.y + b.height)
    }
    if (els.length) fitTo(x0, y0, x1 - x0, y1 - y0)
  }, [paths, gu, fitTo])

  // 목록·순위에서 고른 동으로 옮긴다 (구 맞춤보다 뒤에 둬서 이긴다)
  useEffect(() => {
    if (!paths || !focus) return
    const dong = paths.dongs.find((d) => pathId(d) === focus.dong)
    if (!dong) return
    const [vx, vy, vw, vh] = paths.viewBox
    const k = Math.max(view.current.k, FOCUS_K)
    view.current = { k, x: vx + vw / 2 - k * dong.label[0], y: vy + vh / 2 - k * dong.label[1] }
    apply(true)
  }, [paths, focus, apply])

  // 창 크기가 바뀌면 글자 크기를 다시 맞춘다
  useEffect(() => {
    const box = boxRef.current
    if (!box || !paths) return
    const observer = new ResizeObserver(() => apply())
    observer.observe(box)
    return () => observer.disconnect()
  }, [paths, apply])

  const zoomAt = useCallback(
    (clientX: number, clientY: number, factor: number, animate = false) => {
      const svg = svgRef.current
      if (!svg) return
      const p = new DOMPoint(clientX, clientY).matrixTransform(svg.getScreenCTM()!.inverse())
      const { k, x, y } = view.current
      const k2 = Math.max(1, Math.min(MAX_K, k * factor))
      const r = k2 / k
      view.current = { k: k2, x: p.x - (p.x - x) * r, y: p.y - (p.y - y) * r }
      apply(animate)
    },
    [apply],
  )

  // 휠: React 의 onWheel 은 passive 라 기본 스크롤을 막을 수 없어 직접 붙인다
  useEffect(() => {
    const svg = svgRef.current
    if (!svg || !paths) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      zoomAt(e.clientX, e.clientY, Math.exp(-e.deltaY * 0.0018))
    }
    svg.addEventListener('wheel', onWheel, { passive: false })
    return () => svg.removeEventListener('wheel', onWheel)
  }, [paths, zoomAt])

  function onPointerDown(e: ReactPointerEvent<SVGSVGElement>) {
    if (e.button !== 0) return
    drag.current = { id: e.pointerId, x: e.clientX, y: e.clientY, moved: 0 }
  }

  function onPointerMove(e: ReactPointerEvent<SVGSVGElement>) {
    const box = boxRef.current!.getBoundingClientRect()
    const target = (e.target as Element).closest<SVGPathElement>('path.dong-shape')
    setHover(target ? { id: target.dataset.id!, x: e.clientX - box.left, y: e.clientY - box.top } : null)

    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    const dx = e.clientX - d.x
    const dy = e.clientY - d.y
    d.moved += Math.abs(dx) + Math.abs(dy)
    d.x = e.clientX
    d.y = e.clientY
    if (d.moved > 4) {
      if (!svgRef.current!.hasPointerCapture(e.pointerId)) svgRef.current!.setPointerCapture(e.pointerId)
      const u = unitsPerPx()
      view.current = { ...view.current, x: view.current.x + dx * u, y: view.current.y + dy * u }
      apply()
    }
  }

  function onPointerUp(e: ReactPointerEvent<SVGSVGElement>) {
    const d = drag.current
    drag.current = null
    if (!d || d.moved > 4) return
    // 끌지 않고 눌렀으면 동 선택
    const target = (e.target as Element).closest<SVGPathElement>('path.dong-shape')
    if (target) onSelect(target.dataset.id!)
  }

  function zoomButton(factor: number) {
    const r = svgRef.current!.getBoundingClientRect()
    zoomAt(r.left + r.width / 2, r.top + r.height / 2, factor, true)
  }

  function reset() {
    if (!paths) return
    view.current = { k: 1, x: 0, y: 0 }
    apply(true)
  }

  const hoverScore = hover ? scores.get(hover.id) : undefined
  const hoverPath = hover ? paths?.dongs.find((d) => pathId(d) === hover.id) : undefined
  const selectedPath = paths?.dongs.find((d) => pathId(d) === selected)

  return (
    <section ref={boxRef} className={`score-map panel relative overflow-hidden ${className}`} aria-label={`${cityName} 행정동별 ${title} 지도`}>
      {paths && (
        <svg
          ref={svgRef}
          viewBox={paths.viewBox.join(' ')}
          className="absolute inset-0 size-full"
          role="img"
          aria-label={`${title}. 동을 누르면 결과가 바뀝니다`}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={() => (drag.current = null)}
          onPointerLeave={() => setHover(null)}
        >
          <defs>
            {/* 자료 부족: 색 대신 빗금 (점수가 낮은 것과 구분) */}
            <pattern id="score-empty" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="6" height="6" fill="#f1eee4" />
              <line x1="0" y1="0" x2="0" y2="6" stroke="rgba(14,52,41,.22)" strokeWidth="1.6" />
            </pattern>
          </defs>
          <g ref={gRef} className="score-map-view">
            <Shapes dongs={paths.dongs} scores={scores} gu={gu} colorOf={colorOf} />
            {selectedPath && <path d={selectedPath.d} className="dong-selected" />}
            {showLabels && <Labels dongs={paths.dongs} gu={gu} selected={selected} />}
          </g>
        </svg>
      )}

      {hover && hoverPath && (
        <div className="score-map-tip" style={{ left: hover.x, top: hover.y }} role="status">
          <b>{hoverPath.name}</b> <span className="opacity-70">{hoverPath.gu}</span>{' '}
          {hoverScore === undefined ? emptyLabel : formatValue(hoverScore)}
          {hoverPath.note && <span className="opacity-70"> · {hoverPath.note}</span>}
        </div>
      )}

      <div className="absolute top-5 right-5 z-10 flex flex-col overflow-hidden rounded-full border border-line bg-garden-cream/90 shadow-[0_8px_24px_-12px_rgba(14,52,41,.35)] backdrop-blur-md">
        {zoomButtons(cityName).map((b) => (
          <button
            key={b.label}
            type="button"
            aria-label={b.label}
            title={b.label}
            onClick={() => (b.factor ? zoomButton(b.factor) : reset())}
            className="size-9 border-line font-dm-mono text-[15px] leading-none text-fg transition-colors not-last:border-b hover:bg-garden-deep hover:text-garden-cream"
          >
            {b.text}
          </button>
        ))}
      </div>

      <div className="pointer-events-none absolute bottom-5 left-5 z-10 rounded-2xl border border-line bg-garden-cream/90 px-4 py-3 shadow-[0_8px_24px_-12px_rgba(14,52,41,.35)] backdrop-blur-md">
        <p className="font-dm-mono text-[10px] tracking-[.1em] text-sub uppercase">{title}</p>
        <div className="mt-2 flex items-center gap-1">
          {[...steps].reverse().map((s) => (
            <span key={s.label} className="flex flex-col items-center gap-1">
              <span className="h-2.5 w-9 rounded-[2px] border border-garden-deep/25" style={{ background: s.color }} />
              <span className="font-dm-mono text-[9px] text-sub">{s.label}</span>
            </span>
          ))}
          <span className="ml-2 flex flex-col items-center gap-1">
            <svg className="h-2.5 w-9 rounded-[2px] border border-garden-deep/25" aria-hidden>
              <rect width="100%" height="100%" fill={EMPTY_FILL} />
            </svg>
            <span className="font-dm-mono text-[9px] text-sub">{emptyLabel}</span>
          </span>
        </div>
      </div>

      <p className="pointer-events-none absolute top-5 left-5 z-10 rounded-full bg-garden-cream/85 px-3 py-1 font-dm-mono text-[10px] tracking-[.04em] text-sub">
        드래그 이동 · 휠 확대 · 눌러서 선택
      </p>

      {!paths && !error && <p className="absolute inset-0 grid place-items-center text-[13px] text-sub">지도를 불러오는 중…</p>}
      {error && (
        <div className="absolute inset-x-5 bottom-24 z-10 rounded-xl border border-line bg-garden-cream/90 px-3 py-2 text-xs text-bad">{error}</div>
      )}
    </section>
  )
}

// 동 도형: 점수·구가 바뀔 때만 다시 그린다 (마우스 이동으로 말풍선이 바뀔 때는 그대로)
const Shapes = memo(function Shapes({
  dongs,
  scores,
  gu,
  colorOf,
}: {
  dongs: DongPath[]
  scores: Map<string, number>
  gu: string | null
  colorOf: (value: number) => string
}) {
  return (
    <>
      {dongs.map((d) => {
        const id = pathId(d)
        const score = scores.get(id)
        return (
          <path
            key={d.code}
            d={d.d}
            className={`dong-shape ${gu && d.gu !== gu ? 'is-dim' : ''}`}
            fill={score === undefined ? EMPTY_FILL : colorOf(score)}
            data-id={id}
            data-gu={d.gu}
          />
        )
      })}
    </>
  )
})

const Labels = memo(function Labels({ dongs, gu, selected }: { dongs: DongPath[]; gu: string | null; selected: string | null }) {
  return (
    <g className="dong-labels">
      {dongs
        .filter((d) => !gu || d.gu === gu)
        .map((d) => (
          <text key={d.code} x={d.label[0]} y={d.label[1]} textAnchor="middle" dominantBaseline="middle" className={pathId(d) === selected ? 'is-selected' : ''}>
            {d.name}
          </text>
        ))}
    </g>
  )
})
