"""상업업무용 실거래가(R)와 건축인허가(P) 피처를 38업종 T_tuned_all, 그리고 건물+비용대비수요(B+C3) 조합에 더해 본다.

기준·평가는 feature_combo_experiment.py와 같다. 건물 정상 연결 점포만, 시험 구간(test)은 쓰지 않는다.
  val   관측 2020~2022 학습 -> 2023 관측(2024 생존) 평가
  2022  관측 2020~2021 학습 -> 2022 관측(2023 생존) 평가
값은 모두 관측 연도 T(12월)까지의 거래·허가만 쓴다.

R 실거래 (법정동 x T). 지번이 "1***"처럼 가려져 있어 법정동 단위다. 해제된 거래는 뺀다
  실거래_집합_㎡당가_log      T-2 ~ T 집합 거래의 전용면적 ㎡당 가격 중앙값 (log). 거래가 적으면 구 값 쪽으로 당긴다 (n / (n + 5))
  실거래_일반_대지㎡당가_log  T-2 ~ T 일반 건물 거래의 대지 ㎡당 가격 중앙값 (log). 같은 방식
  실거래_건수_대_건물         T-2 ~ T 거래 수 / 법정동 건물 수 x 1000
  실거래_가격변화             (T-1 ~ T) 대 (T-3 ~ T-2) 건물 ㎡당 가격 중앙값의 log 차. 양쪽 다 5건 이상일 때만
P 인허가
  동_신축허가_대_건물 / 동_용도변경_대_건물 / 동_착공_대_건물   법정동의 T-2 ~ T 신축 허가·용도변경 허가·실제 착공 수 / 건물 수 x 1000
  동_신축연면적_log           T-2 ~ T 신축 허가 연면적 합 (log)
  동_정비구역허가비중         T까지 허가 중 재개발·재건축·정비·주거환경개선 구역·지구 비중
  필지_상업지역 / 필지_주거지역   점포 필지의 T 이전 마지막 허가에 적힌 용도지역 (허가가 없던 필지는 결측)
  필지_최근허가경과           T - 점포 필지의 T 이전 마지막 허가 연도
  필지_용도변경수             점포 필지의 T까지 용도변경 허가 수
출력: 표준출력 (결과표)
실행: .venv/Scripts/python.exe scripts/realestate_permit_experiment.py
"""
import numpy as np
import pandas as pd

import feature_combo_experiment as fc
import kosis_feature_experiment as kx
import make_t_tuned as m

RAW = fc.RAW
SPLITS = fc.SPLITS
REDEV = "재개발|재건축|정비|주거환경개선"


def bjd_name_map():
    """(시군구코드, 법정동명) -> 법정동코드 10자리. 상가정보 파일 전체에서 모은다."""
    pairs = set()
    for path in sorted(RAW.glob("상가(상권)정보_부산_*.csv")):
        d = pd.read_csv(path, dtype=str, encoding="utf-8-sig", usecols=["법정동코드", "법정동명"]).dropna().drop_duplicates()
        pairs |= set(zip(d["법정동코드"], d["법정동명"]))
    return {(code[:5], name.strip()): code for code, name in pairs}


def buildings_per_dong():
    b = pd.read_csv(RAW / "building" / "표제부_부산.csv", dtype=str, encoding="utf-8-sig", usecols=["sigunguCd", "bjdongCd"])
    return (b["sigunguCd"] + b["bjdongCd"]).value_counts()


# ---------------------------------------------------------------- R 실거래
def trades():
    r = pd.read_csv(RAW / "rtms" / "상업업무용_매매_부산.csv", dtype=str, encoding="utf-8-sig")
    r = r[r["cdealType"].fillna("").str.strip() != "O"].copy()  # 해제된 거래
    names = bjd_name_map()
    r["법정동코드"] = [names.get((s, u.strip())) for s, u in zip(r["sggCd"], r["umdNm"].fillna(""))]
    r["연도"] = pd.to_numeric(r["dealYear"])
    amt = pd.to_numeric(r["dealAmount"].str.replace(",", ""), errors="coerce") * 1e4  # 만원 -> 원
    r["건물㎡당"] = amt / pd.to_numeric(r["buildingAr"], errors="coerce")
    r["대지㎡당"] = amt / pd.to_numeric(r["plottageAr"], errors="coerce")
    r = r.replace([np.inf, -np.inf], np.nan)
    print(f"실거래 {len(r):,}건 (해제 제외), 법정동 연결 {r['법정동코드'].notna().mean():.1%}", flush=True)
    return r


