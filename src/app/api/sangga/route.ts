// 상가업소정보 공공데이터 API를 대신 호출해주는 서버 프록시입니다 (Next.js API Route = Vercel의
// 서버리스 함수 - "별도 서버"를 새로 두는 게 아니라 이 프로젝트 안에 포함된 백엔드 기능입니다).
//
// 왜 필요한가: apis.data.go.kr 대부분은 브라우저에서 직접 호출하면 CORS(다른 출처 간 요청 차단)
// 정책 때문에 막힙니다. 그래서 브라우저는 이 라우트(/api/sangga)를 호출하고, 이 라우트가 서버에서
// 대신 공공데이터 API를 호출한 뒤 결과만 클라이언트에 돌려줍니다. (서버끼리의 요청에는 CORS가 적용되지 않음)
//
// 이 파일은 서버에서만 실행되므로, 서비스키를 브라우저에 노출하지 않고 안전하게 쓸 수 있습니다.
// -> 그래서 키 환경변수 이름을 NEXT_PUBLIC_SANGGA_API_KEY 가 아니라 SANGGA_API_KEY(접두사 없음)로 둡니다.
//    (.env.local, README 참고)
//
// 아래 엔드포인트/파라미터명(cx, cy, radius, type)은 실제 키로 호출해서 확인했습니다 (2026-09-03).
//
// 이 API는 한 번 요청에 최대 1,000건까지만 줍니다(numOfRows를 1000보다 크게 보내도 1000으로
// 잘립니다 - 실제로 확인함). 그래서 totalCount가 1,000건보다 많으면, 1페이지를 먼저 받아 totalCount를
// 확인한 뒤 나머지 페이지를 동시에 더 불러와 하나로 합칩니다 (아래 fetchAllPages 참고).
//
// "다각형 안 상가업소 조회"(storeListInPolygon)도 실제 키로 호출해서 확인했습니다 (2026-09-04):
// - 파라미터명은 "key"이고, 값은 WKT POLYGON 형식 문자열입니다.
//   예: "POLYGON ((129.0570 35.1560, 129.0620 35.1560, 129.0620 35.1600, 129.0570 35.1560))"
//   (경도 위도 순서, 첫 좌표와 마지막 좌표가 같아야 도형이 닫힘 - lib/sanggaApi.ts에서 만들어줌)
// - 응답 구조/페이지네이션은 반경 조회와 완전히 동일해서, 아래 fetchAllPages를 그대로 재사용합니다.
// - 요청에 polygon 파라미터가 있으면 다각형 조회로, 없으면 기존 cx/cy/radius 반경 조회로 처리합니다.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { NextRequest, NextResponse } from "next/server";

const SANGGA_API_KEY = process.env.SANGGA_API_KEY;

// 이 API가 한 번에 허용하는 최대 건수 (확인 완료 - 이보다 크게 보내도 이 값으로 잘림)
const NUM_OF_ROWS = 1000;

// 안전장치: 아무리 밀집한 지역이어도 이 건수(페이지 수 x NUM_OF_ROWS)까지만 가져옵니다.
// 너무 크게 잡으면 외부 API를 과도하게 여러 번 호출하게 되어 응답이 느려지거나 타임아웃날 수 있습니다.
// TODO: 실제 사용해보면서 서버리스 함수 타임아웃(Vercel 요금제별 제한)에 안 걸리는 선에서 조정하세요.
const MAX_PAGES = 10; // 최대 10,000건

export async function GET(request: NextRequest) {
  if (!SANGGA_API_KEY) {
    // 키가 아직 없으면, 클라이언트(sanggaApi.ts)가 이 신호를 보고 목업 데이터로 대체합니다.
    return NextResponse.json({ error: "NO_API_KEY" }, { status: 501 });
  }

  const { searchParams } = new URL(request.url);
  const polygon = searchParams.get("polygon"); // WKT POLYGON(...) 문자열 (다각형 조회일 때만 있음)

  let baseUrl: string;
  let baseParams: Record<string, string>;

  if (polygon) {
    baseUrl = "https://apis.data.go.kr/B553077/api/open/sdsc2/storeListInPolygon";
    baseParams = { serviceKey: SANGGA_API_KEY, key: polygon, type: "json" };
  } else {
    const cx = searchParams.get("cx"); // 경도
    const cy = searchParams.get("cy"); // 위도
    const radius = searchParams.get("radius"); // 반경(m)

    if (!cx || !cy || !radius) {
      return NextResponse.json({ error: "MISSING_PARAMS" }, { status: 400 });
    }

    baseUrl = "https://apis.data.go.kr/B553077/api/open/sdsc2/storeListInRadius";
    baseParams = { serviceKey: SANGGA_API_KEY, cx, cy, radius, type: "json" };
  }

  try {
    const result = await fetchAllPages(baseUrl, baseParams);
    return NextResponse.json(result);
  } catch (err: any) {
    if (err instanceof KnownApiError) {
      return NextResponse.json(err.payload, { status: err.status });
    }
    console.error("[api/sangga] 알 수 없는 오류:", err);
    return NextResponse.json({ error: "UNKNOWN_ERROR" }, { status: 502 });
  }
}

