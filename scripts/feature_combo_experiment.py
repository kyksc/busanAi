"""새 데이터(건축물대장, OSM, KOSIS 동 인구)와 기존 열로 만든 파생 조합을 묶음별로 걸러 38업종 T_tuned_all에 더해 본다.

기준: T_tuned_all (피처 39개, depth 6 설정). 시험 구간(test)은 쓰지 않는다.
두 평가 구간을 함께 본다 (kosis_feature_experiment.WINDOWS)
  val   관측 2020~2022 학습 -> 2023 관측(2024 생존) 평가
  2022  관측 2020~2021 학습 -> 2022 관측(2023 생존) 평가
절차
  1) 거르기: 묶음마다 기준 + 묶음(빼기 묶음은 기준 - 묶음)을 시드 1개로 학습. 두 구간 모두 기준보다 높으면 통과
  2) 확인: 통과한 묶음을 합친 조합을 시드 3개로 두 구간 모두에서 재고, 쌍체 부트스트랩 95% CI를 낸다

묶음 (값은 모두 관측 시점 T까지)
  K  동인구동태     KOSIS 읍면동 인구 1·2년 증감률, 60세 이상·19세 이하 비율 (kosis_feature_experiment G1)
  B  건물           건축물대장 표제부: 연식, 연면적, 층수, 승강기, 주차대수, 세대수, 용적률, 같은 필지 건물 수, 주용도·구조 표시.
                    대장이 현재 한 장이라 T 이후 철거·재건축된 자리(폐업률 4~5배)는 결측 자체가 미래 정보다.
                    그래서 모든 구성을 관측 시점에 건물이 확인되는 점포(약 94%)에서만 학습·평가한다
  O  OSM 위치       최근접 교차로·주요도로·버스정류장·횡단보도·주차장 거리, 반경 안 교차로·정류장·횡단보도·주차장 수 (현재 지도 한 장)
  C1 업종내상대     동 인구·역 거리·역 이용객·주변 점포 수·밀도·20대 비율의 같은 연도·같은 업종 안 백분위
  C2 경쟁압력       동종 수 / 동 인구, 전체 점포 / 동 인구, 동종 과거 폐업률 x 동종 비중, 반경 50m 폐업 / 주변 점포
  C3 비용대비수요   면적 / 같은 업종 중앙값, 점포 면적 / 건물 연면적, 브랜드 예상매출(면적당 매출 x 면적) / 창업비용, 창업비용 / 평균매출
  (38업종 학습셋은 공시지가·임대료·이동·매출·격자·자리 이력 열이 비어 있어 쓰지 못한다)
  C4 과거폐업률     같은 업종 x 구, 업종 x 동의 지난 코호트 폐업률 (T까지 라벨이 확정된 코호트만, 업종 평균으로 줄임)
  D1 -업종경기      업종경기_* 4개 빼기 (업종 x 연도 값뿐이라 연도 표시 의심)
  D2 -브랜드부가    브랜드_부산점포수·부산비중·직영비율·명의변경률 빼기
출력: data/interim/combo_features_{스플릿}.parquet (피처 캐시), 결과는 표준출력
실행: .venv/Scripts/python.exe feature_combo_experiment.py
"""
import json
import warnings

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

import kosis_feature_experiment as kx
import make_t_tuned as m

warnings.filterwarnings("ignore")
ROOT = m.ROOT
RAW = ROOT / "data" / "raw"
CACHE = ROOT / "data" / "interim"
TR = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
SPLITS = kx.SPLITS  # 스플릿 -> 관측 연도


def xy(lon, lat):
    x, y = TR.transform(np.asarray(lon, float), np.asarray(lat, float))
    return np.c_[x, y]


# ---------------------------------------------------------------- B 건물
def store_lots():
    """상가업소번호 -> 지번코드. 관측 연도 12월 스냅샷을 먼저 쓰고, 없으면 다른 스냅샷 값."""
    by_year, anyv = {}, {}
    for path in sorted(RAW.glob(f"상가(상권)정보_{kx.CITY}_*.csv")):
        d = pd.read_csv(path, dtype=str, encoding="utf-8-sig", usecols=["상가업소번호", "지번코드"]).dropna()
        period = path.stem.split("_")[-1]
        if period.endswith("12"):
            by_year[int(period[:4])] = dict(zip(d["상가업소번호"], d["지번코드"]))
        anyv.update(dict(zip(d["상가업소번호"], d["지번코드"])))
    return by_year, anyv


