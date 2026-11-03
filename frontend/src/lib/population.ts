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
