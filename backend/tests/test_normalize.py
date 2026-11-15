import pytest

from normalize import normalize_category, resolve_dong


@pytest.mark.parametrize("raw, expected", [
    ("커피숍", "카페"),
    ("통닭", "치킨"),
    ("치킨 집", "치킨"),
    ("치킨전문점", "치킨"),
    ("헤어샵", "미용실"),
    ("편의점", "편의점"),
    ("한식", "한식"),  # 지원 업종이 아니면 그대로 → 호출부에서 안내
    (None, None),
])
def test_normalize_category(raw, expected):
    assert normalize_category(raw) == expected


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
    result = resolve_dong("송정동")
    assert result.status == "ambiguous"
    assert sorted(result.candidates) == ["녹산동", "송정동"]
    assert result.dongs == []


def test_every_legal_dong_in_one_district_is_a_group():
    # busan_dongs.json 에서 여러 행정동으로 나뉜 법정동 56개 중 구가 하나인 55개는 전부 legal_group
    from normalize import ADMIN_DONGS, LEGAL_DONGS
    split = {name: {a for e in entries for a in e["admin_dongs"]} for name, entries in LEGAL_DONGS.items()}
    split = {name: admins for name, admins in split.items() if len(admins) > 1}
    assert len(split) == 56
    for name, admins in split.items():
        result = resolve_dong(name)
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
    assert resolve_dong("강남역").status == "not_found"
    assert resolve_dong("") is None
