"""KOSIS에서 새로 받은 통계(data/raw/kosis/, fetch_kosis.py)를 피처로 더하면 38업종 T_tuned_all의 val AUC가 오르는지 잰다.

기준: T_tuned_all (피처 39개, depth 6 설정, 시드 3개 평균). 학습 = 관측 2020~2022 인허가 연결 점포, 검증 = 2023 관측 -> 2024.
시험 구간(test)은 쓰지 않는다. 묶음마다 기준 39개 + 묶음 피처로 다시 학습하고, 같은 검증 점포의 쌍체 부트스트랩 95% CI를 낸다.
모든 값은 관측 시점 T(12월)까지의 자료만 쓴다 (연간 통계는 T년 값, 월 통계는 T년 12월까지).

묶음
  G1 동인구동태   읍면동 주민등록인구(DT_1B04005N): 1년·2년 증감률, 60세 이상 비율, 19세 이하 비율
  G2 동외국인     읍면동 외국인 주민(DT_110025_A033_A) / 동 인구
  G3 구사업자동태 국세청 시군구 신규·폐업·가동 사업자(DT_133001N_9822, 9816, DT_133N_A9811): 신규율, 폐업률, 가동 증감률
  G4 구인구이동   시군구 이동자수(DT_1B26001): T년 순이동 / 구 인구
  G5 구소득       국세청 시군구 근로소득(주소지, DT_133001N_4215) 1인당 급여, 종합소득(DT_133N_A3212) 1인당 소득
  G6 구산업사업체 시군구 × 산업대분류 사업체(DT_118N_SAUPN75): 사업체 증감률, 사업체당 종사자, 인구 천 명당 사업체
  G7 업종신규     국세청 100대 생활밀접업종 부산 신규 사업자(DT_133001N_9825) 전년비 (업종 x 연도 값뿐)
실행: .venv/Scripts/python.exe kosis_feature_experiment.py          (관측 2020~2022 학습 -> 2023 검증)
      .venv/Scripts/python.exe kosis_feature_experiment.py 2022     (2022 확인 구간: 2020~2021 학습 -> 2022 평가)
"""
import os
import re
import sys
import warnings

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

import make_t_tuned as m

warnings.filterwarnings("ignore")
ROOT = m.ROOT
KOSIS = ROOT / "data" / "raw" / "kosis"
CITY = os.environ.get("CITY", "부산")  # 서울이면 38업종 서울판(busanAi-ext/run_seoul.sh) 결과를 읽는다
SUF = "" if CITY == "부산" else "_seoul"
EXT = ROOT.parent / "busanAi-ext" / "data" / f"processed{SUF}"
MANIFEST = pd.read_csv(KOSIS / "_manifest.csv", dtype=str).set_index("tbl_id")
PRED_DIR = ROOT / "data" / "interim"
# 평가 구간 -> (학습 스플릿, 평가 스플릿, 설명)
WINDOWS = {"val": (("train_2020", "train_2021", "train"), "val", "관측 2020~2022 학습 -> 2023 관측(2024 생존) 평가"),
           "2022": (("train_2020", "train_2021"), "train", "관측 2020~2021 학습 -> 2022 관측(2023 생존) 평가")}
OLD4 = ["카페", "치킨", "편의점", "미용실"]
SPLITS = {"train_2020": 2020, "train_2021": 2021, "train": 2022, "val": 2023}

# 38업종 -> 시군구 산업대분류 (DT_118N_SAUPN75 C2_NM 앞 글자)
INDUSTRY_SECTION = {"편의점": "G", "약국": "G", "안경렌즈 소매업": "G", "의료기기 소매업": "G", "담배/전자담배 소매업": "G",
                    "미용실": "S", "피부 관리실": "S", "네일숍": "S", "목욕탕/사우나": "S",
                    "노래방": "R", "헬스장": "R", "당구장": "R", "PC방": "R", "치과의원": "Q"}  # 나머지(음식점, 모텔)는 I
