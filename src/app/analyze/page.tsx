"use client";
// 실제 분석 도구 화면입니다 (예전에는 이게 첫 화면이었는데, 소개 화면(app/page.tsx)을 새로 만들면서
// 이쪽으로 옮겼습니다. URL 경로: /analyze). 3분할 레이아웃(Sidebar / MapView / ReportPanel)을 조립하고,
// "지금 화면에서 어떤 지역/업종이 선택되어 있는지", "지도에 어떤 상가가 찍혀야 하는지" 같은
// 화면 전체가 공유하는 상태(state)를 여기서 관리합니다. (요구사항대로 별도 상태관리 라이브러리 없이
// React useState만 사용 - 상태를 이 부모 컴포넌트가 들고 있다가 자식들에게 props로 내려줍니다.)
import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import Sidebar from "@/components/Sidebar";
import MapView from "@/components/MapView";
import ReportPanel from "@/components/ReportPanel";
import { DISTRICTS, DEFAULT_CENTER, DEFAULT_RADIUS_M } from "@/data/regions";
import { fetchStoresByPolygon, fetchStoresByRadius } from "@/lib/sanggaApi";
import {
  getCachedStores,
  getCachedStoresByPolygon,
  saveCachedStores,
  saveCachedStoresByPolygon,
} from "@/lib/reportCache";
import { computeAnalysis } from "@/lib/analysis";
import { geocodeAddress } from "@/lib/geocode";
import { fetchPopulationInfo } from "@/lib/populationApi";
import { AnalysisResult, LatLng, PopulationInfo, StoreItem } from "@/types";

export default function AnalyzePage() {
  // useSearchParams()는 Next.js 규칙상 <Suspense>로 감싼 컴포넌트 안에서만 쓸 수 있어서,
  // 실제 내용은 AnalyzePageInner로 분리했습니다. (감싸지 않으면 빌드 시 경고/에러가 납니다)
  return (
    <Suspense fallback={null}>
      <AnalyzePageInner />
    </Suspense>
  );
}

