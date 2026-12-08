# 시간대 생활인구 지도 서비스 스펙

시연 페이지(`docs/map_flow_demo.html`, 만드는 스크립트 `scripts/build_flow_demo.py`)와 같은 화면을 서비스(프론트 카카오맵 + 백엔드)에 붙이는 방법이다.
자료는 `data/service/flow_by_hour.json`(생활인구)과 `data/service/busan_dong.geojson`(경계)이고, `scripts/build_map_base.py`가 만든다.

## 0. 먼저 알아 둘 것

- 자료는 행정동별 시간대(0~23시) **월 평균**이다. 현재 2026년 6월(비교용으로 2025년 6월도 파일에 있다). 요일 구분이 없고 1시간 단위라서 초·분 단위 표시는 불가능하다.
- 행정동은 **206곳**이고 경계 Polygon은 **209개**다(3개 동이 섬·떨어진 조각을 가져 둘 이상으로 나뉜다). 처음 계획의 205곳이 아니다.
- "유동이 많다"와 "안전하다"는 다른 말이다. 폐업과의 관계는 확인한 적이 없으므로, 화면 문구에서 인구가 많거나 적음을 좋고 나쁨으로 해석하지 않는다.
- 합계는 주거·직장·방문의 단순 합이다. 세 유형이 겹치지 않는다는 근거는 확인하지 않았으니 "총인구"라고 부르지 말고 "합계"로 쓴다.

## 1. 카카오맵 JS SDK로 같은 폴리곤 칠하기

### 1.1 키와 SDK

- 키 이름만 적는다. 루트 `.env`에는 `NEXT_PUBLIC_KAKAO_MAP_KEY`가 있고, Vite 프론트는 `frontend/.env`의 `VITE_KAKAO_MAP_KEY`를 읽는다(`frontend/src/lib/kakaoMaps.ts`의 `loadKakaoMaps`). 값은 문서·채팅·코드에 쓰지 않는다.
- 기존 `loadKakaoMaps()`를 그대로 쓴다. 폴리곤은 기본 SDK에 들어 있어 `libraries` 추가가 필요 없다.
- 카카오 개발자 사이트의 Web 플랫폼에 `http://localhost:5173`과 배포 도메인이 등록돼 있어야 지도가 뜬다.

### 1.2 필요한 필드

경계(`busan_dong.geojson`, EPSG:4326, `[경도, 위도]`)

| 필드 | 설명 |
|---|---|
| `properties.code` | 행정동코드 10자리. 생활인구와 연결하는 키 |
| `properties.gu`, `properties.dong` | 구, 동 이름 |
| `properties.part` | 같은 동의 몇 번째 조각인지 (0부터) |
| `geometry.coordinates` | Polygon. 첫 고리가 바깥 경계, 나머지는 구멍. `[경도, 위도]` 순서 |

생활인구(`flow_by_hour.json`의 `dongs[]`)

| 필드 | 설명 |
|---|---|
| `code`, `gu`, `dong` | 위와 같음 |
| `"202606"` / `"202506"` | 월 키 아래에 `resident`, `worker`, `visitor` 각각 길이 24 배열(0~23시, 명) |

주의: GeoJSON은 `[경도, 위도]`이고 카카오 `LatLng`은 `(위도, 경도)`다. 순서를 뒤집어 넣는다.

### 1.3 폴리곤 만들기 (한 번만)

```ts
// 동 코드 -> 폴리곤 조각들
const polys = new Map<string, kakao.maps.Polygon[]>()
for (const f of geo.features) {
  const rings = f.geometry.coordinates.map((ring: number[][]) =>
    ring.map(([lng, lat]) => new kakao.maps.LatLng(lat, lng)))
  const poly = new kakao.maps.Polygon({
    map,
    path: rings,            // 바깥 고리 + 구멍 고리 배열
    strokeWeight: 1, strokeColor: '#ffffff', strokeOpacity: 0.9,
    fillColor: '#cde2fb', fillOpacity: 0.75,   // 바닥 지도가 비치게 0.7~0.8
  })
  ;(polys.get(f.properties.code) ?? polys.set(f.properties.code, []).get(f.properties.code)!).push(poly)
  kakao.maps.event.addListener(poly, 'click', () => onSelect(f.properties.code))
  kakao.maps.event.addListener(poly, 'mouseover', () => onHover(f.properties.code))
  kakao.maps.event.addListener(poly, 'mouseout', () => onHover(null))
}
```

