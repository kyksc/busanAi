import type { City } from './simulator'

// 행정동 경계 SVG 경로. scripts/build_boundary_json.py 가 팀 공유 경계 파일(vuski/admdongkor 2026-07, 약 5m 단순화)로 만든
// public/data/{city}_dong_paths.json 을 도시마다 한 번만 받아 온다 (부산 약 115KB, 서울 약 160KB).
// 좌표는 이미 화면용으로 투영돼 있다 (1 단위 ≈ 11m). 동 이름은 점수표 표기로 맞춰져 있다.

export interface DongPath {
  code: string // 행정동코드 10자리
  gu: string
  name: string
  d: string // SVG path
  label: [number, number] // 이름표 위치 (가장 넓은 조각의 면적 중심)
  note?: string // 보조 표기 (예: 용신동 → "현재 신설동·용두동")
}

export interface DongPaths {
  viewBox: [number, number, number, number]
  dongs: DongPath[]
}

/** 같은 동 이름이 여러 구에 있어서(서울 신사동 등) 동은 항상 구와 함께 구분한다. simulator.ts 의 SimDong.id 와 같은 규칙 */
export const pathId = (d: { gu: string; name: string }) => `${d.gu} ${d.name}`

const loading = new Map<City, Promise<DongPaths>>()

export function loadDongPaths(city: City): Promise<DongPaths> {
  let p = loading.get(city)
  if (!p) {
    p = fetch(`/data/${city}_dong_paths.json`)
      .then((res) => {
        if (!res.ok) throw new Error(`동 경계를 불러오지 못했습니다 (${res.status})`)
        return res.json() as Promise<DongPaths>
      })
      .catch((err: unknown) => {
        loading.delete(city)
        throw err
      })
    loading.set(city, p)
  }
  return p
}
