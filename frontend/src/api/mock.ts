import type { ChatRequest, ChatResponse, PredictResponse, ShapFactor } from '../types/api'

// 백엔드 없이 화면·시연을 돌리기 위한 더미 응답 (VITE_USE_MOCK=true).
// PRD F3 흐름을 흉내 낸다: 질문에서 {동, 업종}을 골라내고, 빠지면 되묻고, 범위 밖이면 안내한다.
// 점수와 요인은 동네별 가짜 프로필로 계산한 값이다. 실제 데이터·모델과 무관하다.

type Category = '카페' | '편의점' | '미용실' | '치킨전문점'

// ── 업종 ───────────────────────────────────────────────
const CATEGORY_WORDS: Record<Category, string[]> = {
  카페: ['카페', '커피', '디저트'],
  편의점: ['편의점', 'CU', 'GS25', '세븐일레븐', '이마트24'],
  미용실: ['미용실', '헤어', '미용'],
  치킨전문점: ['치킨', '통닭'],
}
const OTHER_CATEGORIES = ['식당', '음식점', '빵집', '베이커리', '술집', '호프', '분식', '피자', '네일', '약국', '학원', '헬스']
const CATEGORY_AVG: Record<Category, number> = { 카페: 61, 편의점: 66, 미용실: 63, 치킨전문점: 58 } // 부산 업종 평균 점수(가짜)
const CATEGORY_BASE: Record<Category, number> = { 카페: 25, 편의점: 8, 미용실: 12, 치킨전문점: 7 } // 반경 300m 동종 점포 수 기준

// ── 동네 프로필 (가짜) ──────────────────────────────────
interface Profile {
  dong: string
  station: [name: string, meters: number]
  age20: number // 20대 비율 순위 (상위 %, 작을수록 많음)
  flow: number // 유동인구 순위 (상위 %)
  homes: number // 배후 주거 밀도 0~1
  infra: number // 반경 300m 병의원·학원 수
  rivals: Record<Category, number> // 반경 300m 동종 점포 수
}

const P = (
  dong: string,
  station: [string, number],
  age20: number,
  flow: number,
  homes: number,
  infra: number,
  [카페, 편의점, 미용실, 치킨전문점]: number[],
): Profile => ({ dong, station, age20, flow, homes, infra, rivals: { 카페, 편의점, 미용실, 치킨전문점 } })

const PROFILES: Profile[] = [
  P('전포동', ['전포역', 280], 12, 10, 0.45, 26, [42, 9, 14, 6]),
  P('부전동', ['서면역', 150], 18, 3, 0.3, 48, [58, 14, 22, 9]),
  P('광안동', ['광안역', 350], 30, 15, 0.7, 30, [37, 10, 15, 8]),
  P('우동', ['해운대역', 420], 38, 8, 0.65, 35, [51, 12, 17, 7]),
  P('장전동', ['부산대역', 300], 3, 14, 0.5, 22, [33, 9, 16, 12]),
  P('대연동', ['경성대·부경대역', 250], 6, 12, 0.75, 34, [39, 11, 18, 10]),
  P('하단동', ['하단역', 200], 22, 25, 0.7, 28, [24, 8, 13, 8]),
  P('연산동', ['연산역', 320], 48, 20, 0.9, 41, [28, 12, 19, 9]),
  P('명지동', ['하단역', 2900], 70, 55, 0.95, 30, [18, 7, 11, 5]),
  P('남포동', ['남포역', 120], 35, 5, 0.15, 18, [45, 13, 10, 4]),
]
// 사람들이 흔히 부르는 이름 → 동
const DONG_ALIASES: Record<string, string> = {
  서면: '부전동', 전리단길: '전포동', 전포: '전포동', 해운대: '우동', 센텀: '우동', 광안리: '광안동',
  부산대: '장전동', 경성대: '대연동', 부경대: '대연동', 하단: '하단동', 연산: '연산동', 명지: '명지동', 남포: '남포동',
}
const NOT_DONG = ['운동', '자동', '이동', '행동', '활동', '노동', '감동', '변동', '공동', '작동', '연동', '충동', '협동']
const OTHER_REGIONS = ['서울', '경기', '인천', '대구', '대전', '광주', '울산', '세종', '제주', '강남', '홍대', '창원', '김해', '양산']

// ── 질문 읽기 ───────────────────────────────────────────
function findCategory(text: string): Category | undefined {
  const lower = text.toLowerCase()
  return (Object.keys(CATEGORY_WORDS) as Category[]).find((c) =>
    CATEGORY_WORDS[c].some((w) => lower.includes(w.toLowerCase())),
  )
}