- 카카오 폴리곤의 `fillColor`는 `#RRGGBB` 형식이다. 시연 페이지의 `rgb(...)`는 hex로 바꿔서 넣는다.
- 카카오 기본 지도에는 다크 테마가 없다. 앱이 다크여도 지도 타일은 밝으므로, 서비스에서는 아래 라이트용 색 척도를 쓴다.

### 1.4 성능: 한 번 만들고 색만 바꾼다

- 폴리곤 209개, 경계 점 약 7,800개라서 카카오 폴리곤으로 충분하다. 문제는 개수가 아니라 **슬라이더가 움직일 때마다 폴리곤을 지우고 다시 만드는 것**이다. 만들기는 한 번이고, 이후에는 `setOptions({ fillColor })`만 호출한다.
- 직전 색과 같으면 호출하지 않는다(`lastColor` 캐시). 같은 시각 근처에서는 많은 동의 색이 그대로다.
- 한 프레임에 한 번만 갱신한다(`requestAnimationFrame`으로 묶는다).
- 동이 여러 조각이면 조각 모두에 같은 색을 준다.
- 선택 동은 `setOptions({ strokeWeight: 3, strokeColor })`로 강조하고, 선택이 바뀌면 이전 것을 되돌린다.
- 툴팁은 `CustomOverlay` 하나를 만들어 두고 위치와 내용만 바꾼다. 폴리곤마다 오버레이를 만들지 않는다.

### 1.5 색 척도

한두 곳이 전체를 지배하지 않게 **분위수(순위) 기준**으로 칠한다. 실제 값은 합계 기준 최소 891명, 하위 25% 8,047명, 중앙값 14,149명, 상위 25% 21,270명, 최대 79,437명이라 선형으로 칠하면 소수의 큰 동이 색을 독차지한다.

절대 인구(순차, 파랑 한 색)
1. 유형(합계/주거/직장/방문)별로 **전체 동 x 24시간** 값을 한 줄로 모아 정렬한다(206 x 24 = 4,944개). 시각마다 따로 만들지 않는다. 그래야 재생 중에 색이 바뀌는 것이 값이 바뀐 것이다.
2. 값의 순위 `t` (0~1, 같은 값은 중간 순위)를 구해 파랑 7단계(`#cde2fb`, `#9ec5f4`, `#6da7ec`, `#3987e5`, `#256abf`, `#184f95`, `#0d366b`) 사이를 섞는다. 낮을수록 옅다.
3. 범례는 최소·하위 25%·중앙값·상위 25%·최대 값을 눈금으로 달고, "색은 순위 기준"이라고 적는다.

평소 대비 증감(발산, 파랑 - 회색 - 빨강)
1. `변화율 = (그 시각 값) / (그 동네 24시간 평균) - 1`.
2. 최대폭 `M`은 전체 동 x 24시간 변화율 절댓값의 97번째 백분위를 5% 단위로 올린 값이다. `M`을 넘는 값은 끝 색과 같다. 유형마다 `M`이 다르다.
3. 줄면 파랑(`#184f95`, `#3987e5`, `#a9cdf5`), 0 근처는 회색(`#ecebe8`), 늘면 빨강(`#f6b6ad`, `#e34948`, `#a32a2f`). 7단계 사이를 섞는다.

색 척도 표는 백엔드가 계산해 응답에 넣고(2절), 프론트는 그 표로 색만 입힌다. 색 맹 대응을 위해 툴팁과 패널에 숫자(명, %)를 항상 함께 보여 준다.

### 1.6 슬라이더 이벤트 처리