# 38업종 -> 국세청 100대 생활밀접업종
NTS_INDUSTRY = {"백반/한정식": "한식음식점", "미용실": "미용실", "카페": "커피음료점", "요리 주점": "간이주점",
                "돼지고기 구이/찜": "한식음식점", "편의점": "편의점", "김밥/만두/분식": "분식점", "치킨": "호프주점",
                "일반 유흥 주점": "간이주점", "피부 관리실": "피부관리업", "횟집": "한식음식점", "빵/도넛": "제과점",
                "중국집": "중식음식점", "네일숍": "피부관리업", "약국": "약국", "노래방": "노래방", "국/탕/찌개류": "한식음식점",
                "여관/모텔": "여관ㆍ모텔", "경양식": "기타외국식음식점", "일식 회/초밥": "일식음식점", "국수/칼국수": "한식음식점",
                "피자": "패스트푸드점", "해산물 구이/찜": "한식음식점", "생맥주 전문": "호프주점", "헬스장": "헬스클럽",
                "안경렌즈 소매업": "안경점", "목욕탕/사우나": "목욕탕", "당구장": "당구장", "의료기기 소매업": "의료용품가게",
                "족발/보쌈": "한식음식점", "그 외 기타 간이 음식점": "분식점", "곱창 전골/구이": "한식음식점",
                "닭/오리고기 구이/찜": "한식음식점", "PC방": "pc방", "냉면/밀면": "한식음식점", "버거": "패스트푸드점",
                "치과의원": "치과의원", "담배/전자담배 소매업": "담배ㆍ복권소매"}


def kosis(tbl_id):
    path = ROOT / MANIFEST.loc[tbl_id, "file"]  # 표ID 앞부분이 같은 표가 있어 파일 이름 검색 대신 목록에서 찾는다
    d = pd.read_csv(path, dtype=str, encoding="utf-8-sig")
    d["DT"] = pd.to_numeric(d["DT"], errors="coerce")
    return d


def norm_gu(s):
    return re.sub(r"\s+", "", str(s))


def norm_dong(s):
    """'가야제1동' -> '가야1동'. '거제제1동'(KOSIS)과 '거제1동'(학습셋)이 같아지도록 '제+숫자'가 없어질 때까지 지운다."""
    s, prev = re.sub(r"[\s·.]", "", str(s)), None
    while s != prev:
        s, prev = re.sub(r"제(\d)", r"\1", s), s
    return s


# ---------------------------------------------------------------- 동 단위
def dong_population():
    """(구, 동, 연도) -> 총인구, 60세 이상, 19세 이하. 각 연도 12월 값."""
    d = kosis("DT_1B04005N")
    d = d[(d["ITM_ID"] == "T2") & d["PRD_DE"].str.endswith("12")]
    gu_name = {c: norm_gu(n) for c, n in d[d["C1"].str.len() == 5][["C1", "C1_NM"]].drop_duplicates().values}
    d = d[d["C1"].str.len() == 10].copy()
    d["구"] = d["C1"].str[:5].map(gu_name)
    d["동"] = d["C1_NM"].map(norm_dong)
    d["연도"] = d["PRD_DE"].str[:4].astype(int)
    age = d["C2_NM"].str.extract(r"^(\d+)")[0].astype(float)
    total = d[d["C2"] == "0"].groupby(["구", "동", "연도"])["DT"].sum()
    old = d[age >= 60].groupby(["구", "동", "연도"])["DT"].sum()
    young = d[age < 20].groupby(["구", "동", "연도"])["DT"].sum()
    return pd.DataFrame({"인구": total, "60세이상": old, "19세이하": young}).reset_index()


