"use client";
// 중앙 지도 영역 컴포넌트입니다. Kakao Maps를 그리고, 상가 목록(stores)을 업종별 색상 마커로 표시합니다.
// - 지도는 최초 1번만 생성하고(useEffect 의존성 배열이 비어있음), 이후에는 center/stores가 바뀔 때마다
//   기존 지도 위에 마커만 다시 그리는 방식입니다. (지도를 매번 새로 만들면 사용자가 드래그/줌한 위치가 초기화됨)
// - 지도는 자유롭게 드래그/줌해서 둘러볼 수 있지만, 그것만으로는 데이터를 다시 불러오지 않습니다.
//   분석은 오직 "분석하기"/"이 영역으로 분석하기" 버튼이나 뜨는 상권 클릭처럼 사용자가 명시적으로
//   요청했을 때만 실행됩니다 (예전엔 지도를 옮기기만 해도 자동으로 재조회했는데, 의도치 않게 계속
//   분석이 도는 것처럼 느껴진다는 피드백을 받아 없앴습니다).
// - 상가업소정보 API 결과가 수천 건까지 나올 수 있어서, 마커를 지도에 직접 다 찍는 대신
//   MarkerClusterer로 묶어서 표시합니다 (많이 축소하면 숫자 뭉치로, 확대하면 개별 색상 마커로 보임).
//
// Kakao Maps SDK는 공식 타입스크립트 타입을 제공하지 않으므로, 이 파일에서는 kakao 관련 값에
// any 타입을 사용합니다 (아래 eslint 규칙을 파일 단위로 꺼둠).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useRef, useState } from "react";
import { loadKakaoMaps } from "@/lib/kakaoLoader";
import { getCategoryLabel } from "@/data/categories";
import { getMarkerColor } from "@/lib/markerColors";
import { LatLng, StoreItem } from "@/types";

interface MapViewProps {
  center: { lat: number; lng: number };
  stores: StoreItem[];
  isLoading: boolean;
  errorMessage: string | null;
  /** true면 반경 이동 대신 "지도를 클릭해서 다각형 그리기" 모드로 전환됩니다 */
  drawMode: boolean;
  /** 다각형 그리기를 "완료"했을 때 (꼭짓점 3개 이상) 그 좌표들을 알려주는 콜백 */
  onPolygonComplete: (points: LatLng[]) => void;
  /** 사용자가 그리기를 중간에 취소했을 때 */
  onCancelDraw: () => void;
}

const KAKAO_MAP_KEY = process.env.NEXT_PUBLIC_KAKAO_MAP_KEY ?? "";

