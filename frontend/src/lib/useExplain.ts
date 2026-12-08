import { useEffect, useReducer } from 'react'
import { explain } from '../api/client'
import type { ExplainRequest } from '../types/api'

// 조건 분석 페이지의 "AI 설명 보기". 버튼을 눌렀을 때만 /explain 을 부르고(동을 누를 때마다 자동으로 부르지 않음),
// 같은 (동, 업종, 프랜차이즈)는 페이지를 오가도 다시 부르지 않게 결과를 모듈에 둔다 (새로고침하면 비워진다).
// 실패한 조건은 "다시 시도"로 또 부를 수 있다.

export type ExplainState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'done'; reply: string }
  | { status: 'error'; message: string }

const cache = new Map<string, ExplainState>()
const listeners = new Set<() => void>()
const notify = () => listeners.forEach((fn) => fn())
const keyOf = (r: ExplainRequest) => `${r.city ?? ''}|${r.gu ?? ''}|${r.dong}|${r.category}|${r.franchise ? 1 : 0}`

export function useExplain(req: ExplainRequest | null) {
  const [, rerender] = useReducer((n: number) => n + 1, 0)
  useEffect(() => {
    listeners.add(rerender)
    return () => {
      listeners.delete(rerender)
    }
  }, [])

  const k = req ? keyOf(req) : null
  const state: ExplainState = (k && cache.get(k)) || { status: 'idle' }

  function run() {
    if (!req || !k) return
    const now = cache.get(k)
    if (now?.status === 'loading' || now?.status === 'done') return
    cache.set(k, { status: 'loading' })
    notify()
    explain(req)
      .then((res) => {
        const reply = res.reply.trim()
        if (reply) cache.set(k, { status: 'done', reply })
        else cache.set(k, { status: 'error', message: 'AI가 빈 답을 보냈어요.' })
      })
      .catch((err: unknown) => cache.set(k, { status: 'error', message: err instanceof Error ? err.message : 'AI 설명을 받지 못했어요.' }))
      .finally(notify)
  }

  return { state, run }
}
