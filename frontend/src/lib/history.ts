import type { PredictResponse } from '../types/api'

// 분석 이력. 백엔드에 이력 API가 생기기 전까지는 브라우저 localStorage에 저장한다.
const KEY = 'analysis-history'
const MAX_ITEMS = 50 // 이보다 많아지면 가장 오래된 것부터 지운다

export interface HistoryItem {
  id: string
  createdAt: string // ISO 문자열
  question: string // 이 결과를 만든 사용자 질문
  prediction: PredictResponse
}

export function loadHistory(): HistoryItem[] {
  try {
    const raw = localStorage.getItem(KEY)
    return raw ? (JSON.parse(raw) as HistoryItem[]) : []
  } catch {
    return []
  }
}

function saveHistory(items: HistoryItem[]) {
  try {
    localStorage.setItem(KEY, JSON.stringify(items))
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
