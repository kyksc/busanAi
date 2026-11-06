import type { PredictResponse, ShapFactor } from '../types/api'

// 조건 선택 페이지 데이터. scripts/build_simulator_json.py 가 model/area_scores.json(백엔드 /predict와 같은 점수표)으로 만든
// public/data/simulator.json 을 페이지에 들어갈 때 한 번 받아 온다. 약 2.7MB(전송 시 gzip 약 400KB)라 번들에 넣지 않는다.

type RawFactor = [feature: number, value: number | string, shap: number, text: string]
type RawRow = [category: number, dong: number, franchise: 0 | 1, score: number, sites: number, pos: RawFactor[], neg: RawFactor[]]

interface RawData {
  modelVersion: string | null
  categories: string[]
  dongs: SimDong[]
  features: string[]
  rows: RawRow[]
}

export interface SimDong {
  name: string
  gu: string
  lat: number
  lng: number
}

export interface Factor {
  feature: string
  value: number | string // 그 동의 실제 값 (동 안 자리들의 중앙값)
  shap: number // 양수 = 생존 쪽
  text: string
}

export interface Score {
  dong: SimDong
  category: string
  franchise: boolean
  score: number // 같은 업종·같은 프랜차이즈 설정 안 동 백분위 (0~100)
  sites: number // 점수를 낸 같은 업종 자리 수
  positives: Factor[]
  negatives: Factor[]
}

export interface SimData {
  modelVersion: string | null
  categories: string[]
  dongs: SimDong[]
  gus: string[]
  get(category: string, dong: string, franchise: boolean): Score | undefined
  /** 그 업종·설정에서 점수가 있는 동, 점수 높은 순 */
  ranked(category: string, franchise: boolean): Score[]
  average(category: string, franchise: boolean): number
}

const key = (category: string, dong: string, franchise: boolean) => `${category}|${dong}|${franchise ? 1 : 0}`

let loading: Promise<SimData> | null = null

export function loadSimData(): Promise<SimData> {
  loading ??= fetch('/data/simulator.json')
    .then((res) => {
      if (!res.ok) throw new Error(`점수표를 불러오지 못했습니다 (${res.status})`)
      return res.json() as Promise<RawData>
    })
    .then(build)
    .catch((err: unknown) => {
      loading = null // 실패하면 다음 방문 때 다시 받는다
      throw err
    })
  return loading
}

function build(raw: RawData): SimData {
  const byKey = new Map<string, Score>()
  const groups = new Map<string, Score[]>() // (업종, 설정) → 동 점수들

  const toFactor = ([f, value, shap, text]: RawFactor): Factor => ({ feature: raw.features[f], value, shap, text })

  for (const [c, d, fr, score, sites, pos, neg] of raw.rows) {
    const row: Score = {
      dong: raw.dongs[d],
      category: raw.categories[c],
      franchise: fr === 1,
      score,
      sites,
      positives: pos.map(toFactor),
      negatives: neg.map(toFactor),
    }
    byKey.set(key(row.category, row.dong.name, row.franchise), row)
    const g = `${row.category}|${fr}`
    if (!groups.has(g)) groups.set(g, [])
    groups.get(g)!.push(row)
  }

  const averages = new Map<string, number>()
  for (const [g, list] of groups) {
    list.sort((a, b) => b.score - a.score)
    averages.set(g, list.reduce((s, r) => s + r.score, 0) / list.length)
  }

  const group = (category: string, franchise: boolean) => `${category}|${franchise ? 1 : 0}`

  return {
    modelVersion: raw.modelVersion,
    categories: raw.categories,
    dongs: raw.dongs,
    gus: [...new Set(raw.dongs.map((d) => d.gu))].sort((a, b) => a.localeCompare(b, 'ko')),
    get: (category, dong, franchise) => byKey.get(key(category, dong, franchise)),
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

// 지도 원 색: 점수 구간 5단계. 한 가지 색(초록)의 밝음→어두움 (밝기 0.90 → 0.38로 단조 감소)
export const SCORE_STEPS = [
  { min: 80, color: '#0e4d38', label: '80+' },
  { min: 60, color: '#2b7a5a', label: '60–80' },
  { min: 40, color: '#579f7c', label: '40–60' },
  { min: 20, color: '#94c4a6', label: '20–40' },
  { min: 0, color: '#cfe3d3', label: '0–20' },
] as const

export const scoreColor = (score: number) => SCORE_STEPS.find((s) => score >= s.min)!.color
