// Kakao Maps JavaScript SDK를 <script>로 한 번만 불러오는 로더.
// 예전 Next.js 프로토타입(src/lib/kakaoLoader.ts)을 Vite 환경에 맞게 옮긴 것.

/* 공식 타입 패키지 대신 이 프로젝트에서 쓰는 만큼만 선언한다 */
export interface KakaoLatLng {
  getLat(): number
  getLng(): number
}

export interface KakaoMap {
  setCenter(latlng: KakaoLatLng): void
  relayout(): void
  addControl(control: unknown, position: unknown): void
}

interface GeocodeResult {
  x: string // 경도
  y: string // 위도
}

export interface Kakao {
  maps: {
    load(cb: () => void): void
    LatLng: new (lat: number, lng: number) => KakaoLatLng
    Map: new (el: HTMLElement, opts: { center: KakaoLatLng; level: number }) => KakaoMap
    CustomOverlay: new (opts: {
      position: KakaoLatLng
      content: HTMLElement | string
      yAnchor?: number
      map?: KakaoMap
    }) => { setMap(map: KakaoMap | null): void }
    ZoomControl: new () => unknown
    ControlPosition: { RIGHT: unknown }
    services: {
      Status: { OK: string }
      Geocoder: new () => {
        addressSearch(q: string, cb: (result: GeocodeResult[], status: string) => void): void
      }
      Places: new () => {
        keywordSearch(q: string, cb: (result: GeocodeResult[], status: string) => void): void
      }
    }
  }
}

declare global {
  interface Window {
    kakao?: Kakao
  }
}

const APP_KEY = (import.meta.env.VITE_KAKAO_MAP_KEY ?? '').trim()
let loading: Promise<Kakao> | null = null

export const hasKakaoKey = () => APP_KEY !== ''

/** SDK를 불러와 kakao 객체를 돌려준다. 여러 컴포넌트가 동시에 불러도 스크립트는 한 번만 넣는다 */
export function loadKakaoMaps(): Promise<Kakao> {
  if (window.kakao?.maps?.Map) return Promise.resolve(window.kakao)
  if (loading) return loading

  loading = new Promise<Kakao>((resolve, reject) => {
    if (!hasKakaoKey()) {
      reject(new Error('카카오맵 키가 없습니다. frontend/.env 의 VITE_KAKAO_MAP_KEY 를 확인하세요.'))
      return
    }
    const script = document.createElement('script')
    // autoload=false: 스크립트 로드 직후가 아니라 kakao.maps.load() 시점에 초기화 (React 타이밍과 맞추기 위함)
    // services: 동 이름 → 좌표 변환(Geocoder, Places)에 필요
    script.src = `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${encodeURIComponent(APP_KEY)}&autoload=false&libraries=services`
    script.async = true
    script.onload = () => {
      const kakao = window.kakao
      if (!kakao) return reject(new Error('카카오맵 SDK를 초기화하지 못했습니다.'))
      kakao.maps.load(() => resolve(kakao))
    }
    script.onerror = () => {
      script.remove()
      reject(new Error('카카오맵 SDK를 불러오지 못했습니다. 키와 등록 도메인(플랫폼 → Web)을 확인하세요.'))
    }
    document.head.appendChild(script)
  }).catch((err: unknown) => {
    loading = null // 실패하면 다음 시도 때 다시 불러올 수 있게
    throw err
  })

  return loading
}

/** "전포동" 같은 동 이름을 부산 안의 좌표로 바꾼다. 주소 검색이 실패하면 키워드 검색으로 한 번 더 찾는다 */
export function geocodeDong(kakao: Kakao, dong: string): Promise<KakaoLatLng | null> {
  const { services, LatLng } = kakao.maps
  const query = `부산 ${dong}`
  const toLatLng = (r: GeocodeResult) => new LatLng(Number(r.y), Number(r.x))

  return new Promise((resolve) => {
    new services.Geocoder().addressSearch(query, (result, status) => {
      if (status === services.Status.OK && result[0]) return resolve(toLatLng(result[0]))
      new services.Places().keywordSearch(query, (res, st) => {
        resolve(st === services.Status.OK && res[0] ? toLatLng(res[0]) : null)
      })
    })
  })
}
