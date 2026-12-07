import pytest

from normalize import normalize_category, resolve_dong


@pytest.mark.parametrize("raw, expected", [
    ("커피숍", "카페"),
    ("통닭", "치킨"),
    ("치킨 집", "치킨"),
    ("치킨전문점", "치킨"),
    ("헤어샵", "미용실"),
    ("편의점", "편의점"),
    ("한식", "백반/한정식"),
    ("고깃집", "돼지고기 구이/찜"),
    ("술집", "요리 주점"),
    ("PC방", "PC방"),
    ("피씨방", "PC방"),
    ("꽃집", "꽃집"),  # 매핑에 없으면 그대로 → 호출부에서 안내
    (None, None),
])
def test_normalize_category(raw, expected):
    assert normalize_category(raw) == expected


def test_normalize_category_matches_score_table_names():
    table = {"요리 주점", "카페", "돼지고기 구이/찜"}
    assert normalize_category("요리 주점", table) == "요리 주점"  # 띄어쓰기를 지우지 않는다
    assert normalize_category("요리주점", table) == "요리 주점"   # 띄어쓰기가 달라도 점수표 이름으로
    assert normalize_category("삼겹살집", table) == "돼지고기 구이/찜"
    assert normalize_category("꽃집", table) == "꽃집"


@pytest.mark.parametrize("query, dong", [
    ("전포1동", "전포1동"),
    ("남포", "남포동"),
    ("해운대 송정동", "송정동"),
    ("강서구 송정동", "녹산동"),  # 강서구 법정동 송정동은 행정동 녹산동 소속
    ("초읍동", "초읍동"),  # 법정동 초읍동이 연지동에도 걸치지만 행정동 이름 그대로면 확정
    ("좌천동", "좌천동"),
])
def test_resolve_ok(query, dong):
    result = resolve_dong(query)
    assert result.status == "ok"
    assert result.dong == dong


@pytest.mark.parametrize("query, dongs", [
    ("대연동", ["대연1동", "대연3동", "대연4동", "대연5동", "대연6동"]),
    ("연산동", ["연산1동", "연산2동", "연산3동", "연산4동", "연산5동", "연산6동", "연산8동", "연산9동"]),
    ("전포", ["전포1동", "전포2동"]),
    ("우동", ["우1동", "우2동", "우3동"]),
    ("해운대구 우동", ["우1동", "우2동", "우3동"]),
])
def test_resolve_legal_group(query, dongs):
    # 같은 구 안 여러 행정동으로 나뉜 법정동 → 되묻지 않고 소속 행정동 전부
    result = resolve_dong(query)
    assert result.status == "legal_group"
    assert sorted(result.dongs) == sorted(dongs)


@pytest.mark.parametrize("query, dongs", [
    ("해리단길", ["우1동"]),
    ("해운대구 해리단길", ["우1동"]),
    ("전리단길", ["전포1동", "전포2동"]),
    ("망미단길", ["수영동", "망미1동", "망미2동"]),
    ("하리단길", ["하단1동", "하단2동"]),
    ("의리단길", ["가야1동"]),
    ("서리단길", ["아미동", "부민동"]),
    ("서면", ["부전1동", "부전2동"]),
    ("센텀", ["우2동", "재송1동"]),
    ("센텀동", ["우2동", "재송1동"]),  # 별칭 + '동'
    ("광안리", ["광안2동", "민락동"]),
    ("해운대해수욕장", ["우1동", "중1동"]),
    ("경성대·부경대", ["대연3동"]),
    ("biff 광장", ["남포동"]),
    ("남포", ["남포동"]),
])
def test_resolve_alias(query, dongs):
    # 별칭은 그 지역이 실제로 걸친 행정동 전부. 하나면 ok, 같은 구 여러 개면 legal_group
    result = resolve_dong(query)
    assert result.alias
    assert sorted(result.dongs) == sorted(dongs)
    assert result.status == ("ok" if len(dongs) == 1 else "legal_group")


def test_alias_with_wrong_district_is_not_found():
    assert resolve_dong("수영구 해리단길").status == "not_found"


def test_every_alias_points_to_real_dongs_in_one_district():
    from normalize import ADMIN_DONGS, DONG_ALIASES
    for name, dongs in DONG_ALIASES.items():
        assert dongs and all(d in ADMIN_DONGS for d in dongs), name
        assert len({ADMIN_DONGS[d]["gu"] for d in dongs}) == 1, name  # 구가 섞이면 되묻기로 빠진다
        assert resolve_dong(name).dongs, name