function AnalyzePageInner() {
  // "뜨는 상권" 화면에서 순위 항목을 클릭해 들어온 경우, URL에 ?district=..&dong=.. 이 붙어있습니다.
  const searchParams = useSearchParams();

  // --- 사이드바 선택값 ---
  // URL에 ?district=..&dong=.. 이 있으면(뜨는 상권에서 넘어온 경우) 처음부터 그 값으로 시작합니다.
  // (마운트 후 useEffect에서 setState로 뒤늦게 바꾸는 대신, 초기값 계산 함수로 한 번에 처리합니다)
  const [selectedDistrictId, setSelectedDistrictId] = useState<string | null>(() =>
    searchParams.get("district")
  );
  const [selectedDongId, setSelectedDongId] = useState<string | null>(() => searchParams.get("dong"));
  const [selectedCategoryIds, setSelectedCategoryIds] = useState<string[]>([]);

  // --- 지도/데이터 상태 ---
  const [mapCenter, setMapCenter] = useState(DEFAULT_CENTER);
  const [stores, setStores] = useState<StoreItem[]>([]);
  const [analysis, setAnalysis] = useState<AnalysisResult | null>(null);
  const [regionLabel, setRegionLabel] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [population, setPopulation] = useState<PopulationInfo | null>(null);
  // 반경(구/군→행정동) 방식 대신, 지도에 직접 그린 다각형으로 분석하는 모드
  const [drawMode, setDrawMode] = useState(false);

  /** 주어진 좌표를 기준으로 상가업소정보(또는 목업)를 조회하고, 지도/리포트 상태를 갱신합니다. */
  const runAnalysis = useCallback(
    async (center: { lat: number; lng: number }, categoryIds: string[]) => {
      setIsLoading(true);
      setErrorMessage(null);

      const query = { ...center, radiusM: DEFAULT_RADIUS_M, categoryIds };

      try {
        let result = await getCachedStores(query);
        if (!result) {
          result = await fetchStoresByRadius(query);
          void saveCachedStores(query, result);
        }
        setStores(result);
        setAnalysis(computeAnalysis(result));
      } catch (err) {
        console.error(err);
        setErrorMessage("데이터를 불러오지 못했습니다.");
      } finally {
        setIsLoading(false);
      }

      // 거주인구는 상가 조회와 별개 데이터라, 실패해도 나머지 리포트에 영향을 주지 않게
      // 독립적으로 처리합니다. (키가 없거나 실패하면 population은 null로 남고, 카드에서
      // "정보 없음"으로 표시합니다 - 가짜 숫자를 만들지 않습니다)
      setPopulation(await fetchPopulationInfo(center));
    },
    []
  );

  /** 지도에 직접 그린 다각형으로 상가업소정보(또는 목업)를 조회합니다. runAnalysis의 다각형 버전. */
  const runAnalysisByPolygon = useCallback(async (points: LatLng[], categoryIds: string[]) => {
    setIsLoading(true);
    setErrorMessage(null);

    try {
      let result = await getCachedStoresByPolygon(points, categoryIds);
      if (!result) {
        result = await fetchStoresByPolygon({ points, categoryIds });
        void saveCachedStoresByPolygon(points, categoryIds, result);
      }
      setStores(result);
      setAnalysis(computeAnalysis(result));
    } catch (err) {
      console.error(err);
      setErrorMessage("데이터를 불러오지 못했습니다.");
    } finally {
      setIsLoading(false);
    }

    // 거주인구는 위경도 좌표 하나가 기준이라, 다각형의 중심점을 대신 씁니다.
    const centerLat = points.reduce((sum, p) => sum + p.lat, 0) / points.length;
    const centerLng = points.reduce((sum, p) => sum + p.lng, 0) / points.length;
    setPopulation(await fetchPopulationInfo({ lat: centerLat, lng: centerLng }));
  }, []);

  const handleSelectDistrict = (districtId: string) => {
    setSelectedDistrictId(districtId);
    setSelectedDongId(null); // 구/군이 바뀌면 이전에 고른 행정동은 초기화 (연동 드롭다운)
  };

  const handleToggleCategory = (categoryId: string) => {
    setSelectedCategoryIds((prev) =>
      prev.includes(categoryId) ? prev.filter((id) => id !== categoryId) : [...prev, categoryId]
    );
  };

  /** 사이드바의 업종 "그룹" 체크박스 하나로 여러 업종 id를 한번에 켜거나 끕니다. */
  const handleToggleCategoryGroup = (categoryIds: string[], select: boolean) => {
    setSelectedCategoryIds((prev) => {
      if (select) {
        return Array.from(new Set([...prev, ...categoryIds]));
      }
      return prev.filter((id) => !categoryIds.includes(id));
    });
  };

  /**
   * "분석하기" 버튼 또는 URL 파라미터(뜨는 상권에서 항목 클릭)로 호출됩니다.
   * districtId/dongId를 직접 넘기면 그 값을 쓰고, 안 넘기면 지금 사이드바에서 고른 값을 씁니다.
   * (state로 setSelectedDistrictId를 먼저 부르고 바로 이 함수를 호출하면, React state 업데이트가
   * 비동기라서 아직 반영 전 값을 읽어버릴 수 있어 이렇게 명시적으로 받게 만들었습니다)
   */
  const handleAnalyze = useCallback(
    async (districtId?: string, dongId?: string) => {
      const district = DISTRICTS.find((d) => d.id === (districtId ?? selectedDistrictId));
      const dong = district?.dongs.find((d) => d.id === (dongId ?? selectedDongId));
      if (!district || !dong) return;

      setRegionLabel(`${district.name} ${dong.name}`);

      // data/regions.ts의 좌표는 "구 단위" 대략값이라서, 실제 그 동의 정확한 위치로 지도를 옮기기 위해
      // 먼저 카카오맵 주소 검색으로 정확한 좌표를 구해봅니다. (동 이름 뒤 "(서면)" 같은 설명은 실제 주소가
      // 아니므로 지오코딩 전에 떼어냅니다) 실패하면 regions.ts의 대략 좌표를 그대로 씁니다.
      setIsLoading(true);
      const dongNameOnly = dong.name.replace(/\(.*\)$/, "");
      const geocoded = await geocodeAddress(`부산광역시 ${district.name} ${dongNameOnly}`);
      const center = geocoded ?? { lat: dong.lat, lng: dong.lng };

      setMapCenter(center);
      void runAnalysis(center, selectedCategoryIds);
    },
    [selectedDistrictId, selectedDongId, selectedCategoryIds, runAnalysis]
  );

  // 페이지가 처음 열릴 때, URL에 ?district=..&dong=.. 이 있으면(뜨는 상권에서 넘어온 경우)
  // 곧바로 분석까지 실행합니다. (구/군·행정동 선택 자체는 위에서 이미 초기값으로 반영했습니다)
  // 의도적으로 최초 진입 시 한 번만 실행합니다(의존성 배열을 비워둠) - searchParams나
  // handleAnalyze가 나중에 바뀌어도 다시 실행할 필요는 없습니다(그러면 사용자가 사이드바에서
  // 직접 바꾼 선택을 URL 값으로 도로 덮어써버립니다).
  // handleAnalyze는 실제로 setState를 부르긴 하지만, 전부 await 뒤(지오코딩/API 응답 이후)에
  // 일어나서 이 effect가 실행되는 순간에 "즉시" 렌더가 겹치지는 않습니다.
  /* eslint-disable react-hooks/exhaustive-deps, react-hooks/set-state-in-effect */
  useEffect(() => {
    const districtId = searchParams.get("district");
    const dongId = searchParams.get("dong");
    if (!districtId || !dongId) return;

    const district = DISTRICTS.find((d) => d.id === districtId);
    const dong = district?.dongs.find((d) => d.id === dongId);
    if (!district || !dong) return; // 잘못된/오래된 링크면 조용히 무시

    void handleAnalyze(districtId, dongId);
  }, []);
  /* eslint-enable react-hooks/exhaustive-deps, react-hooks/set-state-in-effect */

  const handleToggleDrawMode = () => {
    setDrawMode((prev) => !prev);
  };

  /** MapView에서 "이 영역으로 분석하기"를 눌렀을 때 (다각형 꼭짓점 3개 이상) */
  const handlePolygonComplete = (points: LatLng[]) => {
    setDrawMode(false);
    setRegionLabel("직접 그린 영역");
    void runAnalysisByPolygon(points, selectedCategoryIds);
  };

  const handleCancelDraw = () => {
    setDrawMode(false);
  };

  return (
    <div className="flex h-screen w-full flex-col overflow-hidden">
      {/* 얇은 상단바: 어느 화면에 있는지 알려주고 홈으로 돌아가는 링크를 둡니다 */}
      <header className="flex h-12 shrink-0 items-center justify-between border-b border-neutral-200 bg-white px-4">
        <Link href="/" className="text-sm font-bold text-neutral-900 hover:text-blue-600">
          🧭 부산 상권 나침반
        </Link>
        <div className="flex items-center gap-4">
          <Link href="/trending" className="text-xs font-medium text-neutral-600 hover:text-blue-600">
            뜨는 상권
          </Link>
          <Link href="/" className="text-xs text-neutral-500 hover:text-blue-600">
            ← 홈으로
          </Link>
        </div>
      </header>

      <div className="flex min-h-0 w-full flex-1 overflow-hidden">
        <Sidebar
          selectedDistrictId={selectedDistrictId}
          selectedDongId={selectedDongId}
          selectedCategoryIds={selectedCategoryIds}
          isLoading={isLoading}
          onSelectDistrict={handleSelectDistrict}
          onSelectDong={setSelectedDongId}
          onToggleCategory={handleToggleCategory}
          onToggleCategoryGroup={handleToggleCategoryGroup}
          onAnalyze={() => handleAnalyze()}
          drawMode={drawMode}
          onToggleDrawMode={handleToggleDrawMode}
        />

        <main className="min-w-0 flex-1">
          <MapView
            center={mapCenter}
            stores={stores}
            isLoading={isLoading}
            errorMessage={errorMessage}
            drawMode={drawMode}
            onPolygonComplete={handlePolygonComplete}
            onCancelDraw={handleCancelDraw}
          />
        </main>

        <ReportPanel
          regionLabel={regionLabel}
          analysis={analysis}
          population={population}
          errorMessage={errorMessage}
        />
      </div>
    </div>
  );
}