def shrunk_median(win, col, a=5):
    """법정동 log 중앙값을 구 log 중앙값 쪽으로 n / (n + a) 비율로 당긴다."""
    v = win.dropna(subset=[col]).assign(lv=lambda x: np.log(x[col]))
    dong = v.groupby("법정동코드")["lv"].agg(["median", "count"])
    gu = v.groupby(v["법정동코드"].str[:5])["lv"].median()
    g = dong.index.str[:5].map(gu)
    w = dong["count"] / (dong["count"] + a)
    return pd.Series(w * dong["median"] + (1 - w) * g, index=dong.index), gu


def trade_features(r, year, n_bld):
    win = r[(r["연도"] >= year - 2) & (r["연도"] <= year) & r["법정동코드"].notna()]
    out = pd.DataFrame(index=n_bld.index)
    for name, col, typ in (("실거래_집합_㎡당가_log", "건물㎡당", "집합"), ("실거래_일반_대지㎡당가_log", "대지㎡당", "일반")):
        dong, gu = shrunk_median(win[win["buildingType"] == typ], col)
        out[name] = dong
        miss = out[name].isna()
        out.loc[miss, name] = out.index[miss].str[:5].map(gu)  # 거래가 없던 동은 구 값
    out["실거래_건수_대_건물"] = win.groupby("법정동코드").size().reindex(out.index).fillna(0) / n_bld * 1000
    recent = r[(r["연도"] >= year - 1) & (r["연도"] <= year)].groupby("법정동코드")["건물㎡당"]
    before = r[(r["연도"] >= year - 3) & (r["연도"] <= year - 2)].groupby("법정동코드")["건물㎡당"]
    rc, bc = recent.agg(["median", "count"]), before.agg(["median", "count"])
    j = rc.join(bc, lsuffix="_r", rsuffix="_b", how="inner")
    j = j[(j["count_r"] >= 5) & (j["count_b"] >= 5)]
    out["실거래_가격변화"] = np.log(j["median_r"] / j["median_b"]).reindex(out.index)
    return out


# ---------------------------------------------------------------- P 인허가
def permits():
    p = pd.read_csv(RAW / "building" / "인허가기본개요_부산.csv", dtype=str, encoding="utf-8-sig")
    p["법정동코드"] = p["sigunguCd"] + p["bjdongCd"]
    plat = p["platGbCd"].map({"0": "1", "1": "2"}).fillna("1")
    p["지번코드"] = np.where(p["bun"].str.strip("0").fillna("") == "", None,
                         p["법정동코드"] + plat + p["bun"].str.zfill(4) + p["ji"].str.zfill(4))
    yr = lambda c: pd.to_numeric(p[c].str[:4], errors="coerce").where(lambda s: s.between(1950, 2026))
    p["허가연도"], p["착공연도"] = yr("archPmsDay"), yr("realStcnsDay")
    p["구분"] = p["archGbCdNm"].fillna("").str.strip()
    p["연면적"] = pd.to_numeric(p["totArea"], errors="coerce")
    zone = p["jiyukCdNm"].fillna("")
    p["상업"] = np.where(zone.str.strip() == "", np.nan, zone.str.contains("상업").astype(float))
    p["주거"] = np.where(zone.str.strip() == "", np.nan, zone.str.contains("주거").astype(float))
    p["정비"] = (p["guyukCdNm"].fillna("") + p["jiguCdNm"].fillna("")).str.contains(REDEV).astype(float)
    print(f"인허가 {len(p):,}건, 허가연도 있음 {p['허가연도'].notna().mean():.1%}, 필지 지번 있음 {p['지번코드'].notna().mean():.1%}", flush=True)
    return p


