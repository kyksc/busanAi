// 행정동 "이름"을 실제 지도 좌표(위도/경도)로 바꿔주는 유틸입니다.
// data/regions.ts에는 동마다 정확한 좌표를 넣어두지 않았습니다(구 단위 대략값만 있음).
// 대신 카카오맵의 주소 검색 기능(Geocoder, kakaoLoader.ts에서 이미 libraries=services로 불러옴)을
// 이용해서, "분석하기"를 누르는 시점에 정확한 좌표를 실시간으로 조회합니다.
//
// 카카오 키가 없거나 조회에 실패하면 null을 반환하고, 호출한 쪽(page.tsx)이 구 단위 대략
// 좌표(Dong.lat/lng)로 대체합니다 - 그래서 키가 없어도 앱은 계속 동작합니다.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { loadKakaoMaps } from "@/lib/kakaoLoader";

const KAKAO_MAP_KEY = process.env.NEXT_PUBLIC_KAKAO_MAP_KEY ?? "";

// 같은 동을 반복 조회할 때 매번 카카오에 물어보지 않도록 결과를 메모리에 캐시합니다.
const cache = new Map<string, { lat: number; lng: number }>();

/**
 * "부산광역시 OO구 OO동" 같은 주소 문자열을 좌표로 변환합니다.
 * 실패하면(키 없음, 검색 결과 없음, 네트워크 오류 등) null을 반환합니다.
 */
export async function geocodeAddress(address: string): Promise<{ lat: number; lng: number } | null> {
  if (cache.has(address)) return cache.get(address)!;
  if (!KAKAO_MAP_KEY) return null;

  try {
    const kakao = await loadKakaoMaps(KAKAO_MAP_KEY);
    if (!kakao?.maps?.services) return null;

    const result = await new Promise<{ lat: number; lng: number } | null>((resolve) => {
      const geocoder = new kakao.maps.services.Geocoder();
      geocoder.addressSearch(address, (results: any[], status: string) => {
        if (status === kakao.maps.services.Status.OK && results[0]) {
          resolve({ lat: Number(results[0].y), lng: Number(results[0].x) });
        } else {
          resolve(null);
        }
      });
    });

    if (result) cache.set(address, result);
    return result;
  } catch (err) {
    console.warn("[geocode] 주소 -> 좌표 변환 실패:", err);
    return null;
  }
}
