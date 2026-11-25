"""건축물대장 층별개요로 만든 건물 용도 구성(F)을 38업종 T_tuned_all, 그리고 건물+비용대비수요(B+C3) 조합에 더해 본다.
같은 실행에서 neighborhood_experiment의 G 배후인구·H 병원을 B+C3에 더한 조합도 잰다 (그 실험에서 단독으로 오른 두 묶음).

기준·평가는 feature_combo_experiment.py와 같다. 건물 정상 연결 점포만, 시험 구간(test)은 쓰지 않는다.
  val   관측 2020~2022 학습 -> 2023 관측(2024 생존) 평가
  2022  관측 2020~2021 학습 -> 2022 관측(2023 생존) 평가

F 층별 용도 (점포 필지의 모든 건물·층을 합친다. 용도는 건축물 용도코드 앞 두 자리)
  층별_상업면적비중      제1·2종 근린생활(03, 04)·판매(07)·숙박(15)·위락(16) 면적 / 전체 층 면적
  층별_주거면적비중      단독(01)·공동주택(02) 면적 비중
  층별_업무면적비중      업무시설(14) 면적 비중
  층별_상업면적_log      상업 면적 합 (log)
  층별_1층상업비중       지상 1층 면적 중 상업 비중
  층별_지하상업면적_log  지하층 상업 면적 합 (log)
  층별_상업층수          상업 용도가 있는 층 수 (지상·지하 구분)
  층별_용도종류수        층별 주용도(코드 다섯 자리) 종류 수
층별개요는 현재 한 장이다. T 이후 지어진 건물은 B 묶음과 같이 '정상'이 아니라 빠지지만, T 이후 용도변경은 남는다.
출력: 표준출력 (결과표)
실행: .venv/Scripts/python.exe scripts/floor_experiment.py
"""
import numpy as np
import pandas as pd

import feature_combo_experiment as fc
import kosis_feature_experiment as kx
import make_t_tuned as m
import neighborhood_experiment as nb

RAW = fc.RAW
SPLITS = fc.SPLITS
COMMERCIAL = ["03", "04", "07", "15", "16"]
F_COLS = ["층별_상업면적비중", "층별_주거면적비중", "층별_업무면적비중", "층별_상업면적_log", "층별_1층상업비중",
          "층별_지하상업면적_log", "층별_상업층수", "층별_용도종류수"]


def floor_lots():
    f = pd.read_csv(RAW / "building" / "층별개요_부산.csv", dtype=str, encoding="utf-8-sig",
                    usecols=["sigunguCd", "bjdongCd", "platGbCd", "bun", "ji", "flrGbCdNm", "flrNo", "mainPurpsCd", "area"])
    plat = f["platGbCd"].map({"0": "1", "1": "2"}).fillna("1")
    f["지번코드"] = f["sigunguCd"] + f["bjdongCd"] + plat + f["bun"].str.zfill(4) + f["ji"].str.zfill(4)
    f["area"] = pd.to_numeric(f["area"], errors="coerce").fillna(0)
    code = f["mainPurpsCd"].fillna("").str[:2]
    f["상업"] = code.isin(COMMERCIAL)
    f["주거"] = code.isin(["01", "02"])
    f["업무"] = code == "14"
    f["지상1층"] = (f["flrGbCdNm"].str.strip() == "지상") & (f["flrNo"].str.strip() == "1")
    f["지하"] = f["flrGbCdNm"].str.strip() == "지하"
    f["층"] = f["flrGbCdNm"].str.strip() + f["flrNo"].fillna("").str.strip()
    a = f["area"]
    tmp = pd.DataFrame({"지번코드": f["지번코드"], "전체": a, "상업": a * f["상업"], "주거": a * f["주거"], "업무": a * f["업무"],
                        "1층": a * f["지상1층"], "1층상업": a * (f["지상1층"] & f["상업"]), "지하상업": a * (f["지하"] & f["상업"])})
    g = tmp.groupby("지번코드").sum()
    total = g["전체"].where(g["전체"] > 0)
    out = pd.DataFrame({
        "층별_상업면적비중": g["상업"] / total,
        "층별_주거면적비중": g["주거"] / total,
        "층별_업무면적비중": g["업무"] / total,
        "층별_상업면적_log": np.log1p(g["상업"]),
        "층별_1층상업비중": g["1층상업"] / g["1층"].where(g["1층"] > 0),
        "층별_지하상업면적_log": np.log1p(g["지하상업"]),
    })
    out["층별_상업층수"] = f[f["상업"]].groupby("지번코드")["층"].nunique().reindex(out.index).fillna(0)
    out["층별_용도종류수"] = f.groupby("지번코드")["mainPurpsCd"].nunique().reindex(out.index)
    return out


def main():
    data = fc.build()
    for s, d in data.items():
        data[s] = d[d["건물_상태"] == "정상"].reset_index(drop=True)
    lots, (by_year, anyv) = floor_lots(), fc.store_lots()
    for s, d in data.items():
        key = d["상가업소번호"].map(by_year.get(SPLITS[s], {})).fillna(d["상가업소번호"].map(anyv))
        data[s] = pd.concat([d, lots.reindex(key.values).reset_index(drop=True).set_index(d.index)], axis=1)
    data = nb.add_features(data)
    for c in F_COLS:
        v = data["val"][c]
        print(f"  F {c}: 채움 val {v.notna().mean():.1%} / train_2020 {data['train_2020'][c].notna().mean():.1%}, "
              f"val 중앙값 {v.median():.2f}, val 폐업 상관 {v.corr(1 - data['val']['survived'], method='spearman'):+.3f}", flush=True)
    bc3 = fc.groups_of(data)["B 건물"] + fc.C_GROUPS["C3 비용대비수요"]
    gh = nb.G_COLS + nb.H_COLS
    configs = {"기준 T_tuned_all": m.FEATURES, "+ F 층별용도": m.FEATURES + F_COLS,
               "B + C3 (지난 최고)": m.FEATURES + bc3, "B + C3 + F": m.FEATURES + bc3 + F_COLS,
               "B + C3 + H": m.FEATURES + bc3 + nb.H_COLS, "B + C3 + G + H": m.FEATURES + bc3 + gh,
               "B + C3 + G + H + F": m.FEATURES + bc3 + gh + F_COLS}
    for w in kx.WINDOWS:
        preds = {}
        for n, f in configs.items():
            preds[n] = (fc.run(data, w, f, m.SEEDS), len(f))
            print(f"  {w} {n} 학습 끝", flush=True)
        fc.report(data, w, preds, "기준 T_tuned_all")


if __name__ == "__main__":
    main()
