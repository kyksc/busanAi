"use client";
// "뜨는 상권" 화면입니다. 서울시 상권분석서비스의 "뜨는 상권" 메뉴(지역별 순위 보기)를 참고했지만,
// 디자인/문구는 새로 만들었고, 범위도 우리 형편에 맞게 줄였습니다(아래 data/trendingSpots.ts 주석 참고).
// 구/군 대표 지점 16곳을 반경 500m 점포수 기준으로 비교해서 순위를 매깁니다.
import { useEffect, useState } from "react";
import Link from "next/link";
import { TRENDING_SPOTS } from "@/data/trendingSpots";
import { DEFAULT_RADIUS_M } from "@/data/regions";
import { fetchStoresByRadius } from "@/lib/sanggaApi";
import { getCachedStores, saveCachedStores } from "@/lib/reportCache";
import { geocodeAddress } from "@/lib/geocode";

interface RankedSpot {
  districtId: string;
  districtName: string;
  dongId: string;
  dongName: string;
  count: number;
}

export default function TrendingPage() {
  const [ranked, setRanked] = useState<RankedSpot[] | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    async function run() {
      setIsLoading(true);
      setErrorMessage(null);

      try {
        // 16개 지점을 동시에 조회합니다 (순서대로 하나씩 부르면 16배 느려짐).
        // 상가업소정보 조회 결과는 lib/reportCache.ts가 24시간 캐시해주므로, 하루 안에 다시
        // 이 화면을 열면 공공데이터 API를 다시 부르지 않고 캐시를 씁니다.
        const results = await Promise.all(
          TRENDING_SPOTS.map(async (spot) => {
            const dongNameOnly = spot.dongName.replace(/\(.*\)$/, "");
            const geocoded = await geocodeAddress(`부산광역시 ${spot.districtName} ${dongNameOnly}`);
            const center = geocoded ?? { lat: spot.lat, lng: spot.lng };

            const query = { ...center, radiusM: DEFAULT_RADIUS_M, categoryIds: [] as string[] };
            let stores = await getCachedStores(query);
            if (!stores) {
              stores = await fetchStoresByRadius(query);
              void saveCachedStores(query, stores);
            }

            return {
              districtId: spot.districtId,
              districtName: spot.districtName,
              dongId: spot.dongId,
              dongName: spot.dongName,
              count: stores.length,
            };
          })
        );

        if (cancelled) return;
        results.sort((a, b) => b.count - a.count);
        setRanked(results);
      } catch (err) {
        console.error(err);
        if (!cancelled) setErrorMessage("데이터를 불러오지 못했습니다.");
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    }

    void run();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="min-h-screen bg-white">
      <header className="flex h-14 items-center justify-between border-b border-neutral-200 px-6">
        <Link href="/" className="text-sm font-bold text-neutral-900 hover:text-blue-600">
          🧭 부산 상권 나침반
        </Link>
        <Link href="/analyze" className="text-xs font-medium text-blue-600 hover:underline">
          내가 원하는 지역 직접 분석하기 →
        </Link>
      </header>

      <main className="mx-auto max-w-xl px-6 py-12">
        <h1 className="text-2xl font-bold text-neutral-900">뜨는 상권</h1>
        <p className="mt-2 text-sm text-neutral-500">
          부산 16개 구·군의 대표 지점을 반경 500m 점포 밀집도로 비교한 순위입니다. 구 전체가 아니라
          대표 지점 1곳만 비교한 값이라 참고용으로 봐주세요 - 항목을 클릭하면 그 지역의 정확한
          분석 리포트로 바로 이동합니다.
        </p>

        {isLoading && (
          <p className="mt-8 text-sm text-neutral-400">16개 지점을 조회하는 중입니다...</p>
        )}
        {errorMessage && <p className="mt-8 text-sm text-red-600">{errorMessage}</p>}

        {ranked && (
          <ol className="mt-8 flex flex-col gap-2">
            {ranked.map((spot, index) => (
              <li key={`${spot.districtId}-${spot.dongId}`}>
                <Link
                  href={`/analyze?district=${spot.districtId}&dong=${spot.dongId}`}
                  className="flex items-center gap-3 rounded-lg border border-neutral-200 p-3 transition hover:border-blue-300 hover:bg-blue-50"
                >
                  <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-blue-600 text-sm font-bold text-white">
                    {index + 1}
                  </span>
                  <div className="flex-1">
                    <p className="font-semibold text-neutral-900">
                      {spot.districtName} {spot.dongName}
                    </p>
                    <p className="text-xs text-neutral-500">반경 500m 기준</p>
                  </div>
                  <p className="font-bold text-neutral-900">
                    {spot.count.toLocaleString()}
                    <span className="ml-1 text-xs font-normal text-neutral-500">개</span>
                  </p>
                </Link>
              </li>
            ))}
          </ol>
        )}

        <p className="mt-8 text-xs text-neutral-400">
          공공데이터 API 키가 아직 없다면, 여기 보이는 숫자는 화면 테스트용 예시(목업) 데이터입니다.
        </p>
      </main>
    </div>
  );
}
