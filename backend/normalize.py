import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

# ==========================================
# 1. 업종 정규화
# ==========================================
# PRD 2장: 분석 대상 업종은 4종만. 이름은 모델(model/features.json)·데이터(Supabase industry_minor)와 같게 쓴다
SUPPORTED_CATEGORIES = ("카페", "편의점", "미용실", "치킨")

# 일상어 → 4개 업종 (PRD F3: 커피숍→카페, 통닭→치킨, 헤어샵→미용실)
CATEGORY_SYNONYMS = {
    "커피숍": "카페",
    "커피": "카페",
    "커피집": "카페",
    "카페": "카페",
    "편의점": "편의점",
    "편의점업": "편의점",
    "헤어샵": "미용실",
    "헤어숍": "미용실",
    "미장원": "미용실",
    "미용": "미용실",
    "미용실": "미용실",
    "치킨집": "치킨",
    "통닭": "치킨",
    "통닭집": "치킨",
    "치킨": "치킨",
    "치킨전문점": "치킨",
}

def normalize_category(category: str | None):
    if not category:
        return None
    category = category.strip().replace(" ", "")
    return CATEGORY_SYNONYMS.get(category, category)  # 매핑에 없으면 원본 그대로 반환

# ==========================================
# 2. 동 이름 → 행정동 확정
# ==========================================
# scripts/build_dong_table.py 로 만든 조회표 (부산 16개 구·군, 행정동 206개)
DONG_TABLE_PATH = Path(__file__).resolve().parent / "data" / "busan_dongs.json"
_table = json.loads(DONG_TABLE_PATH.read_text(encoding="utf-8"))
ADMIN_DONGS: dict = _table["admin_dongs"]   # 행정동명 → {gu, lat, lng, stores}
LEGAL_DONGS: dict = _table["legal_dongs"]   # 법정동명 → [{gu, admin_dongs}]
DISTRICTS = sorted({v["gu"] for v in ADMIN_DONGS.values()})

