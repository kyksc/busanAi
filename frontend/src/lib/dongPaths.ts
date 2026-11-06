// 부산 행정동 경계 SVG 경로. scripts/build_boundary_json.py 가 팀 공유 경계 파일(vuski/admdongkor, 약 5m 단순화)로 만든
// public/data/busan_dong_paths.json 을 한 번만 받아 온다 (약 115KB). 좌표는 이미 화면용으로 투영돼 있다 (1 단위 ≈ 11m).

export interface DongPath {
  code: string // 행정동코드 10자리
  gu: string
  name: string
  d: string // SVG path
  label: [number, number] // 이름표 위치 (가장 넓은 조각의 면적 중심)
}

export interface DongPaths {
  viewBox: [number, number, number, number]
  dongs: DongPath[]
}

let loading: Promise<DongPaths> | null = null

export function loadDongPaths(): Promise<DongPaths> {
  loading ??= fetch('/data/busan_dong_paths.json')
    .then((res) => {
      if (!res.ok) throw new Error(`동 경계를 불러오지 못했습니다 (${res.status})`)
      return res.json() as Promise<DongPaths>
    })
    .catch((err: unknown) => {
      loading = null
      throw err
    })
  return loading
}
