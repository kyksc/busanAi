# 부산 상권 나침반 (가칭)

예비 창업자가 부산의 특정 지역을 골라, 그 주변 업종 분포와 상가 밀집도를 지도와 리포트로 한눈에 볼 수 있는 웹 서비스입니다.

- `/` (홈): 서비스 소개 + "분석 시작하기" 버튼
- `/analyze` (분석 도구): 3분할 화면
  - 좌측: 지역(구/군 → 행정동) + 업종 선택(9개 그룹 간단 선택 + 25개 세부 선택) + "지도에 영역 직접 그리기" 전환 버튼
  - 중앙: Kakao 지도 위에 업종별 색상 마커 (많으면 자동으로 뭉쳐 보임). 영역 직접 그리기 모드에서는
    지도를 클릭해서 원하는 다각형 모양의 상권을 그릴 수 있음(반경 원이 아닌 임의의 모양)
  - 우측: 총 점포수 / 업종별 분포 / 대표 업종 Top3 / 거주인구(연령대 그래프 포함) 리포트
- `/trending` (뜨는 상권): 부산 16개 구·군 대표 지점을 점포 밀집도로 비교한 순위

> 홈 화면은 서울시 상권분석 서비스의 "홈 -> 분석 도구" 구조를 참고했지만, 디자인/문구는 새로 만들었습니다.
> 서울시 홈에 있던 "전체 점포수/매출액/유동인구 현황판"은 넣지 않았습니다 - 저희는 아직 그 데이터를
> 갖고 있지 않아서, 숫자를 지어내는 대신 아예 뺐습니다 (매출/유동인구는 2단계 연동 예정).

---

## 1. 기술 스택과 선택 이유

| 영역 | 선택 | 비고 |
|---|---|---|
| 프론트엔드 | Next.js(App Router) + TypeScript | 요구사항 고정 |
| 스타일 | Tailwind CSS | 요구사항 고정 |
| 지도 | **Kakao Maps JavaScript API** | 아래 설명 |
| 차트 | Recharts | 도넛 차트 구현용 |
| 백엔드/DB | Firebase (Firestore) | 별도 서버 없이 구성 |
| 배포 | Vercel | 요구사항 고정 |

### 지도를 Kakao Maps로 고른 이유

- **비용/쿼터**: Kakao Maps JavaScript API는 웹(JS SDK) 사용량 기준 **무료 쿼터가 매우 넉넉**하고, 신용카드 등록 없이 바로 키를 발급받아 쓸 수 있습니다. Google Maps JavaScript API는 월 $200 크레딧 이후 종량 과금이며, 크레딧카드 등록이 필수라 학생 팀 프로젝트에는 부담과 리스크(과금 실수)가 있습니다.
- **국내 데이터 정합성**: 이 프로젝트가 다루는 데이터(소상공인시장진흥공단 상가업소정보)는 한국 좌표계·주소 체계 기준이라, 카카오 지도가 국내 주소/좌표 표현과 더 잘 맞습니다.
- 결론: 무료로 충분히 운영 가능하고 한국 서비스에 최적화된 **Kakao Maps**를 선택했습니다.

---

## 2. 폴더 구조 (주요 파일만)

```
src/
  app/
    layout.tsx        # 전체 페이지 틀 (제목, 폰트, <html>/<body>)
    page.tsx           # 홈(소개) 화면 - "/"
    analyze/page.tsx    # 분석 도구 화면 - "/analyze" (3분할 레이아웃 조립 + 전체 상태 관리)
    globals.css          # Tailwind 전역 스타일
    api/sangga/route.ts   # 상가업소정보 API를 대신 호출하는 서버 프록시 (CORS 회피용)
    api/sgis-population/route.ts # SGIS 거주인구 API 서버 프록시 (인증토큰 발급 + 좌표→행정동코드 변환 포함)
  components/
    Sidebar.tsx         # 좌측: 지역/업종 선택 + 분석하기 버튼
    MapView.tsx          # 중앙: Kakao 지도 + 마커 + 인포윈도우
    ReportPanel.tsx     # 우측: 리포트 카드 (총 점포수/분포차트/Top3)
  lib/
    kakaoLoader.ts      # Kakao Maps SDK를 스크립트로 불러오는 유틸
    geocode.ts            # 행정동 이름 -> 정확한 좌표 (카카오 주소 검색)
    populationApi.ts       # /api/sgis-population 프록시 호출 (실패 시 가짜 숫자 없이 "정보 없음")
    sanggaApi.ts         # /api/sangga 프록시 호출 + 실패 시 목업 데이터 생성
    analysis.ts           # 상가 목록 -> 리포트 통계 계산 + 차트용 3색+기타 집계
    markerColors.ts        # 지도 마커/차트 색상 규칙 (접근성 때문에 3색+기타로 제한)
    firebase.ts            # Firebase 초기화 + Firestore 인스턴스
    reportCache.ts          # Firestore를 캐시로 쓰는 함수 (API 호출 절약용)
  data/
    regions.ts               # 구/군 -> 행정동 전체 목록(실제 행정동명), 기본 좌표/반경
    categories.ts             # 실제 업종대분류 25개 목록 (공공데이터 API 기준)
  types/
    index.ts                   # 공통 타입 정의
.env.local.example              # 필요한 환경변수 목록 (값은 비어있음)
```

