import busan from '../data/population.json'
import seoul from '../data/population_seoul.json'

// 유동인구 페이지 데이터. 동별 정적 파일을 읽는다 (둘 다 생활인구 2023, 보행량 아님).
//   부산: scripts/build_population_json.py — 방문·직장·주거 구분, 시간대별 방문 인구
//   서울: scripts/build_population_seoul_json.py — 구분 없이 일평균 총생활인구 + 낮밤비·20~30대 비율

export type Slot = 'morning' | 'afternoon' | 'night'
export type City = 'busan' | 'seoul'

export const CITIES: { key: City; label: string }[] = [
  { key: 'busan', label: '부산' },
  { key: 'seoul', label: '서울' },
]
export const cityLabel = (city: City) => CITIES.find((c) => c.key === city)!.label

interface DongBase {
  id: string // '구 동' (서울은 같은 동 이름이 여러 구에 있다). 경계 지도(lib/dongPaths.ts pathId)와 같은 규칙
  name: string
  gu: string
  lat: number
  lng: number
}

export interface BusanDong extends DongBase {
  city: 'busan'
  visit: Record<Slot, number> // 시간대 평균 방문 인구 (2023 생활인구)
  work: number // 오후 평균 직장 인구
  home: number // 심야 평균 주거 인구
  moves: number | null // 일평균 이동건수 (2022-04~06). 사람 수가 아니다
}

export interface SeoulDong extends DongBase {
  city: 'seoul'
  total: number // 일평균 총생활인구 (2023)
  dayNight: number // 낮(11~17시) 평균 ÷ 밤(0~5시) 평균
  young: number // 20~39세 생활인구 비율 (0~1)
  perResident: number | null // 일평균 생활인구 ÷ 주민등록 인구
}

export type DongFlow = BusanDong | SeoulDong

export const DONGS: Record<City, DongFlow[]> = {
  busan: busan.dongs.map((d): BusanDong => ({ ...d, city: 'busan', id: `${d.gu} ${d.name}` })),
  seoul: seoul.dongs.map((d): SeoulDong => ({ ...d, city: 'seoul', id: `${d.gu} ${d.name}` })),
}

export const gusOf = (city: City) => [...new Set(DONGS[city].map((d) => d.gu))].sort((a, b) => a.localeCompare(b, 'ko'))

/** 검색·목록에 보이는 이름. 서울은 같은 동 이름이 여러 구에 있어 구를 붙인다 */
export const dongLabel = (d: DongFlow) => (d.city === 'seoul' ? d.id : d.name)

/** 원 크기·순위에 쓰는 값. 부산은 고른 시간대 방문 인구, 서울은 일평균 생활인구 (시간대 구분 자료가 없다) */
export const valueOf = (d: DongFlow, slot: Slot) => (d.city === 'busan' ? d.visit[slot] : d.total)

export const metricLabel = (city: City, slot: Slot) => (city === 'busan' ? `${slotLabel(slot)} 방문 인구` : '일평균 생활인구')

export const SLOTS: { key: Slot; label: string; hours: string }[] = [
  { key: 'morning', label: '오전', hours: '06–11시' },
  { key: 'afternoon', label: '오후', hours: '12–21시' },
  { key: 'night', label: '심야', hours: '22–05시' },
]

export const slotLabel = (slot: Slot) => SLOTS.find((s) => s.key === slot)!.label

const STEP_COLORS = ['#0e4d38', '#2b7a5a', '#579f7c', '#94c4a6', '#cfe3d3'] // 조건 분석 지도와 같은 색 (진한 것 = 많음)
const compact = new Intl.NumberFormat('ko-KR', { notation: 'compact', maximumFractionDigits: 1 })

/**
 * 지도 색 단계. 값이 한쪽으로 몰려 있어(도심 몇 곳만 큼) 같은 간격 대신 그 도시 동들의 5분위로 나눈다.
 * 부산은 시간대를 바꿔도 색을 비교할 수 있게 세 시간대 값을 모두 모아 나눈다.
 */
export function flowSteps(city: City) {
  const values = DONGS[city].flatMap((d) => (d.city === 'busan' ? Object.values(d.visit) : [d.total])).sort((a, b) => a - b)
  const at = (q: number) => values[Math.floor(q * (values.length - 1))]
  const cuts = [at(0.8), at(0.6), at(0.4), at(0.2)]
  const steps = cuts.map((min, i) => ({ min, color: STEP_COLORS[i], label: `${compact.format(min)}+` }))
  steps.push({ min: -Infinity, color: STEP_COLORS[4], label: `${compact.format(cuts[3])} 미만` })
  return steps
}

/** 많은 순으로 정렬한 새 배열 */
export const byValue = (dongs: DongFlow[], slot: Slot) => [...dongs].sort((a, b) => valueOf(b, slot) - valueOf(a, slot))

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