def building_lots():
    b = pd.read_csv(RAW / "building" / f"표제부_{kx.CITY}.csv", dtype=str, encoding="utf-8-sig")
    plat = b["platGbCd"].map({"0": "1", "1": "2"}).fillna("1")
    b["지번코드"] = b["sigunguCd"] + b["bjdongCd"] + plat + b["bun"].str.zfill(4) + b["ji"].str.zfill(4)
    num = ["totArea", "platArea", "vlRat", "grndFlrCnt", "ugrndFlrCnt", "rideUseElvtCnt", "emgenUseElvtCnt",
           "indrMechUtcnt", "oudrMechUtcnt", "indrAutoUtcnt", "oudrAutoUtcnt", "hhldCnt", "fmlyCnt", "hoCnt"]
    for c in num:
        b[c] = pd.to_numeric(b[c], errors="coerce")
    b["승인연도"] = pd.to_numeric(b["useAprDay"].str[:4], errors="coerce")
    main = b[b["mainAtchGbCdNm"].str.strip() == "주건축물"]
    n_main = main.groupby("지번코드").size().rename("건물_필지내동수")
    top = main.sort_values("totArea", ascending=False).drop_duplicates("지번코드").set_index("지번코드")
    purp = top["mainPurpsCdNm"].fillna("")
    out = pd.DataFrame({
        "승인연도": top["승인연도"],
        "건물_연면적_log": np.log1p(top["totArea"]),
        "건물_대지면적_log": np.log1p(top["platArea"]),
        "건물_용적률": top["vlRat"].where(top["vlRat"] > 0),
        "건물_지상층수": top["grndFlrCnt"],
        "건물_지하층수": top["ugrndFlrCnt"],
        "건물_승강기수": top["rideUseElvtCnt"].fillna(0) + top["emgenUseElvtCnt"].fillna(0),
        "건물_주차대수": top[["indrMechUtcnt", "oudrMechUtcnt", "indrAutoUtcnt", "oudrAutoUtcnt"]].sum(axis=1),
        "건물_세대수": top[["hhldCnt", "fmlyCnt", "hoCnt"]].sum(axis=1),
        "건물_근생": purp.str.contains("근린생활").astype(float),
        "건물_주거용": purp.str.contains("주택").astype(float),
        "건물_판매업무": purp.str.contains("판매|업무").astype(float),
        "건물_숙박위락": purp.str.contains("숙박|위락").astype(float),
        "건물_비철근": (~top["strctCdNm"].fillna("").str.contains("철근|철골|콘크리트|SRC|RC")).astype(float),
    }).join(n_main)
    return out


def add_building(d, year, lots, by_year, anyv):
    key = d["상가업소번호"].map(by_year.get(year, {})).fillna(d["상가업소번호"].map(anyv))
    f = lots.reindex(key.values).reset_index(drop=True)
    f["건물_연식"] = year - f["승인연도"]
    after = (f["승인연도"] > year).values  # T 이후 지어진 건물: 그 시점의 건물 정보가 아니다
    cols = [c for c in f.columns if c != "승인연도"]
    f.loc[after, cols] = np.nan
    # 누수 차단용 표시. 대장은 현재 한 장이라 T 이후 철거(필지 없음)·재건축(T 이후 건물)된 자리는 폐업률이 4~5배다.
    # 결측 자체가 미래 정보이므로 실험은 '정상' 점포만 학습·평가한다 (서비스에서는 건물이 항상 현재 존재)
    f["건물_상태"] = np.where(~key.isin(lots.index).values, "필지 없음", np.where(after, "T 이후 건물", "정상"))
    return f[cols + ["건물_상태"]].set_index(d.index)


# ---------------------------------------------------------------- O OSM
def osm_points(name, center=False):
    els = json.loads((RAW / "osm" / f"{name}.json").read_text(encoding="utf-8"))["elements"]
    pts = [(e["lon"], e["lat"]) if "lon" in e else (e["center"]["lon"], e["center"]["lat"])
           for e in els if "lon" in e or "center" in e]
    a = np.array(pts)
    return xy(a[:, 0], a[:, 1])


