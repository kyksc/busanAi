import { motion, useReducedMotion, type Transition } from 'motion/react'
import type { ReactNode } from 'react'
import { EASE } from '../../lib/transitions'
import { GARDEN } from '../garden/scenes'
import { K, T } from './motion'

// 채팅 왼쪽 빈 공간의 작은 정원. 질문 하나에 식물 하나를 심는다 (최대 MAX_PLANTS).
// 각 식물은 답변을 기다리는 동안 씨앗 → 줄기 → 잎 → 꽃봉오리로 자라고(T.expandAt에 맞춤),
// 답변 카드가 펼쳐지면(bloom) 자기만의 모양으로 꽃이 핀다. 앞서 핀 꽃들은 그대로 남는다.

export const MAX_PLANTS = 7

export interface GardenPlant {
  id: string
  bloom: boolean
  restored?: boolean // 저장된 대화에서 되살린 식물. 다시 자라지 않고 다 큰 모습으로 시작한다
}

const GROW = T.expandAt * K // 씨앗부터 꽃봉오리까지 걸리는 시간(초)
const GROUND = 320 // 땅 높이 (viewBox 0 0 240 340 기준)
const STEM_MAX = 230 // 가장 큰 식물의 줄기 길이

type Pt = [number, number]

// ── 꽃 7종. 모두 (0,0)이 줄기 끝이다 ──────────────────────
interface Flower {
  name: string
  bud: string // 꽃봉오리 색
  origin: [number, number] // 필 때 커지는 기준점 (fill-box 비율). 위로 피는 꽃은 아래쪽
  draw: ReactNode
}

const ring = (n: number, render: (deg: number) => ReactNode) =>
  Array.from({ length: n }, (_, i) => render((360 / n) * i))

const FLOWERS: Flower[] = [
  {
    name: 'rose',
    bud: GARDEN.rose,
    origin: [0.5, 0.5],
    draw: (
      <>
        {ring(6, (d) => (
          <ellipse key={d} cy={-16} rx={8.5} ry={15} fill={GARDEN.rose} transform={`rotate(${d})`} />
        ))}
        <circle r={8} fill={GARDEN.sun} />
      </>
    ),
  },
  {
    name: 'tulip',
    bud: GARDEN.clay,
    origin: [0.5, 1],
    draw: (
      <>
        <path d="M0 4 C -15 0, -15 -22, -7 -29 C -3 -21, 3 -21, 7 -29 C 15 -22, 15 0, 0 4 Z" fill={GARDEN.clay} />
        <path d="M0 4 C -9 -2, -9 -21, 0 -31 C 9 -21, 9 -2, 0 4 Z" fill={GARDEN.rose} />
      </>
    ),
  },
  {
    name: 'daisy',
    bud: GARDEN.sky,
    origin: [0.5, 0.5],
    draw: (
      <>
        {ring(12, (d) => (
          <ellipse key={d} cy={-14} rx={3.6} ry={11} fill={GARDEN.sky} transform={`rotate(${d})`} />
        ))}
        <circle r={6.5} fill={GARDEN.sun} />
      </>
    ),
  },
  {
    name: 'lavender',
    bud: '#7a9cc6',
    origin: [0.5, 1],
    draw: (
      <>
        {Array.from({ length: 8 }, (_, i) => (
          <circle
            key={i}
            cx={i % 2 ? 3 : -3}
            cy={-i * 5.5}
            r={4.4 - i * 0.35}
            fill={i % 3 === 0 ? GARDEN.sky : '#7a9cc6'}
          />
        ))}
      </>
    ),
  },
  {
    name: 'sunflower',
    bud: GARDEN.sun,
    origin: [0.5, 0.5],
    draw: (
      <>
        {ring(16, (d) => (
          <ellipse key={d} cy={-16} rx={4.6} ry={10} fill={GARDEN.sun} transform={`rotate(${d})`} />
        ))}
        <circle r={9.5} fill="#7a4a2a" />
        {ring(6, (d) => (
          <circle key={d} cy={-4.5} r={1.2} fill={GARDEN.deep} transform={`rotate(${d})`} />
        ))}
      </>
    ),
  },
  {
    name: 'poppy',
    bud: GARDEN.rose,
    origin: [0.5, 0.5],
    draw: (
      <>
        {ring(4, (d) => (
          <circle key={d} cy={-10} r={12} fill={GARDEN.rose} fillOpacity={0.9} transform={`rotate(${d + 45})`} />
        ))}
        <circle r={5.5} fill={GARDEN.deep} />
      </>
    ),
  },
  {
    name: 'star',
    bud: GARDEN.clay,
    origin: [0.5, 0.5],
    draw: (
      <>
        {ring(5, (d) => (
          <path
            key={d}
            d="M0 0 C 7 -6, 6 -17, 0 -24 C -6 -17, -7 -6, 0 0 Z"
            fill={GARDEN.clay}
            transform={`rotate(${d})`}
          />
        ))}
        <circle r={4} fill={GARDEN.sun} />
      </>
    ),
  },
]