# 사용자가 흔히 부르는 지명·거리 별칭 → 그 지역이 실제로 걸친 행정동 전부 (구·군 단위 지명은 여기 넣지 않는다)
# 공식 경계가 없는 이름이라 출처(부산시·구청·비짓부산·언론)가 말하는 도로·랜드마크 좌표를
# 행정동 경계(data/raw/busan_dong_boundary, 2026-07)에 대조해 정했다 (2026-11-15 조사).
# 걸친 동은 빼지 않고 전부 넣는다. 키는 띄어쓰기·가운뎃점(·)을 뺀 형태로 쓴다
DONG_ALIASES = {
    # 기존 지명 (법정동 전체 → 실제 범위로 좁힘)
    "서면": ("부전1동", "부전2동"),                  # 서면시장 부전2동, 부전시장·서면문화로 부전1동
    "남포": ("남포동",),
    "광안리": ("광안2동", "민락동"),                 # 광안해변로(해변 앞 도로)가 지나는 동
    "광안리해수욕장": ("광안2동", "민락동"),
    "해운대해수욕장": ("우1동", "중1동"),            # 해운대해변로: 해변 서쪽 우1동 ~ 미포 중1동
    "센텀": ("우2동", "재송1동"),                    # 센텀시티역·벡스코 우2동, 센텀중앙로·센텀북대로 재송1동
    "센텀시티": ("우2동", "재송1동"),
    # '○리단길' (경리단길에서 따온 이름)
    "해리단길": ("우1동",),                          # 옛 해운대역 뒤 우동1로20번길·38번가길
    "전리단길": ("전포1동", "전포2동"),              # 전포카페거리·전포공구길, 서전로58·68번길이 두 동에 걸침
    "전포카페거리": ("전포1동", "전포2동"),
    "전포공구길": ("전포1동", "전포2동"),
    "광리단길": ("광안2동",),                        # 수영로510번길
    "깡리단길": ("부평동",),                         # 부평 깡통시장 일대
    "깡통시장": ("부평동",),
    "부평깡통시장": ("부평동",),
    "부리단길": ("장전2동",),                        # 부산대 앞 부산대학로
    "부산대앞": ("장전2동",),
    "부대앞": ("장전2동",),
    "범리단길": ("청룡노포동", "남산동"),            # 범어사로 일대 (아랫부분 남산동)
    "서리단길": ("아미동", "부민동"),                # 서구 조성 관광거리: 비석문화마을(아미동) ~ 임시수도기념관·석당박물관(부민동)
    "망미단길": ("수영동", "망미1동", "망미2동"),    # 중심 망미번영로52번길·연수로357번길(수영동), F1963(망미2동), 망미역(망미1동)
    "망리단길": ("수영동", "망미1동", "망미2동"),
    "하리단길": ("하단1동", "하단2동"),              # 사하구 특화거리: 하단교차로 젊음의 거리 ~ 에덴공원 ~ 동아대 승학캠퍼스
    "의리단길": ("가야1동",),                        # 가야대로 ~ 동의대 대학로 (동의대역·캠퍼스 모두 가야1동)
    # 상권·명소
    "경성대부경대": ("대연3동",),
    "경성대": ("대연3동",),
    "부경대": ("대연3동",),
    "경대": ("대연3동",),
    "BIFF광장": ("남포동",),
    "비프광장": ("남포동",),
    "광복로": ("광복동", "남포동"),                  # 광복로 보행자 거리가 두 동에 걸침
    "자갈치": ("남포동",),
    "자갈치시장": ("남포동",),
    "흰여울문화마을": ("영선2동",),
    "흰여울마을": ("영선2동",),
    "감천문화마을": ("감천2동",),
    "초량이바구길": ("초량1동",),
    "이바구길": ("초량1동",),
    "168계단": ("초량1동",),
    "오시리아": ("기장읍",),
    "온천장": ("온천1동",),
    "청사포": ("중2동",),
    "송정해수욕장": ("송정동",),
    "다대포": ("다대1동",),
    "다대포해수욕장": ("다대1동",),
    "사직야구장": ("사직2동",),
    "정관신도시": ("정관읍",),
}
_unknown = sorted({d for dongs in DONG_ALIASES.values() for d in dongs} - set(ADMIN_DONGS))
assert not _unknown, f"DONG_ALIASES 에 없는 행정동: {_unknown}"

# '해운대' → '해운대구' 처럼 구·군의 줄임말. '중', '서' 처럼 한 글자는 오인식이 많아 제외
DISTRICT_SHORT_NAMES = {gu[:-1]: gu for gu in DISTRICTS if len(gu) > 2}

@dataclass
class DongResult:
    # ok: 행정동 하나로 확정 / legal_group: 같은 구 안 여러 행정동으로 나뉜 법정동 ('대연동' → 대연1·3·4·5·6동, 전부 분석)
    # ambiguous: 구가 다른 동네가 섞여 되물어야 함 ('송정동' → 해운대구 송정동 / 강서구 녹산동)
    status: Literal["ok", "legal_group", "ambiguous", "district", "not_found"]
    query: str
    dong: str | None = None                            # status == ok 일 때 확정된 행정동
    gu: str | None = None
    candidates: list[str] = field(default_factory=list)  # legal_group: 소속 행정동 전부 / ambiguous·district: 고를 수 있는 행정동
    alias: bool = False                                # 별칭('해리단길', '망미단길')으로 찾음 → 답변에 어느 동 기준인지 밝힌다
    alias_key: str | None = None                       # 찾은 DONG_ALIASES 키 ('센텀동' → '센텀'). 구역 점수(predictor.alias_area) 조회용

    @property
    def dongs(self):
        """분석할 행정동 목록. ok 면 1개, legal_group 이면 소속 행정동 전부, 나머지(되묻기)는 빈 목록."""
        if self.status == "ok":
            return [self.dong]
        if self.status == "legal_group":
            return list(self.candidates)
        return []

