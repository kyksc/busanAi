"""자리 이력: "이 자리에서 과거에 어떤 가게가 얼마나 있다 사라졌나"를 좌표 반경으로 조회한다 (임대 계약 전 확인용).

세 자료를 하나의 기록 표로 합친다 (우선순위: 인허가 > 부산시 점포이력 > 상가정보).
  상가정보 분기 스냅샷 27개 (2019-12 ~ 2026-06): 번호별 처음·마지막으로 보인 분기. 분기 간격이라 날짜가 정확하지 않다.
  인허가 4종 (식품_휴게음식점, 식품_일반음식점, 생활_미용업, 기타_담배소매업): 개업일·폐업일이 있다. 2026-10까지.
  부산시 점포이력 API (data/raw/busan_commercial_history.csv): 모든 업종의 개업일·폐업일이 있으나 2023-06-01에서 끝난다.
같은 가게는 반경 40m 안 정규화 상호 유사도 0.6 이상(또는 접두어)이면 하나로 본다. 합쳐진 기록의 날짜는 인허가 쪽을 쓴다.
번호만 바뀐 재등록은 같은 자리·비슷한 상호가 이어지는 기록을 한 가게로 이어 붙인다 (조회 시 처리).

사용:  python place_history.py build            -> data/service/place_records.parquet
       python place_history.py lookup 35.158 129.060 [반경m]
한계: 날짜의 정확도는 출처마다 다르다(source 열). 스냅샷만 있는 기록의 종료일은 "마지막으로 확인된 분기"이고,
2023-12·2024-09 원본 일부 누락 때문에 가짜 종료가 있을 수 있다. 폐업 원인은 데이터에 없다.
"""
import sys
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

from build_labels import QUARTER_FILES, normalize_name

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "service" / "place_records.parquet"
LICENSE = ["식품_휴게음식점", "식품_일반음식점", "생활_미용업", "기타_담배소매업"]
LAST = "202606"
_to5179 = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
_tm = Transformer.from_crs("EPSG:5174", "EPSG:5179", always_xy=True)


def period_date(p, end=True):
    d = pd.Timestamp(f"{p[:4]}-{p[4:]}-01")
    return d + pd.offsets.MonthEnd(0) if end else d


def same_name(a, b):
    return bool(a and b) and (SequenceMatcher(None, a, b).ratio() >= 0.6 or a.startswith(b) or b.startswith(a))


def load_snapshots():
    frames = []
    for p in QUARTER_FILES:
        d = pd.read_csv(RAW / f"상가(상권)정보_부산_{p}.csv", dtype=str, encoding="utf-8-sig",
                        usecols=["상가업소번호", "상호명", "상권업종대분류명", "상권업종소분류명", "도로명주소", "경도", "위도"]).dropna(subset=["경도", "위도"])
        d = d[d["경도"].astype(float).between(128.7, 129.4) & d["위도"].astype(float).between(34.9, 35.4)]  # 202503 경북 점포 제외
        d["p"] = p
        frames.append(d)
    a = pd.concat(frames, ignore_index=True)
    g = a.groupby("상가업소번호")["p"].agg(first="min", last="max", n="count")
    latest = a.sort_values("p").drop_duplicates("상가업소번호", keep="last").set_index("상가업소번호")
    s = latest.join(g)
    x, y = _to5179.transform(s["경도"].astype(float).values, s["위도"].astype(float).values)
    out = pd.DataFrame({"name": s["상호명"].fillna("").values, "industry": s["상권업종소분류명"].fillna("").values, "addr": s["도로명주소"].fillna("").values,
                        "x": x, "y": y, "first": s["first"].values, "last": s["last"].values, "n_snap": s["n"].values}, index=s.index)
    return out


