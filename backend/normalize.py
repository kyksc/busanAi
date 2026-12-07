import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

# ==========================================
# 1. 업종 정규화
# ==========================================
# 처음 PRD 는 4업종이었다. 2026-11-25 부터 채팅·/predict 도 점수표 업종(38개) 전부를 받는다.
# SUPPORTED_CATEGORIES 는 점수표가 없을 때의 기본값·예시 문구용. 이름은 모델(model/features.json)·데이터(Supabase industry_minor)와 같게 쓴다
SUPPORTED_CATEGORIES = ("카페", "편의점", "미용실", "치킨")

# 일상어 → 점수표 업종 이름 (PRD F3: 커피숍→카페, 통닭→치킨, 헤어샵→미용실). 키는 띄어쓰기 없이 비교한다
_SYNONYM_GROUPS = {
    "카페": ["커피숍", "커피", "커피집", "커피전문점", "카페"],
    "편의점": ["편의점", "편의점업"],
    "미용실": ["헤어샵", "헤어숍", "미장원", "미용", "미용실", "헤어살롱"],
    "치킨": ["치킨집", "통닭", "통닭집", "치킨", "치킨전문점"],
    "백반/한정식": ["한식", "한식당", "한식집", "백반", "백반집", "한정식", "한정식집", "밥집", "가정식"],
    "돼지고기 구이/찜": ["고깃집", "고기집", "삼겹살", "삼겹살집", "돼지갈비", "돼지고기", "갈비집", "고기구이"],
    "김밥/만두/분식": ["분식", "분식집", "김밥", "김밥집", "떡볶이", "떡볶이집", "만두", "만두집"],
    "요리 주점": ["술집", "주점", "이자카야", "포차", "포장마차", "요리주점", "선술집"],
    "중국집": ["중식", "중식당", "중국음식", "중국요리", "짜장면", "중화요리", "중국집"],
    "빵/도넛": ["빵집", "베이커리", "제과점", "도넛", "도넛가게", "빵"],
    "약국": ["약국"],
    "네일숍": ["네일", "네일샵", "네일숍", "네일아트"],
    "횟집": ["횟집", "회집", "활어회"],
    "피부 관리실": ["피부관리", "피부관리실", "피부샵", "에스테틱"],
    "국/탕/찌개류": ["국밥", "국밥집", "찌개", "찌개집", "해장국", "감자탕", "탕집", "국밥전문점"],
    "국수/칼국수": ["국수", "국수집", "국숫집", "칼국수", "칼국수집"],
    "노래방": ["노래방", "코인노래방", "노래연습장"],
    "해산물 구이/찜": ["조개구이", "해산물", "해물찜", "아구찜", "해산물구이"],
    "피자": ["피자", "피자집", "피자가게"],
    "경양식": ["경양식", "양식", "양식당", "돈까스", "돈가스", "레스토랑"],
    "일식 회/초밥": ["일식", "일식당", "초밥", "초밥집", "스시", "스시집"],
    "일반 유흥 주점": ["유흥주점", "룸살롱", "단란주점"],
    "헬스장": ["헬스", "헬스장", "헬스클럽", "피트니스", "피트니스센터", "짐"],
    "생맥주 전문": ["호프", "호프집", "맥주집", "생맥주", "펍"],
    "여관/모텔": ["모텔", "여관", "숙박", "숙박업"],
    "당구장": ["당구", "당구장"],
    "의료기기 소매업": ["의료기기", "의료기기판매", "의료기기점"],
    "족발/보쌈": ["족발", "족발집", "보쌈", "보쌈집"],
    "목욕탕/사우나": ["목욕탕", "사우나", "찜질방", "대중목욕탕"],
    "안경렌즈 소매업": ["안경", "안경점", "안경원", "렌즈", "콘택트렌즈"],
    "그 외 기타 간이 음식점": ["간이음식점", "푸드트럭", "도시락", "도시락집", "토스트", "토스트가게"],
    "곱창 전골/구이": ["곱창", "곱창집", "막창", "막창집", "대창"],
    "닭/오리고기 구이/찜": ["닭갈비", "닭갈비집", "오리고기", "오리구이", "찜닭", "닭볶음탕"],
    "치과의원": ["치과", "치과의원", "치과병원"],
    "PC방": ["pc방", "피씨방", "pc카페", "게임방"],
    "냉면/밀면": ["냉면", "냉면집", "밀면", "밀면집"],
    "버거": ["버거", "햄버거", "햄버거집", "수제버거", "버거집"],
    "담배/전자담배 소매업": ["담배", "담배가게", "전자담배", "전자담배가게"],
}
def _category_key(text: str):
    return text.replace(" ", "").lower()
