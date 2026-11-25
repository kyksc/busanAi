"""한 도시의 61피처(B + C3 + H, make_bc3h.py와 같은 구성) 데이터셋을 만들어 캐시로 저장한다. 도시는 CITY 환경변수 (기본 부산).

서울은 먼저 C:/busanAi-ext/run_seoul.sh 로 38업종 서울판(busanAi-ext/data/processed_seoul)을 만들어 둘 것.
모집단은 make_bc3h와 같다: 인허가 연결 38업종 (kx.load), 건물_상태 == 정상.
출력: data/interim/bc3h{,_seoul}_{스플릿}.parquet (61피처 + survived·업종·구·동·연도·상가업소번호). 스플릿은 train_2020·train_2021·train·val·test
실행: CITY=서울 .venv/Scripts/python.exe scripts/city_bc3h_cache.py
"""
import feature_combo_experiment as fc
import kosis_feature_experiment as kx
import make_t_tuned as m
import neighborhood_experiment as nb

KEEP = ["상가업소번호", "survived", "업종", "구", "동", "연도", "행정동명", "경도", "위도"]  # 행정동명·좌표는 동 점수표 입력용 (피처 아님)
kx.SPLITS["test"] = 2024  # 시험 구간도 캐시에 넣는다 (학습·선택에는 안 쓰고, eval_bc3h_seoul_test.py에서 한 번만 평가)


def feature_list(data):
    groups = fc.groups_of(data)
    return m.FEATURES + groups["B 건물"] + fc.C_GROUPS["C3 비용대비수요"] + nb.H_COLS


def main():
    data = fc.build()
    for s, d in data.items():
        data[s] = d[d["건물_상태"] == "정상"].reset_index(drop=True)
    data = nb.add_features(data)
    feats = feature_list(data)
    for s, d in data.items():
        if kx.CITY != "부산":  # 중구·강서구는 부산과 이름이 같다. 합쳐 학습할 때 다른 범주가 되도록 도시 이름을 붙인다 (부산 값은 서빙과 같게 그대로)
            d["구"] = kx.CITY + " " + d["구"].astype(str)
        out = fc.CACHE / f"bc3h{kx.SUF}_{s}.parquet"
        d[KEEP + [c for c in feats if c not in KEEP]].to_parquet(out, index=False)
        print(f"[{kx.CITY}] {s}: {len(d):,}행, 폐업률 {1 - d['survived'].mean():.1%}, 피처 {len(feats)}개 -> {out.name}", flush=True)


if __name__ == "__main__":
    main()
