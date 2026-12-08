"""
폐업신고일 기준 라벨. 인허가 연결 점포가 관측 시점 T 이후 N년 안에 폐업신고를 했는지(`closed_Ny`)를 만든다.
스냅샷 비교 라벨(build_labels.py)과 달리 번호 재등록·명단 누락 노이즈가 없고, 기간을 마음대로 정할 수 있다.

정의
  - 점포는 `인허가_관리번호`로 인허가 파일의 행과 이어진다 (license_features.py가 T 시점 영업 중인 인허가만 연결).
  - closed_Ny = 1: 폐업일자가 (T, T + N년] 안에 있다. 0: 그 기간 동안 폐업신고가 없다.
  - 자료의 마지막 날짜(CUTOFF, 인허가 원본 기준)보다 T + N년이 늦으면 관측 가능한 기간이 짧아서 `관측_개월`에 실제 개월 수를 적는다.
    그 점포의 closed_Ny는 CUTOFF까지만 본 값이다 (예: 2023-12 관측의 3년은 2.75년).
  - 폐업일자가 2100년 이후이면 결측으로 본다 (무기한 값).

입력: data/processed/{train_2020,train_2021,train,val,test}.parquet (인허가_관리번호), data/raw/license/*.csv
출력: data/processed/license_close_labels.parquet
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
LICENSE_DIR = ROOT / "data" / "raw" / "license"
PROCESSED = ROOT / "data" / "processed"
SPLITS = {"train_2020": "2020-12-31", "train_2021": "2021-12-31", "train": "2022-12-31", "val": "2023-12-31", "test": "2024-12-31"}
FILES = ["식품_휴게음식점", "식품_일반음식점", "생활_미용업", "기타_담배소매업"]
HORIZONS = (1, 2, 3)


def load_close_dates():
    parts = []
    for name in FILES:
        d = pd.read_csv(LICENSE_DIR / f"{name}.csv", dtype=str, encoding="cp949", low_memory=False, usecols=["관리번호", "폐업일자"])
        d["close"] = pd.to_datetime(d["폐업일자"].where(d["폐업일자"].str[:4] < "2100"), errors="coerce")
        parts.append(d[["관리번호", "close"]])
    all_ = pd.concat(parts, ignore_index=True)
    # 같은 관리번호가 여러 파일에 있으면 가장 이른 폐업일자가 아니라 있는 값(폐업 기록)을 우선한다
    return all_.sort_values("close").drop_duplicates("관리번호", keep="first").set_index("관리번호")["close"], all_["close"].max()


def main():
    close, cutoff = load_close_dates()
    print(f"인허가 폐업일자 마지막 날짜(CUTOFF): {cutoff.date()}")
    out = []
    for split, t_str in SPLITS.items():
        t = pd.Timestamp(t_str)
        d = pd.read_parquet(PROCESSED / f"{split}.parquet", columns=["상가업소번호", "업종", "인허가_매칭", "인허가_관리번호", "survived"])
        d = d[d["인허가_매칭"] == 1].copy()
        d["폐업일자"] = d["인허가_관리번호"].map(close)
        d["split"], d["관측시점"] = split, t
        for h in HORIZONS:
            end = min(t + pd.DateOffset(years=h), cutoff)
            d[f"closed_{h}y"] = ((d["폐업일자"] > t) & (d["폐업일자"] <= end)).astype(int)
            d[f"관측_개월_{h}y"] = round((end - t).days / 30.44, 1)
        out.append(d)
        print(f"{split}: 연결 점포 {len(d):,}개 | 스냅샷 라벨 폐업률 {1 - d['survived'].mean():.1%} | 폐업신고 1년 {d['closed_1y'].mean():.1%}, "
              f"2년 {d['closed_2y'].mean():.1%}, 3년 {d['closed_3y'].mean():.1%} (3년 관측 {d['관측_개월_3y'].iloc[0]}개월)")
    pd.concat(out, ignore_index=True).to_parquet(PROCESSED / "license_close_labels.parquet", index=False)
    print("-> data/processed/license_close_labels.parquet")


if __name__ == "__main__":
    main()
