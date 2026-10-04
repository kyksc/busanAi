import type { CSSProperties } from 'react'
import type { Answer } from './mock'

export default function ReasonList({ reasons }: { reasons: Answer['reasons'] }) {
  return (
    <ul className="mt-6 border-t border-line pt-4">
      {reasons.map(([label, delta], i) => (
        <li
          key={label}
          className="reason flex items-center justify-between py-2"
          style={{ '--i': i } as CSSProperties}
        >
          <span className="text-[15px] text-fg">{label}</span>
          <span className={`font-dm-mono text-[14px] font-medium tabular-nums ${delta >= 0 ? 'text-good' : 'text-bad'}`}>
            {delta >= 0 ? `+${delta}` : `−${Math.abs(delta)}`}
          </span>
        </li>
      ))}
    </ul>
  )
}