CATEGORY_SYNONYMS = {_category_key(word): category for category, words in _SYNONYM_GROUPS.items() for word in words}


def normalize_category(category: str | None, categories=None):
    """업종을 점수표 이름으로. 점수표 이름 그대로 → 띄어쓰기 무시하고 점수표 이름 → 일상어 순으로 찾는다.
    못 찾으면 말한 그대로 돌려준다 (호출부에서 '분석할 수 없는 업종' 안내).
    categories: 점수표 업종 (없으면 일상어 매핑만). '요리주점' 처럼 띄어쓰기가 달라도 '요리 주점' 으로 맞춘다."""
    if not category:
        return None
    category = category.strip()
    categories = categories or ()
    if category in categories:
        return category
    key = _category_key(category)
    for name in categories:
        if _category_key(name) == key:
            return name
    return CATEGORY_SYNONYMS.get(key, category)

# ==========================================
# 2. 동 이름 → 행정동 확정 (부산 + 서울)
# ==========================================
# 부산: scripts/build_dong_table.py 로 만든 조회표 (16개 구·군, 행정동 206개)
DONG_TABLE_PATH = Path(__file__).resolve().parent / "data" / "busan_dongs.json"
_table = json.loads(DONG_TABLE_PATH.read_text(encoding="utf-8"))
ADMIN_DONGS: dict = _table["admin_dongs"]   # 부산 행정동명 → {gu, lat, lng, stores}
LEGAL_DONGS: dict = _table["legal_dongs"]   # 부산 법정동명 → [{gu, admin_dongs}]
DISTRICTS = sorted({v["gu"] for v in ADMIN_DONGS.values()})  # 부산 구·군
# 서울: scripts/build_seoul_dong_table.py 로 만든 조회표 (25개 구, 행정동 426개). 같은 행정동 이름이 여러 구에 있다 (신사동: 강남구·관악구)
SEOUL_TABLE_PATH = Path(__file__).resolve().parent / "data" / "seoul_dongs.json"
_seoul = json.loads(SEOUL_TABLE_PATH.read_text(encoding="utf-8"))

# 행정동 id: 부산은 행정동 이름 그대로 ('전포1동', 예전과 같음), 서울은 '서울 강남구 신사동'.
# 점수표 키(predictor)·응답의 dong·답변 문장에 이 id 를 그대로 쓴다 → 서울 동은 화면에서도 도시·구가 함께 보인다
CITIES = ("부산", "서울")
CITY_WORDS = {"부산": "부산", "부산시": "부산", "부산광역시": "부산", "서울": "서울", "서울시": "서울", "서울특별시": "서울"}

def seoul_id(gu: str, dong: str):
    return f"서울 {gu} {dong}"

PLACES: dict = {}  # id → {city, gu, name, lat, lng, stores}
for _name, _v in ADMIN_DONGS.items():
    PLACES[_name] = {"city": "부산", "name": _name, **_v}
for _v in _seoul["admin_dongs"]:
    PLACES[seoul_id(_v["gu"], _v["dong"])] = {"city": "서울", "name": _v["dong"], "gu": _v["gu"],
                                              "lat": _v.get("lat"), "lng": _v.get("lng"), "stores": _v["stores"]}
NAME_INDEX: dict = {}  # 행정동 이름 → [id] (두 도시·여러 구)
for _id, _v in PLACES.items():
    NAME_INDEX.setdefault(_v["name"], []).append(_id)
