// Firestore를 "캐시 저장소"로 사용하는 함수들입니다.
// 같은 좌표/반경/업종 조합(또는 같은 다각형/업종 조합)으로 다시 분석을 요청하면, 공공데이터 API를
// 또 호출하지 않고 Firestore에 저장해둔 이전 결과를 재사용해서 API 호출 횟수(쿼터)를 아낍니다.
//
// TODO: 지금은 캐시 유효기간(예: 1일)을 간단히 두었는데, 실제 서비스에서는
//       필요에 따라 캐시 무시 새로고침 버튼 등을 추가로 만들 수 있습니다.
import { doc, getDoc, setDoc, Timestamp } from "firebase/firestore";
import { db } from "@/lib/firebase";
import { LatLng, RadiusQuery, StoreItem } from "@/types";

const CACHE_COLLECTION = "sangga_reports";
const CACHE_TTL_MS = 1000 * 60 * 60 * 24; // 24시간

/** 실제 Firestore 문서를 읽고 쓰는 공통 로직 (반경/다각형 캐시가 이 두 함수를 공유합니다) */
async function getCachedByKey(key: string): Promise<StoreItem[] | null> {
  try {
    const snap = await getDoc(doc(db, CACHE_COLLECTION, key));
    if (!snap.exists()) return null;

    const data = snap.data();
    const cachedAt = (data.cachedAt as Timestamp | undefined)?.toMillis() ?? 0;
    if (Date.now() - cachedAt > CACHE_TTL_MS) {
      return null; // 캐시가 오래되어 만료됨
    }
    return (data.stores as StoreItem[]) ?? null;
  } catch (err) {
    // 캐시는 있으면 좋고 없어도 그만인 기능이므로, 실패해도 앱 전체를 멈추지 않습니다.
    console.warn("[reportCache] 캐시 조회 실패:", err);
    return null;
  }
}

async function saveCachedByKey(key: string, stores: StoreItem[]): Promise<void> {
  try {
    await setDoc(doc(db, CACHE_COLLECTION, key), {
      stores,
      cachedAt: Timestamp.now(),
    });
  } catch (err) {
    console.warn("[reportCache] 캐시 저장 실패:", err);
  }
}

/** 같은 쿼리를 항상 같은 문서로 찾아갈 수 있도록, 쿼리 값을 하나의 문자열 key로 만듭니다. */
function buildRadiusCacheKey(query: RadiusQuery): string {
  const categoryKey = [...query.categoryIds].sort().join(",") || "all";
  // 좌표는 소수점 4자리(약 11m 오차)까지만 반올림해서, 미세한 지도 이동은 같은 캐시를 쓰도록 함
  const lat = query.lat.toFixed(4);
  const lng = query.lng.toFixed(4);
  return `radius_${lat}_${lng}_${query.radiusM}_${categoryKey}`;
}

/** 다각형은 꼭짓점 목록 자체를 key에 담습니다 (순서가 같으면 같은 도형으로 취급). */
function buildPolygonCacheKey(points: LatLng[], categoryIds: string[]): string {
  const categoryKey = [...categoryIds].sort().join(",") || "all";
  const pointsKey = points.map((p) => `${p.lat.toFixed(4)},${p.lng.toFixed(4)}`).join("|");
  return `polygon_${pointsKey}_${categoryKey}`;
}

export async function getCachedStores(query: RadiusQuery): Promise<StoreItem[] | null> {
  return getCachedByKey(buildRadiusCacheKey(query));
}

export async function saveCachedStores(query: RadiusQuery, stores: StoreItem[]): Promise<void> {
  return saveCachedByKey(buildRadiusCacheKey(query), stores);
}

export async function getCachedStoresByPolygon(
  points: LatLng[],
  categoryIds: string[]
): Promise<StoreItem[] | null> {
  return getCachedByKey(buildPolygonCacheKey(points, categoryIds));
}

export async function saveCachedStoresByPolygon(
  points: LatLng[],
  categoryIds: string[],
  stores: StoreItem[]
): Promise<void> {
  return saveCachedByKey(buildPolygonCacheKey(points, categoryIds), stores);
}