def osm_roads():
    els = json.loads((RAW / "osm" / "roads.json").read_text(encoding="utf-8"))["elements"]
    tags = {e["id"]: e.get("tags", {}).get("highway", "")
            for e in json.loads((RAW / "osm" / "road_tags.json").read_text(encoding="utf-8"))["elements"]}
    coord = {e["id"]: (e["lon"], e["lat"]) for e in els if e["type"] == "node"}
    nbr, major = {}, set()
    for e in els:
        if e["type"] != "way":
            continue
        ns = e["nodes"]
        for a, b in zip(ns[:-1], ns[1:]):
            nbr.setdefault(a, set()).add(b)
            nbr.setdefault(b, set()).add(a)
        if tags.get(e["id"], "").replace("_link", "") in ("motorway", "trunk", "primary", "secondary"):
            major.update(ns)
    inter = [n for n, s in nbr.items() if len(s) >= 3 and n in coord]
    to = lambda ids: xy(*np.array([coord[i] for i in ids if i in coord]).T)
    return to(inter), to(sorted(major))


def osm_features(d):
    p = xy(d["경도"], d["위도"])
    inter, major = osm_roads()
    layers = {"교차로": (inter, [30, 100]), "주요도로": (major, []), "버스정류장": (osm_points("bus_stops"), [200]),
              "횡단보도": (osm_points("crossings"), [100]), "주차장": (osm_points("parking", True), [300])}
    out = {}
    for name, (pts, radii) in layers.items():
        tree = cKDTree(pts)
        out[f"OSM_{name}거리"] = tree.query(p)[0]
        for r in radii:
            out[f"OSM_반경{r}m_{name}수"] = np.array([len(x) for x in tree.query_ball_point(p, r)], float)
    return pd.DataFrame(out, index=d.index)


# ---------------------------------------------------------------- C 파생 조합
# 38업종 학습셋에는 공시지가·임대료·이동·매출·격자·자리 이력 열이 비어 있어 값이 있는 열로만 만든다
REL = ["동총인구", "최근접역거리", "역이용객수", "반경300m_전체점포수", "반경300m_밀도", "20대비율"]


def combo_features(d):
    """건물·OSM 열을 붙인 뒤에 부른다 (면적 / 건물 연면적)."""
    g = d.groupby("업종", observed=True)
    out = {f"{c}_업종내백분위": g[c].rank(pct=True) for c in REL}
    same = d["반경300m_동종업종수"]
    exp_sales = d["브랜드_면적당매출"] * d["인허가_시설면적"]
    out |= {
        "동종수_대_동인구": same / d["동총인구"] * 1000,
        "전체점포_대_동인구": d["반경300m_전체점포수"] / d["동총인구"] * 1000,
        "동종과거폐업률_x_비중": d["반경300m_동종_과거1년_폐업률"] * d["동종업종비중"],
        "반경50m폐업_대_전체점포": d["반경50m_과거1년_폐업수"] / (d["반경300m_전체점포수"] + 1),
        "면적_대_업종중앙값": d["인허가_시설면적"] / g["인허가_시설면적"].transform("median"),
        "점포면적_건물비중": d["인허가_시설면적"] / np.expm1(d["건물_연면적_log"]),
        "브랜드_예상매출_대_창업비용": exp_sales / d["브랜드_창업비용"],
        "브랜드_창업비용_대_매출": d["브랜드_창업비용"] / d["브랜드_평균매출"],
    }
    return pd.DataFrame(out, index=d.index).replace([np.inf, -np.inf], np.nan)


C_GROUPS = {"C1 업종내상대": [f"{c}_업종내백분위" for c in REL],
            "C2 경쟁압력": ["동종수_대_동인구", "전체점포_대_동인구", "동종과거폐업률_x_비중", "반경50m폐업_대_전체점포"],
            "C3 비용대비수요": ["면적_대_업종중앙값", "점포면적_건물비중", "브랜드_예상매출_대_창업비용", "브랜드_창업비용_대_매출"]}


def past_closure(data):
    """C4: 관측 연도 T의 점포에 T까지 라벨이 확정된 코호트(관측 T-1 이하)의 업종 x 구, 업종 x 동 폐업률을 붙인다."""
    lab = pd.concat([d[["업종", "구", "동", "연도", "survived"]] for d in data.values()], ignore_index=True)
    lab["업종"] = lab["업종"].astype(str)
    lab["폐업"] = 1 - lab["survived"]
    for s, d in data.items():
        y = SPLITS[s]
        past = lab[lab["연도"] <= y - 1]
        ind = d["업종"].astype(str)
        if past.empty:
            d["업종구_과거폐업률"] = np.nan
            d["업종동_과거폐업률"] = np.nan
            continue
        prior = past.groupby("업종")["폐업"].mean()
        for name, keys, a in (("업종구_과거폐업률", ["업종", "구"], 50), ("업종동_과거폐업률", ["업종", "동"], 30)):
            st = past.groupby(keys)["폐업"].agg(["sum", "count"]).reset_index()
            st["prior"] = st["업종"].map(prior)
            st[name] = (st["sum"] + a * st["prior"]) / (st["count"] + a)
            key = pd.DataFrame({"업종": ind.values, **{k: d[k].values for k in keys[1:]}})
            d[name] = key.merge(st[keys + [name]], on=keys, how="left")[name].fillna(ind.map(prior)).values


