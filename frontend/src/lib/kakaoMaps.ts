// Kakao Maps JavaScript SDK를 <script>로 한 번만 불러오는 로더.
// 예전 Next.js 프로토타입(src/lib/kakaoLoader.ts)을 Vite 환경에 맞게 옮긴 것.

/* 공식 타입 패키지 대신 이 프로젝트에서 쓰는 만큼만 선언한다 */
export interface KakaoLatLng {
  getLat(): number
  getLng(): number
}

export interface KakaoMap {
  setCenter(latlng: KakaoLatLng): void
  setBounds(bounds: KakaoLatLngBounds, paddingTop?: number, paddingRight?: number, paddingBottom?: number, paddingLeft?: number): void
  getLevel(): number
  setLevel(level: number, opts?: { animate?: boolean }): void
  relayout(): void
  addControl(control: unknown, position: unknown): void
}

export interface KakaoLatLngBounds {
  extend(latlng: KakaoLatLng): void
}

export interface KakaoOverlay {
  setMap(map: KakaoMap | null): void
}

interface GeocodeResult {
  x: string // 경도
  y: string // 위도
}

/** 장소 검색 결과 1곳 (Places.keywordSearch) */
export interface KakaoPlace extends GeocodeResult {
  id: string
  place_name: string
  category_name: string // "음식점 > 카페 > 커피전문점"
  road_address_name: string
  address_name: string
  distance: string // 검색 중심에서의 거리(m). location 옵션을 줬을 때만 채워진다
  place_url: string
}

interface Pagination {
  totalCount: number // 반경 안 전체 개수 (지도에 받아올 수 있는 건 최대 45곳)
  hasNextPage: boolean
  nextPage(): void
}

export interface Kakao {
  maps: {
    load(cb: () => void): void
    LatLng: new (lat: number, lng: number) => KakaoLatLng
    Map: new (el: HTMLElement, opts: { center: KakaoLatLng; level: number }) => KakaoMap
    CustomOverlay: new (opts: {
      position: KakaoLatLng
      content: HTMLElement | string
      xAnchor?: number
      yAnchor?: number
      zIndex?: number
      clickable?: boolean
      map?: KakaoMap
    }) => KakaoOverlay
    Circle: new (opts: {
      center: KakaoLatLng
      radius: number
      strokeWeight?: number
      strokeColor?: string
      strokeOpacity?: number
      strokeStyle?: string
      fillColor?: string
      fillOpacity?: number
      map?: KakaoMap
    }) => KakaoOverlay & { getBounds(): KakaoLatLngBounds }
    LatLngBounds: new () => KakaoLatLngBounds
    Polygon: new (opts: {
      path: KakaoLatLng[] | KakaoLatLng[][]
      strokeWeight?: number
      strokeColor?: string
      strokeOpacity?: number
      strokeStyle?: string
      fillColor?: string
      fillOpacity?: number
      zIndex?: number
      map?: KakaoMap
    }) => KakaoOverlay
    ZoomControl: new () => unknown
    ControlPosition: { RIGHT: unknown }
    event: {
      addListener(target: KakaoMap, type: string, handler: () => void): void
    }
    services: {
      Status: { OK: string; ZERO_RESULT: string }
      SortBy: { DISTANCE: unknown }
      Geocoder: new () => {
        addressSearch(q: string, cb: (result: GeocodeResult[], status: string) => void): void
      }
      Places: new () => {
        keywordSearch(
          q: string,
          cb: (result: KakaoPlace[], status: string, pagination: Pagination) => void,
          opts?: { location?: KakaoLatLng; radius?: number; sort?: unknown },
        ): void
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
  const query = dong.startsWith('서울 ') ? dong : `부산 ${dong}` // 서울 동은 백엔드가 '서울 강남구 신사동' 처럼 보낸다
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

/**
 * center 반경 radius(m) 안에서 keyword(업종)로 검색한 장소들. 가까운 순.
 * 카카오 장소 검색은 한 페이지 15곳, 최대 3페이지(45곳)까지만 받을 수 있어서 전체 개수(total)를 따로 알려 준다.
 */
export function searchPlacesNear(
  kakao: Kakao,
  keyword: string,
  center: KakaoLatLng,
  radius: number,
): Promise<{ places: KakaoPlace[]; total: number }> {
  const { services } = kakao.maps
  const places: KakaoPlace[] = []

  return new Promise((resolve, reject) => {
    new services.Places().keywordSearch(
      keyword,
      (result, status, pagination) => {
        if (status === services.Status.ZERO_RESULT) return resolve({ places, total: 0 })
        if (status !== services.Status.OK) return reject(new Error('주변 점포를 불러오지 못했습니다.'))
        places.push(...result)
        if (pagination.hasNextPage) return pagination.nextPage()
        resolve({ places, total: Math.max(pagination.totalCount, places.length) })
      },
      { location: center, radius, sort: services.SortBy.DISTANCE },
    )
  })
}