export default function MapView({
  center,
  stores,
  isLoading,
  errorMessage,
  drawMode,
  onPolygonComplete,
  onCancelDraw,
}: MapViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<any>(null);
  const markersRef = useRef<any[]>([]);
  const infoWindowRef = useRef<any>(null);
  // 상가가 수천 건일 때 마커를 다 따로 찍으면 버벅이므로, 줌 레벨에 따라 마커를 뭉쳐서
  // 보여주는 클러스터러를 씁니다. (지도 생성 시 1번만 만들고, 이후엔 마커만 갈아끼웁니다)
  const clustererRef = useRef<any>(null);

  // --- 다각형 직접 그리기 상태 ---
  // 지도 클릭 리스너는 지도 생성 시 1번만 등록하므로, "지금 그리기 모드인지"는 ref로 따로
  // 추적합니다(리스너 콜백이 최신 drawMode 값을 읽을 수 있도록).
  const drawModeRef = useRef(drawMode);
  const drawPointsRef = useRef<LatLng[]>([]);
  const drawPreviewRef = useRef<any>(null); // 그리는 중인 다각형 미리보기 (kakao.maps.Polygon)
  const drawVertexMarkersRef = useRef<any[]>([]); // 꼭짓점 표시용 작은 점 마커들
  const [drawPointCount, setDrawPointCount] = useState(0); // 버튼 활성화/안내문구 표시용

  useEffect(() => {
    drawModeRef.current = drawMode;
    if (!drawMode) {
      clearDrawState();
    }
  }, [drawMode]);

  /** 그리기 중이던 점/미리보기 도형을 전부 지웁니다 (지도에서도 제거). */
  function clearDrawState() {
    drawPointsRef.current = [];
    setDrawPointCount(0);
    drawVertexMarkersRef.current.forEach((m) => m.setMap(null));
    drawVertexMarkersRef.current = [];
    if (drawPreviewRef.current) {
      drawPreviewRef.current.setMap(null);
      drawPreviewRef.current = null;
    }
  }

  /** 지금까지 찍은 점들로 미리보기 도형(점 마커 + 다각형/선)을 다시 그립니다. */
  function redrawDrawPreview() {
    const map = mapRef.current;
    const kakao = window.kakao;
    if (!map || !kakao) return;

    drawVertexMarkersRef.current.forEach((m) => m.setMap(null));
    drawVertexMarkersRef.current = drawPointsRef.current.map((p) => {
      const marker = new kakao.maps.Marker({
        position: new kakao.maps.LatLng(p.lat, p.lng),
        image: createColorMarkerImage(kakao, "#2563eb"),
      });
      marker.setMap(map);
      return marker;
    });

    if (drawPreviewRef.current) {
      drawPreviewRef.current.setMap(null);
      drawPreviewRef.current = null;
    }
    if (drawPointsRef.current.length >= 2) {
      const path = drawPointsRef.current.map((p) => new kakao.maps.LatLng(p.lat, p.lng));
      const overlay = new kakao.maps.Polygon({
        path,
        strokeWeight: 2,
        strokeColor: "#2563eb",
        strokeOpacity: 0.9,
        fillColor: "#2563eb",
        fillOpacity: 0.15,
      });
      overlay.setMap(map);
      drawPreviewRef.current = overlay;
    }
  }

  function handleUndoLastPoint() {
    drawPointsRef.current = drawPointsRef.current.slice(0, -1);
    setDrawPointCount(drawPointsRef.current.length);
    redrawDrawPreview();
  }

  function handleFinishDraw() {
    if (drawPointsRef.current.length < 3) return;
    onPolygonComplete([...drawPointsRef.current]);
    clearDrawState();
  }

  function handleCancelDraw() {
    clearDrawState();
    onCancelDraw();
  }

  // Kakao SDK 로딩 자체가 실패했을 때(키 오류, 도메인 미등록, 네트워크 차단 등) 화면에 보여줄 메시지.
  // 콘솔에만 찍히면 개발자 도구를 안 열어본 사람은 원인을 알 수 없어서 화면에도 노출합니다.
  const [sdkError, setSdkError] = useState<string | null>(null);

  // 지도는 최초 1번만 생성합니다.
  useEffect(() => {
    let cancelled = false;

    loadKakaoMaps(KAKAO_MAP_KEY)
      .then((kakao) => {
        if (cancelled || !containerRef.current) return;

        const map = new kakao.maps.Map(containerRef.current, {
          center: new kakao.maps.LatLng(center.lat, center.lng),
          level: 4, // 확대 레벨 (숫자가 작을수록 더 확대됨)
        });
        mapRef.current = map;
        infoWindowRef.current = new kakao.maps.InfoWindow({ zIndex: 10 });
        clustererRef.current = new kakao.maps.MarkerClusterer({
          map,
          averageCenter: true,
          minLevel: 6, // 이 레벨보다 넓게 축소하면 마커를 뭉쳐서 숫자로 보여줌
        });

        // 그리기 모드일 때만(drawModeRef 참고) 클릭한 지점을 다각형 꼭짓점으로 추가합니다.
        kakao.maps.event.addListener(map, "click", (mouseEvent: any) => {
          if (!drawModeRef.current) return;
          const latlng = mouseEvent.latLng;
          drawPointsRef.current = [
            ...drawPointsRef.current,
            { lat: latlng.getLat(), lng: latlng.getLng() },
          ];
          setDrawPointCount(drawPointsRef.current.length);
          redrawDrawPreview();
        });
      })
      .catch((err) => {
        console.error(err);
        if (!cancelled) {
          setSdkError(
            err instanceof Error ? err.message : "Kakao 지도를 불러오지 못했습니다."
          );
        }
      });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // "분석하기" 등으로 center가 바뀌면, 지도 중심을 그 위치로 이동시킵니다.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !window.kakao) return;
    map.setCenter(new window.kakao.maps.LatLng(center.lat, center.lng));
  }, [center.lat, center.lng]);

  // stores가 바뀔 때마다 마커를 전부 지우고 다시 그립니다. (클러스터러에도 새로 등록)
  useEffect(() => {
    const map = mapRef.current;
    const kakao = window.kakao;
    const clusterer = clustererRef.current;
    if (!map || !kakao || !clusterer) return;

    // 기존 마커 제거 (클러스터러에서 지우면 지도에서도 같이 사라짐)
    clusterer.clear();
    markersRef.current = [];

    const newMarkers = stores.map((store) => {
      const color = getMarkerColor(store.categoryId);
      const markerImage = createColorMarkerImage(kakao, color);

      // 주의: map을 바로 지정하지 않습니다. 클러스터러가 마커의 표시 여부를 관리합니다.
      const marker = new kakao.maps.Marker({
        position: new kakao.maps.LatLng(store.lat, store.lng),
        image: markerImage,
        title: store.name,
      });

      kakao.maps.event.addListener(marker, "click", () => {
        const content = `
          <div style="padding:8px 10px;font-size:12px;line-height:1.5;max-width:220px;">
            <strong>${escapeHtml(store.name)}</strong><br/>
            업종: ${escapeHtml(getCategoryLabel(store.categoryId))}<br/>
            주소: ${escapeHtml(store.address)}
          </div>`;
        infoWindowRef.current.setContent(content);
        infoWindowRef.current.open(map, marker);
      });

      return marker;
    });

    markersRef.current = newMarkers;
    clusterer.addMarkers(newMarkers);
  }, [stores]);

  return (
    <div className="relative h-full w-full">
      {/* relative를 명시: Kakao SDK가 내부 컨트롤(저작권 표시 등)을 절대위치로 배치할 때, 이 div
          자신이 position:static이면 그 기준점이 바깥 래퍼로 새어나가 우리 오버레이와 같은 층에서
          z-index 경쟁을 하게 됩니다. 이 div를 기준점으로 만들어 카카오 내부 요소를 여기 가둡니다. */}
      <div
        ref={containerRef}
        className={`relative h-full w-full ${drawMode ? "cursor-crosshair" : ""}`}
      />

      {/* ⚠️ 아래 오버레이들은 전부 z-20을 명시적으로 줬습니다. Kakao 지도가 내부적으로 그리는
          컨트롤(저작권 표시, 확대축소 버튼 등)이 z-index를 갖고 있어서, 우리 쪽에 z-index를 안
          주면 평소엔 그 밑에 가려져 있다가 지도가 다시 그려지는 순간(줌 등)에만 잠깐 비쳐 보이는
          현상이 있었습니다 - 명시적으로 더 높은 z-index를 줘서 항상 위에 보이도록 고쳤습니다. */}
      {!KAKAO_MAP_KEY && (
        <div className="absolute inset-0 z-20 flex items-center justify-center bg-neutral-100/90 p-6 text-center">
          <p className="text-sm text-neutral-600">
            Kakao Maps 앱 키가 설정되지 않았습니다.
            <br />
            .env.local의 <code>NEXT_PUBLIC_KAKAO_MAP_KEY</code>를 확인하세요.
          </p>
        </div>
      )}

      {KAKAO_MAP_KEY && sdkError && (
        <div className="absolute inset-0 z-20 flex items-center justify-center bg-neutral-100/90 p-6 text-center">
          <p className="text-sm text-neutral-600">
            Kakao 지도를 불러오지 못했습니다.
            <br />
            {sdkError}
            <br />
            <span className="text-xs text-neutral-400">
              Web 플랫폼에 현재 접속 주소가 등록되어 있는지, 브라우저 확장 프로그램이 요청을
              막고 있지 않은지 확인해보세요.
            </span>
          </p>
        </div>
      )}

      {isLoading && (
        <div className="absolute left-1/2 top-4 z-20 -translate-x-1/2 rounded-full bg-white px-4 py-1.5 text-sm shadow">
          상가 데이터를 불러오는 중...
        </div>
      )}

      {errorMessage && (
        <div className="absolute left-1/2 top-4 z-20 -translate-x-1/2 rounded-full bg-red-50 px-4 py-1.5 text-sm text-red-600 shadow">
          {errorMessage}
        </div>
      )}

      {/* 다각형 그리기 모드일 때만 보이는 안내/조작 패널.
          지도 하단(bottom-4)에 뒀더니 화면/캡처에 따라 안 보인다는 피드백이 있어서, 이미 잘 보이는
          걸 확인한 상단(top-4, 로딩/에러 문구와 같은 자리) 바로 아래로 옮기고 z-index도 명시했습니다. */}
      {drawMode && (
        <div className="absolute left-1/2 top-16 z-20 flex -translate-x-1/2 flex-col items-center gap-2 rounded-lg bg-white px-4 py-3 shadow-lg">
          <p className="text-sm text-neutral-700">
            지도를 클릭해서 영역의 꼭짓점을 찍어주세요 ({drawPointCount}개 선택됨, 최소 3개 필요)
          </p>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={handleUndoLastPoint}
              disabled={drawPointCount === 0}
              className="rounded-md border border-neutral-300 px-3 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-50 disabled:cursor-not-allowed disabled:opacity-40"
            >
              마지막 점 취소
            </button>
            <button
              type="button"
              onClick={handleCancelDraw}
              className="rounded-md border border-neutral-300 px-3 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-50"
            >
              그리기 취소
            </button>
            <button
              type="button"
              onClick={handleFinishDraw}
              disabled={drawPointCount < 3}
              className="rounded-md bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-neutral-300"
            >
              이 영역으로 분석하기
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/** 업종 색상에 맞는 원형 마커 이미지를 SVG로 즉석에서 만듭니다. (별도 이미지 파일 불필요) */
function createColorMarkerImage(kakao: any, color: string) {
  const svg = `
    <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24">
      <circle cx="12" cy="12" r="9" fill="${color}" stroke="white" stroke-width="2" />
    </svg>`;
  const dataUrl = `data:image/svg+xml;base64,${btoa(svg)}`;
  return new kakao.maps.MarkerImage(dataUrl, new kakao.maps.Size(24, 24), {
    offset: new kakao.maps.Point(12, 12),
  });
}

function escapeHtml(text: string): string {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}
