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

# 사용자가 흔히 부르는 지명 → 동 이름 (구·군 단위 지명은 여기 넣지 않는다)
DONG_ALIASES = {
    "서면": "부전동",
    "남포": "남포동",
    "광안리": "광안동",
    "해운대해수욕장": "우동",
    "센텀": "우동",
    "센텀시티": "우동",
}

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
    # 별칭 뒤에 '동' 을 붙여 말한 경우도 별칭으로 본다 ('센텀동' → '센텀')
    name = DONG_ALIASES.get(name) or (name.endswith("동") and DONG_ALIASES.get(name[:-1])) or name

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