class KnownApiError extends Error {
  constructor(public status: number, public payload: Record<string, unknown>) {
    super(String(payload.error ?? "API_ERROR"));
  }
}

/** 한 페이지를 요청하고, JSON 파싱 + resultCode 확인까지 마친 body를 반환합니다. */
async function fetchOnePage(
  baseUrl: string,
  baseParams: Record<string, string>,
  pageNo: number
): Promise<any> {
  const params = new URLSearchParams({
    ...baseParams,
    numOfRows: String(NUM_OF_ROWS),
    pageNo: String(pageNo),
  });

  let res: Response;
  try {
    res = await fetch(`${baseUrl}?${params.toString()}`);
  } catch (err) {
    console.error("[api/sangga] 공공데이터 API 호출 자체가 실패:", err);
    throw new KnownApiError(502, { error: "FETCH_FAILED" });
  }

  const text = await res.text();

  if (!res.ok) {
    console.error("[api/sangga] 공공데이터 API가 에러 응답을 줌:", res.status, text);
    throw new KnownApiError(502, { error: "UPSTREAM_ERROR", status: res.status, body: text });
  }

  // type=json으로 요청하면 실제로 JSON이 옵니다 (확인 완료).
  let json: any;
  try {
    json = JSON.parse(text);
  } catch {
    console.error("[api/sangga] JSON 파싱 실패. 응답이 XML이거나 형식이 다를 수 있음:", text);
    throw new KnownApiError(502, { error: "PARSE_ERROR", raw: text });
  }

  // ⚠️ 이 API는 인증 실패 같은 오류도 HTTP 200으로 응답하면서, 본문의 header.resultCode로만
  // 성공/실패를 알려주는 경우가 있습니다 (정상: "00"). 그래서 여기서 한 번 더 확인합니다.
  const resultCode = json?.header?.resultCode;
  if (resultCode && resultCode !== "00") {
    console.error("[api/sangga] API가 정상 코드가 아닌 응답을 줌:", resultCode, json?.header?.resultMsg);
    throw new KnownApiError(502, {
      error: "API_RESULT_ERROR",
      resultCode,
      resultMsg: json?.header?.resultMsg,
    });
  }

  return json;
}

/**
 * 1페이지를 먼저 받아 totalCount를 확인하고, 필요하면 나머지 페이지를 동시에(Promise.all) 더 받아와
 * 하나의 items 배열로 합쳐서 반환합니다.
 */
async function fetchAllPages(baseUrl: string, baseParams: Record<string, string>): Promise<any> {
  const first = await fetchOnePage(baseUrl, baseParams, 1);
  const totalCount: number = first?.body?.totalCount ?? 0;
  const items: any[] = [...(first?.body?.items ?? [])];

  const totalPages = Math.min(MAX_PAGES, Math.ceil(totalCount / NUM_OF_ROWS));

  if (totalPages > 1) {
    const restPages = await Promise.all(
      Array.from({ length: totalPages - 1 }, (_, i) => fetchOnePage(baseUrl, baseParams, i + 2))
    );
    for (const page of restPages) {
      items.push(...(page?.body?.items ?? []));
    }
  }

  return {
    header: first.header,
    body: {
      items,
      numOfRows: items.length,
      pageNo: 1,
      totalCount,
      // 안전장치(MAX_PAGES)에 걸려 일부만 가져온 경우, 클라이언트가 알 수 있도록 표시해둡니다.
      truncated: items.length < totalCount,
    },
  };
}