def load_licenses():
    parts = []
    for n in LICENSE:
        d = pd.read_csv(RAW / "license" / f"{n}.csv", dtype=str, encoding="cp949", encoding_errors="replace", low_memory=False)
        d = d[d["좌표정보(X)"].fillna("").str.strip() != ""].copy()
        x, y = _tm.transform(pd.to_numeric(d["좌표정보(X)"], errors="coerce").values, pd.to_numeric(d["좌표정보(Y)"], errors="coerce").values)
        parts.append(pd.DataFrame({"name": d["사업장명"].fillna("").values, "industry": (d["업태구분명"].fillna("").values if "업태구분명" in d else np.full(len(d), n.split("_")[1])), "addr": d["도로명주소"].fillna("").values,
                                   "x": x, "y": y, "start": pd.to_datetime(d["인허가일자"], errors="coerce").values, "end": pd.to_datetime(d["폐업일자"], errors="coerce").values,
                                   "status": d["영업상태명"].fillna("").values, "src": "인허가"}))
    r = pd.concat(parts, ignore_index=True)
    return r[np.isfinite(r.x) & np.isfinite(r.y)].reset_index(drop=True)


def load_history_api():
    d = pd.read_csv(RAW / "busan_commercial_history.csv", dtype=str, encoding="utf-8-sig").dropna(subset=["경도", "위도"])
    d = d[d["중분류"] != "전자상거래업"]  # 실제 매장이 아닌 것
    x, y = _to5179.transform(d["경도"].astype(float).values, d["위도"].astype(float).values)
    return pd.DataFrame({"name": d["상호"].fillna("").values, "industry": d["업종명"].fillna("").values, "addr": d["도로명주소"].fillna("").values, "x": x, "y": y,
                         "start": pd.to_datetime(d["개업일"], errors="coerce").values, "end": pd.to_datetime(d["폐업일"], errors="coerce").values,
                         "status": d["영업상태"].fillna("").values, "src": "부산시 점포이력"})


def match(a, b, radius=40):
    """a의 각 행에 대해 b에서 반경 radius 안·상호가 비슷한 가장 가까운 행의 위치 (없으면 -1)."""
    tree = cKDTree(b[["x", "y"]].values)
    bn = b["norm"].values
    pts = a[["x", "y"]].values
    out = np.full(len(a), -1)
    for i, (p, cands) in enumerate(zip(pts, tree.query_ball_point(pts, radius))):
        best = None
        for j in cands:
            if same_name(a["norm"].values[i], bn[j]):
                d = float(np.hypot(*(p - b[["x", "y"]].values[j])))
                if best is None or d < best[1]:
                    best = (j, d)
        if best:
            out[i] = best[0]
    return out


