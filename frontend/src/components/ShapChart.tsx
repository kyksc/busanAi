import { motion } from 'motion/react'
import { useState } from 'react'
import { EASE } from '../lib/transitions'
import type { PredictResponse } from '../types/api'

// F2: 요인별 SHAP 기여도. 가운데 0 기준선에서 유리하면 오른쪽, 불리하면 왼쪽으로 뻗는 막대.
// 색은 극성(유리/불리)만 나타내는 두 색이고, 색약에서도 구분되도록 검증했다 (dataviz validate_palette: 전 항목 통과).
// 극성은 색 말고도 방향(좌/우)과 부호(+/−)로 한 번 더 드러난다.
const UP = '#3070b8' // 유리 (차가운 쪽)
const DOWN = '#d96a3b' // 불리 (따뜻한 쪽)

const fmt = (v: number) => `${v >= 0 ? '+' : '−'}${Math.abs(v).toFixed(2)}`

export default function ShapChart({ prediction }: { prediction: PredictResponse }) {
  const data = [...prediction.positives, ...prediction.negatives].sort((a, b) => b.value - a.value)
  const max = Math.max(...data.map((d) => Math.abs(d.value)), 0.01)
  const [hover, setHover] = useState<string | null>(null)

  return (
    <section className="panel p-5">
      <header className="mb-4">
        <h2 className="font-dm-mono text-[11px] tracking-[.08em] text-fg uppercase">항목별 기여도</h2>
        <p className="mt-1 text-[13px] leading-snug text-sub">각 요인이 생존 점수를 얼마나 올리고 내렸는지</p>
      </header>

      {/* 방향 안내: 기준선 양쪽이 무엇을 뜻하는지 */}
      <div className="mb-2 grid grid-cols-2 font-dm-mono text-[10px] tracking-[.06em] text-sub">
        <span className="flex items-center gap-1.5 pr-2">
          <span className="size-2 rounded-[2px]" style={{ background: DOWN }} />← 불리
        </span>
        <span className="flex items-center justify-end gap-1.5 pl-2">
          유리 →<span className="size-2 rounded-[2px]" style={{ background: UP }} />
        </span>
      </div>

      {data.length === 0 && <p className="py-3 text-[13px] text-sub">이 결과에는 표시할 요인이 없어요.</p>}
      <ul className="relative" onMouseLeave={() => setHover(null)}>
        {/* 0 기준선 */}
        <span aria-hidden className="absolute inset-y-0 left-1/2 w-px -translate-x-1/2 bg-garden-deep/35" />

        {data.map((d, i) => {
          const up = d.value >= 0
          // 가장 큰 막대가 행 폭의 36%. 기준선에서 끝까지 50% 중 나머지는 값 글자 자리
          const width = (Math.abs(d.value) / max) * 36
          const dim = hover !== null && hover !== d.feature
          return (
            <li
              key={d.feature}
              className="relative py-2.5 transition-opacity duration-200"
              style={{ opacity: dim ? 0.4 : 1 }}
              onMouseEnter={() => setHover(d.feature)}
              aria-label={`${d.label}: ${fmt(d.value)} (${up ? '유리' : '불리'})`}
            >
              {/* 이름은 막대가 뻗는 반대쪽에 둬서 막대와 겹치지 않게 */}
              <p
                className={`relative mb-1.5 w-1/2 text-[13px] leading-snug break-keep text-fg ${
                  up ? 'pr-3 text-right' : 'ml-auto pl-3'
                }`}
              >
                {d.label}
              </p>
              <div className="relative h-3">
                <motion.div
                  className="absolute top-0 h-full"
                  style={{
                    background: up ? UP : DOWN,
                    width: `${width}%`,
                    // 바깥 끝만 4px 둥글게, 기준선 쪽은 각지게
                    borderRadius: up ? '0 4px 4px 0' : '4px 0 0 4px',
                    ...(up ? { left: '50%', originX: 0 } : { right: '50%', originX: 1 }),
                  }}
                  initial={{ scaleX: 0 }}
                  animate={{ scaleX: 1 }}
                  transition={{ duration: 0.7, ease: EASE, delay: 0.15 + i * 0.07 }}
                />
                {/* 값은 막대 끝 바깥에, 글자색으로 (막대 색 아님) */}
                <motion.span
                  className="absolute top-1/2 -translate-y-1/2 font-dm-mono text-[11px] text-fg tabular-nums"
                  style={up ? { left: `calc(50% + ${width}% + 6px)` } : { right: `calc(50% + ${width}% + 6px)` }}
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  transition={{ duration: 0.4, delay: 0.55 + i * 0.07 }}
                >
                  {fmt(d.value)}
                </motion.span>
              </div>
            </li>
          )
        })}
      </ul>

    </section>
  )
}
