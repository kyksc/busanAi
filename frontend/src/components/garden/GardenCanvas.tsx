import { useEffect, useRef, type RefObject } from 'react'
import { addSun, createSunlight, drawGarden, drawSunlight, plantFocus, withWarmth } from './scenes'

interface Props {
  /** 목표 장면 위치(0~4). 스크롤이 바꾸고, 캔버스는 이 값을 부드럽게 따라간다 */
  targetRef: RefObject<number>
  /** "ADD A LITTLE SUN" 요청 수. 버튼이 올리고, 캔버스가 현재 장면 위치에 맞춰 해를 띄우며 소모한다 */
  sunRequestsRef: RefObject<number>
}

export default function GardenCanvas({ targetRef, sunRequestsRef }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    const x = canvas?.getContext('2d')
    if (!canvas || !x) return

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    let W = 0
    let H = 0
    let progress = targetRef.current
    let t = 0
    let raf = 0
    const sunlight = createSunlight()

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio, 2)
      W = window.innerWidth
      H = window.innerHeight
      canvas.width = W * dpr
      canvas.height = H * dpr
      x.setTransform(dpr, 0, 0, dpr, 0, 0)
    }

    const frame = () => {
      // 목표 장면을 지수적으로 따라가며 자라는 느낌을 낸다 (동작 줄이기면 더 빨리 도착)
      progress += (targetRef.current - progress) * (reduced ? 0.25 : 0.075)
      for (; sunRequestsRef.current > 0; sunRequestsRef.current--) addSun(sunlight, W, H, progress)
      const focus = plantFocus(W, H, progress)
      withWarmth(x, focus, sunlight.warmth, () => drawGarden(x, W, H, progress, t))
      drawSunlight(x, sunlight, focus, t, reduced)
      t++
      raf = requestAnimationFrame(frame)
    }

    resize()
    window.addEventListener('resize', resize)
    raf = requestAnimationFrame(frame)
    // 다른 페이지로 나가면 그리기 루프와 리스너를 반드시 정리한다 (SPA라 페이지가 사라져도 루프는 남는다)
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', resize)
    }
  }, [targetRef, sunRequestsRef])

  return (
    <canvas
      ref={canvasRef}
      className="pointer-events-none fixed inset-0 z-0 size-full"
      aria-label="씨앗에서 나무로 자라는 가게를 그린 그림"
      role="img"
    />
  )
}
