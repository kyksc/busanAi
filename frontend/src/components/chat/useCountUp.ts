import { useEffect, useState } from 'react'

/** active가 true가 되는 순간부터 0 → target 으로 ease-out cubic 카운트업. instant면 바로 target.
 *  점수는 소수 첫째 자리까지 오므로 0.1 단위로 올라가고, 마지막에는 target 그대로 멈춘다 */
export function useCountUp(target: number, durationMs: number, active: boolean, instant = false) {
  const [value, setValue] = useState(instant ? target : 0)

  useEffect(() => {
    if (!active || instant) return
    let raf = 0
    const start = performance.now()
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs)
      setValue(t < 1 ? Math.round(target * (1 - Math.pow(1 - t, 3)) * 10) / 10 : target)
      if (t < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [target, durationMs, active, instant])

  return instant ? target : value
}
