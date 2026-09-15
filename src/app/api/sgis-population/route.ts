// 통계청(국가데이터처) SGIS Open API를 대신 호출해주는 서버 프록시입니다.
// 브라우저에서 좌표(lat, lng)를 넘기면: (1) 인증토큰 발급 -> (2) 좌표를 WGS84->UTM-K로 변환
// -> (3) 그 UTM-K 좌표로 행정동코드 조회 -> (4) 그 행정동의 거주인구 통계 조회, 순서로 동작합니다.
//
// 아래 스펙은 실제 키로 호출해서 전부 확인했습니다 (2026-09-04):
// - 호스트는 sgisapi.kostat.go.kr이 아니라 **sgisapi.mods.go.kr**을 써야 합니다
//   (kostat.go.kr로 요청하면 mods.go.kr로 302 리다이렉트됩니다. fetch가 자동으로 따라가긴 하지만,
//   처음부터 mods.go.kr로 부르는 게 리다이렉트 왕복을 줄여서 더 빠릅니다)
// - 좌표는 WGS84를 그대로 넣으면 안 됩니다(엉뚱한 지역이 나옴 - 예: 서면 좌표를 그대로 넣었더니
//   제주도가 나왔습니다). transformation/transcoord.json으로 UTM-K(EPSG:5179)로 변환한 뒤에
//   personal/findcodeinsmallarea.json에 넣어야 정확합니다.
// - adm_cd(8자리)는 findcodeinsmallarea가 따로 주는 sido_cd(2자리)+sgg_cd(3자리)+emdong_cd(3자리)를
//   이어붙여서 만들어야 합니다 (예: "21"+"050"+"820" = "21050820").
// - stats/population.json 응답의 실제 필드명: tot_ppltn(총인구), avg_age(평균나이),
//   tot_family(가구수) - "household"가 아니라 "tot_family"였습니다.
// - year는 2023까지 조회 확인됨.
// - 연령대별 인구는 stats/searchpopulation.json + age_type 파라미터로 조회합니다. age_type 코드는
//   SGIS "연령 코드표"(dataCode/PplAgeCode.html) 기준 10년 단위 코드를 씁니다: 31=10대, 32=20대,
//   33=30대, 34=40대, 35=50대. "60대 이상"에 해당하는 코드는 따로 없어서, 60대(36)+70대(37)+
//   80대(38)+90대(39)+100세이상(21)을 다 더해서 만듭니다.
//
// 왜 서버 프록시인가요? consumer_secret은 절대 브라우저에 노출되면 안 되는 값이라, 반드시 서버에서만
// 써야 합니다. (같은 이유로 SANGGA_API_KEY도 서버 전용으로 두고 있습니다 - README 참고)
import { NextRequest, NextResponse } from "next/server";

const SGIS_CONSUMER_KEY = process.env.SGIS_CONSUMER_KEY;
const SGIS_CONSUMER_SECRET = process.env.SGIS_CONSUMER_SECRET;

const SGIS_BASE = "https://sgisapi.mods.go.kr/OpenAPI3";

// 인증 토큰은 발급 시 같이 오는 accessTimeout(만료 "시각", epoch ms)까지 재사용합니다.
// 실제로 확인한 유효기간은 약 4시간입니다. 서버리스 환경 특성상(콜드 스타트 시 초기화됨) 캐시가
// 매번 유지되진 않지만, 같은 서버 인스턴스가 살아있는 동안에는 재인증 횟수를 줄여줍니다.
let cachedToken: { token: string; expiresAt: number } | null = null;
// 혹시 만료시각 파싱이 안 되는 경우를 대비한 보수적인 기본 유효시간(20분)
const FALLBACK_TTL_MS = 20 * 60 * 1000;

async function getAccessToken(): Promise<string> {
  if (cachedToken && Date.now() < cachedToken.expiresAt) {
    return cachedToken.token;
  }

  const url = `${SGIS_BASE}/auth/authentication.json?consumer_key=${SGIS_CONSUMER_KEY}&consumer_secret=${SGIS_CONSUMER_SECRET}`;
  const res = await fetch(url);
  const json = await res.json();

  const token = json?.result?.accessToken;
  if (!token) {
    throw new Error(`SGIS 인증 실패: ${JSON.stringify(json)}`);
  }

  const accessTimeout = Number(json?.result?.accessTimeout);
  const expiresAt = Number.isFinite(accessTimeout) ? accessTimeout : Date.now() + FALLBACK_TTL_MS;

  cachedToken = { token, expiresAt };
  return token;
}

/** 위경도(WGS84)를 SGIS 좌표계(UTM-K, EPSG:5179)로 변환합니다. */
async function toUtmK(token: string, lat: number, lng: number) {
  const url = `${SGIS_BASE}/transformation/transcoord.json?accessToken=${token}&src=4326&dst=5179&posX=${lng}&posY=${lat}`;
  const res = await fetch(url);
  const json = await res.json();

  const result = json?.result;
  if (!result?.posX || !result?.posY) {
    throw new Error(`SGIS 좌표 변환 실패: ${JSON.stringify(json)}`);
  }

  return { x: result.posX, y: result.posY };
}

