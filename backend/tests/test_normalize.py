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


@pytest.mark.parametrize("query, candidates", [
    ("서면", ["부전1동", "부전2동"]),
    ("전포", ["전포1동", "전포2동"]),
    ("우동", ["우1동", "우2동", "우3동"]),
    ("센텀동", ["우1동", "우2동", "우3동"]),  # 별칭 + '동'
    ("송정동", ["송정동", "녹산동"]),
])
def test_resolve_ambiguous(query, candidates):
    result = resolve_dong(query)
    assert result.status == "ambiguous"
    assert sorted(result.candidates) == sorted(candidates)


@pytest.mark.parametrize("query, gu", [("해운대", "해운대구"), ("수영", "수영구"), ("기장군", "기장군")])
def test_resolve_district(query, gu):
    result = resolve_dong(query)
    assert result.status == "district"
    assert result.gu == gu
    assert result.candidates


def test_resolve_not_found():
    assert resolve_dong("강남역").status == "not_found"
    assert resolve_dong("") is None
