"""T_bc3h(61피처) 학습·서비스 점수표용 parquet 5개를 만든다. 38업종 원본 parquet에 새 피처 22개와 건물_상태를 붙인 것.

원본: C:/busanAi-ext/data/processed{,_seoul}/{train_2020,train_2021,train,val,test}.parquet (T_tuned_all이 쓰는 38업종 학습셋)
  모든 행·열을 그대로 둔다 (인허가 미매칭 점포 포함, 값 변환 없음). 연도 안 백분위·업종 안 순위는 predict와 같이 쓰는 쪽에서 계산한다
붙이는 열: B 건물 15개 + 건물_상태 (feature_combo_experiment.add_building), C3 비용대비수요 4개 (combo_features), H 병원 3개 (neighborhood_experiment)
  새 22개는 백분위 변환 열(동점포증감률·업종점포증감률)을 쓰지 않아 학습 때 값과 같다 (인허가 매칭·건물 정상 점포에서 bc3h 캐시와 대조)
학습 모집단(T_bc3h): 인허가_매칭 == 1 그리고 건물_상태 == 정상
출력: data/processed/versions/T_bc3h/{스플릿}.parquet (부산). CITY=서울이면 data/processed/versions/T_bc3h_seoul/seoul_{스플릿}.parquet
실행: .venv/Scripts/python.exe scripts/export_bc3h_parquet.py
"""
import numpy as np
import pandas as pd

import feature_combo_experiment as fc
import kosis_feature_experiment as kx
import make_t_tuned as m
import neighborhood_experiment as nb

YEARS = {"train_2020": 2020, "train_2021": 2021, "train": 2022, "val": 2023, "test": 2024}
C3 = fc.C_GROUPS["C3 비용대비수요"]


def main():
    vers = m.ROOT / "data" / "processed" / "versions"
    out_dir, prefix = (vers / "T_bc3h", "") if kx.CITY == "부산" else (vers / "T_bc3h_seoul", "seoul_")
    lots, (by_year, anyv) = fc.building_lots(), fc.store_lots()
    fac = nb.facilities()
    for s, y in YEARS.items():
        raw = pd.read_parquet(kx.EXT / f"{s}.parquet")
        b = fc.add_building(raw, y, lots, by_year, anyv)
        c = fc.combo_features(m.add_features(pd.concat([raw, b], axis=1)))[C3]  # combo_features가 파생 열(동종업종비중)도 읽는다. C3 입력은 변환 안 됨
        h = nb.facility_features(fc.xy(raw["경도"], raw["위도"]), y, fac)
        h = pd.DataFrame({k: h[k] for k in nb.H_COLS}, index=raw.index)
        out = pd.concat([raw, b, c, h], axis=1)
        if kx.CITY != "부산":  # T_bc3h_seoul 범주와 같게 ('서울 중구'. city_bc3h_cache.py와 같은 규칙)
            out["구"] = kx.CITY + " " + out["구"].astype(str)
        new = [col for col in b.columns if col != "건물_상태"] + C3 + nb.H_COLS
        assert len(new) == 22 and not set(new) & set(raw.columns), new
        out.to_parquet(out_dir / f"{prefix}{s}.parquet", index=False)

        # 학습 캐시와 대조 (인허가 매칭·건물 정상 점포). 시험 구간은 캐시에도 같은 방식으로 들어 있다
        cache = fc.CACHE / f"bc3h{kx.SUF}_{s}.parquet"
        msg = ""
        if cache.exists():
            ref = pd.read_parquet(cache, columns=["상가업소번호"] + new).set_index("상가업소번호")
            ref = ref[~ref.index.duplicated()]
            mine = out[(out["인허가_매칭"] == 1) & (out["건물_상태"] == "정상")].set_index("상가업소번호")[new]
            mine = mine.loc[ref.index]
            diff = max(float(np.nanmax(np.abs(mine[col].astype(float).values - ref[col].astype(float).values)))
                       if mine[col].notna().any() else 0.0 for col in new)
            same_na = all((mine[col].isna() == ref[col].isna()).all() for col in new)
            msg = f", 캐시 대조 {len(ref):,}행 최대 차이 {diff:.2g} 결측 위치 {'같음' if same_na else '다름'}"
        ok = (out["인허가_매칭"] == 1) & (out["건물_상태"] == "정상")
        print(f"{prefix}{s}: {len(out):,}행 x {out.shape[1]}열 (학습 모집단 {ok.sum():,}행){msg}", flush=True)


if __name__ == "__main__":
    main()
