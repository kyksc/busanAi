// Kakao Maps JavaScript SDK를 브라우저에 <script> 태그로 동적으로 불러오는 유틸리티입니다.
// (Google Maps 대신 Kakao Maps를 선택한 이유는 README.md 상단에 정리해뒀습니다.)
// - MapView.tsx가 이 함수 하나만 호출하면 되도록 로딩/캐싱 로직을 여기에 감춰뒀습니다.
// - 같은 스크립트를 여러 번 넣으면 에러가 나므로, 이미 불러오는 중이면 그 Promise를 재사용합니다.

// window 객체에 kakao 지도 SDK가 실릴 것이므로, 타입스크립트에게 그 존재를 알려줍니다.
// (공식 타입 패키지를 쓰지 않고 최소한의 타입만 선언 - 필요한 부분은 점차 추가하면 됩니다)
/* eslint-disable @typescript-eslint/no-explicit-any */
declare global {
  interface Window {
    kakao: any;
  }
}

let kakaoLoadingPromise: Promise<any> | null = null;

/**
 * Kakao Maps SDK를 로드하고, 사용 준비가 끝난 kakao 객체(window.kakao)를 반환합니다.
 * @param appKey .env.local 의 NEXT_PUBLIC_KAKAO_MAP_KEY 값
 */
export function loadKakaoMaps(appKey: string): Promise<any> {
  // 이미 로드되어 있으면 즉시 반환
  if (typeof window !== "undefined" && window.kakao && window.kakao.maps) {
    return Promise.resolve(window.kakao);
  }

  // 로딩이 이미 진행 중이면 그 Promise를 그대로 재사용 (중복 로드 방지)
  if (kakaoLoadingPromise) {
    return kakaoLoadingPromise;
  }

  kakaoLoadingPromise = new Promise((resolve, reject) => {
    if (typeof window === "undefined") {
      reject(new Error("Kakao Maps는 브라우저 환경에서만 로드할 수 있습니다."));
      return;
    }
    if (!appKey) {
      reject(
        new Error(
          "Kakao Maps 앱 키가 없습니다. .env.local의 NEXT_PUBLIC_KAKAO_MAP_KEY를 확인하세요."
        )
      );
      return;
    }

    const existingScript = document.getElementById("kakao-maps-sdk");
    if (existingScript) {
      existingScript.addEventListener("load", () => {
        window.kakao.maps.load(() => resolve(window.kakao));
      });
      return;
    }

    const script = document.createElement("script");
    script.id = "kakao-maps-sdk";
    // autoload=false: 스크립트가 로드된 직후 바로 초기화하지 않고,
    // 아래 kakao.maps.load(콜백)을 호출한 시점에 초기화되도록 함 (React와 타이밍을 맞추기 위함)
    // libraries=clusterer: 상가 수가 많을 때(수천 건) 마커를 하나하나 다 찍으면 브라우저가
    // 느려지므로, 줌 레벨에 따라 마커를 뭉쳐 보여주는 MarkerClusterer를 쓰기 위해 추가했습니다.
    script.src = `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${appKey}&autoload=false&libraries=services,clusterer`;
    script.async = true;
    script.onload = () => {
      window.kakao.maps.load(() => resolve(window.kakao));
    };
    script.onerror = () => {
      kakaoLoadingPromise = null;
      reject(new Error("Kakao Maps SDK 스크립트를 불러오지 못했습니다."));
    };
    document.head.appendChild(script);
  });

  return kakaoLoadingPromise;
}