def g1(pop):
    p = pop.set_index(["구", "동", "연도"])
    rows = []
    for (gu, dong, y), r in p.iterrows():
        prev1 = p["인구"].get((gu, dong, y - 1), np.nan)
        prev2 = p["인구"].get((gu, dong, y - 2), np.nan)
        rows.append({"구": gu, "동": dong, "연도": y, "동인구_1년증감률": r["인구"] / prev1 - 1,
                     "동인구_2년증감률": r["인구"] / prev2 - 1, "동_60세이상비율": r["60세이상"] / r["인구"],
                     "동_19세이하비율": r["19세이하"] / r["인구"]})
    return pd.DataFrame(rows), ["구", "동", "연도"]


def g2(pop):
    d = kosis("DT_110025_A033_A")
    d = d[d["C2_NM"] == "합계"].copy()
    # 행 순서가 시군구 -> 그 아래 읍면동이라 구를 앞으로 채운다 (코드에 구 정보가 없다)
    d["구"] = np.where(d["C1_NM"].str.endswith(("구", "군")) & ~d["C1_NM"].str.endswith("동"), d["C1_NM"].map(norm_gu), None)
    d["구"] = d.groupby("PRD_DE")["구"].ffill()
    d = d[d["C1_NM"].str.endswith(("동", "읍", "면"))].copy()
    d["동"] = d["C1_NM"].map(norm_dong)
    d["연도"] = d["PRD_DE"].astype(int)
    d = d.merge(pop, on=["구", "동", "연도"], how="left")
    d["동_외국인비율"] = d["DT"] / d["인구"]
    return d[["구", "동", "연도", "동_외국인비율"]], ["구", "동", "연도"]


# ---------------------------------------------------------------- 구 단위
def gu_year(tbl_id, c2=None, itm=None):
    d = kosis(tbl_id)
    if c2 is not None:
        d = d[d["C2_NM"] == c2]
    if itm is not None:
        d = d[d["ITM_NM"] == itm]
    d = d.assign(구=d["C1_NM"].map(norm_gu), 연도=d["PRD_DE"].str[:4].astype(int))
    return d.groupby(["구", "연도"])["DT"].sum()


def g3():
    new, close, active = (gu_year("DT_133001N_9822", "총계"), gu_year("DT_133001N_9816", "총계"),
                          gu_year("DT_133N_A9811", "총계"))
    out = pd.DataFrame({"신규": new, "폐업": close, "가동": active}).reset_index()
    out["가동_전년"] = out.groupby("구")["가동"].shift(1)
    out["구_신규사업자율"] = out["신규"] / out["가동"]
    out["구_폐업사업자율"] = out["폐업"] / out["가동"]
    out["구_가동사업자증감률"] = out["가동"] / out["가동_전년"] - 1
    return out[["구", "연도", "구_신규사업자율", "구_폐업사업자율", "구_가동사업자증감률"]], ["구", "연도"]


def gu_population():
    d = kosis("DT_1B04005N")
    d = d[(d["ITM_ID"] == "T2") & (d["C2"] == "0") & (d["C1"].str.len() == 5) & d["PRD_DE"].str.endswith("12")]
    return d.assign(구=d["C1_NM"].map(norm_gu), 연도=d["PRD_DE"].str[:4].astype(int)).set_index(["구", "연도"])["DT"]


def g4(gpop):
    d = kosis("DT_1B26001")
    d = d[(d["ITM_NM"] == "순이동") & (d["C2_NM"] == "계") & (d["C3_NM"] == "계")]
    net = d.assign(구=d["C1_NM"].map(norm_gu), 연도=d["PRD_DE"].str[:4].astype(int)).groupby(["구", "연도"])["DT"].sum()
    out = pd.DataFrame({"순이동": net, "인구": gpop}).reset_index()
    out["구_순이동률"] = out["순이동"] / out["인구"]
    return out[["구", "연도", "구_순이동률"]], ["구", "연도"]


