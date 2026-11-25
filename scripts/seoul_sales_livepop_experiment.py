"""서울 추정매출(S)·생활인구(L)를 61피처(B + C3 + H)에 더하면 서울 점포에서 오르는지 본다 (2026-11-15).

부산에는 같은 자료가 학습 기간(관측 2020~2022)에 없어서(2023년부터) 서울만 학습·평가한다. 기준은 서울만 학습한 61피처.
  L 생활인구 (서울 열린데이터광장 OA-14991 행정동 생활인구, data/raw/living_pop_seoul/) — 행정동 x 관측 연도(1~12월)
    생활인구_일평균_log   시간대별 총생활인구의 연 평균 (log1p)
    생활인구_낮밤비       11~17시 평균 / 0~5시 평균 (낮에 사람이 모이는 동인가)
    생활인구_2030비율     20~39세 생활인구 / 총생활인구
    생활인구_증감률       전년 대비 일평균 증감 (2020은 전년 자료가 없어 결측)
    생활인구_대_주민      일평균 생활인구 / 동총인구 (주민등록)
  S 추정매출 (OA-22175 상권분석서비스 추정매출-행정동, data/raw/sales_seoul/) — 행정동 x 서비스업종 x 관측 연도 4개 분기
    동업종_연매출_log, 동업종_점포당매출_log (연매출 / 같은 동·서비스업종 점포 수, 38업종 학습셋 기준),
    동업종_객단가 (매출 금액 / 건수), 동업종_매출증감률 (전년 대비. 2021부터 자료라 2020·2021은 결측)
    38업종 -> 서비스업종 대응은 SALES_MAP. 대응이 없는 업종(그 외 기타 간이 음식점, 담배, 목욕탕)은 결측
  동 연결: 자료의 행정동코드 8자리 = 행정동 경계(admdongkor ver20260701) adm_cd2 앞 8자리 -> (구, 동 이름) -> 점포의 (구, 행정동명)
시점: 관측 연도 Y의 피처는 Y년 1~12월 자료만 쓴다 (관측 시점 Y-12 이후 정보 없음)
평가: val (학습 관측 2020~2022 -> 2023), 2022 (학습 2020~2021 -> 2022). 쌍체 부트스트랩 300회로 기준 대비 AUC 차이 95% 구간
입력: data/interim/bc3h_seoul_{스플릿}.parquet (city_bc3h_cache.py), 집계 캐시: data/interim/seoul_livepop_year.parquet, seoul_sales_year.parquet
실행: .venv/Scripts/python.exe scripts/seoul_sales_livepop_experiment.py [combined]
  combined: 부산+서울 합친 학습에 넣어 두 도시를 따로 평가 (부산 점포는 S·L 결측)
"""
import glob
import json
import zipfile

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

import make_t_tuned as m
import seoul_bc3h_experiment as se

RAW = m.ROOT / "data" / "raw"
CACHE = m.ROOT / "data" / "interim"
SPLITS = {"train_2020": 2020, "train_2021": 2021, "train": 2022, "val": 2023}
KOREAN = {"백반/한정식", "돼지고기 구이/찜", "국/탕/찌개류", "국수/칼국수", "해산물 구이/찜", "족발/보쌈", "곱창 전골/구이",
          "닭/오리고기 구이/찜", "냉면/밀면"}
SALES_MAP = {**{k: "한식음식점" for k in KOREAN},
             "김밥/만두/분식": "분식전문점", "중국집": "중식음식점", "경양식": "양식음식점", "일식 회/초밥": "일식음식점", "횟집": "일식음식점",
             "치킨": "치킨전문점", "피자": "패스트푸드점", "버거": "패스트푸드점",
             "요리 주점": "호프-간이주점", "일반 유흥 주점": "호프-간이주점", "생맥주 전문": "호프-간이주점",
             "카페": "커피-음료", "빵/도넛": "제과점", "편의점": "편의점", "의료기기 소매업": "의료기기", "안경렌즈 소매업": "안경",
             "약국": "의약품", "치과의원": "치과의원", "미용실": "미용실", "피부 관리실": "피부관리실", "네일숍": "네일숍",
             "PC방": "PC방", "노래방": "노래방", "당구장": "당구장", "헬스장": "스포츠클럽", "여관/모텔": "여관"}