def test_resolve_ambiguous_across_districts():
    # 동명이동: 해운대구 행정동 송정동 / 강서구 법정동 송정동(행정동 녹산동) → 다른 동네라 되묻기
    result = resolve_dong("부산 송정동")
    assert result.status == "ambiguous"
    assert result.city == "부산"
    assert sorted(result.candidates) == ["녹산동", "송정동"]
    assert result.dongs == []
    # 도시를 말하지 않으면 서울 성동구 송정동(행정동, 법정동 송정동은 용답동에도 걸침)까지 후보
    result = resolve_dong("송정동")
    assert result.status == "ambiguous" and result.city is None
    assert "서울 성동구 송정동" in result.candidates and "송정동" in result.candidates


def test_every_legal_dong_in_one_district_is_a_group():
    # busan_dongs.json 에서 여러 행정동으로 나뉜 법정동 56개 중 구가 하나인 55개는 전부 legal_group
    # (서울에도 같은 이름이 있는 동(사직동 등)이 있어 '부산' 을 붙여 묻는다)
    from normalize import ADMIN_DONGS, LEGAL_DONGS
    split = {name: {a for e in entries for a in e["admin_dongs"]} for name, entries in LEGAL_DONGS.items()}
    split = {name: admins for name, admins in split.items() if len(admins) > 1}
    assert len(split) == 56
    for name, admins in split.items():
        result = resolve_dong(f"부산 {name}")
        if len({ADMIN_DONGS[a]["gu"] for a in admins}) > 1:
            assert result.status == "ambiguous", name
        elif result.status == "ok":  # '초읍동' 처럼 행정동 이름과 같은 법정동은 그 행정동 하나
            assert result.dong == name
        else:
            assert result.status == "legal_group", name
            assert set(result.dongs) == admins, name


@pytest.mark.parametrize("query, gu", [("해운대", "해운대구"), ("수영", "수영구"), ("기장군", "기장군")])
def test_resolve_district(query, gu):
    result = resolve_dong(query)
    assert result.status == "district"
    assert result.gu == gu
    assert result.candidates


def test_resolve_not_found():
    assert resolve_dong("판교").status == "not_found"
    assert resolve_dong("") is None


# ---------- 서울 (같은 동 이름이 서울 안 여러 구, 부산·서울 사이에도 있다) ----------

@pytest.mark.parametrize("query, place", [
    ("강남구 신사동", "서울 강남구 신사동"),
    ("서울 강남구 신사동", "서울 강남구 신사동"),
    ("서울특별시 관악구 신사동", "서울 관악구 신사동"),
    ("관악 신사동", "서울 관악구 신사동"),          # 구 줄임말
    ("역삼1동", "서울 강남구 역삼1동"),             # 서울에만 있는 행정동은 도시를 말하지 않아도 확정
    ("명동", "서울 중구 명동"),
    ("서울 중앙동", "서울 관악구 중앙동"),
    ("부산 중앙동", "중앙동"),                      # 부산 동 id 는 예전처럼 이름 그대로
    ("용두동", "서울 동대문구 용신동"),             # 법정동 용두동 → 행정동 용신동 (신설동·용두동을 합친 동)
])
def test_resolve_seoul_ok(query, place):
    result = resolve_dong(query)
    assert result.status == "ok", result
    assert result.dong == place


def test_resolve_seoul_legal_group():
    result = resolve_dong("역삼동")
    assert result.status == "legal_group" and result.city == "서울" and result.gu == "강남구"
    assert result.dongs == ["서울 강남구 역삼1동", "서울 강남구 역삼2동"]


@pytest.mark.parametrize("query, must_include, city", [
    ("신사동", ["서울 강남구 신사동", "서울 관악구 신사동"], "서울"),   # 서울 안에서 구가 여러 개
    ("서울 신사동", ["서울 강남구 신사동", "서울 관악구 신사동"], "서울"),
    ("중앙동", ["중앙동", "서울 관악구 중앙동"], None),                # 부산 중구 / 서울 관악구 → 도시도 되묻기
])
def test_resolve_seoul_ambiguous(query, must_include, city):
    result = resolve_dong(query)
    assert result.status == "ambiguous"
    assert result.city == city
    assert set(must_include) <= set(result.candidates)


