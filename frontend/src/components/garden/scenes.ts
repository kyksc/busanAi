// 홈 "Business Garden" 캔버스 그림. 가게가 씨앗 → 뿌리 → 줄기 → 물 → 꽃으로 자라는 5장면.
// 각 장면은 p(0~1, 그 장면에 얼마나 들어와 있는지)에 따라 자라나듯 그려진다.

export const GARDEN = {
  deep: '#0e3429',
  leaf: '#1f6e55',
  cream: '#f5f0e4',
  sun: '#f4c744',
  rose: '#ed756c',
  sky: '#9bc2d3',
  clay: '#bd6e4a',
} as const

type Pt = [number, number]

export interface Sun {
  x: number
  y: number
  vx: number
  vy: number
  r: number
  life: number
}

const C = GARDEN
const lerp = (a: number, b: number, n: number) => a + (b - a) * n

function painter(x: CanvasRenderingContext2D) {
  const fill = (color: string, a = 1) => {
    x.globalAlpha = a
    x.fillStyle = color
  }
  const line = (a: Pt, b: Pt, width: number, color: string, alpha = 1) => {
    x.globalAlpha = alpha
    x.strokeStyle = color
    x.lineWidth = width
    x.lineCap = 'round'
    x.beginPath()
    x.moveTo(...a)
    x.lineTo(...b)
    x.stroke()
  }
  const dot = (a: Pt, r: number, color: string, alpha = 1) => {
    fill(color, alpha)
    x.beginPath()
    x.arc(a[0], a[1], r, 0, Math.PI * 2)
    x.fill()
  }
  const leaf = (px: number, py: number, rx: number, ry: number, angle: number, col: string, alpha = 1) => {
    x.save()
    x.translate(px, py)
    x.rotate(angle)
    fill(col, alpha)
    x.beginPath()
    x.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2)
    x.fill()
    x.restore()
  }
  return { fill, line, dot, leaf }
}

/** 01 IDEA — 흙 위의 씨앗과 첫 잎 */
function seed(x: CanvasRenderingContext2D, W: number, H: number, p: number) {
  const { fill, line, dot, leaf } = painter(x)
  const cx = W * 0.66
  const cy = H * 0.67
  fill(C.cream)
  x.fillRect(0, 0, W, H)
  fill(C.clay)
  x.fillRect(0, cy + 44, W, H - cy)
  for (let i = 0; i < 14; i++) dot([W * (i / 13), cy + 46 + Math.sin(i * 3) * 7], 2, C.deep, 0.23)
  dot([cx, cy], lerp(5, 17, p), C.deep)
  leaf(cx + 10 * p, cy - 14 * p, 4 + 8 * p, 8 + 15 * p, -0.7, C.leaf, p)
  line([cx, cy + 8 * p], [cx, cy + 33], 2, C.deep, 0.45 * p)
}

/** 02 RESEARCH — 땅속으로 뻗는 뿌리 */
function roots(x: CanvasRenderingContext2D, W: number, H: number, p: number) {
  const { fill, line, leaf } = painter(x)
  const cx = W * 0.66
  const cy = H * 0.58
  const base: Pt = [cx, cy + 60]
  // 원본은 윗부분을 지우지 않아 이전 프레임이 번져 남았다. 매 프레임 배경을 칠해 깔끔하게 그린다.
  fill(C.cream)
  x.fillRect(0, 0, W, H)
  fill(C.deep)
  x.fillRect(0, cy + 64, W, H)
  line([cx, cy], [cx, cy + 60], 8, C.clay, p)
  for (let i = 0; i < 8; i++) {
    const a = Math.PI * 0.18 + i * Math.PI * 0.08
    const len = (70 + i * 17) * p
    line(base, [cx + Math.cos(a) * len, cy + 60 + Math.sin(a) * len], 3, C.clay, 0.9 * p)
  }
  for (let i = 0; i < 7; i++) {
    const a = -2.65 + i * 0.45
    const end: Pt = [cx + Math.cos(a) * 110 * p, cy + 10 + Math.sin(a) * 80 * p]
    line([cx, cy + 11], end, 3, C.leaf, 0.8 * p)
    leaf(end[0], end[1], 16, 8, a, C.leaf, p)
  }
}

/** 03 PLAN — 방향을 잡는 줄기와 가지 */
function plan(x: CanvasRenderingContext2D, W: number, H: number, p: number) {
  const { fill, line, dot, leaf } = painter(x)
  const cx = W * 0.66
  const cy = H * 0.75
  fill(C.cream)
  x.fillRect(0, 0, W, H)
  fill(C.deep, 0.08)
  for (let i = 0; i < 11; i++) x.fillRect(0, cy + i * 24, W, 1)
  line([cx, cy], [cx, cy - 330 * p], 12, C.clay, p)
  const branches: [number, number][] = [[-0.7, 155], [-0.42, 235], [0.62, 155], [0.28, 260], [-0.95, 80]]
  for (const [a, len] of branches) {
    const e: Pt = [cx + Math.cos(a) * len * p, cy - 180 * p + Math.sin(a) * len * p]
    line([cx, cy - 170 * p], e, 7, C.clay, p)
    leaf(e[0], e[1], 21, 12, a, C.leaf, 0.95 * p)
    leaf(e[0] + 14, e[1] - 15, 14, 8, a + 0.4, C.sky, 0.8 * p)
  }
  dot([cx, cy - 335 * p], 16 * p, C.rose, 0.9 * p)
}