L_COLS = ["생활인구_일평균_log", "생활인구_낮밤비", "생활인구_2030비율", "생활인구_증감률", "생활인구_대_주민"]
S_COLS = ["동업종_연매출_log", "동업종_점포당매출_log", "동업종_객단가", "동업종_매출증감률"]


def dong_names():
    g = json.load(open(RAW / "admdongkor_HangJeongDong_ver20260701.geojson", encoding="utf-8"))
    p = [f["properties"] for f in g["features"] if f["properties"]["sidonm"] == "서울특별시"]
    return pd.DataFrame({"code": [str(x["adm_cd2"])[:8] for x in p], "구": [x["sggnm"] for x in p],
                         "동": [x["adm_nm"].split()[-1] for x in p]}).drop_duplicates("code")


def livepop_year():
    path = CACHE / "seoul_livepop_year.parquet"
    if path.exists():
        return pd.read_parquet(path)
    young = [f"{s}{a}세부터{a + 4}세생활인구수" for s in ("남자", "여자") for a in (20, 25, 30, 35)]
    parts = []
    for zp in sorted(glob.glob(str(RAW / "living_pop_seoul" / "*.zip"))):
        if int(zp.split("LOCAL_PEOPLE_DONG_")[1][:4]) > max(SPLITS.values()) + 1:  # 관측 연도 다음 해까지만 (그 뒤는 안 씀)
            continue
        with zipfile.ZipFile(zp) as z:
            for info in z.infolist():
                if not info.filename.lower().endswith(".csv"):
                    continue
                for enc in ("utf-8-sig", "cp949"):  # 2025-09 파일 하나만 cp949
                    try:
                        with z.open(info) as f:
                            d = pd.read_csv(f, encoding=enc, index_col=False, usecols=["기준일ID", "시간대구분", "행정동코드", "총생활인구수"] + young,
                                            dtype={"기준일ID": str, "행정동코드": str})
                        break
                    except UnicodeDecodeError:
                        continue
                d["year"] = d["기준일ID"].str[:4].astype(int)
                d["young"] = d[young].sum(axis=1)
                d["day"] = d["시간대구분"].between(11, 17)
                d["night"] = d["시간대구분"].between(0, 5)
                g = d.groupby(["year", "행정동코드"]).agg(
                    tot=("총생활인구수", "sum"), n=("총생활인구수", "size"), young=("young", "sum"),
                    day=("총생활인구수", lambda s: s[d.loc[s.index, "day"]].sum()), dayn=("day", "sum"),
                    night=("총생활인구수", lambda s: s[d.loc[s.index, "night"]].sum()), nightn=("night", "sum")).reset_index()
                parts.append(g)
                print(f"  {info.filename}: {len(d):,}행", flush=True)
    a = pd.concat(parts).groupby(["year", "행정동코드"], as_index=False).sum()
    out = pd.DataFrame({"year": a["year"], "code": a["행정동코드"], "pop": a["tot"] / a["n"],
                        "daynight": (a["day"] / a["dayn"]) / (a["night"] / a["nightn"]), "young": a["young"] / a["tot"]})
    out.to_parquet(path, index=False)
    return out


def sales_year():
    path = CACHE / "seoul_sales_year.parquet"
    if path.exists():
        return pd.read_parquet(path)
    parts = []
    for zp in sorted(glob.glob(str(RAW / "sales_seoul" / "*.zip"))):
        with zipfile.ZipFile(zp) as z:
            d = pd.read_csv(z.open(z.infolist()[0]), encoding="cp949", dtype={"행정동_코드": str},
                            usecols=["기준_년분기_코드", "행정동_코드", "서비스_업종_코드_명", "당월_매출_금액", "당월_매출_건수"])
        d["year"] = d["기준_년분기_코드"] // 10
        parts.append(d.groupby(["year", "행정동_코드", "서비스_업종_코드_명"], as_index=False)[["당월_매출_금액", "당월_매출_건수"]].sum())
    out = pd.concat(parts).rename(columns={"행정동_코드": "code", "서비스_업종_코드_명": "svc", "당월_매출_금액": "amt", "당월_매출_건수": "cnt"})
    out.to_parquet(path, index=False)
    return out


