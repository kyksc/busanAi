"""6개월 생존 라벨 만들기: 관측 시점(2020-12, 2021-12, 2022-12, 2023-12)은 그대로 두고 비교 시점만 6개월 뒤 스냅샷으로 바꾼다.
build_labels의 5가지 보정(ID재등록, 발행공백, 중복등록, 대표선택, 지연재등록)을 그대로 쓴다. 비교 시점 다음 분기가 발행공백 확인용이다.
  202012 -> 202106 (다음 202109), 202112 -> 202206 (202209), 202212 -> 202306 (202309), 202312 -> 202406 (202409)
출력: C:/busanAi-ext/data/labels_6m/sangga_labeled_{base}_{compare}.csv  (기존 data/processed는 건드리지 않는다)
실행: python half_year_label.py
"""
from pathlib import Path

import build_labels as bl

OUT = Path("C:/busanAi-ext/data/labels_6m")
OUT.mkdir(parents=True, exist_ok=True)

bl.OUT_DIR = OUT
bl.PAIRS = [("202012", "202106"), ("202112", "202206"), ("202212", "202306"), ("202312", "202406")]
bl.PREV_PERIOD = {"202012": "201912", "202112": "202012", "202212": "202112", "202312": "202212"}
bl.AFTER_COMPARE = {"202106": "202109", "202206": "202209", "202306": "202309", "202406": "202409"}

if __name__ == "__main__":
    bl.main()