def _split_gu(text: str):
    # '해운대구 우동' → ('해운대구', '우동')
    parts = text.split()
    if len(parts) >= 2:
        gu = DISTRICT_SHORT_NAMES.get(parts[0], parts[0])
        if gu in DISTRICTS:
            return gu, "".join(parts[1:])
    return None, text.replace(" ", "")

def _top_dongs(gu: str, n: int = 5):
    dongs = [(name, v["stores"]) for name, v in ADMIN_DONGS.items() if v["gu"] == gu]
    return [name for name, _ in sorted(dongs, key=lambda x: -x[1])[:n]]

def _admin_candidates(name: str, gu: str | None):
    # 행정동 이름 일치 + 법정동 이름에 속한 행정동들 ('송정동' 은 해운대구 행정동이자 강서구 법정동)
    found = []
    if name in ADMIN_DONGS:
        found.append(name)
    for entry in LEGAL_DONGS.get(name, []):
        found.extend(entry["admin_dongs"])
    found = list(dict.fromkeys(found))  # 순서 유지 중복 제거
    return [d for d in found if gu is None or ADMIN_DONGS[d]["gu"] == gu]

def _result_from(query: str, candidates: list[str]):
    if len(candidates) == 1:
        return DongResult("ok", query, dong=candidates[0], gu=ADMIN_DONGS[candidates[0]]["gu"])
    gus = {ADMIN_DONGS[c]["gu"] for c in candidates}
    if len(gus) == 1:  # 한 법정동이 같은 구 안 여러 행정동으로 나뉨 → 되묻지 않고 전부 분석
        return DongResult("legal_group", query, gu=gus.pop(), candidates=candidates)
    return DongResult("ambiguous", query, candidates=candidates)

def resolve_dong(text: str | None):
    """사용자가 말한 동 이름을 행정동으로 확정한다. 못 하면 이유와 후보를 돌려준다."""
    if not text or not text.strip():
        return None
    query = text.strip()
    gu, name = _split_gu(query)

    # 0) 별칭 → 그 지역이 걸친 행정동 전부. 별칭 뒤에 '동' 을 붙여 말한 경우도 별칭으로 본다 ('센텀동' → '센텀')
    key = name.replace("·", "").upper()  # 'biff광장' → 'BIFF광장'
    if key not in DONG_ALIASES and key.endswith("동"):
        key = key[:-1]
    alias = DONG_ALIASES.get(key)
    if alias:
        dongs = [d for d in alias if gu is None or ADMIN_DONGS[d]["gu"] == gu]
        if not dongs:  # '수영구 해리단길' 처럼 구가 맞지 않음
            return DongResult("not_found", query)
        result = _result_from(query, dongs)
        result.alias, result.alias_key = True, key
        return result

    # 1) 행정동·법정동 이름과 정확히 일치
    if candidates := _admin_candidates(name, gu):
        # 행정동 이름 그대로 말했고 다른 후보가 같은 구 안이면 그 행정동으로 본다
        # ('초읍동' 은 법정동 초읍동이 연지동에도 걸쳐 있지만, 행정동 초읍동을 뜻하는 경우)
        if name in candidates and len({ADMIN_DONGS[c]["gu"] for c in candidates}) == 1:
            return _result_from(query, [name])
        return _result_from(query, candidates)

    # 2) 구·군 단위 지명 ('해운대', '수영구')
    district = DISTRICT_SHORT_NAMES.get(name, name)
    if district in DISTRICTS:
        return DongResult("district", query, gu=district, candidates=_top_dongs(district))

    # 3) '전포' → '전포동' 처럼 '동' 을 빼고 말한 경우
    if candidates := _admin_candidates(name + "동", gu):
        return _result_from(query, candidates)

    return DongResult("not_found", query)

def label_dongs(dongs: list[str]):
    # 후보가 여러 구에 걸쳐 있으면 '해운대구 송정동' 처럼 구 이름을 붙여 보여준다
    if len({ADMIN_DONGS[d]["gu"] for d in dongs}) > 1:
        return [f"{ADMIN_DONGS[d]['gu']} {d}" for d in dongs]
    return dongs
