import { useEffect, useRef, type RefObject } from 'react'
import { drawGarden, drawSuns, type Sun } from './scenes'

interface Props {
  /** 목표 장면 위치(0~4). 스크롤이 바꾸고, 캔버스는 이 값을 부드럽게 따라간다 */
  targetRef: RefObject<number>
  /** 햇살 입자 목록. 버튼이 여기에 추가하고 캔버스가 그리며 소모한다 */
  sunsRef: RefObject<Sun[]>
}

export default function GardenCanvas({ targetRef, sunsRef }: Props) {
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
      drawGarden(x, W, H, progress, t)
      sunsRef.current = drawSuns(x, sunsRef.current)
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
  }, [targetRef, sunsRef])

  return (
    <canvas
      ref={canvasRef}
      className="pointer-events-none fixed inset-0 z-0 size-full"
      aria-label="씨앗에서 나무로 자라는 가게를 그린 그림"
      role="img"
    />
  )
}
