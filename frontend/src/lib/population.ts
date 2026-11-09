import data from '../data/population.json'

// 유동인구 페이지 데이터. scripts/build_population_json.py 가 만든 동별 정적 파일을 읽는다.

export type Slot = 'morning' | 'afternoon' | 'night'

export interface DongFlow {
  name: string
  gu: string
  lat: number
  lng: number
  visit: Record<Slot, number> // 시간대 평균 방문 인구 (2023 생활인구)
  work: number // 오후 평균 직장 인구
  home: number // 심야 평균 주거 인구
  moves: number | null // 일평균 이동건수 (2022-04~06). 사람 수가 아니다
}

export const DONGS: DongFlow[] = data.dongs

export const SLOTS: { key: Slot; label: string; hours: string }[] = [
  { key: 'morning', label: '오전', hours: '06–11시' },
  { key: 'afternoon', label: '오후', hours: '12–21시' },
  { key: 'night', label: '심야', hours: '22–05시' },
]

export const GUS = [...new Set(DONGS.map((d) => d.gu))].sort((a, b) => a.localeCompare(b, 'ko'))

export const slotLabel = (slot: Slot) => SLOTS.find((s) => s.key === slot)!.label

/** 시간대를 바꿔도 원 크기를 비교할 수 있게 모든 시간대의 최댓값을 기준으로 삼는다 */
export const MAX_VISIT = Math.max(...DONGS.flatMap((d) => Object.values(d.visit)))

/** 많은 순으로 정렬한 새 배열 */
export const byVisit = (dongs: DongFlow[], slot: Slot) => [...dongs].sort((a, b) => b.visit[slot] - a.visit[slot])

export function median(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b)
  const mid = sorted.length >> 1
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2
}

export const formatCount = (n: number) => n.toLocaleString('ko-KR')

/**
 * 생활인구 '주거'(심야 평균)가 주민등록 인구와 크게 어긋나는 동. 원본 자료 문제라 값은 고치지 않고 화면에 주의만 표시한다.
 * 기준: 생활_주거_심야 ÷ 동총인구(주민등록, 2023-12)가 0.4 미만 또는 1.5 초과 (205개 동 중앙값 0.86).
 * 출처: data/processed/N_allfeat/val.parquet 에서 2026-11-09 계산. 방문 인구 순위에는 영향 없음.
 */
export const HOME_OUTLIERS: Record<string, { registered: number; ratio: number }> = {
  영주1동: { registered: 4408, ratio: 0.08 },
  초량6동: { registered: 5398, ratio: 0.26 },
  좌천동: { registered: 11333, ratio: 0.34 },
  영선1동: { registered: 3702, ratio: 0.38 },
  남포동: { registered: 807, ratio: 2.58 },
  중앙동: { registered: 3077, ratio: 2.09 },
}

export function homeOutlierNote(name: string) {
  const o = HOME_OUTLIERS[name]
  if (!o) return null
  const how = o.ratio < 1 ? `${Math.round(o.ratio * 100)}%만` : `${o.ratio.toFixed(1)}배로`
  return `원본 자료에서 이 동의 주거 인구가 주민등록 인구(${formatCount(o.registered)}명)의 ${how} 잡혀 있어 실제와 다를 수 있어요.`
}