def g5():
    pay = gu_year("DT_133001N_4215", "급여총계", "금액") / gu_year("DT_133001N_4215", "급여총계", "인원")
    inc = gu_year("DT_133N_A3212", "종합소득금액") / gu_year("DT_133N_A3212", "신고인원")
    out = pd.DataFrame({"구_1인당급여": pay, "구_1인당종합소득": inc}).reset_index()
    return out, ["구", "연도"]


def g6(gpop):
    d = kosis("DT_118N_SAUPN75")
    d = d[(d["C3_NM"] == "전규모") & d["C2_NM"].str.match(r"^[GIQRS]\.")]
    d = d.assign(구=d["C1_NM"].map(norm_gu), 연도=d["PRD_DE"].astype(int), 산업=d["C2_NM"].str[0])
    biz = d[d["ITM_NM"] == "사업체수"].groupby(["구", "산업", "연도"])["DT"].sum()
    emp = d[d["ITM_NM"] == "총종사자수_계"].groupby(["구", "산업", "연도"])["DT"].sum()
    out = pd.DataFrame({"사업체": biz, "종사자": emp}).reset_index()
    out["전년"] = out.groupby(["구", "산업"])["사업체"].shift(1)
    out["구산업_사업체증감률"] = out["사업체"] / out["전년"] - 1
    out["구산업_사업체당종사자"] = out["종사자"] / out["사업체"]
    out = out.merge(gpop.rename("인구").reset_index(), on=["구", "연도"], how="left")
    out["구산업_천명당사업체"] = out["사업체"] / out["인구"] * 1000
    return out[["구", "산업", "연도", "구산업_사업체증감률", "구산업_사업체당종사자", "구산업_천명당사업체"]], ["구", "산업", "연도"]


def g7():
    d = kosis("DT_133001N_9825")
    d = d[d["C1_NM"] == "부산"].assign(연도=lambda x: x["PRD_DE"].astype(int)).rename(columns={"C2_NM": "생활업종"})
    s = d.groupby(["생활업종", "연도"])["DT"].sum().reset_index().sort_values("연도")
    s["업종신규_전년비"] = s["DT"] / s.groupby("생활업종")["DT"].shift(1) - 1
    return s[["생활업종", "연도", "업종신규_전년비"]], ["생활업종", "연도"]


# ---------------------------------------------------------------- 실험
def load():
    out = {}
    for s, y in SPLITS.items():
        d = m.add_features(pd.read_parquet(EXT / f"{s}.parquet"))
        d = d[d["인허가_매칭"] == 1].reset_index(drop=True)
        d["연도"] = y
        d["구"] = d["구"].astype(str).map(norm_gu)
        d["동"] = d["행정동명"].map(norm_dong)
        d["산업"] = d["업종"].astype(str).map(INDUSTRY_SECTION).fillna("I")
        d["생활업종"] = d["업종"].astype(str).map(NTS_INDUSTRY)
        out[s] = d
    return out


