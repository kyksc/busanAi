import { Bar, BarChart, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { PredictResponse } from '../types/api'

// recharts는 SVG 속성이라 CSS 변수 대신 index.css 토큰과 같은 값을 직접 쓴다
const TEXT = '#EEF0F5'
const SUB = '#8A8F9C'
const LINE = 'rgba(255,255,255,0.09)'
const GOOD = '#5AA8FF'
const BAD = '#FF6B6B'

// F2: 요인별 SHAP 기여도 가로 막대 차트
export default function ShapChart({ prediction }: { prediction: PredictResponse }) {
  const data = [...prediction.positives, ...prediction.negatives].sort((a, b) => b.value - a.value)

  return (
    <div className="panel p-5">
      <h2 className="mb-2 text-sm font-semibold text-fg">항목별 기여도</h2>
      <ResponsiveContainer width="100%" height={data.length * 44 + 20}>
        <BarChart data={data} layout="vertical" margin={{ left: 8, right: 16 }}>
          <XAxis type="number" tick={{ fontSize: 12, fill: SUB }} stroke={LINE} />
          <YAxis type="category" dataKey="label" width={180} tick={{ fontSize: 12, fill: TEXT }} stroke={LINE} />
          <Tooltip
            formatter={(v) => Number(v).toFixed(2)}
            cursor={{ fill: 'rgba(255,255,255,0.04)' }}
            contentStyle={{ background: '#10131B', border: `1px solid ${LINE}`, borderRadius: 12 }}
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
