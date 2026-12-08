import { parsePrediction } from '../api/validate'
import type { PredictResponse } from '../types/api'

// 분석 이력. 백엔드에 이력 API가 생기기 전까지는 브라우저 localStorage에 저장한다.
// 같은 브라우저에서 계정을 바꿔도 서로의 이력이 보이지 않도록 로그인한 사용자별로 키를 나눈다.
const LEGACY_KEY = 'analysis-history' // 로그인 기능 전에 쓰던 공용 키
const MAX_ITEMS = 50 // 이보다 많아지면 가장 오래된 것부터 지운다

let owner: string | null = null
const key = () => `${LEGACY_KEY}:${owner ?? 'guest'}`

export const historyOwner = () => owner

// 로그인 상태가 바뀔 때 AuthProvider가 부른다. 처음 로그인한 계정은 로그인 전 공용 이력을 이어받는다
export function setHistoryOwner(userId: string | null) {
  owner = userId
  if (!userId) return
  try {
    const legacy = localStorage.getItem(LEGACY_KEY)
    if (legacy !== null && localStorage.getItem(key()) === null) {
      localStorage.setItem(key(), legacy)
      localStorage.removeItem(LEGACY_KEY)
    }
  } catch {
    // 저장소를 못 쓰는 환경이면 옮기지 않는다
  }
}

export interface HistoryItem {
  id: string
  createdAt: string // ISO 문자열
  question: string // 이 결과를 만든 사용자 질문
  prediction: PredictResponse
}

export function loadHistory(): HistoryItem[] {
  try {
    const raw = localStorage.getItem(key())
    const list: unknown = raw ? JSON.parse(raw) : []
    // 예전 형식으로 저장됐거나 손상된 항목은 화면(이력·비교·결과)을 멈추게 하지 않도록 조용히 뺀다
    return Array.isArray(list) ? list.flatMap(toItem) : []
  } catch {
    return []
  }
}

function toItem(v: unknown): HistoryItem[] {
  if (typeof v !== 'object' || v === null) return []
  const { id, createdAt, question, prediction } = v as Record<string, unknown>
  if (typeof id !== 'string' || typeof createdAt !== 'string' || typeof question !== 'string') return []
  try {
    return [{ id, createdAt, question, prediction: parsePrediction(prediction) }]
  } catch {
    return []
  }
}

function saveHistory(items: HistoryItem[]) {
  try {
    localStorage.setItem(key(), JSON.stringify(items))
  } catch {
    // 저장 공간 부족·사생활 보호 모드 등은 무시한다
  }
}

export function addHistory(question: string, prediction: PredictResponse): HistoryItem {
  const item: HistoryItem = {
    id: crypto.randomUUID(),
    createdAt: new Date().toISOString(),
    question,
    prediction,
  }
  // 최신이 맨 앞이므로 뒤(오래된 것)를 잘라 낸다
  saveHistory([item, ...loadHistory()].slice(0, MAX_ITEMS))
  return item
}

export function getHistory(id: string): HistoryItem | undefined {
  return loadHistory().find((h) => h.id === id)
}

export function removeHistory(id: string) {
  saveHistory(loadHistory().filter((h) => h.id !== id))
}