def add_features(data):
    names = dong_names()
    lp = livepop_year().merge(names, on="code")
    lp = lp.sort_values("year")
    lp["growth"] = lp.groupby("code")["pop"].pct_change()
    lp.loc[lp.groupby("code")["year"].diff() != 1, "growth"] = np.nan
    sl = sales_year().merge(names, on="code")
    sl = sl.sort_values("year")
    sl["growth"] = sl.groupby(["code", "svc"])["amt"].pct_change()
    sl.loc[sl.groupby(["code", "svc"])["year"].diff() != 1, "growth"] = np.nan
    cover = {}
    for s, d in data.items():
        y = SPLITS[s]
        d["구0"] = d["구"].astype(str).str.removeprefix("서울 ")
        d["svc"] = d["업종"].astype(str).map(SALES_MAP)
        l = lp[lp.year == y][["구", "동", "pop", "daynight", "young", "growth"]].rename(columns={"구": "구0", "동": "행정동명"})
        d = d.merge(l, on=["구0", "행정동명"], how="left")
        d["생활인구_일평균_log"] = np.log1p(d["pop"])
        d["생활인구_낮밤비"] = d["daynight"]
        d["생활인구_2030비율"] = d["young"]
        d["생활인구_증감률"] = d["growth"]
        d["생활인구_대_주민"] = d["pop"] / d["동총인구"].replace(0, np.nan)
        d = d.drop(columns=["pop", "daynight", "young", "growth"])
        n = d.groupby(["구0", "행정동명", "svc"]).size().rename("n_svc").reset_index()  # 같은 동·서비스업종 점포 수 (38업종 학습셋)
        q = sl[sl.year == y][["구", "동", "svc", "amt", "cnt", "growth"]].rename(columns={"구": "구0", "동": "행정동명"})
        d = d.merge(q, on=["구0", "행정동명", "svc"], how="left").merge(n, on=["구0", "행정동명", "svc"], how="left")
        d["동업종_연매출_log"] = np.log1p(d["amt"])
        d["동업종_점포당매출_log"] = np.log1p(d["amt"] / d["n_svc"])
        d["동업종_객단가"] = d["amt"] / d["cnt"].replace(0, np.nan)
        d["동업종_매출증감률"] = d["growth"]
        data[s] = d.drop(columns=["amt", "cnt", "growth", "n_svc", "구0", "svc"])
        cover[s] = (data[s]["생활인구_일평균_log"].notna().mean(), data[s]["동업종_연매출_log"].notna().mean(),
                    data[s]["동업종_매출증감률"].notna().mean())
    for s, (a, b, c) in cover.items():
        print(f"  {s}: 생활인구 {a:.1%}, 매출 {b:.1%}, 매출증감률 {c:.1%} 채움", flush=True)
    return data


