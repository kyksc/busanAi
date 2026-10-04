import { Bar, BarChart, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { PredictResponse } from '../types/api'

// recharts는 SVG 속성이라 CSS 변수 대신 index.css 토큰과 같은 값을 직접 쓴다
const TEXT = '#0e3429'
const SUB = '#5d7168'
const LINE = 'rgba(14,52,41,0.14)'
const GOOD = '#1f6e55'
const BAD = '#ed756c'

// F2: 요인별 SHAP 기여도 가로 막대 차트
export default function ShapChart({ prediction }: { prediction: PredictResponse }) {
  const data = [...prediction.positives, ...prediction.negatives].sort((a, b) => b.value - a.value)

  return (
    <div className="panel p-5">
      <h2 className="mb-3 font-dm-mono text-[11px] tracking-[.08em] text-fg uppercase">항목별 기여도</h2>
      <ResponsiveContainer width="100%" height={data.length * 44 + 20}>
        <BarChart data={data} layout="vertical" margin={{ left: 8, right: 16 }}>
          <XAxis type="number" tick={{ fontSize: 12, fill: SUB }} stroke={LINE} />
          <YAxis type="category" dataKey="label" width={180} tick={{ fontSize: 12, fill: TEXT }} stroke={LINE} />
          <Tooltip
            formatter={(v) => Number(v).toFixed(2)}
            cursor={{ fill: 'rgba(14,52,41,0.05)' }}
            contentStyle={{ background: '#f5f0e4', border: `1px solid ${LINE}`, borderRadius: 12 }}
            labelStyle={{ color: TEXT }}
            itemStyle={{ color: TEXT }}
          />
          <ReferenceLine x={0} stroke={SUB} />
          <Bar dataKey="value" name="기여도">
            {data.map((d) => (
              <Cell key={d.feature} fill={d.value >= 0 ? GOOD : BAD} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