def build():
    snap = load_snapshots().reset_index().rename(columns={"index": "id"})
    lic, api = load_licenses(), load_history_api()
    for d in (snap, lic, api):
        d["norm"] = d["name"].map(normalize_name)
    print(f"상가정보 {len(snap):,} / 인허가 {len(lic):,} / 점포이력 {len(api):,}", flush=True)
    # 점포이력에서 인허가와 겹치는 것은 인허가를 쓴다
    m = match(api, lic)
    api = api[m < 0].reset_index(drop=True)
    print(f"점포이력 중 인허가와 겹쳐 제외 {int((m >= 0).sum()):,}건, 남음 {len(api):,}", flush=True)
    official = pd.concat([lic, api], ignore_index=True)
    mm = match(snap, official)
    print(f"상가정보 {int((mm >= 0).sum()):,}/{len(snap):,}건이 인허가·점포이력과 연결", flush=True)
    last_ts = period_date(LAST)
    rows = []
    used = set()
    for i, r in snap.iterrows():
        s_start = period_date(r["first"], end=False)
        s_end = period_date(r["last"])
        active = r["last"] >= "202603"
        j = mm[i]
        if j >= 0:
            o = official.iloc[j]
            used.add(j)
            start = o["start"] if pd.notna(o["start"]) else s_start
            if pd.notna(o["end"]):
                end, basis, status = o["end"], f"{o['src']} 폐업일", "폐업"
            elif active:
                end, basis, status = pd.NaT, "", "영업 중"
            else:
                end, basis, status = s_end, "상가정보 마지막 확인 분기", "종료(추정)"
            src = f"상가정보+{o['src']}"
        else:
            start = s_start
            src = "상가정보"
            if active:
                end, basis, status = pd.NaT, "", "영업 중"
            else:
                end, basis, status = s_end, "상가정보 마지막 확인 분기", "종료(추정)"
        rows.append((r["name"], r["industry"], r["addr"], r["x"], r["y"], start, end, basis, status, src, r["first"] == QUARTER_FILES[0] and pd.isna(o["start"]) if j >= 0 else r["first"] == QUARTER_FILES[0]))
    rec = pd.DataFrame(rows, columns=["name", "industry", "addr", "x", "y", "start", "end", "end_basis", "status", "source", "start_before_2019"])
    # 상가정보와 연결되지 않은 인허가·점포이력 기록 (2019-12 이전 이력 등)
    rest = official.drop(index=list(used)) if used else official
    extra = []
    for _, o in rest.iterrows():
        closed = pd.notna(o["end"])
        if closed:
            status, basis = "폐업", f"{o['src']} 폐업일"
        elif o["src"] == "부산시 점포이력":
            status, basis = "확인 불가(2023-06 이후 미확인)", ""
        else:
            status, basis = "영업 신고(상가정보에서 확인 안 됨)", ""
        extra.append((o["name"], o["industry"], o["addr"], o["x"], o["y"], o["start"], o["end"], basis, status, o["src"], False))
    rec = pd.concat([rec, pd.DataFrame(extra, columns=rec.columns)], ignore_index=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    rec.to_parquet(OUT)
    print(f"기록 {len(rec):,}건 -> {OUT}")
    print(rec["source"].value_counts().to_dict())
    print(rec["status"].value_counts().to_dict())
    both = rec[rec["source"].str.startswith("상가정보+") & (rec["end_basis"].str.contains("폐업일"))]
    print(f"인허가 폐업일이 있는 연결 기록 {len(both):,}건")


_cache = {}


def lookup(lat, lon, radius=15):
    if "rec" not in _cache:
        rec = pd.read_parquet(OUT)
        _cache["rec"] = rec
        _cache["tree"] = cKDTree(rec[["x", "y"]].values)
        _cache["norm"] = rec["name"].map(normalize_name).values
    rec, tree = _cache["rec"], _cache["tree"]
    x, y = _to5179.transform(lon, lat)
    idx = tree.query_ball_point([x, y], radius)
    sub = rec.iloc[idx].copy()
    sub["norm"] = _cache["norm"][idx]
    sub = sub.drop_duplicates(["name", "start", "end"]).sort_values("start", na_position="first").reset_index(drop=True)  # 같은 가게의 중복 등록 번호
    # 번호만 바뀐 재등록 이어 붙이기: 이어지는 기록의 상호가 비슷하고 시작이 앞 기록 종료 후 6개월 안이면 한 가게
    chains = []
    for _, r in sub.iterrows():
        for c in chains:
            last = c[-1]
            if pd.notna(last["end"]) and pd.notna(r["start"]) and same_name(last["norm"], r["norm"]) and abs((r["start"] - last["end"]).days) <= 183:
                c.append(r)
                break
        else:
            chains.append([r])
    out = []
    for c in chains:
        first, last = c[0], c[-1]
        start, end = first["start"], last["end"]
        months = round((end - start).days / 30.4) if pd.notna(start) and pd.notna(end) else None
        out.append({"상호": last["name"], "업종": last["industry"], "시작": None if pd.isna(start) else str(start.date()), "2019년_이전_시작_가능": bool(first["start_before_2019"]),
                    "종료": None if pd.isna(end) else str(end.date()), "상태": last["status"], "영업기간_개월": months, "종료_근거": last["end_basis"],
                    "출처": last["source"], "번호_변경_이어붙임": len(c) > 1})
    closed = [o for o in out if o["상태"] in ("폐업", "종료(추정)")]
    summary = {"기록수": len(out), "종료_횟수": len(closed), "평균_영업기간_개월": round(np.mean([o["영업기간_개월"] for o in closed if o["영업기간_개월"]]), 1) if any(o["영업기간_개월"] for o in closed) else None,
               "현재_영업중": any(o["상태"] == "영업 중" for o in out)}
    return {"요약": summary, "이력": out, "한계": ["날짜 출처가 다르다(인허가 > 점포이력 > 상가정보 분기). 상가정보 종료일은 마지막 확인 분기다.", "폐업 원인은 데이터에 없다."]}


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        build()
    elif len(sys.argv) > 3 and sys.argv[1] == "lookup":
        import json
        print(json.dumps(lookup(float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]) if len(sys.argv) > 4 else 15), ensure_ascii=False, indent=1))
    else:
        print(__doc__)
