import { useReducedMotion } from 'motion/react'
import { useEffect, useState, type CSSProperties } from 'react'
import { GARDEN } from './garden/scenes'

// 서브 페이지 정원 배경에 가끔 지나가는 것들: 새 떼가 하늘을 가로지르거나 꽃잎이 바람에 흩날린다.
// 무엇이, 언제, 어디로 지나갈지는 매번 무작위. 움직임은 모두 CSS 애니메이션(index.css .bird / .petal)이고
// 여기서는 등장 시점과 값만 정한다.

const FIRST = [2, 4] // 첫 등장까지 (초)
const GAP = [6, 14] // 그다음부터 등장 간격 (초)
const PETAL_COLORS = [GARDEN.rose, GARDEN.sun, GARDEN.sky, '#f2b8a8']

interface Item {
  key: string
  kind: 'bird' | 'petal'
  style: CSSProperties
  inner: CSSProperties
}
interface Wave {
  id: number
  items: Item[]
}

const rand = (min: number, max: number) => min + Math.random() * (max - min)
const pick = <T,>(list: readonly T[]) => list[Math.floor(Math.random() * list.length)]
const vars = (v: Record<string, string | number>) => v as CSSProperties

/** 새 1~3마리가 한쪽에서 반대쪽으로 날아간다 */
function birds(): { items: Item[]; life: number } {
  const y = rand(8, 36)
  const dur = rand(16, 24)
  const reverse = Math.random() < 0.5
  const items = Array.from({ length: Math.floor(rand(1, 4)) }, (_, i) => {
    const delay = i === 0 ? 0 : rand(0.3, 1.4)
    const size = rand(0.7, 1.1)
    return {
      key: `b${i}`,
      kind: 'bird' as const,
      style: vars({
        top: `calc(${y}vh + ${i === 0 ? 0 : rand(-22, 22)}px)`,
        animationDuration: `${dur}s`,
        animationDelay: `${delay}s`,
        animationDirection: reverse ? 'reverse' : 'normal',
      }),
      inner: vars({
        '--flap': `${rand(0.32, 0.5)}s`,
        '--bob': `${rand(2, 3)}s`,
        '--sx': reverse ? -size : size, // 반대로 날 때는 좌우를 뒤집는다
        '--sy': size,
      }),
    }
  })
  return { items, life: dur + 1.5 }
}

/** 꽃잎 3~6장이 한 지점 근처에서 떨어져 바람 방향으로 흩날린다 */
function petals(): { items: Item[]; life: number } {
  const base = rand(10, 85)
  const wind = rand(-10, 22) // vw. 대체로 오른쪽으로 분다
  let life = 0
  const items = Array.from({ length: Math.floor(rand(3, 7)) }, (_, i) => {
    const delay = rand(0, 2.5)
    const dur = rand(10, 15)
    life = Math.max(life, delay + dur)
    return {
      key: `p${i}`,
      kind: 'petal' as const,
      style: vars({
        left: `${base + rand(-10, 10)}vw`,
        animationDuration: `${dur}s`,
        animationDelay: `${delay}s`,
        '--dx': `${wind + rand(-6, 6)}vw`,
      }),
      inner: vars({
        background: pick(PETAL_COLORS),
        scale: `${rand(0.8, 1.35)}`,
        '--swing': `${rand(2, 3.4)}s`,
      }),
    }
  })
  return { items, life: life + 0.5 }
}

export default function GardenAmbient() {
  const reduce = useReducedMotion()
  const [waves, setWaves] = useState<Wave[]>([])

  useEffect(() => {
    if (reduce) return
    let id = 0
    const timers = new Set<ReturnType<typeof setTimeout>>()
    const later = (sec: number, fn: () => void) => {
      const t = setTimeout(() => {
        timers.delete(t)
        fn()
      }, sec * 1000)
      timers.add(t)
    }

    const spawn = () => {
      // 탭이 가려져 있으면 애니메이션이 멈춰 쌓이기만 하므로 건너뛴다
      if (!document.hidden) {
        const { items, life } = Math.random() < 0.45 ? birds() : petals()
        const wave = { id: id++, items }
        setWaves((prev) => [...prev, wave])
        later(life, () => setWaves((prev) => prev.filter((w) => w !== wave)))
      }
      later(rand(GAP[0], GAP[1]), spawn)
    }
    later(rand(FIRST[0], FIRST[1]), spawn)

    return () => timers.forEach(clearTimeout)
  }, [reduce])

  if (reduce) return null
  return (
    <>
      {waves.flatMap((w) =>
        w.items.map((it) =>
          it.kind === 'bird' ? (
            <div key={`${w.id}${it.key}`} className="bird" style={it.style}>
              <div className="bird__body" style={it.inner}>
                <svg viewBox="-15 -8 30 12" className="bird__wings">
                  <path d="M0 0 Q -6 -7 -14 -3 M0 0 Q 6 -7 14 -3" />
                </svg>
              </div>
            </div>
          ) : (
            <div key={`${w.id}${it.key}`} className="petal" style={it.style}>
              <div className="petal__leaf" style={it.inner} />
            </div>
          ),
        ),
      )}
    </>
  )
}