/** UTM-K 좌표를 SGIS 행정동코드(8자리)로 변환합니다. */
async function findAdmCode(token: string, utmX: number, utmY: number) {
  const url = `${SGIS_BASE}/personal/findcodeinsmallarea.json?accessToken=${token}&x_coor=${utmX}&y_coor=${utmY}`;
  const res = await fetch(url);
  const json = await res.json();

  const result = json?.result;
  if (!result?.emdong_cd) {
    throw new Error(`SGIS 행정동코드 조회 실패: ${JSON.stringify(json)}`);
  }

  return {
    // sido_cd(2) + sgg_cd(3) + emdong_cd(3) = 8자리 행정동코드 (population.json이 요구하는 형식)
    admCode: `${result.sido_cd}${result.sgg_cd}${result.emdong_cd}`,
    admName: `${result.sgg_nm ?? ""} ${result.emdong_nm ?? ""}`.trim(),
  };
}

/** 행정동코드로 거주인구 통계(총인구/평균나이/가구수)를 조회합니다. */
async function fetchPopulationStats(token: string, admCode: string, year: number) {
  const url = `${SGIS_BASE}/stats/population.json?accessToken=${token}&adm_cd=${admCode}&year=${year}&low_search=0`;
  const res = await fetch(url);
  const json = await res.json();

  const item = json?.result?.[0];
  if (!item) {
    throw new Error(`SGIS 인구통계 조회 실패: ${JSON.stringify(json)}`);
  }

  return {
    totalPopulation: Number(item.tot_ppltn ?? 0),
    averageAge: Number(item.avg_age ?? 0),
    householdCount: Number(item.tot_family ?? 0),
  };
}

// SGIS 연령 코드표(10년 단위) 기준. "60대 이상"은 여러 코드를 더해서 만듭니다.
const AGE_GROUP_DEFS: { label: string; ageTypeCodes: string[] }[] = [
  { label: "10대", ageTypeCodes: ["31"] },
  { label: "20대", ageTypeCodes: ["32"] },
  { label: "30대", ageTypeCodes: ["33"] },
  { label: "40대", ageTypeCodes: ["34"] },
  { label: "50대", ageTypeCodes: ["35"] },
  { label: "60대 이상", ageTypeCodes: ["36", "37", "38", "39", "21"] }, // 60/70/80/90대 + 100세 이상
];

/** 하나의 age_type 코드에 대한 인구수를 조회합니다. 값이 없으면(N/A) 0으로 취급합니다. */
async function fetchPopulationByAgeType(
  token: string,
  admCode: string,
  year: number,
  ageTypeCode: string
): Promise<number> {
  const url = `${SGIS_BASE}/stats/searchpopulation.json?accessToken=${token}&adm_cd=${admCode}&year=${year}&low_search=0&age_type=${ageTypeCode}`;
  const res = await fetch(url);
  const json = await res.json();

  const value = json?.result?.[0]?.population;
  const num = Number(value);
  return Number.isFinite(num) ? num : 0; // "N/A" 같은 값은 0명으로 취급
}

/** 10대~60대 이상, 6개 구간의 인구수를 전부 조회합니다 (구간별로 동시에 호출해서 속도를 아낍니다). */
async function fetchAgeGroups(token: string, admCode: string, year: number) {
  return Promise.all(
    AGE_GROUP_DEFS.map(async (group) => {
      const counts = await Promise.all(
        group.ageTypeCodes.map((code) => fetchPopulationByAgeType(token, admCode, year, code))
      );
      return { label: group.label, count: counts.reduce((sum, c) => sum + c, 0) };
    })
  );
}

export async function GET(request: NextRequest) {
  if (!SGIS_CONSUMER_KEY || !SGIS_CONSUMER_SECRET) {
    return NextResponse.json({ error: "NO_API_KEY" }, { status: 501 });
  }

  const { searchParams } = new URL(request.url);
  const lat = Number(searchParams.get("lat"));
  const lng = Number(searchParams.get("lng"));
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
    return NextResponse.json({ error: "MISSING_PARAMS" }, { status: 400 });
  }

  // TODO: 매년 이맘때쯤 최신 연도가 갱신될 수 있으니, 가끔 이 값을 늘려서 최신 데이터가
  // 나오는지 확인해보세요 (2026-09-04 기준 2023년까지 조회 확인됨).
  const YEAR = 2023;

  try {
    const token = await getAccessToken();
    const utm = await toUtmK(token, lat, lng);
    const { admCode, admName } = await findAdmCode(token, utm.x, utm.y);
    const [stats, ageGroups] = await Promise.all([
      fetchPopulationStats(token, admCode, YEAR),
      fetchAgeGroups(token, admCode, YEAR),
    ]);

    return NextResponse.json({
      admCode,
      admName,
      year: YEAR,
      ...stats,
      ageGroups,
    });
  } catch (err) {
    console.error("[api/sgis-population]", err);
    return NextResponse.json({ error: "SGIS_ERROR" }, { status: 502 });
  }
}
