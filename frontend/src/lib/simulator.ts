import type { PredictResponse, ShapFactor } from '../types/api'

// 조건 분석 페이지 데이터. scripts/build_simulator_json.py 가 model/t_bc3h_all/{city}/area_scores.json(새 점수 공식)으로 만든
// public/data/simulator_{city}.json 을 그 도시를 고를 때 한 번 받아 온다. 부산 약 2.4MB(gzip 약 340KB), 서울 약 6.2MB(gzip 약 850KB)라
// 번들에 넣지 않고 도시별로 나눴다. 백엔드 /predict·/explain 은 아직 예전 점수표(0~100)를 읽는다.

export type City = 'busan' | 'seoul'
export const CITIES: { id: City; name: string }[] = [
  { id: 'busan', name: '부산' },
  { id: 'seoul', name: '서울' },
]
export const cityName = (city: City) => CITIES.find((c) => c.id === city)!.name

type RawFactor = [feature: number, shap: number, text: string]
type RawRow = [
  category: number,
  dong: number,
  franchise: 0 | 1,
  score: number,
  sites: number,
  pos: RawFactor[],
  neg: RawFactor[],
  ratio: number,
  risk: number,
  grade: number,
  popDaily: number | null,
  popLevel: number | null,
]

interface RawData {
  city: string
  modelVersion: string | null
  categories: string[]
  dongs: { name: string; gu: string; note?: string }[]
  features: string[]
  grades: string[]
  popLevels: string[]
  avgRisk: Record<string, number> // "업종번호|프랜차이즈" → 업종 평균 폐업위험
  rows: RawRow[]
}

export interface SimDong {
  id: string // "구 동" — 같은 동 이름이 여러 구에 있어서(서울 신사동 등) 이름만으로는 구분이 안 된다
  name: string
  gu: string
  note?: string // 보조 표기 (예: 용신동 → "현재 신설동·용두동")
}

export interface Factor {
  feature: string
  shap: number // 양수 = 생존 쪽
  text: string // 그 동의 실제 값(동 안 자리들의 중앙값)이 들어간 문장
}

export interface Score {
  dong: SimDong
  category: string
  franchise: boolean
  score: number // 호환용 순위(0~100). 화면에는 배수·등급을 쓴다
  ratio: number // 배수 = 동 폐업위험 ÷ 같은 도시·업종·설정 평균. 1보다 작으면 평균보다 덜 위험
  risk: number // 동 폐업위험 (1년 안 폐업 확률, 자리가 적으면 업종 평균 쪽으로 당긴 값)
  avgRisk: number // 같은 도시·업종·설정의 평균 폐업위험
  grade: string // 폐업 위험 5단계 (매우 낮음 ~ 매우 높음)
  reference: boolean // 자리 20곳 미만 → 참고용
  sites: number // 점수를 낸 같은 업종 자리 수
  pop: { daily: number; level: string } | null // 2024 생활인구 일평균·수준. 점수에 섞지 않은 참고 값
  positives: Factor[]
  negatives: Factor[]
}

export interface SimData {
  city: City
  cityName: string
  modelVersion: string | null
  categories: string[]
  dongs: SimDong[]
  gus: string[]
  dong(id: string): SimDong | undefined
  get(category: string, dongId: string, franchise: boolean): Score | undefined
  /** 그 업종·설정에서 점수가 있는 동, 폐업 위험 낮은(배수 작은) 순 */
  ranked(category: string, franchise: boolean): Score[]
  average(category: string, franchise: boolean): number
}

const key = (category: string, dongId: string, franchise: boolean) => `${category}|${dongId}|${franchise ? 1 : 0}`

const loading = new Map<City, Promise<SimData>>()

export function loadSimData(city: City): Promise<SimData> {
  let p = loading.get(city)
  if (!p) {
    p = fetch(`/data/simulator_${city}.json`)
      .then((res) => {
        if (!res.ok) throw new Error(`점수표를 불러오지 못했습니다 (${res.status})`)
        return res.json() as Promise<RawData>
      })
      .then((raw) => build(city, raw))
      .catch((err: unknown) => {
        loading.delete(city) // 실패하면 다음에 다시 받는다
        throw err
      })
    loading.set(city, p)
  }
  return p
}