def main():
    data = {s: pd.read_parquet(CACHE / f"bc3h_seoul_{s}.parquet") for s in SPLITS}
    base = [c for c in data["val"].columns if c not in ("상가업소번호", "survived", "동", "연도", "행정동명", "경도", "위도")]
    assert len(base) == 61, len(base)
    data = add_features(data)
    configs = {"기준 61": base, "+ L 생활인구": base + L_COLS, "+ S 추정매출": base + S_COLS, "+ L + S": base + L_COLS + S_COLS}
    windows = {"val": (["train_2020", "train_2021", "train"], "val"), "2022": (["train_2020", "train_2021"], "train")}
    rows = []
    for wname, (trs, ev) in windows.items():
        tr = pd.concat([data[s] for s in trs], ignore_index=True)
        va = data[ev]
        y = (1 - va["survived"]).values
        cats = {c: sorted(set(tr[c].dropna()) | set(va[c].dropna())) for c in m.CAT_FEATURES}
        preds = {}
        for name, feats in configs.items():
            preds[name] = m.predict(m.fit(tr, feats, cats, m.PARAMS), va, feats, cats)
            rel = ""
            if name != "기준 61":
                rng = np.random.default_rng(0)
                dd = [roc_auc_score(y[b], preds[name][b]) - roc_auc_score(y[b], preds["기준 61"][b])
                      for b in (rng.choice(len(y), len(y)) for _ in range(300))]
                diff = roc_auc_score(y, preds[name]) - roc_auc_score(y, preds["기준 61"])
                rel = f"{diff:+.4f} [{np.percentile(dd, 2.5):+.4f}, {np.percentile(dd, 97.5):+.4f}]"
            rows.append(f"| {wname} | {name} ({len(feats)}) | {len(tr):,} | {len(va):,} | {se.metrics(va, preds[name])} | {rel} |")
            print(rows[-1], flush=True)
    print("\n| 구간 | 구성 (피처 수) | 학습 행 | 평가 행 | AUC [95% CI] | 업종 내 가중평균 | PR-AUC | F1(폐업) | 기준 대비 [95%] |")
    print("|---|---|---:|---:|---|---:|---:|---:|---|")
    print("\n".join(rows))


def combined():
    """부산+서울 합친 학습 (서빙 T_bc3h_seoul과 같은 방식)에 S·L을 넣었을 때 두 도시 각각 어떻게 되나. 부산 점포는 S·L이 전부 결측"""
    seoul = add_features({s: pd.read_parquet(CACHE / f"bc3h_seoul_{s}.parquet") for s in SPLITS})
    busan = {s: pd.read_parquet(CACHE / f"bc3h_{s}.parquet") for s in SPLITS}
    base = [c for c in busan["val"].columns if c not in ("상가업소번호", "survived", "동", "연도", "행정동명", "경도", "위도")]
    assert len(base) == 61, len(base)
    for s in SPLITS:
        busan[s] = busan[s].assign(**{c: np.nan for c in L_COLS + S_COLS})
    configs = {"기준 61": base, "+ S 추정매출": base + S_COLS, "+ L + S": base + L_COLS + S_COLS}
    windows = {"val": (["train_2020", "train_2021", "train"], "val"), "2022": (["train_2020", "train_2021"], "train")}
    rows = []
    for wname, (trs, ev) in windows.items():
        tr = pd.concat([d[s] for d in (busan, seoul) for s in trs], ignore_index=True)
        evs = {"부산": busan[ev], "서울": seoul[ev]}
        cats = {c: sorted(set(tr[c].dropna()) | set().union(*[set(v[c].dropna()) for v in evs.values()])) for c in m.CAT_FEATURES}
        models = {name: m.fit(tr, feats, cats, m.PARAMS) for name, feats in configs.items()}
        for city, va in evs.items():
            y = (1 - va["survived"]).values
            preds = {name: m.predict(models[name], va, feats, cats) for name, feats in configs.items()}
            for name in configs:
                rel = ""
                if name != "기준 61":
                    rng = np.random.default_rng(0)
                    dd = [roc_auc_score(y[b], preds[name][b]) - roc_auc_score(y[b], preds["기준 61"][b])
                          for b in (rng.choice(len(y), len(y)) for _ in range(300))]
                    diff = roc_auc_score(y, preds[name]) - roc_auc_score(y, preds["기준 61"])
                    rel = f"{diff:+.4f} [{np.percentile(dd, 2.5):+.4f}, {np.percentile(dd, 97.5):+.4f}]"
                rows.append(f"| {wname} | {city} | {name} ({len(configs[name])}) | {len(tr):,} | {len(va):,} | {se.metrics(va, preds[name])} | {rel} |")
                print(rows[-1], flush=True)
    print("\n| 구간 | 평가 도시 | 구성 (피처 수) | 학습 행 (부산+서울) | 평가 행 | AUC [95% CI] | 업종 내 가중평균 | PR-AUC | F1(폐업) | 기준 대비 [95%] |")
    print("|---|---|---|---:|---:|---|---:|---:|---:|---|")
    print("\n".join(rows))


if __name__ == "__main__":
    import sys
    combined() if "combined" in sys.argv else main()