// ── 심는 자리. 첫 꽃은 가운데 가장 크게, 이후 양옆·앞으로 낮게 채운다 ──
// 나중에 심는 식물이 앞(위에 그려짐)에 오므로 뒤로 갈수록 키가 작다
const SLOTS = [
  { x: 120, h: 1, sway: 1 },
  { x: 78, h: 0.8, sway: -1 },
  { x: 162, h: 0.84, sway: 1 },
  { x: 44, h: 0.6, sway: -1 },
  { x: 198, h: 0.66, sway: 1 },
  { x: 100, h: 0.46, sway: -1 },
  { x: 142, h: 0.52, sway: 1 },
]

/** 줄기 두 구간(3차 베지어)의 제어점 */
function stemCurves(x: number, len: number, w: number): [Pt, Pt, Pt, Pt][] {
  const y = (k: number) => GROUND - len * k
  const mid: Pt = [x + w, y(0.55)]
  return [
    [[x, GROUND], [x - w * 1.3, y(0.2)], [x + w * 1.6, y(0.38)], mid],
    [mid, [x + w * 0.4, y(0.72)], [x - w * 0.8, y(0.88)], [x, y(1)]],
  ]
}

function bezier([a, b, c, d]: [Pt, Pt, Pt, Pt], t: number): Pt {
  const s = 1 - t
  const f = (i: 0 | 1) => s * s * s * a[i] + 3 * s * s * t * b[i] + 3 * s * t * t * c[i] + t * t * t * d[i]
  return [f(0), f(1)]
}

const LEAF = 'M0 0 C 12 -14, 34 -14, 46 0 C 34 10, 12 10, 0 0 Z'

