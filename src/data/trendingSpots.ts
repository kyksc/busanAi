// "뜨는 상권" 랭킹에 쓸 대표 지점 목록입니다.
// 서울시 상권분석서비스의 "뜨는 상권"(지역별 순위) 메뉴를 참고했지만, 서울시는 자체 상권 경계
// 데이터와 대량 배치 처리 인프라가 있는 반면, 저희는 부산 전체 263개 행정동을 매번 다 조회할
// 여력이 없습니다(공공데이터 API 호출량 문제). 그래서 "구/군마다 대표 지점 1곳(총 16곳)"만
// 비교하는 것으로 범위를 줄였습니다 - 화면에도 이 점을 정직하게 표시합니다.
//
// 대표 지점은 data/regions.ts에 이미 있는 동 중, 이름에 유명 장소가 괄호로 적혀있는 동
// (예: "부전1동(서면)")을 우선 고르고, 없으면 그냥 첫 번째 동을 씁니다.
import { DISTRICTS } from "@/data/regions";

export interface TrendingSpot {
  districtId: string;
  districtName: string;
  dongId: string;
  dongName: string;
  lat: number;
  lng: number;
}

export const TRENDING_SPOTS: TrendingSpot[] = DISTRICTS.map((district) => {
  const landmarkDong = district.dongs.find((d) => d.name.includes("("));
  const dong = landmarkDong ?? district.dongs[0];
  return {
    districtId: district.id,
    districtName: district.name,
    dongId: dong.id,
    dongName: dong.name,
    lat: dong.lat,
    lng: dong.lng,
  };
});