각 파일 상단에는 "이 파일이 왜 필요한지" 주석을 달아뒀으니, 코드를 열어보면 역할을 바로 알 수 있습니다.

---

## 3. ⚠️ 너희가 직접 해야 하는 작업

AI가 코드는 다 만들어뒀지만, **키 발급/계정 관련 작업은 대신 해줄 수 없습니다.** 아래를 순서대로 진행하세요.

### 3-1. Kakao Maps 앱 키 발급 (필수 — 지도가 안 뜨는 걸 막으려면 꼭 필요)
1. https://developers.kakao.com 가입 후 로그인
2. "내 애플리케이션" → 애플리케이션 추가하기
3. 앱 생성 후, 좌측 메뉴 "앱 키"에서 **JavaScript 키**를 복사
4. Kakao Developers 콘솔 → "플랫폼" 설정에서 **Web 플랫폼**에 `http://localhost:3000` 을 등록 (등록 안 하면 로컬에서 지도 로딩 에러가 납니다). 나중에 Vercel 배포 주소도 여기에 추가로 등록해야 합니다.
5. `.env.local`의 `NEXT_PUBLIC_KAKAO_MAP_KEY` 에 붙여넣기

### 3-2. 공공데이터포털 상가업소정보 API 키 발급 (필수 — 실제 데이터 연동 시 필요)
1. https://www.data.go.kr 가입
2. "소상공인시장진흥공단_상가(상권)정보" 검색 → 활용신청
3. 승인 후 마이페이지에서 서비스키 확인 — **"디코딩(Decoding)" 버전**을 복사하세요. ("인코딩" 버전을 넣으면 이중 인코딩되어 인증이 실패합니다. 예: 키에 `%2B`, `%2F`, `%3D` 같은 문자가 보이면 인코딩 버전이니 다시 확인하세요.)
4. `.env.local`의 `SANGGA_API_KEY` 에 붙여넣기 (⚠️ `NEXT_PUBLIC_` 접두사가 없는 변수입니다 — 아래 참고)
5. 요청/응답 스펙은 실제 키로 호출해서 이미 확인해뒀습니다 (`src/app/api/sangga/route.ts`, `src/lib/sanggaApi.ts`에 정리). 이 API는 한 번 요청에 최대 1,000건까지만 주기 때문에(그 이상 요청해도 1,000건으로 잘림 - 확인함), `route.ts`가 1페이지를 먼저 받아 전체 건수(totalCount)를 확인한 뒤 나머지 페이지를 동시에 더 받아와 합쳐줍니다. 서면처럼 극도로 밀집한 지역(500m 반경 6,000건+)도 전부 받아오는 것을 확인했습니다. 다만 무한정 받아오면 응답이 느려질 수 있어 안전장치로 최대 10,000건(`MAX_PAGES`)까지만 가져오도록 제한을 뒀습니다 — 필요하면 `route.ts`의 `MAX_PAGES` 값을 조정하세요. **키가 없어도 앱은 자동으로 목업(가짜) 데이터로 동작하니, 지금 당장은 화면 테스트에 문제 없습니다.**
6. "영역 직접 그리기" 기능은 같은 API의 다른 오퍼레이션(`storeListInPolygon`)을 씁니다 - 반경(원) 대신 WKT POLYGON 형식으로 다각형 좌표를 넘기면 그 안의 상가만 돌려줍니다. 이것도 실제 키로 호출해서 확인했습니다 (2026-09-04).

> **왜 이 API는 브라우저에서 직접 못 부르나요?** `apis.data.go.kr`은 대부분 브라우저의 CORS(다른 출처 요청)를 막아둬서, 클라이언트 JS에서 바로 fetch하면 키가 맞아도 실패합니다. 그래서 브라우저는 우리 서버(Next.js API Route, `/api/sangga` = Vercel 서버리스 함수)를 부르고, 그 서버가 대신 공공데이터 API를 호출합니다. 이 방식 덕분에 서비스키도 브라우저에 노출되지 않아서, 애초 요구사항의 `NEXT_PUBLIC_SANGGA_API_KEY`가 아니라 `SANGGA_API_KEY`(접두사 없음)로 이름을 바꿨습니다.

