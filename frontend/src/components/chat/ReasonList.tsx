import type { CSSProperties } from 'react'
import type { ShapFactor } from '../../types/api'

// 답변 카드의 근거 목록. 값은 SHAP 기여도(양수 = 생존에 유리)이고, 유리한 것부터 위에 둔다
export default function ReasonList({ factors }: { factors: ShapFactor[] }) {
  const sorted = [...factors].sort((a, b) => b.value - a.value)
  if (sorted.length === 0) return null // 상식과 반대인 요인을 빼서 0개가 될 수 있다 (빈 테두리만 남지 않게)
  return (
    <ul className="mt-6 border-t border-line pt-4">
      {sorted.map((f, i) => (
        <li
          key={f.feature}
          className="reason flex items-center justify-between gap-4 py-2"
          style={{ '--i': i } as CSSProperties}
        >
          <span className="text-[15px] text-fg">{f.label}</span>
          <span className={`font-dm-mono text-[14px] font-medium tabular-nums ${f.value >= 0 ? 'text-good' : 'text-bad'}`}>
            {f.value >= 0 ? '+' : '−'}
            {Math.abs(f.value).toFixed(2)}
          </span>
        </li>
      ))}
    </ul>
  )
}