function build(city: City, raw: RawData): SimData {
  const byKey = new Map<string, Score>()
  const groups = new Map<string, Score[]>() // (업종, 설정) → 동 점수들
  const dongs: SimDong[] = raw.dongs.map((d) => ({ ...d, id: `${d.gu} ${d.name}` }))
  const byId = new Map(dongs.map((d) => [d.id, d]))

  const toFactor = ([f, shap, text]: RawFactor): Factor => ({ feature: raw.features[f], shap, text })

  for (const [c, d, fr, score, sites, pos, neg, ratio, risk, grade, popDaily, popLevel] of raw.rows) {
    const row: Score = {
      dong: dongs[d],
      category: raw.categories[c],
      franchise: fr === 1,
      score,
      ratio,
      risk,
      avgRisk: raw.avgRisk[`${c}|${fr}`],
      grade: raw.grades[grade],
      reference: sites < REFERENCE_SITES,
      sites,
      pop: popDaily === null || popLevel === null ? null : { daily: popDaily, level: raw.popLevels[popLevel] },
      positives: pos.map(toFactor),
      negatives: neg.map(toFactor),
    }
    byKey.set(key(row.category, row.dong.id, row.franchise), row)
    const g = `${row.category}|${fr}`
    if (!groups.has(g)) groups.set(g, [])
    groups.get(g)!.push(row)
  }

  const averages = new Map<string, number>()
  for (const [g, list] of groups) {
    list.sort((a, b) => a.ratio - b.ratio || b.score - a.score)
    averages.set(g, list.reduce((s, r) => s + r.score, 0) / list.length)
  }

  const group = (category: string, franchise: boolean) => `${category}|${franchise ? 1 : 0}`

  return {
    city,
    cityName: raw.city,
    modelVersion: raw.modelVersion,
    categories: raw.categories,
    dongs,
    gus: [...new Set(dongs.map((d) => d.gu))].sort((a, b) => a.localeCompare(b, 'ko')),
    dong: (id) => byId.get(id),
    get: (category, dongId, franchise) => byKey.get(key(category, dongId, franchise)),
    ranked: (category, franchise) => groups.get(group(category, franchise)) ?? [],
    average: (category, franchise) => averages.get(group(category, franchise)) ?? 0,
  }
}

/** 결과 카드·기여도 차트가 받는 /predict 응답 모양으로 바꾼다 (백엔드 predictor.py 의 to_factors 와 같은 규칙) */
export function toPrediction(row: Score, average: number): PredictResponse {
  const used = new Set<string>()
  const convert = (items: Factor[], sign: 1 | -1): ShapFactor[] =>
    items
      // 반올림으로 0이 된 요인은 기여가 없고, 차트는 0 이상을 '유리'로 그린다
      .filter((f) => f.shap * sign > 0)
      .map((f) => {
        let feature = f.feature
        while (used.has(feature)) feature += '_' // 차트가 feature 를 React key 로 쓴다
        used.add(feature)
        return { feature, label: f.text, value: f.shap }
      })

  const score = Math.round(row.score * 10) / 10
  return {
    dong: row.dong.name,
    category: row.category,
    score,
    diffFromAvg: Math.round((score - average) * 10) / 10,
    positives: convert(row.positives, 1),
    negatives: convert(row.negatives, -1),
  }
}

export const REFERENCE_SITES = 20 // 자리 이만큼 미만이면 '참고용'

/** "0.88배" */
export const formatRatio = (ratio: number) => `${ratio.toFixed(2)}배`

// 폐업 위험 등급 5단계 (make_score_tables.py 와 같은 경계). 위험이 낮을수록 진한 초록 — 예전 점수 색을 그대로 옮겼다
export const GRADE_STEPS = [
  { max: 0.8, color: '#0e4d38', label: '매우 낮음' },
  { max: 0.95, color: '#2b7a5a', label: '낮음' },
  { max: 1.05, color: '#579f7c', label: '보통' },
  { max: 1.2, color: '#94c4a6', label: '높음' },
  { max: Infinity, color: '#cfe3d3', label: '매우 높음' },
] as const

export const ratioColor = (ratio: number) => GRADE_STEPS.find((s) => ratio < s.max)!.color

// (예전) 점수 구간 5단계. 한 가지 색(초록)의 밝음→어두움 (밝기 0.90 → 0.38로 단조 감소)
export const SCORE_STEPS = [
  { min: 80, color: '#0e4d38', label: '80+' },
  { min: 60, color: '#2b7a5a', label: '60–80' },
  { min: 40, color: '#579f7c', label: '40–60' },
  { min: 20, color: '#94c4a6', label: '20–40' },
  { min: 0, color: '#cfe3d3', label: '0–20' },
] as const

export const scoreColor = (score: number) => SCORE_STEPS.find((s) => score >= s.min)!.color