function findDong(text: string): string | undefined {
  const known = PROFILES.find((p) => text.includes(p.dong))
  if (known) return known.dong
  const alias = Object.keys(DONG_ALIASES).find((a) => text.includes(a))
  if (alias) return DONG_ALIASES[alias]
  // 목록에 없는 동도 "○○동" 꼴이면 받는다 (점수는 이름으로 만든 가짜 프로필)
  const m = text.match(/([가-힣]{1,4}동)(?![가-힣])/)
  return m && !NOT_DONG.includes(m[1]) ? m[1] : undefined
}

// ── 점수 계산 ───────────────────────────────────────────
/** 문자열 → 0~1 고정 난수. 같은 이름이면 늘 같은 값이 나온다 */
function seeded(text: string, salt = 0) {
  let h = 2166136261 ^ salt
  for (const ch of text) h = Math.imul(h ^ ch.charCodeAt(0), 16777619)
  return ((h >>> 0) % 10000) / 10000
}

function profileFor(dong: string): Profile {
  const known = PROFILES.find((p) => p.dong === dong)
  if (known) return known
  const r = (i: number) => seeded(dong, i)
  return P(dong, ['최근접 역', Math.round(200 + r(1) * 1600)], Math.round(5 + r(2) * 75), Math.round(5 + r(3) * 70),
    r(4), Math.round(10 + r(5) * 35), [10 + r(6) * 40, 4 + r(7) * 12, 6 + r(8) * 16, 3 + r(9) * 10].map(Math.round))
}

// 업종마다 요인이 얼마나 중요한지 (역·20대·경쟁·유동·주거·인프라)
const WEIGHTS: Record<Category, number[]> = {
  카페: [1, 1, 1.2, 1, 0.4, 0.2],
  편의점: [0.6, 0.3, 1.4, 0.8, 1, 0.6],
  미용실: [0.4, 0.6, 1, 0.4, 1.2, 0.5],
  치킨전문점: [0.2, 0.9, 1.1, 0.5, 1.2, 0.2],
}
const clamp = (v: number) => Math.max(-1, Math.min(1, v))

function predict(dong: string, category: Category): PredictResponse {
  const p = profileFor(dong)
  const [station, meters] = p.station
  const rivals = p.rivals[category]
  const w = WEIGHTS[category]
  const near = meters < 600

  const all: ShapFactor[] = [
    {
      feature: 'station_dist',
      label: near ? `역 접근성 (${station} ${meters}m)` : `역에서 멀어요 (${station} ${meters.toLocaleString()}m)`,
      value: clamp((700 - meters) / 700) * 0.12 * w[0],
    },
    {
      feature: 'age20_ratio',
      label: p.age20 <= 50 ? `20대 비율 높음 (상위 ${p.age20}%)` : `20대 비율 낮음 (하위 ${100 - p.age20}%)`,
      value: clamp((50 - p.age20) / 45) * 0.1 * w[1],
    },
    {
      feature: 'same_cat_300m',
      label: `반경 300m 내 ${category} ${rivals}곳 ${rivals > CATEGORY_BASE[category] ? '(과밀)' : '(경쟁 적음)'}`,
      value: clamp((CATEGORY_BASE[category] - rivals) / CATEGORY_BASE[category]) * 0.15 * w[2],
    },
    {
      feature: 'floating_pop',
      label: p.flow <= 50 ? `유동인구 많음 (부산 상위 ${p.flow}%)` : `유동인구 적음 (부산 하위 ${100 - p.flow}%)`,
      value: clamp((50 - p.flow) / 45) * 0.09 * w[3],
    },
    {
      feature: 'households_500m',
      label: p.homes >= 0.5 ? '배후 주거지 탄탄함' : '배후 주거지 적음 (상업지 위주)',
      value: (p.homes - 0.5) * 2 * 0.1 * w[4],
    },
    {
      feature: 'infra_300m',
      label: `주변 병의원·학원 ${p.infra}곳`,
      value: clamp((p.infra - 20) / 20) * 0.06 * w[5],
    },
  ]
    .map((f) => ({ ...f, value: Math.round(f.value * 100) / 100 }))
    .filter((f) => Math.abs(f.value) >= 0.02)

  const sum = all.reduce((s, f) => s + f.value, 0)
  const avg = CATEGORY_AVG[category]
  const noise = Math.round((seeded(dong + category) - 0.5) * 6)
  // 프로필이 대체로 번화가라 요인 합이 양수로 쏠린다 → 0.08만큼 내려 평균 근처에 고르게 퍼지게
  const score = Math.max(15, Math.min(95, Math.round(avg + (sum - 0.08) * 110 + noise)))

  return {
    dong,
    category,
    score,
    survivalProb: Math.round((0.25 + (score / 100) * 0.7) * 100) / 100,
    diffFromAvg: score - avg,
    // API 약속: 유리·불리 각각 최대 3개, 영향이 큰 순
    positives: all.filter((f) => f.value > 0).sort((a, b) => b.value - a.value).slice(0, 3),
    negatives: all.filter((f) => f.value < 0).sort((a, b) => a.value - b.value).slice(0, 3),
  }
}

