// 소상공인시장진흥공단 "상가업소정보" 공공데이터 API(반경상권 조회)를 호출하는 함수를 모아둔 파일입니다.
//
// 요청/응답 스펙은 실제 키로 한 번 호출해보고 확인했습니다 (2026-09-03).
// - 엔드포인트: https://apis.data.go.kr/B553077/api/open/sdsc2/storeListInRadius
// - 응답 형태(JSON): { header: {...}, body: { items: [...], numOfRows, pageNo, totalCount } }
//   (items가 배열로 바로 옵니다. XML 변환형처럼 items.item으로 감싸져 있지 않았습니다.)
// - 실제로 확인한 item 필드: bizesId, bizesNm, indsLclsCd/indsLclsNm(업종대분류 코드/명),
//   rdnmAdr(도로명주소), lnoAdr(지번주소), lon(경도), lat(위도) 등
// - 업종 코드(indsLclsCd)는 data/categories.ts의 25개 업종대분류 코드와 그대로 일치합니다
//   (largeUpjongList 오퍼레이션으로 확인) - 그래서 우리 앱의 categoryId = API의 indsLclsCd를
//   그대로 씁니다. 예전처럼 업종명을 보고 4~5개로 임의로 재분류하는 코드는 없앴습니다.
// - totalCount가 numOfRows(기본 요청값)보다 훨씬 클 수 있음(예: 서면 500m 반경 6000건 이상) ->
//   TODO: 지금은 numOfRows를 늘려서 한 번에 받아오는 정도로만 처리했습니다. 상권이 아주 밀집된
//   지역에서는 여러 페이지(pageNo)를 순회해서 합쳐야 정확한 총 점포수가 나옵니다.
//
// 왜 서버 프록시(src/app/api/sangga/route.ts)를 거치나요? apis.data.go.kr는 브라우저의 CORS(다른
// 출처 요청)를 막아두어서, 클라이언트에서 바로 fetch하면 키가 맞아도 실패합니다.
//
// "다각형 안 상가업소 조회"(storeListInPolygon)도 실제 키로 확인했습니다 (2026-09-04) - 지도에서
// 사용자가 직접 영역을 그리는 기능(MapView의 "영역 직접 그리기")에서 씁니다. 파라미터는
// WKT POLYGON 문자열 하나뿐이고, 응답 형태는 반경 조회와 완전히 같습니다.
//
// 서버 프록시 호출이 실패하거나(키 미설정, 네트워크 오류 등) 아직 키가 없으면, 자동으로
// 화면 테스트용 "목업 데이터 생성 모드"로 동작합니다.
/* eslint-disable @typescript-eslint/no-explicit-any */

import { CATEGORIES } from "@/data/categories";
import { LatLng, PolygonQuery, RadiusQuery, StoreItem } from "@/types";

/**
 * 반경(원형) 상권 내 상가 목록을 조회합니다.
 * 사이드바에서 "분석하기"를 누르거나, 지도를 이동/줌 했을 때 호출됩니다.
 */
export async function fetchStoresByRadius(query: RadiusQuery): Promise<StoreItem[]> {
  try {
    const params = new URLSearchParams({
      cx: String(query.lng),
      cy: String(query.lat),
      radius: String(query.radiusM),
    });
    const result = await callSanggaProxy(params);
    if (result) return filterByCategory(result, query.categoryIds);
  } catch (err) {
    console.warn("[sanggaApi] 서버 프록시 호출 실패, 목업 데이터로 대체합니다:", err);
  }

  console.warn("[sanggaApi] 목업(mock) 데이터로 동작합니다.");
  return generateMockStores(query);
}

/**
 * 사용자가 지도에 직접 그린 다각형 영역 안의 상가 목록을 조회합니다.
 * 다각형은 최소 3개 꼭짓점이 필요하고, 여기서 WKT POLYGON 문자열로 변환해 서버에 넘깁니다.
 */
export async function fetchStoresByPolygon(query: PolygonQuery): Promise<StoreItem[]> {
  if (query.points.length < 3) {
    throw new Error("다각형은 꼭짓점이 최소 3개 필요합니다.");
  }

  try {
    const params = new URLSearchParams({ polygon: toWktPolygon(query.points) });
    const result = await callSanggaProxy(params);
    if (result) return filterByCategory(result, query.categoryIds);
  } catch (err) {
    console.warn("[sanggaApi] 서버 프록시 호출 실패, 목업 데이터로 대체합니다:", err);
  }

  // 다각형 목업은 꼭짓점들의 중심점을 기준으로, 반경 목업 생성기를 재사용합니다(정확한 도형 모양은
  // 아니지만 화면 테스트용으로는 충분합니다).
  console.warn("[sanggaApi] 목업(mock) 데이터로 동작합니다.");
  const center = centerOf(query.points);
  return generateMockStores({ ...center, radiusM: 400, categoryIds: query.categoryIds });
}

function filterByCategory(stores: StoreItem[], categoryIds: string[]): StoreItem[] {
  if (categoryIds.length === 0) return stores;
  return stores.filter((store) => categoryIds.includes(store.categoryId));
}