function Plant({ slot, flower, bloom, restored }: { slot: number; flower: Flower; bloom: boolean; restored?: boolean }) {
  const reducedMotion = useReducedMotion()
  const reduce = reducedMotion || restored
  const { x, h, sway } = SLOTS[slot]
  const len = STEM_MAX * h
  const curves = stemCurves(x, len, 6 * sway)
  const top = curves[1][3]
  const d = `M${curves[0][0].join(' ')} ${curves.map((c) => `C ${c.slice(1).map((p) => p.join(' ')).join(', ')}`).join(' ')}`
  // 줄기 위 u(0~1) 지점. 앞 절반은 첫 구간, 뒤 절반은 둘째 구간
  const at = (u: number) => (u < 0.5 ? bezier(curves[0], u * 2) : bezier(curves[1], u * 2 - 1))
  const leaves = (h >= 0.8 ? [0.16, 0.36, 0.58] : [0.2, 0.46]).map((u, i) => ({
    u,
    pos: at(u),
    angle: (i % 2 === 0) === sway > 0 ? -155 + i * 6 : -25 - i * 6,
    size: 0.55 + 0.4 * h - i * 0.08,
  }))
  const scale = 0.75 + 0.25 * h

  // 성장 구간 [from, to] (0~1, GROW 기준). 동작 줄이기면 바로 다 자란 모습으로
  const span = (from: number, to: number): Transition =>
    reduce ? { duration: 0 } : { delay: from * GROW, duration: (to - from) * GROW, ease: EASE }

  return (
    // 밑동을 축으로 살랑인다 (chat.css .plant-sway). 식물마다 박자를 어긋나게
    <g
      className="plant-sway"
      style={{ transformOrigin: `${x}px ${GROUND}px`, animationDelay: `${-slot * 0.9}s` }}
    >
      {/* 씨앗 */}
      <motion.ellipse
        cx={x}
        cy={GROUND - 3}
        rx={5}
        ry={4}
        fill={GARDEN.deep}
        initial={{ opacity: 0, y: -14 }}
        animate={{ opacity: 1, y: 0 }}
        transition={span(0, 0.12)}
      />

      <motion.path
        d={d}
        fill="none"
        stroke={GARDEN.leaf}
        strokeWidth={3 + h}
        strokeLinecap="round"
        initial={{ pathLength: 0 }}
        animate={{ pathLength: 1 }}
        transition={span(0.12, 0.85)}
      />

      {leaves.map((l) => (
        <g key={l.u} transform={`translate(${l.pos.join(' ')}) rotate(${l.angle}) scale(${l.size})`}>
          {/* 줄기가 그 높이에 닿을 즈음 돋는다 */}
          <motion.g
            initial={{ scale: 0 }}
            animate={{ scale: 1 }}
            transition={span(0.12 + l.u * 0.6, 0.32 + l.u * 0.6)}
            style={{ originX: 0, originY: 0.5 }}
          >
            <path d={LEAF} fill={GARDEN.leaf} />
            <path d="M4 0 L 38 0" stroke={GARDEN.deep} strokeOpacity={0.35} strokeWidth={1.2} strokeLinecap="round" />
          </motion.g>
        </g>
      ))}

      <g transform={`translate(${top.join(' ')}) scale(${scale})`}>
        {/* 꽃봉오리: 줄기가 다 자랄 즈음 맺히고, 꽃이 피면 사라진다 */}
        <motion.g
          initial={{ scale: 0 }}
          animate={{ scale: bloom ? 0 : 1 }}
          transition={bloom ? { duration: reduce ? 0 : 0.25 } : span(0.82, 1)}
          style={{ originX: 0.5, originY: 1 }}
        >
          <path d="M0 2 C -10 -2, -8 -14, 0 -22 C 8 -14, 10 -2, 0 2 Z" fill={flower.bud} />
          <path d="M0 4 C -7 2, -8 -4, -6 -8 L 0 -2 L 6 -8 C 8 -4, 7 2, 0 4 Z" fill={GARDEN.leaf} />
        </motion.g>

        {/* 꽃: 이 질문의 답변 카드가 펼쳐지는 순간 핀다 */}
        <motion.g
          initial={{ scale: 0, rotate: -40, opacity: 0 }}
          animate={bloom ? { scale: 1, rotate: 0, opacity: 1 } : { scale: 0, rotate: -40, opacity: 0 }}
          transition={reduce ? { duration: 0 } : { type: 'spring', stiffness: 160, damping: 14 }}
          style={{ originX: flower.origin[0], originY: flower.origin[1] }}
        >
          {flower.draw}
        </motion.g>
      </g>
    </g>
  )
}

interface Props {
  plants: GardenPlant[] // 심은 순서대로, 최대 MAX_PLANTS
}

export default function ChatGarden({ plants }: Props) {
  const reduce = useReducedMotion()
  const growing = plants.some((p) => !p.bloom)
  const bloomed = plants.filter((p) => p.bloom).length

  return (
    <motion.figure
      className="flex flex-col items-center"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      aria-hidden
    >
      <svg viewBox="0 0 240 340" className="w-full overflow-visible">
        {/* 흙두둑: 심은 식물 수만큼 옆으로 넓어진다 */}
        <motion.ellipse
          cx={120}
          cy={GROUND + 3}
          ry={9}
          fill={GARDEN.clay}
          fillOpacity={0.35}
          initial={{ rx: plants[0]?.restored ? 40 + plants.length * 12 : 0 }}
          animate={{ rx: 40 + plants.length * 12 }}
          transition={reduce ? { duration: 0 } : { duration: 0.6, ease: EASE }}
        />
        {plants.map((p, i) => (
          <Plant key={p.id} slot={i} flower={FLOWERS[i]} bloom={p.bloom} restored={p.restored} />
        ))}
      </svg>

      <figcaption className="mt-3 font-dm-mono text-[10px] tracking-[.1em] text-sub uppercase">
        {growing ? (
          <span className="plant-label">Growing your idea</span>
        ) : (
          <span>
            <span className="text-garden-rose">
              {bloomed} / {MAX_PLANTS}
            </span>{' '}
            {bloomed === MAX_PLANTS ? 'Garden in full bloom' : 'In bloom'}
          </span>
        )}
      </figcaption>
    </motion.figure>
  )
}