# ---------------------------------------------------------------- 데이터
def build():
    paths = {s: CACHE / f"combo_features{kx.SUF}_{s}.parquet" for s in SPLITS}
    if all(p.exists() for p in paths.values()):
        return {s: pd.read_parquet(p) for s, p in paths.items()}
    data = kx.load()
    pop = kx.dong_population()
    g1, keys = kx.g1(pop)
    lots, (by_year, anyv) = building_lots(), store_lots()
    for s, d in data.items():
        d = d.merge(g1, on=keys, how="left")
        d = pd.concat([d, add_building(d, SPLITS[s], lots, by_year, anyv), osm_features(d)], axis=1)
        data[s] = pd.concat([d, combo_features(d)], axis=1)
    past_closure(data)
    CACHE.mkdir(parents=True, exist_ok=True)
    for s, d in data.items():
        d.to_parquet(paths[s], index=False)
    return data


def groups_of(data):
    cols = data["val"].columns
    return {
        "K 동인구동태": ["동인구_1년증감률", "동인구_2년증감률", "동_60세이상비율", "동_19세이하비율"],
        "B 건물": [c for c in cols if c.startswith("건물_") and c != "건물_상태"],
        "O OSM위치": [c for c in cols if c.startswith("OSM_")],
        **C_GROUPS,
        "C4 과거폐업률": ["업종구_과거폐업률", "업종동_과거폐업률"],
    }


# 이동_대_인구비·동업종_점포당일매출·업종관련_점포당이동량·동업종_매출_대_인구는 38업종 학습셋에서 전부 비어 있어 빼도 같다
DROPS = {"D1 -업종경기": ["업종경기_수준", "업종경기_모멘텀", "업종경기_전년비", "업종경기_변동성"],
         "D2 -브랜드부가": ["브랜드_부산점포수", "브랜드_부산비중", "브랜드_직영비율", "브랜드_명의변경률"]}


# ---------------------------------------------------------------- 평가
def run(data, window, feats, seeds):
    train_splits, eval_split, _ = kx.WINDOWS[window]
    tr = pd.concat([data[s] for s in train_splits], ignore_index=True)
    va = data[eval_split]
    cats = {c: sorted(set().union(*[set(d[c].dropna()) for d in data.values()])) for c in m.CAT_FEATURES}
    return m.predict(m.fit(tr, feats, cats, m.PARAMS, seeds=seeds), va, feats, cats)


def report(data, window, preds, base_name):
    va = data[kx.WINDOWS[window][1]]
    y = (1 - va["survived"]).values
    ind = va["업종"].astype(str).values
    is4 = np.isin(ind, kx.OLD4)
    lines = []
    for label, mask in (("38업종", np.ones(len(y), bool)), ("4업종", is4)):
        yy, ii = y[mask], ind[mask]
        rng = np.random.default_rng(0)
        boots = [b for b in (rng.choice(len(yy), len(yy)) for _ in range(500)) if yy[b].min() != yy[b].max()]
        ok = [i for i in np.unique(ii) if yy[ii == i].min() != yy[ii == i].max()]
        within = lambda q: np.average([roc_auc_score(yy[ii == i], q[ii == i]) for i in ok], weights=[(ii == i).sum() for i in ok])
        k = int(round(yy.mean() * len(yy)))
        f1 = lambda q: f1_score(yy, (q >= np.sort(q)[::-1][k - 1]).astype(int))
        base = preds[base_name][0][mask]
        lines.append(f"\n#### {window} · {label} (평가 {mask.sum():,}행, 폐업률 {yy.mean():.1%})\n")
        lines.append("| 구성 | 피처 | AUC [95% CI] | 기준 대비 [쌍체 95% CI] | 업종 내 가중평균 | PR-AUC | F1(폐업) |\n|---|---:|---|---|---:|---:|---:|")
        for name, (p_all, nf) in preds.items():
            p = p_all[mask]
            auc = roc_auc_score(yy, p)
            lo, hi = np.percentile([roc_auc_score(yy[b], p[b]) for b in boots], [2.5, 97.5])
            if name == base_name:
                rel = "-"
            else:
                dd = [roc_auc_score(yy[b], p[b]) - roc_auc_score(yy[b], base[b]) for b in boots]
                rel = f"{auc - roc_auc_score(yy, base):+.4f} [{np.percentile(dd, 2.5):+.4f}, {np.percentile(dd, 97.5):+.4f}]"
            lines.append(f"| {name} | {nf} | {auc:.4f} [{lo:.4f}~{hi:.4f}] | {rel} | {within(p):.4f} | "
                         f"{average_precision_score(yy, p):.3f} | {f1(p):.3f} |")
    print("\n".join(lines), flush=True)