LEGAL_INDEX: dict = {}  # 법정동 이름 → [(city, gu, [id])]
for _name, _entries in LEGAL_DONGS.items():
    for _e in _entries:
        LEGAL_INDEX.setdefault(_name, []).append(("부산", _e["gu"], list(_e["admin_dongs"])))
for _name, _entries in _seoul["legal_dongs"].items():
    for _e in _entries:
        LEGAL_INDEX.setdefault(_name, []).append(("서울", _e["gu"], [seoul_id(_e["gu"], d) for d in _e["admin_dongs"]]))
# '성수동1가'·'성수동2가' 처럼 '가' 로 나뉜 법정동은 사람들이 '성수동' 이라고 부른다 → 앞부분 이름으로도 찾는다
# (서울 성수동 → 성수1가1·2동, 성수2가1·3동 / 부산 동대신동 → 동대신1~3동). 같은 이름의 행정동·법정동이 있으면 그쪽이 우선
_ga_groups: dict = {}  # '성수동' → {(도시, 구): [행정동 id]}
for _name, _entries in LEGAL_INDEX.items():
    if _m := re.fullmatch(r"(.+동)\d+가", _name):
        for _c, _g, _places in _entries:
            _group = _ga_groups.setdefault(_m.group(1), {}).setdefault((_c, _g), [])
            _group += [p for p in _places if p not in _group]
for _base, _groups in _ga_groups.items():
    if _base not in LEGAL_INDEX and _base not in NAME_INDEX:
        LEGAL_INDEX[_base] = [(c, g, places) for (c, g), places in _groups.items()]

GU_CITIES: dict = {}  # 구 이름 → 그 구가 있는 도시들 ('중구' → 부산·서울)
for _v in PLACES.values():
    GU_CITIES.setdefault(_v["gu"], set()).add(_v["city"])

def city_of(place: str):
    return PLACES[place]["city"] if place in PLACES else ("서울" if place.startswith("서울 ") else "부산")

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
    # 옛 동 이름 — 1957년 대신동이 동대신동·서대신동으로 나뉘었지만 지금도 '대신동'(대신공원·동대신역 일대)으로 부른다.
    # 별칭이 없으면 '대신동' 이 서울 법정동 대신동(서대문구 신촌동)으로 풀렸다 (2026-12-07 정훈님 점검). '서울 대신동' 은 서울 그대로
    "대신": ("동대신1동", "동대신2동", "동대신3동", "서대신1동", "서대신3동", "서대신4동"),
}
_unknown = sorted({d for dongs in DONG_ALIASES.values() for d in dongs} - set(ADMIN_DONGS))
assert not _unknown, f"DONG_ALIASES 에 없는 행정동: {_unknown}"

# 지하철역 → 역이 있는 행정동 + 역에서 100m 안에 경계가 있는 이웃 동 (scripts/build_station_aliases.py, 부산·서울 384곳)
# 키는 '강남역' 처럼 '역' 을 붙인 이름에서 띄어쓰기·가운뎃점을 뺀 형태
STATION_TABLE_PATH = Path(__file__).resolve().parent / "data" / "station_aliases.json"
STATION_ALIASES: dict = {}
if STATION_TABLE_PATH.exists():
    for _key, _places in json.loads(STATION_TABLE_PATH.read_text(encoding="utf-8"))["stations"].items():
        STATION_ALIASES[_key.replace("·", "").replace(" ", "")] = [p for p in _places if p in PLACES]

# '해운대' → '해운대구', '강남' → '강남구' 처럼 구·군의 줄임말 (두 도시). '중', '서' 처럼 한 글자는 오인식이 많아 제외
DISTRICT_SHORT_NAMES = {gu[:-1]: gu for gu in GU_CITIES if len(gu) > 2}