/** [lat,lng] 점들을 WKT POLYGON 문자열로 바꿉니다 (경도 위도 순서, 도형을 닫기 위해 첫 점을 끝에 반복). */
function toWktPolygon(points: LatLng[]): string {
  const closed = [...points];
  const first = points[0];
  const last = points[points.length - 1];
  if (first.lat !== last.lat || first.lng !== last.lng) {
    closed.push(first);
  }
  const coordList = closed.map((p) => `${p.lng} ${p.lat}`).join(", ");
  return `POLYGON ((${coordList}))`;
}

function centerOf(points: LatLng[]): LatLng {
  const lat = points.reduce((sum, p) => sum + p.lat, 0) / points.length;
  const lng = points.reduce((sum, p) => sum + p.lng, 0) / points.length;
  return { lat, lng };
}

/**
 * 우리 서버의 /api/sangga 프록시를 통해 공공데이터 API를 호출합니다 (반경/다각형 공통).
 * 서버에 SANGGA_API_KEY가 설정되어 있지 않으면 null을 반환해서, 호출부가 목업으로 대체하게 합니다.
 */
async function callSanggaProxy(params: URLSearchParams): Promise<StoreItem[] | null> {
  const res = await fetch(`/api/sangga?${params.toString()}`);
  const raw = await res.json();

  if (!res.ok) {
    if (raw?.error === "NO_API_KEY") {
      return null; // 키 미설정 -> 목업으로 대체 (경고 없이 조용히 넘어감)
    }
    throw new Error(`상가업소정보 API 호출 실패: ${raw?.error ?? res.status}`);
  }

  return parseSanggaResponse(raw);
}

/** 상가업소정보 API의 실제 응답(raw)을 우리 앱의 StoreItem[] 형태로 변환합니다. */
function parseSanggaResponse(raw: any): StoreItem[] {
  const items: any[] = raw?.body?.items ?? [];
  return items
    .filter((item) => Number.isFinite(Number(item.lat)) && Number.isFinite(Number(item.lon)))
    .map((item, index) => ({
      id: String(item.bizesId ?? index),
      name: item.bizesNm || "이름 없음",
      categoryId: item.indsLclsCd || "etc",
      address: item.rdnmAdr || item.lnoAdr || "",
      lat: Number(item.lat),
      lng: Number(item.lon),
    }));
}

// ----------------------------------------------------------------------------
// 아래부터는 실제 API 연동 전, 화면 개발/테스트를 위한 목업 데이터 생성 로직입니다.
// 실제 API가 붙으면 이 섹션은 그대로 둬도 되고(개발용으로 남겨둬도 무방), 지워도 됩니다.
// ----------------------------------------------------------------------------

// 키는 data/categories.ts와 같은 실제 업종대분류 코드입니다 (예: I2=음식, G2=소매).
const MOCK_SHOP_NAMES: Record<string, string[]> = {
  I2: ["맛있는 부산집", "서면 돼지국밥", "할매 국수", "카페 서면", "브런치하우스"], // 음식(카페 포함)
  G2: ["부산 마트", "편의점", "옷가게 서면점", "생활잡화점", "핸드폰 매장"], // 소매
  S2: ["부산 미용실", "네일아트샵", "세탁소", "휴대폰 수리점"], // 수리·개인
  Q1: ["서면 한의원", "부산 치과", "이비인후과"], // 보건의료
  P1: ["영어학원", "수학공부방", "피아노학원"], // 교육
  N1: ["부동산 공인중개사", "고용알선센터"], // 시설관리·임대
  etc: ["기타 업종 상가", "무인 매장", "복합 문화공간"],
};

function generateMockStores(query: RadiusQuery): StoreItem[] {
  const categoryIds =
    query.categoryIds.length > 0 ? query.categoryIds : CATEGORIES.map((c) => c.id);

  const count = 30; // 목업으로 생성할 점포 수
  const stores: StoreItem[] = [];

  for (let i = 0; i < count; i++) {
    const categoryId = categoryIds[i % categoryIds.length];
    const names = MOCK_SHOP_NAMES[categoryId] ?? MOCK_SHOP_NAMES.etc;
    const name = names[i % names.length];

    // 반경(radiusM) 안의 임의의 지점을 대략적으로 생성 (정확한 지리 계산이 아닌 데모용 근사치)
    const angle = Math.random() * Math.PI * 2;
    const distanceRatio = Math.random(); // 0~1
    const metersToDegLat = query.radiusM * distanceRatio * Math.cos(angle) / 111_000;
    const metersToDegLng =
      (query.radiusM * distanceRatio * Math.sin(angle)) /
      (111_000 * Math.cos((query.lat * Math.PI) / 180));

    stores.push({
      id: `mock-${i}`,
      name: `${name} ${i + 1}호점`,
      categoryId,
      address: `부산광역시 (목업 주소) ${i + 1}번지`,
      lat: query.lat + metersToDegLat,
      lng: query.lng + metersToDegLng,
    });
  }

  return stores;
}