### 3-3. SGIS(통계청) 거주인구 API 키 발급 (선택 — 리포트의 "거주인구" 카드용)
1. https://sgis.kostat.go.kr (또는 https://sgis.mods.go.kr) 개발지원센터에서 회원가입
2. "인증키 신청" 메뉴에서 `consumer_key`, `consumer_secret` 발급
3. `.env.local`의 `SGIS_CONSUMER_KEY`, `SGIS_CONSUMER_SECRET` 에 각각 붙여넣기 (⚠️ 둘 다 `NEXT_PUBLIC_` 접두사 없는 서버 전용 변수)
4. 요청 흐름(인증토큰 발급 → 좌표를 UTM-K로 변환 → 행정동코드 조회 → 인구통계 조회)은 실제 키로 호출해서 전부 확인했습니다 (`src/app/api/sgis-population/route.ts`에 정리, 2026-09-04). 특히 **호스트는 `sgisapi.mods.go.kr`을 써야 하고**(kostat.go.kr는 여기로 리다이렉트됨), **좌표는 WGS84를 그대로 넣으면 안 되고 UTM-K로 변환해야** 정확한 행정동이 나온다는 걸 실제로 확인했습니다 (안 그러면 서면 좌표가 제주도로 나옵니다).
5. ⚠️ **"유동인구"가 아니라 "거주인구"입니다**: 원래 원했던 실시간 유동인구(통신사 신호 기반)는 서울시가 KT와 별도 계약해서 만든 "서울 생활인구"라는 서울 전용 데이터라, 부산에는 없습니다. SGIS가 전국 단위로 주는 건 인구총조사 기반 "거주인구" 통계(2023년까지 확인됨)라서 리포트에도 그렇게 정직하게 표시해뒀습니다. **키가 없어도 앱은 죽지 않고, 거주인구 카드에 "정보 없음"만 표시됩니다.**
6. 연령대별 비율(10대~60대 이상, 6구간)도 같은 카드에 막대그래프로 표시됩니다. SGIS의 "연령 코드표"(10년 단위 코드)를 이용해 구간마다 따로 조회한 뒤 합산합니다 - `route.ts`의 `AGE_GROUP_DEFS`에서 코드를 확인/조정할 수 있습니다.

### 3-4. Firebase 프로젝트 생성 (필수 — Firestore 캐시 기능을 쓰려면 필요)
1. https://console.firebase.google.com 에서 새 프로젝트 생성
2. 프로젝트 설정 → 일반 → "내 앱"에서 웹 앱 추가 (</> 아이콘) → SDK 설정 값 확인
3. `.env.local`의 `NEXT_PUBLIC_FIREBASE_*` 값들을 채우기
4. 좌측 메뉴 "Firestore Database" → 데이터베이스 만들기 (테스트 모드로 시작해도 됨)
5. Firestore 규칙(Rules) 탭에서, 아래처럼 캐시 컬렉션에 대해 읽기/쓰기를 허용해주세요. (로그인 기능이 없는 MVP 단계이므로 우선 이렇게 열어두고, 실제 서비스 전에는 더 엄격하게 바꿔야 합니다.)
   ```
   rules_version = '2';
   service cloud.firestore {
     match /databases/{database}/documents {
       match /sangga_reports/{docId} {
         allow read, write: if true;
       }
     }
   }
   ```
   > Firestore 규칙을 설정하지 않아도 앱이 죽지는 않습니다(캐시 기능만 조용히 실패하고, 매번 새로 조회합니다). 다만 캐시 효과(API 호출 절약)를 보려면 규칙 설정이 필요합니다.

### 3-5. Vercel 배포 (완성 후)
1. 이 프로젝트 폴더를 GitHub 저장소로 올리기
2. https://vercel.com 에서 GitHub 저장소 Import
3. Vercel 프로젝트 설정 → Environment Variables 에 `.env.local`에 있는 모든 키를 **동일한 이름으로** 등록
4. 배포 후 나온 도메인(`https://your-app.vercel.app`)을 3-1의 Kakao 플랫폼 설정에도 추가 등록

---

## 4. 로컬에서 실행하는 방법

```bash
# 1) 이 폴더로 이동
cd busan-sangkwon-compass

# 2) 패키지 설치 (최초 1회, 또는 package.json이 바뀌었을 때)
npm install

# 3) .env.local 파일에 위 3번 항목의 키들을 채워 넣기
#    (이미 .env.local 파일은 만들어져 있고, 값만 채우면 됩니다)

# 4) 개발 서버 실행
npm run dev
```

브라우저에서 http://localhost:3000 접속 → 홈 화면에서 "분석 시작하기" 클릭(또는 바로 http://localhost:3000/analyze 접속) → 좌측에서 구/군, 행정동, 업종 선택 후 "분석하기" 클릭.

- Kakao 키가 없어도 지도 자리에 안내 문구가 뜨고, 상가업소정보 키가 없어도 목업 데이터로 리포트가 채워지므로 **키를 아직 못 받았어도 레이아웃/흐름 테스트는 바로 가능합니다.**

그 외 명령어:
```bash
npm run build   # 배포용 빌드 (Vercel도 내부적으로 이 명령을 씁니다)
npm run lint    # 코드 검사
npm run start   # build 후 프로덕션 모드로 로컬 실행
```

---

## 5. 지금은 구현하지 않은 것 (다음 단계 예정)

- LLM/AI 자연어 질의
- 소상공인365 유동인구/매출 실제 연동 (리포트에 "준비 중" 카드로 자리만 있음)
- 행정동 경계 폴리곤 시각화
- 로그인/회원가입
- 모바일 반응형 (데스크톱 기준)