// ── 답변 만들기 ─────────────────────────────────────────
/** 받침에 맞는 조사: 을/를 */
function josa(word: string, pair: '을를') {
  const code = word.charCodeAt(word.length - 1) - 0xac00
  const batchim = code >= 0 && code <= 11171 && code % 28 !== 0
  return word + (batchim ? pair[0] : pair[1])
}

const EXAMPLE = '예: "전포동에 카페 열면 어때?"'
const CATEGORIES_TEXT = '카페·편의점·미용실·치킨전문점'

function answer(message: string, history: ChatRequest['history']): ChatResponse {
  const has = (words: string[]) => words.some((w) => message.includes(w))

  if (has(OTHER_REGIONS) && !findDong(message)) {
    return { reply: `지금은 부산 16개 구·군만 분석할 수 있어요. 부산의 동 이름으로 다시 물어봐 주세요. ${EXAMPLE}` }
  }
  if (has(['비교'])) {
    return {
      reply:
        '한 번에 한 곳씩 분석해 드릴게요. 동네별로 하나씩 물어본 뒤, 이력에서 2~3개를 골라 "비교하기"를 누르면 나란히 볼 수 있어요.',
    }
  }

  let dong = findDong(message)
  let category = findCategory(message)
  if (!category && has(OTHER_CATEGORIES)) {
    return { reply: `지금은 ${CATEGORIES_TEXT} 4개 업종만 분석할 수 있어요. 이 중 하나로 물어봐 주세요.` }
  }

  // 빠진 슬롯은 최근 대화에서 이어받는다 ("편의점은?" → 직전에 물은 동네로)
  for (const turn of [...history].reverse()) {
    if (turn.role !== 'user' || (dong && category)) continue
    dong ??= findDong(turn.content)
    category ??= findCategory(turn.content)
  }

  if (!dong && !category) {
    if (has(['안녕', '하이', '반가'])) {
      return { reply: `안녕하세요! 부산에서 가게를 열고 싶은 동네와 업종을 알려 주시면 생존 점수를 계산해 드릴게요. ${EXAMPLE}` }
    }
    if (has(['고마', '감사'])) return { reply: '도움이 됐다니 다행이에요. 다른 동네나 업종도 언제든 물어봐 주세요.' }
    return { reply: `어느 동네에 어떤 가게를 생각하세요? ${EXAMPLE}` }
  }
  if (!category) {
    return { reply: `${dong}에서 어떤 업종을 생각하세요? 지금은 ${CATEGORIES_TEXT}을 분석할 수 있어요.` }
  }
  if (!dong) {
    return { reply: `${josa(category, '을를')} 어느 동네에 열 생각이세요? 부산의 동 이름으로 알려 주세요. (예: 전포동, 광안동, 장전동)` }
  }

  const prediction = predict(dong, category)
  const { score, diffFromAvg, positives, negatives } = prediction
  const vs = diffFromAvg === 0 ? '과 같아요' : `보다 ${Math.abs(diffFromAvg)}점 ${diffFromAvg > 0 ? '높아요' : '낮아요'}`
  const best = positives[0] ? ` 가장 큰 강점은 '${positives[0].label}'이고,` : ''
  const worst = negatives[0] ? ` '${negatives[0].label}' 부분은 주의할 점이에요.` : ''
  return {
    reply: `${dong} ${category}의 생존 점수는 ${score}점으로, 부산 ${category} 평균${vs}.${best}${worst}`,
    prediction,
  }
}

export async function mockChat(req: ChatRequest): Promise<ChatResponse> {
  // 실제 서버처럼 응답 시간을 조금씩 다르게 (0.6~1.6초)
  await new Promise((r) => setTimeout(r, 600 + Math.random() * 1000))
  return answer(req.message, req.history)
}