def permit_dong_features(p, year, n_bld):
    win = p[(p["허가연도"] >= year - 2) & (p["허가연도"] <= year)]
    cnt = lambda s: s.groupby("법정동코드").size().reindex(n_bld.index).fillna(0) / n_bld * 1000
    new = win[win["구분"] == "신축"]
    upto = p[p["허가연도"] <= year]
    return pd.DataFrame({
        "동_신축허가_대_건물": cnt(new),
        "동_용도변경_대_건물": cnt(win[win["구분"] == "용도변경"]),
        "동_착공_대_건물": cnt(p[(p["착공연도"] >= year - 2) & (p["착공연도"] <= year)]),
        "동_신축연면적_log": np.log1p(new.groupby("법정동코드")["연면적"].sum().reindex(n_bld.index).fillna(0)),
        "동_정비구역허가비중": upto.groupby("법정동코드")["정비"].mean().reindex(n_bld.index),
    })


def permit_lot_features(p, year):
    upto = p[(p["허가연도"] <= year) & p["지번코드"].notna()].sort_values("허가연도")
    last = upto.groupby("지번코드").last()  # last()는 열마다 마지막 비결측값
    zone = upto.dropna(subset=["상업"]).groupby("지번코드")[["상업", "주거"]].last()
    return pd.DataFrame({
        "필지_상업지역": zone["상업"],
        "필지_주거지역": zone["주거"],
        "필지_최근허가경과": year - last["허가연도"],
        "필지_용도변경수": upto[upto["구분"] == "용도변경"].groupby("지번코드").size(),
    }).reindex(last.index.union(zone.index)).assign(필지_용도변경수=lambda x: x["필지_용도변경수"].fillna(0))


# ---------------------------------------------------------------- 붙이기
R_COLS = ["실거래_집합_㎡당가_log", "실거래_일반_대지㎡당가_log", "실거래_건수_대_건물", "실거래_가격변화"]
P_COLS = ["동_신축허가_대_건물", "동_용도변경_대_건물", "동_착공_대_건물", "동_신축연면적_log", "동_정비구역허가비중",
          "필지_상업지역", "필지_주거지역", "필지_최근허가경과", "필지_용도변경수"]


def add_features(data):
    r, p, n_bld = trades(), permits(), buildings_per_dong()
    by_year, anyv = fc.store_lots()
    for s, d in data.items():
        y = SPLITS[s]
        lot = d["상가업소번호"].map(by_year.get(y, {})).fillna(d["상가업소번호"].map(anyv))
        bjd = lot.str[:10]
        dong = trade_features(r, y, n_bld).join(permit_dong_features(p, y, n_bld))
        f = dong.reindex(bjd.values).reset_index(drop=True)
        f = f.join(permit_lot_features(p, y).reindex(lot.values).reset_index(drop=True))
        f["필지_용도변경수"] = f["필지_용도변경수"].fillna(0)
        data[s] = pd.concat([d.reset_index(drop=True), f[R_COLS + P_COLS]], axis=1)
    return data


def main():
    data = fc.build()
    for s, d in data.items():
        data[s] = d[d["건물_상태"] == "정상"].reset_index(drop=True)
    data = add_features(data)
    for name, cols in (("R 실거래", R_COLS), ("P 인허가", P_COLS)):
        for c in cols:
            print(f"  {name} {c}: 채움 val {data['val'][c].notna().mean():.1%} / train_2020 {data['train_2020'][c].notna().mean():.1%}, "
                  f"val 폐업 상관 {data['val'][c].corr(1 - data['val']['survived'], method='spearman'):+.3f}", flush=True)
    groups = fc.groups_of(data)
    bc3 = groups["B 건물"] + fc.C_GROUPS["C3 비용대비수요"]
    configs = {
        "기준 T_tuned_all": m.FEATURES,
        "+ R 실거래": m.FEATURES + R_COLS,
        "+ P 인허가": m.FEATURES + P_COLS,
        "+ R + P": m.FEATURES + R_COLS + P_COLS,
        "B + C3 (지난 최고)": m.FEATURES + bc3,
        "B + C3 + R": m.FEATURES + bc3 + R_COLS,
        "B + C3 + P": m.FEATURES + bc3 + P_COLS,
        "B + C3 + R + P": m.FEATURES + bc3 + R_COLS + P_COLS,
    }
    for w in kx.WINDOWS:
        preds = {}
        for n, f in configs.items():
            preds[n] = (fc.run(data, w, f, m.SEEDS), len(f))
            print(f"  {w} {n} 학습 끝", flush=True)
        fc.report(data, w, preds, "기준 T_tuned_all")


if __name__ == "__main__":
    main()
