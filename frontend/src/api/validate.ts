import type { ChatResponse, ExplainResponse, PredictResponse, RiskGrade, ShapFactor } from '../types/api'

// 백엔드 응답이 types/api.ts의 약속과 맞는지 실제로 확인한다.
// TypeScript 타입은 실행 중에는 아무것도 검사하지 않아서, 필드 이름 하나만 달라도
// 화면이 undefined를 그리다 멈춘다. 여기서 먼저 걸러 "어느 필드가 틀렸는지"를 오류 카드에 보여 준다.

export class ResponseFormatError extends Error {
  constructor(path: string, expected: string, got: unknown) {
    super(`응답 형식이 약속과 달라요: ${path} (${expected} 필요, 받은 값: ${describe(got)})`)
    this.name = 'ResponseFormatError'
  }
}

function describe(v: unknown) {
  if (v === undefined) return '없음'
  if (v === null) return 'null'
  if (Array.isArray(v)) return '배열'
  return `${typeof v} ${JSON.stringify(v)?.slice(0, 40)}`
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

function str(o: Record<string, unknown>, key: string, path: string): string {
  const v = o[key]
  if (typeof v !== 'string') throw new ResponseFormatError(`${path}.${key}`, '문자열', v)
  return v
}

function num(o: Record<string, unknown>, key: string, path: string): number {
  const v = o[key]
  if (typeof v !== 'number' || !Number.isFinite(v)) throw new ResponseFormatError(`${path}.${key}`, '숫자', v)
  return v
}

function factors(o: Record<string, unknown>, key: string, path: string): ShapFactor[] {
  const list = o[key]
  if (!Array.isArray(list)) throw new ResponseFormatError(`${path}.${key}`, '배열', list)
  return list.map((f, i) => {
    const at = `${path}.${key}[${i}]`
    if (!isObject(f)) throw new ResponseFormatError(at, '객체', f)
    return { feature: str(f, 'feature', at), label: str(f, 'label', at), value: num(f, 'value', at) }
  })
}

/** 선택 필드 outline: [[[위도, 경도], ...], ...]. 없거나 null 이면 undefined */
function outline(v: Record<string, unknown>, path: string): [number, number][][] | undefined {
  const o = v.outline
  if (o == null) return undefined
  const at = `${path}.outline`
  if (!Array.isArray(o)) throw new ResponseFormatError(at, '배열', o)
  return o.map((ring, i) => {
    if (!Array.isArray(ring)) throw new ResponseFormatError(`${at}[${i}]`, '배열', ring)
    return ring.map((pt, j) => {
      if (!Array.isArray(pt) || pt.length !== 2 || !pt.every((n) => typeof n === 'number' && Number.isFinite(n)))
        throw new ResponseFormatError(`${at}[${i}][${j}]`, '[위도, 경도]', pt)
      return [pt[0], pt[1]] as [number, number]
    })
  })
}

const GRADES: RiskGrade[] = ['매우 낮음', '낮음', '보통', '높음', '매우 높음']
const LIVE_POP_LEVELS = ['많음', '보통', '적음'] as const

/** 새 점수 공식 필드 (선택). 값이 있으면 형식을 확인하고, 없으면 넣지 않는다 */
function riskFields(v: Record<string, unknown>, path: string): Partial<PredictResponse> {
  if (v.ratio == null) return {}
  const out: Partial<PredictResponse> = {
    closureRisk: num(v, 'closureRisk', path),
    industryAvg: num(v, 'industryAvg', path),
    ratio: num(v, 'ratio', path),
    sites: num(v, 'sites', path),
  }
  if (!GRADES.includes(v.grade as RiskGrade)) throw new ResponseFormatError(`${path}.grade`, GRADES.join('/'), v.grade)
  out.grade = v.grade as RiskGrade
  if (typeof v.reference !== 'boolean') throw new ResponseFormatError(`${path}.reference`, 'true/false', v.reference)
  out.reference = v.reference
  if (v.livePop != null) out.livePop = num(v, 'livePop', path)
  if (LIVE_POP_LEVELS.includes(v.livePopLevel as (typeof LIVE_POP_LEVELS)[number]))
    out.livePopLevel = v.livePopLevel as (typeof LIVE_POP_LEVELS)[number]
  return out
}

/** 예측 결과 하나. 통과하면 약속한 필드만 골라 새 객체로 돌려준다 */
export function parsePrediction(v: unknown, path = 'prediction'): PredictResponse {
  if (!isObject(v)) throw new ResponseFormatError(path, '객체', v)
  return {
    dong: str(v, 'dong', path),
    category: str(v, 'category', path),
    ...(v.city === '부산' || v.city === '서울' ? { city: v.city } : {}), // 선택 필드 (없으면 부산)
    score: num(v, 'score', path),
    diffFromAvg: num(v, 'diffFromAvg', path),
    positives: factors(v, 'positives', path),
    negatives: factors(v, 'negatives', path),
    ...(outline(v, path) ? { outline: outline(v, path) } : {}),
    ...riskFields(v, path),
  }
}

/** POST /chat 응답. prediction은 없거나 null이면 "예측이 아닌 답변"으로 본다 */
export function parseChatResponse(v: unknown): ChatResponse {
  if (!isObject(v)) throw new ResponseFormatError('응답', '객체', v)
  const reply = str(v, 'reply', '응답')
  const prediction = v.prediction == null ? undefined : parsePrediction(v.prediction)
  const comparison = Array.isArray(v.comparison)
    ? v.comparison.map((p, i) => parsePrediction(p, `comparison[${i}]`))
    : undefined
  const noDataDongs = Array.isArray(v.noDataDongs)
    ? v.noDataDongs.filter((d): d is string => typeof d === 'string')
    : undefined
  return {
    reply,
    prediction,
    ...(comparison?.length ? { comparison } : {}),
    ...(noDataDongs?.length ? { noDataDongs } : {}),
  }
}

/** POST /explain 응답. /chat 과 달리 prediction 이 항상 있다 */
export function parseExplainResponse(v: unknown): ExplainResponse {
  if (!isObject(v)) throw new ResponseFormatError('응답', '객체', v)
  return { prediction: parsePrediction(v.prediction), reply: str(v, 'reply', '응답') }
}