@dataclass
class DongResult:
    # ok: 행정동 하나로 확정 / legal_group: 같은 도시·구 안 여러 행정동으로 나뉜 법정동 ('대연동' → 대연1·3·4·5·6동, 전부 분석)
    # ambiguous: 구나 도시가 다른 동네가 섞여 되물어야 함 ('송정동' → 해운대구 송정동 / 강서구 녹산동, '신사동' → 서울 강남구·관악구·은평구)
    # district: 구·도시 이름만 말함 ('해운대', '서울')
    status: Literal["ok", "legal_group", "ambiguous", "district", "not_found"]
    query: str
    dong: str | None = None                            # status == ok 일 때 확정된 행정동 id (부산 '전포1동', 서울 '서울 강남구 신사동')
    gu: str | None = None
    candidates: list[str] = field(default_factory=list)  # legal_group: 소속 행정동 전부 / ambiguous·district: 고를 수 있는 행정동 (모두 id)
    alias: bool = False                                # 별칭('해리단길', '망미단길')으로 찾음 → 답변에 어느 동 기준인지 밝힌다
    alias_key: str | None = None                       # 찾은 DONG_ALIASES 키 ('센텀동' → '센텀'). 구역 점수(predictor.alias_area) 조회용
    city: str | None = None                            # '부산' / '서울'. 도시가 섞인 ambiguous·도시를 못 정한 district 는 None

    @property
    def dongs(self):
        """분석할 행정동 id 목록. ok 면 1개, legal_group 이면 소속 행정동 전부, 나머지(되묻기)는 빈 목록."""
        if self.status == "ok":
            return [self.dong]
        if self.status == "legal_group":
            return list(self.candidates)
        return []

    @property
    def area_label(self):
        """district 되묻기에 쓰는 지역 이름 ('해운대구', '서울 강남구', '서울')."""
        if self.gu and (self.city == "서울" or len(GU_CITIES.get(self.gu, ())) > 1):
            return f"{self.city} {self.gu}" if self.city else self.gu
        return self.gu or self.city or ""

def _split(text: str):
    """'서울 강남구 신사동' → ('서울', '강남구', '신사동'), '해운대구 우동' → (None, '해운대구', '우동'), '전포1동' → (None, None, '전포1동')."""
    parts = text.split()
    city = None
    if parts and parts[0] in CITY_WORDS:
        city = CITY_WORDS[parts[0]]
        parts = parts[1:]
    if len(parts) >= 2:
        gu = DISTRICT_SHORT_NAMES.get(parts[0], parts[0])
        if gu in GU_CITIES and (city is None or city in GU_CITIES[gu]):
            return city, gu, "".join(parts[1:])
    return city, None, "".join(parts)

def _in_scope(place: str, city: str | None, gu: str | None):
    v = PLACES[place]
    return (city is None or v["city"] == city) and (gu is None or v["gu"] == gu)

def _top_dongs(city: str | None, gu: str | None, n: int = 5):
    places = [(p, v["stores"]) for p, v in PLACES.items() if _in_scope(p, city, gu)]
    return [p for p, _ in sorted(places, key=lambda x: -x[1])[:n]]

def _admin_candidates(name: str, city: str | None, gu: str | None):
    # 행정동 이름 일치 + 법정동 이름에 속한 행정동들 ('송정동' 은 해운대구 행정동이자 강서구 법정동)
    found = list(NAME_INDEX.get(name, []))
    for _, _, places in LEGAL_INDEX.get(name, []):
        found.extend(places)
    found = list(dict.fromkeys(found))  # 순서 유지 중복 제거
    return [p for p in found if _in_scope(p, city, gu)]

def _place_key(place: str):
    return PLACES[place]["city"], PLACES[place]["gu"]

def _result_from(query: str, candidates: list[str]):
    if len(candidates) == 1:
        city, gu = _place_key(candidates[0])
        return DongResult("ok", query, dong=candidates[0], gu=gu, city=city)
    places = {_place_key(c) for c in candidates}
    if len(places) == 1:  # 한 법정동이 같은 도시·구 안 여러 행정동으로 나뉨 → 되묻지 않고 전부 분석
        city, gu = places.pop()
        return DongResult("legal_group", query, gu=gu, candidates=candidates, city=city)
    cities = {city for city, _ in places}
    return DongResult("ambiguous", query, candidates=candidates, city=cities.pop() if len(cities) == 1 else None)

