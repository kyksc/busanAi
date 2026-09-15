// Firebase 프로젝트를 초기화하고, Firestore(db) 인스턴스를 내보내는 파일입니다.
// 이 파일 하나만 두면, 다른 파일에서는 `import { db } from "@/lib/firebase"` 로 바로 Firestore를 씁니다.
//
// 이 프로젝트는 별도 백엔드 서버 없이 Firebase만 사용하기로 했으므로,
// 지금 단계에서는 Firestore를 "반경 상권 조회 결과 캐시"용으로만 사용합니다 (lib/reportCache.ts 참고).
// - 같은 위치/반경/업종 조합을 반복 조회할 때 공공데이터 API 호출 횟수를 줄이기 위함입니다.
// - 로그인/회원 기능은 이번 단계 요구사항에서 제외되어 있으므로 Auth는 아직 쓰지 않습니다.
import { initializeApp, getApps, FirebaseOptions } from "firebase/app";
import { getFirestore } from "firebase/firestore";

const firebaseConfig: FirebaseOptions = {
  apiKey: process.env.NEXT_PUBLIC_FIREBASE_API_KEY,
  authDomain: process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN,
  projectId: process.env.NEXT_PUBLIC_FIREBASE_PROJECT_ID,
  storageBucket: process.env.NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET,
  messagingSenderId: process.env.NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID,
  appId: process.env.NEXT_PUBLIC_FIREBASE_APP_ID,
};

// Next.js는 파일을 여러 번 다시 불러올 수 있으므로(핫 리로드 등),
// 이미 초기화된 앱이 있으면 재사용하고 없을 때만 새로 초기화합니다.
const app = getApps().length > 0 ? getApps()[0] : initializeApp(firebaseConfig);

export const db = getFirestore(app);