- `<input type="range" min=0 max=23 step=1>`의 `input` 이벤트에서 `hour` 상태만 바꾸고, 색 갱신은 `requestAnimationFrame` 한 번으로 묶는다. 드래그 중 이벤트가 초당 수십 번 와도 프레임당 한 번만 칠한다.
- 슬라이더를 움직일 때마다 서버에 요청하지 않는다. 유형을 고를 때 해당 유형의 24시간 전체를 한 번 받아(2.2절) 메모리에서 색을 바꾼다.
- 재생은 `setTimeout` 재귀로 한다(`setInterval`은 탭이 느려질 때 쌓인다). 1시간당 약 1초가 기본이고 0.5배·2배·4배를 둔다. 정지 중에는 타이머를 지운다. 컴포넌트가 사라질 때도 지운다.
- 값은 1시간 단위라서 시각 사이를 보간하지 않는다. 보간을 넣는다면 화면에 "보간값"이라고 표시해야 하고, 지금은 넣지 않았다.
- 화면에 항상 보일 것: 현재 시각(크게), "시간별 일평균, 1시간 단위", 자료 월(2026년 6월), 범례와 이 시각의 최소·최대.

## 2. 백엔드 응답 형식

경계는 자주 바뀌지 않으므로 정적 파일(`busan_dong.geojson`, 0.19MB)로 한 번 내려주고 브라우저가 캐시한다. 인구는 API로 준다.

### 2.1 한 시각: `GET /map/flow`

쿼리: `hour`(0~23), `type`(`total`|`resident`|`worker`|`visit`), `mode`(`absolute`|`relative`). `month`는 기본이 최신(202606).
`type=visit`은 파일의 `visitor`에 해당한다.

```
GET /map/flow?hour=18&type=visit&mode=relative
```
```json
{
  "month": "202606",
  "hour": 18,
  "type": "visit",
  "mode": "relative",
  "unit": "명(월 일평균)",
  "granularity": "1시간 단위, 요일 구분 없음",
  "scale": {
    "kind": "diverging",
    "max": 0.65,
    "note": "그 동네 24시간 평균 대비. max를 넘는 값은 끝 색과 같다"
  },
  "range": { "min": -0.14, "max": 0.752 },
  "items": [
    { "code": "2611051000", "gu": "중구", "dong": "중앙동", "value": 8907, "mean": 6352.5, "relative": 0.402 }
  ]
}
```

`mode=absolute`이면 `scale`이 아래처럼 바뀐다.
```json
"scale": { "kind": "quantile", "breaks": [198, 1703, 2970, 4721, 26118],
           "labels": ["최소", "하위 25%", "중앙값", "상위 25%", "최대"],
           "note": "전체 동 x 24시간 값의 순위 기준" }
```
`items`는 206개이고 `code`로 경계와 잇는다. 값이 없는 동은 빼지 않고 `value: null`로 보낸다(경계 쪽에 칠할 대상이 남도록).

오류: `hour`가 0~23이 아니거나 `type`·`mode`가 목록에 없으면 422와 한국어 메시지. 자료가 없는 월은 404.

### 2.2 하루 전체(권장): `GET /map/flow/day`

슬라이더가 서버를 부르지 않게, 유형 하나의 24시간을 한 번에 준다(206 x 24 정수라 압축 전 약 39KB, 방문 기준으로 측정).

```
GET /map/flow/day?type=visit
```
```json
{
  "month": "202606", "type": "visit", "unit": "명(월 일평균)",
  "scale": { "absolute": { "kind": "quantile", "breaks": [198, 1703, 2970, 4721, 26118] },
             "relative": { "kind": "diverging", "max": 0.65 } },
  "dongs": [ { "code": "2611051000", "gu": "중구", "dong": "중앙동", "values": [3328, 3247, 3157, "...24개"] } ]
}
```
프론트는 이 응답에서 `mean`, 변화율, 순위를 계산해 두 모드를 모두 보여 준다. 예시의 `breaks`·`max`·중앙동 값은 `flow_by_hour.json`(202606, 방문)에서 계산한 실제 값이다. 서버는 시작 때 같은 방식으로 계산한다.

### 2.3 구현 메모

- 백엔드는 `data/service/flow_by_hour.json`을 서버 시작 때 한 번 읽어 메모리에 둔다(0.18MB). DB는 필요 없다.
- 이 파일은 git에 올라가지 않는다(`data/`). 배포 때 파일을 어떻게 전달할지는 백엔드(토토)와 정해야 한다.
- 인증은 기존 `/chat`·`/predict`와 같은 방식(`auth.require_user`)을 쓸지 정한다. 공개 통계라 열어도 되지만 정책 결정이다.