def resolve_dong(text: str | None):
    """사용자가 말한 동 이름을 행정동 id 로 확정한다 (부산·서울). 못 하면 이유와 후보를 돌려준다."""
    if not text or not text.strip():
        return None
    query = text.strip()
    city, gu, name = _split(query)
    if not name:  # '서울' 처럼 도시만 말함
        return DongResult("district", query, city=city, candidates=_top_dongs(city, None))

    # 0) 별칭(부산 지명) → 그 지역이 걸친 행정동 전부. 별칭 뒤에 '동' 을 붙여 말한 경우도 별칭으로 본다 ('센텀동' → '센텀')
    key = name.replace("·", "").upper()  # 'biff광장' → 'BIFF광장'
    if key not in DONG_ALIASES and key.endswith("동"):
        key = key[:-1]
    alias = DONG_ALIASES.get(key) if city in (None, "부산") else None
    if alias:
        dongs = [d for d in alias if _in_scope(d, None, gu)]
        if not dongs:  # '수영구 해리단길' 처럼 구가 맞지 않음
            return DongResult("not_found", query)
        result = _result_from(query, dongs)
        result.alias, result.alias_key = True, key
        return result

    # 0-1) 지하철역 ('강남역', '서면역') → 역 주변 행정동. 같은 도시 안이면 구가 달라도 같은 역 상권이라 전부 분석
    #      (강남역 → 역삼1동·서초2동·서초4동). 두 도시에 같은 역 이름이면 ('시청역') 도시를 되묻는다
    station = STATION_ALIASES.get(key) if key.endswith("역") else None
    if station:
        places = [p for p in station if _in_scope(p, city, gu)]
        if not places:
            return DongResult("not_found", query, city=city)
        cities = {PLACES[p]["city"] for p in places}
        if len(places) == 1:
            result = _result_from(query, places)
        elif len(cities) == 1:
            gus = {PLACES[p]["gu"] for p in places}
            result = DongResult("legal_group", query, gu=gus.pop() if len(gus) == 1 else None, candidates=places, city=cities.pop())
        else:
            result = DongResult("ambiguous", query, candidates=places)
        result.alias = True
        return result

    # 1) 행정동·법정동 이름과 정확히 일치
    if candidates := _admin_candidates(name, city, gu):
        # 행정동 이름 그대로 말했고 다른 후보가 같은 도시·구 안이면 그 행정동으로 본다
        # ('초읍동' 은 법정동 초읍동이 연지동에도 걸쳐 있지만, 행정동 초읍동을 뜻하는 경우.
        #  '강남구 신사동' 도 법정동 신사동이 압구정동에 걸치지만 행정동 신사동)
        exact = [c for c in candidates if PLACES[c]["name"] == name]
        if exact and len({_place_key(c) for c in candidates}) == 1:
            return _result_from(query, exact[:1])
        return _result_from(query, candidates)

    # 2) 구·군 단위 지명 ('해운대', '수영구', '강남'). 두 도시에 있는 구('중구')는 도시도 같이 되묻는다
    district = DISTRICT_SHORT_NAMES.get(name, name)
    if gu is None and district in GU_CITIES and (city is None or city in GU_CITIES[district]):
        cities = GU_CITIES[district] if city is None else {city}
        only = next(iter(cities)) if len(cities) == 1 else None
        return DongResult("district", query, gu=district, city=only, candidates=_top_dongs(only, district))

    # 3) '전포' → '전포동' 처럼 '동' 을 빼고 말한 경우
    if candidates := _admin_candidates(name + "동", city, gu):
        return _result_from(query, candidates)

    return DongResult("not_found", query, city=city)

def label_dongs(dongs: list[str]):
    """되묻기·안내에 보여줄 이름. 부산 동은 이름만 ('전포1동'), 여러 구에 걸치면 '해운대구 송정동',
    도시가 섞이면 '부산 중구 중앙동'. 서울 동은 id 가 이미 '서울 강남구 신사동' 이다."""
    if len({city_of(d) for d in dongs}) > 1:
        return [d if city_of(d) == "서울" else f"부산 {PLACES[d]['gu']} {d}" for d in dongs]
    if len({PLACES[d]["gu"] for d in dongs if d in PLACES}) > 1:
        return [d if city_of(d) == "서울" else f"{PLACES[d]['gu']} {d}" for d in dongs]
    return list(dongs)