/** 04 FUNDING — 물줄기를 받아 무성해지는 나무 */
function funding(x: CanvasRenderingContext2D, W: number, H: number, p: number) {
  const { fill, line, dot, leaf } = painter(x)
  const cx = W * 0.66
  const cy = H * 0.72
  fill(C.sky)
  x.fillRect(0, 0, W, H)
  line([cx, cy], [cx, cy - 350 * p], 15, C.clay, p)
  const branches: [number, number][] = [[-0.85, 175], [-0.55, 250], [-0.22, 285], [0.34, 275], [0.63, 220], [0.92, 150]]
  const tints = [C.sun, C.rose, C.leaf]
  branches.forEach(([a, len], i) => {
    const start: Pt = [cx, cy - 150 * p]
    const end: Pt = [cx + Math.cos(a) * len * p, cy - 225 * p + Math.sin(a) * len * p]
    line(start, end, 8, C.clay, p)
    leaf(end[0], end[1], 30, 16, a, C.leaf, p)
    leaf(end[0] + Math.cos(a + 0.8) * 21, end[1] + Math.sin(a + 0.8) * 21, 22, 12, a + 0.8, tints[i % 3], p)
  })
  // 빗방울
  for (let i = 0; i < 12; i++) {
    const sx = W * 0.35 + (i % 5) * W * 0.1
    const sy = H * 0.18 + Math.floor(i / 5) * 75
    line([sx, sy], [sx + 4, sy + 18], 2, C.cream, 0.7 * p)
    dot([sx + 4, sy + 23], 3, C.cream, 0.8 * p)
  }
}

const BLOOM_LABELS = ['MARKET', 'LOCATION', 'FUNDING', 'CUSTOMERS', 'BUSINESS', 'IDEA', 'OPEN']

/** 05 OPEN — 꽃이 핀 나무와 주위를 도는 햇살 */
function bloom(x: CanvasRenderingContext2D, W: number, H: number, p: number, t: number) {
  const { fill, line, dot, leaf } = painter(x)
  const cx = W * 0.66
  const cy = H * 0.78
  fill(C.cream)
  x.fillRect(0, 0, W, H)
  fill(C.deep)
  x.fillRect(0, cy + 18, W, H - cy)
  line([cx, cy], [cx, cy - 380 * p], 19, C.clay, p)
  const branches: [number, number][] = [[-1.02, 205], [-0.72, 270], [-0.42, 340], [-0.1, 300], [0.28, 320], [0.62, 275], [0.94, 205]]
  branches.forEach(([a, len], i) => {
    const start: Pt = [cx, cy - 190 * p]
    const end: Pt = [cx + Math.cos(a) * len * p, cy - 265 * p + Math.sin(a) * len * p]
    line(start, end, 10, C.clay, p)
    for (let j = 0; j < 3; j++) {
      const q = a + (j - 1) * 0.24
      leaf(end[0] + Math.cos(q) * 28, end[1] + Math.sin(q) * 28, 38, 17, q, C.leaf, 0.94 * p)
    }
    const fx = end[0] + Math.cos(a) * 50
    const fy = end[1] + Math.sin(a) * 47
    dot([fx, fy], 18, C.rose, p)
    x.globalAlpha = p
    x.fillStyle = C.cream
    x.font = '500 9px "DM Mono", monospace'
    x.textAlign = 'center'
    x.fillText(BLOOM_LABELS[i], fx, fy + 3)
  })
  for (let i = 0; i < 25; i++) {
    const a = i * 2.4 + t * 0.025
    const r = 110 + (i % 5) * 42
    dot([cx + Math.cos(a) * r, cy - 230 + Math.sin(a) * r * 0.65], i % 4 === 0 ? 4 : 2, i % 4 === 0 ? C.sun : C.leaf, 0.7 * p)
  }
}

const SCENES = [seed, roots, plan, funding, bloom]
export const STAGE_COUNT = SCENES.length

/** progress(0~4)에 해당하는 장면을 그린다. 장면 경계에서는 p가 0으로 줄어 이전 그림이 접히고 다음 그림이 자란다 */
export function drawGarden(x: CanvasRenderingContext2D, W: number, H: number, progress: number, t: number) {
  const idx = Math.round(progress)
  const p = Math.max(0, Math.min(1, 1 - Math.abs(progress - idx) * 1.8))
  SCENES[idx]?.(x, W, H, p, t)
}

/** "ADD A LITTLE SUN" 햇살 입자 */
export function drawSuns(x: CanvasRenderingContext2D, suns: Sun[]): Sun[] {
  const { dot } = painter(x)
  const alive = suns.filter((s) => s.life > 0)
  for (const s of alive) {
    s.y -= s.vy
    s.x += s.vx
    s.life -= 0.012
    dot([s.x, s.y], s.r, C.sun, Math.max(0, s.life))
  }
  x.globalAlpha = 1
  return alive
}

export function spawnSuns(W: number, H: number): Sun[] {
  return Array.from({ length: 26 }, () => {
    const a = Math.random() * Math.PI * 2
    return {
      x: W * 0.63 + (Math.random() - 0.5) * 120,
      y: H * 0.56 + (Math.random() - 0.5) * 120,
      vx: Math.cos(a) * 1.3,
      vy: 1 + Math.random() * 2,
      r: 2 + Math.random() * 4,
      life: 1,
    }
  })
}