def main():
    data = build()
    for s, d in data.items():
        keep = d["건물_상태"] == "정상"
        print(f"{s}: 건물 정상 연결 {keep.mean():.1%} ({keep.sum():,}행) 만 사용. 제외 폐업률 {1 - d.loc[~keep, 'survived'].mean():.1%}"
              f" / 사용 폐업률 {1 - d.loc[keep, 'survived'].mean():.1%}")
        data[s] = d[keep].reset_index(drop=True)
    groups = groups_of(data)
    for name, cols in groups.items():
        print(f"{name} ({len(cols)}개): 채움률 val {data['val'][cols].notna().mean().mean():.1%}, "
              f"train_2020 {data['train_2020'][cols].notna().mean().mean():.1%} | {cols}", flush=True)

    # 1) 거르기: 시드 1개. 결과를 저장해 두고 다시 돌릴 때는 건너뛴다
    screen_path = CACHE / "combo_screen.json"
    if screen_path.exists():
        screen = json.loads(screen_path.read_text(encoding="utf-8"))
    else:
        screen = {}
        base = {w: roc_auc_score(1 - data[kx.WINDOWS[w][1]]["survived"], run(data, w, m.FEATURES, (0,))) for w in kx.WINDOWS}
        screen["기준"] = base
        for name, cols in list(groups.items()) + list(DROPS.items()):
            feats = [f for f in m.FEATURES if f not in cols] if name.startswith("D") else m.FEATURES + cols
            screen[name] = {w: roc_auc_score(1 - data[kx.WINDOWS[w][1]]["survived"], run(data, w, feats, (0,))) - base[w]
                            for w in kx.WINDOWS}
            print(f"  거르기 {name}: {screen[name]}", flush=True)
        screen_path.write_text(json.dumps(screen, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n## 1) 거르기 (시드 1개, 38업종 AUC, 기준 대비)\n\n| 묶음 | val | 2022 | 통과 |\n|---|---:|---:|---|")
    print(f"| 기준 | {screen['기준']['val']:.4f} | {screen['기준']['2022']:.4f} | |")
    passed = []
    for name in list(groups) + list(DROPS):
        d = screen[name]
        ok = d["val"] > 0 and d["2022"] > 0
        if ok:
            passed.append(name)
        print(f"| {name} | {d['val']:+.4f} | {d['2022']:+.4f} | {'통과' if ok else ''} |", flush=True)

    # 2) 확인: 시드 3개, 통과 묶음 합친 조합 + 각 통과 묶음 단독
    def feats_of(names):
        add = sum([groups[n] for n in names if n in groups], [])
        drop = sum([DROPS[n] for n in names if n in DROPS], [])
        return [f for f in m.FEATURES if f not in drop] + add

    # 두 구간 모두 +0.002 이상인 묶음은 단독으로도 재고, 그 묶음끼리 합친 조합과 통과 묶음 전부를 잰다
    strong = [n for n in passed if min(screen[n].values()) >= 0.002]
    configs = {"기준 T_tuned_all": m.FEATURES} | {n: feats_of([n]) for n in strong}
    if len(strong) > 1:
        configs[" + ".join(n.split()[0] for n in strong)] = feats_of(strong)
    if len(passed) > len(strong):
        configs["통과 묶음 전부 (" + ", ".join(n.split()[0] for n in passed) + ")"] = feats_of(passed)
    print(f"\n## 2) 확인 (시드 3개). 통과: {passed}")
    for w in kx.WINDOWS:
        preds = {n: (run(data, w, f, m.SEEDS), len(f)) for n, f in configs.items()}
        report(data, w, preds, "기준 T_tuned_all")


if __name__ == "__main__":
    main()
