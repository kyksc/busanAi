"""
조건 분석 페이지용 도시 설정과 행정동 이름 맞춤 규칙 (build_boundary_json.py, build_simulator_json.py 가 같이 쓴다).

점수표(2024-12 자료)와 경계 파일(vuski/admdongkor 2026-07)은 동 이름 표기가 조금 다르다.
억지로 맞추지 않고 아래 두 가지 규칙만 쓴다 (팀장 승인 11/16).
  1) 표기 규칙: 가운뎃점 '·' → '.', 숫자 앞 '제' 빼기. '제' 빼기는 원래 이름이 점수표 동 목록에 없고 뺀 이름은 있을 때만 한다
     (거제1동·홍제1동처럼 '제'가 이름의 일부인 동을 지키기 위해)
     서울 9곳: 상일제1동→상일1동, 상일제2동→상일2동, 상계3·4동→상계3.4동, 상계6·7동→상계6.7동, 중계2·3동→중계2.3동,
               금호2·3가동→금호2.3가동, 종로1·2·3·4가동→종로1.2.3.4가동, 종로5·6가동→종로5.6가동, 면목3·8동→면목3.8동
     부산: 팀원이 잘라 둔 busan_dong.geojson 이 이미 가야1동 표기라 바꿀 곳 없음
  2) 합친 동: 동대문구 용신동은 2008년 신설동+용두동이 합쳐진 동인데, 경계 파일(2026-07)에서는 다시 둘로 나뉘어 있다.
     땅 범위가 같으므로 지도에서는 두 경계를 합친 영역을 '용신동'으로 칠하고 "현재 신설동·용두동"을 보조 표기로 단다.
같은 동 이름이 여러 구에 있으므로(예: 서울 신사동) 동은 항상 (구, 동) 짝으로 구분한다.
"""
import re

CITIES = {
    # key: (화면 이름, 경계 파일 sido 코드)
    "busan": ("부산", "26"),
    "seoul": ("서울", "11"),
}

# (도시 key, 구, 경계 파일의 동 이름들) → 점수표 동 이름
MERGED = {
    ("seoul", "동대문구", "용신동"): ["신설동", "용두동"],
}

# 카드·지도 말풍선에 붙는 보조 표기
NOTES = {
    ("seoul", "동대문구", "용신동"): "현재 신설동·용두동",
}


def normalize(name: str, known: set[str]) -> str:
    """경계 파일 동 이름 → 점수표 표기. known = 그 구의 점수표 동 이름들"""
    name = name.replace("·", ".")
    if name not in known:
        dropped = re.sub(r"제(?=\d)", "", name)
        if dropped in known:
            return dropped
    return name


def dong_list(root, city) -> dict[str, list[str]]:
    """구 → 점수표 동 이름 목록 (model/t_bc3h_seoul/{city}/dongs.json, 점수가 없는 동도 들어 있다)"""
    import json
    return json.loads((root / "model" / "t_bc3h_seoul" / city / "dongs.json").read_text(encoding="utf-8"))["by_gu"]