def main():
    data = load()
    pop, gpop = dong_population(), gu_population()
    groups = {"G1 동인구동태": g1(pop), "G2 동외국인": g2(pop), "G3 구사업자동태": g3(), "G4 구인구이동": g4(gpop),
              "G5 구소득": g5(), "G6 구산업사업체": g6(gpop), "G7 업종신규": g7()}
    new_cols = {}
    for name, (tab, keys) in groups.items():
        cols = [c for c in tab.columns if c not in keys]
        new_cols[name] = cols
        tab = tab.drop_duplicates(keys)
        for s in data:
            data[s] = data[s].merge(tab, on=keys, how="left")
        cover = {s: f"{data[s][cols[0]].notna().mean():.1%}" for s in data}
        print(f"{name}: {cols} 채움률 {cover}")

    window = sys.argv[1] if len(sys.argv) > 1 else "val"
    train_splits, eval_split, desc = WINDOWS[window]
    tr = pd.concat([data[s] for s in train_splits], ignore_index=True)
    va = data[eval_split]
    cats = {c: sorted(set().union(*[set(d[c].dropna()) for d in data.values()])) for c in m.CAT_FEATURES}
    y = (1 - va["survived"]).values
    ind = va["업종"].astype(str).values
    print(f"\n{desc}: 학습 {len(tr):,}행, 평가 {len(va):,}행 (폐업률 {y.mean():.1%}), 업종 {len(set(ind))}개")

    is4 = np.isin(ind, OLD4)
    print(f"  그중 기존 4업종({', '.join(OLD4)}) 검증 {is4.sum():,}행, 폐업률 {y[is4].mean():.1%}")

    # 모델은 하나(38업종 학습)이고, 평가만 38업종 전체와 기존 4업종 점포로 나눠 본다
    configs = {"기준 T_tuned_all": []} | {n: c for n, c in new_cols.items()} | {"G1~G7 전부": sum(new_cols.values(), [])}
    preds = {}
    for name, extra in configs.items():
        feats = m.FEATURES + extra
        preds[name] = m.predict(m.fit(tr, feats, cats, m.PARAMS), va, feats, cats)
        print(f"  학습 끝: {name} (피처 {len(feats)}개, AUC {roc_auc_score(y, preds[name]):.4f})", flush=True)
    out = va[["상가업소번호", "업종", "survived"]].copy()
    for name, p in preds.items():
        out[name] = p
    PRED_DIR.mkdir(parents=True, exist_ok=True)
    out.to_parquet(PRED_DIR / f"kosis_feature_experiment_{window}_preds.parquet", index=False)

    for label, mask in (("38업종 전체", np.ones(len(y), bool)), ("기존 4업종", is4)):
        yy, ii = y[mask], ind[mask]
        rng = np.random.default_rng(0)
        boots = [b for b in (rng.choice(len(yy), len(yy)) for _ in range(500)) if yy[b].min() != yy[b].max()]
        ok = [i for i in np.unique(ii) if yy[ii == i].min() != yy[ii == i].max()]
        within = lambda q: np.average([roc_auc_score(yy[ii == i], q[ii == i]) for i in ok], weights=[(ii == i).sum() for i in ok])
        k = int(round(yy.mean() * len(yy)))
        f1 = lambda q: f1_score(yy, (q >= np.sort(q)[::-1][k - 1]).astype(int))
        base = preds["기준 T_tuned_all"][mask]
        print(f"\n### {label} (검증 {mask.sum():,}행, 폐업률 {yy.mean():.1%})\n")
        head = "| 구성 | 피처 | AUC [95% CI] | 기준 대비 [쌍체 95% CI] | 업종 내 가중평균 | PR-AUC | F1(폐업) |"
        if label == "기존 4업종":
            head += " " + " | ".join(OLD4) + " |"
        print(head + "\n|" + "---|" * (head.count("|") - 1))
        for name, extra in configs.items():
            p = preds[name][mask]
            auc = roc_auc_score(yy, p)
            lo, hi = np.percentile([roc_auc_score(yy[b], p[b]) for b in boots], [2.5, 97.5])
            if name == "기준 T_tuned_all":
                rel = "-"
            else:
                dd = [roc_auc_score(yy[b], p[b]) - roc_auc_score(yy[b], base[b]) for b in boots]
                rel = f"{auc - roc_auc_score(yy, base):+.4f} [{np.percentile(dd, 2.5):+.4f}, {np.percentile(dd, 97.5):+.4f}]"
            row = (f"| {name} | {len(m.FEATURES) + len(extra)} | {auc:.4f} [{lo:.4f}~{hi:.4f}] | {rel} | {within(p):.4f} | "
                   f"{average_precision_score(yy, p):.3f} | {f1(p):.3f} |")
            if label == "기존 4업종":
                row += " " + " | ".join(f"{roc_auc_score(yy[ii == i], p[ii == i]):.4f}" for i in OLD4) + " |"
            print(row, flush=True)


if __name__ == "__main__":
    main()