def test_label_dongs_shows_city_when_cities_mix():
    from normalize import label_dongs
    assert label_dongs(["중앙동", "서울 관악구 중앙동"]) == ["부산 중구 중앙동", "서울 관악구 중앙동"]
    assert label_dongs(["송정동", "녹산동"]) == ["해운대구 송정동", "강서구 녹산동"]  # 부산끼리는 예전처럼 구만


def test_resolve_seoul_district():
    assert resolve_dong("강남").gu == "강남구" and resolve_dong("강남").city == "서울"
    both = resolve_dong("중구")  # 부산·서울에 다 있는 구
    assert both.status == "district" and both.city is None
    assert resolve_dong("서울").status == "district"
    assert resolve_dong("서울 서면").status == "not_found"  # 부산 별칭은 서울로 묻지 않는다


def test_every_seoul_score_dong_is_reachable():
    # 서울 점수표의 (구, 행정동) 은 전부 '구 동' 으로 찾을 수 있어야 한다
    import json
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "model" / "t_bc3h_all" / "seoul" / "area_scores.json"
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    pairs = {(r["구"], r["행정동"]) for r in rows}
    for gu, dong in pairs:
        result = resolve_dong(f"서울 {gu} {dong}")
        assert result.status == "ok" and result.dong == f"서울 {gu} {dong}", (gu, dong, result)


# ---------- 지하철역 (data/station_aliases.json: 역이 있는 동 + 100m 안 이웃 동) ----------

@pytest.mark.parametrize("query, places", [
    ("홍대입구역", ["서울 마포구 서교동"]),
    ("서면역", ["부전1동", "부전2동"]),
    ("해운대역", ["우1동"]),
])
def test_resolve_station(query, places):
    result = resolve_dong(query)
    assert result.alias
    assert sorted(result.dongs) == sorted(places)


def test_station_across_districts_in_one_city_is_analyzed_together():
    # 강남역은 강남구·서초구 경계 → 같은 역 상권이라 되묻지 않고 전부
    result = resolve_dong("강남역")
    assert result.status == "legal_group" and result.city == "서울"
    assert {"서울 강남구 역삼1동", "서울 서초구 서초2동"} <= set(result.dongs)


def test_station_in_both_cities_asks_city():
    result = resolve_dong("시청역")  # 서울 시청역 / 부산 시청역
    assert result.status == "ambiguous" and result.city is None
    assert resolve_dong("부산 시청역").dongs and all(not d.startswith("서울 ") for d in resolve_dong("부산 시청역").dongs)
    assert all(d.startswith("서울 ") for d in resolve_dong("서울 시청역").dongs)


def test_every_station_points_to_known_dongs():
    from normalize import PLACES, STATION_ALIASES
    assert len(STATION_ALIASES) > 300
    for key, places in STATION_ALIASES.items():
        assert places and all(p in PLACES for p in places), key


@pytest.mark.parametrize("query, places", [
    ("성수동", ["서울 성동구 성수1가1동", "서울 성동구 성수1가2동", "서울 성동구 성수2가1동", "서울 성동구 성수2가3동"]),
    ("성수", ["서울 성동구 성수1가1동", "서울 성동구 성수1가2동", "서울 성동구 성수2가1동", "서울 성동구 성수2가3동"]),
    ("동대신동", ["동대신1동", "동대신2동", "동대신3동"]),  # 부산 법정동 동대신동1~3가
])
def test_legal_dong_split_by_ga_is_found_by_base_name(query, places):
    # 법정동 '성수동1가'·'성수동2가' 를 사람들은 '성수동' 이라고 부른다
    result = resolve_dong(query)
    assert result.status == "legal_group"
    assert sorted(result.dongs) == sorted(places)


def test_old_busan_name_daesin():
    # 옛 대신동(1957년 동·서대신동으로 나뉨) → 부산 6개 동. 서울 법정동 대신동은 '서울 대신동' 으로
    busan = resolve_dong("대신동")
    assert busan.alias and sorted(busan.dongs) == ["동대신1동", "동대신2동", "동대신3동", "서대신1동", "서대신3동", "서대신4동"]
    assert sorted(resolve_dong("부산 대신동").dongs) == sorted(busan.dongs)
    assert resolve_dong("서울 대신동").dong == "서울 서대문구 신촌동"
