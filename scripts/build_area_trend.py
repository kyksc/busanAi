"""
행정동 단위 점포 증감 추세를 만든다 (연 단위 12월 스냅샷 + 분기 막대).

단위: 행정동. 부산 상권 영역 SHP(data.go.kr 15117350 "부산광역시_상권 집객시설 현황")는 내려받기에 보안문자 확인이 있어
자동으로 받지 못했고, 이미 가진 행정동 경계(busan_dong.geojson)는 점포가 100% 매칭된다.

창(window)
  2021     2020-12 -> 2021-12
  2022     2021-12 -> 2022-12
  2023-24  2022-12 -> 2024-12 (2년 비교. 2023-03~2024-09 분기 파일의 점포 수가 앞뒤보다 4~11% 적어서 중간 12월 스냅샷을 쓰지 않는다)
  2025     2024-12 -> 2025-12
각 창의 소멸(D)과 신규(A)는 scripts/build_labels.py의 이어 붙이기 규칙(ID재등록·발행공백·지연재등록·중복등록)을 거친 값이다.
  시작 점포 수 N = 시작 스냅샷의 중복 묶음 대표 수, 소멸 D = 라벨 survived=0, 신규 A = 끝 스냅샷에서 시작 스냅샷에도 없고 ID재등록 짝도 아닌 새 점포
  순증감 = A - D, 증감률 = (A - D) / N, 점포 N < 30인 동은 표본 적음.
분기 막대: 인접한 분기 스냅샷의 점포 수(중복 묶음 대표) 차이. 번호만 바뀐 재등록은 차이에 영향이 없다.

출력: data/service/area_trend.json, 중간 라벨 파일 data/interim/area_trend/
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_labels as bl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "data" / "interim" / "area_trend"
OUT = ROOT / "data" / "service" / "area_trend.json"
FLOW = ROOT / "data" / "service" / "flow_by_hour.json"

WINDOWS = {"2021": ("202012", "202112"), "2022": ("202112", "202212"), "2023-24": ("202212", "202412"), "2025": ("202412", "202512")}
YEAR_TO_WINDOW = {2021: "2021", 2022: "2022", 2023: "2023-24", 2024: "2023-24", 2025: "2025"}
QUARTERS = {2021: ["202103", "202106", "202109", "202112"], 2022: ["202203", "202206", "202209", "202212"],
            2023: ["202303", "202306", "202309", "202312"], 2024: ["202403", "202406", "202409", "202412"],
            2025: ["202503", "202506", "202510", "202512"]}  # 2025-09 분기 파일은 202510으로 저장돼 있다
SNAPS = ["202012"] + [q for y in sorted(QUARTERS) for q in QUARTERS[y]]
GROUPS = ["외식업", "서비스업", "소매업"]
GROUP_OF = {"음식": "외식업", "소매": "소매업"}  # 나머지 대분류 8개(수리·개인, 과학·기술, 교육, 예술·스포츠, 부동산, 시설관리·임대, 숙박, 보건의료)는 서비스업
MIN_SUB_STORES = 1000  # 2024-12 기준 점포가 이만큼 이상인 소분류만 세부 업종으로 둔다
MIN_SAMPLE = 30
FLAG_DEV = 0.03  # 앞뒤 12월 스냅샷을 이은 선보다 3% 넘게 적으면 자료 누락 가능

code_of = {}
for d in json.loads(FLOW.read_text(encoding="utf-8"))["dongs"]:
    code_of[(d["gu"], d["dong"])] = d["code"]
DONGS = {d["code"]: d for d in json.loads(FLOW.read_text(encoding="utf-8"))["dongs"]}


def pick_subs():
    """2024-12 스냅샷에서 점포 1,000곳 이상인 소분류 -> {소분류: (대분류, 중분류, 점포 수)}. 4업종은 항상 넣는다."""
    cnt, info = Counter(), {}
    for r in bl.load_rows("202412"):
        cnt[r["상권업종소분류명"]] += 1
        info[r["상권업종소분류명"]] = (r["상권업종대분류명"], r["상권업종중분류명"].strip())
    return {s: (*info[s], n) for s, n in cnt.items() if n >= MIN_SUB_STORES or s in bl.TARGET_SUBCATEGORIES}


SUB_INFO = pick_subs()
SUBS = set(SUB_INFO)
INDS = ["all"] + GROUPS + sorted(SUBS, key=lambda s: (GROUPS.index(GROUP_OF.get(SUB_INFO[s][0], "서비스업")), -SUB_INFO[s][2]))


def keys_of(code, major, sub):
    """점포 하나가 속하는 업종 키들: 전체, 그룹, (세부 업종이면) 소분류."""
    ks = [(code, "all"), (code, GROUP_OF.get(major, "서비스업"))]
    if sub in SUBS:
        ks.append((code, sub))
    return ks


def load_snapshot(period):
    """스냅샷 -> 점포 ID 목록, 중복 묶음 id, 묶음 대표의 (동코드, 대분류, 소분류), 동x업종 점포 수(묶음 1개 = 1점포)."""
    rows = bl.load_rows(period)
    gid = bl.duplicate_group_ids(rows)
    ids = [r["상가업소번호"] for r in rows]
    rep = {}
    for r, g in zip(rows, gid):
        sub = r["상권업종소분류명"]
        key = (code_of[(r["시군구명"], r["행정동명"])], r["상권업종대분류명"], sub)
        # 묶음 대표는 build_labels와 같이 4업종 소분류를 우선한다
        if g not in rep or (rep[g][2] not in bl.TARGET_SUBCATEGORIES and sub in bl.TARGET_SUBCATEGORIES):
            rep[g] = key
    counts = Counter()
    for code, major, sub in rep.values():
        for k in keys_of(code, major, sub):
            counts[k] += 1
    return {"ids": ids, "gid": gid, "rep": rep, "counts": counts, "raw_n": len(rows), "groups": len(rep)}


def pair_stats(base, compare, snaps):
    """창 하나의 (N, A, D)를 동x업종별로 센다."""
    out_path = WORK / f"sangga_labeled_{base}_{compare}.csv"
    if not out_path.exists():
        bl.OUT_DIR = WORK
        bl.build_pair(base, compare)
    base_ids = set(snaps[base]["ids"])
    n, d, matched = Counter(), Counter(), set()
    absent_survivor = 0
    with open(out_path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            keys = keys_of(code_of[(r["시군구명"], r["행정동명"])], r["상권업종대분류명"], r["상권업종소분류명"])
            for k in keys:
                n[k] += 1
                if r["survived"] == "0":
                    d[k] += 1
            if r["라벨보정"] == "ID재등록":
                matched.add(r["매칭상가업소번호"])
            if r["survived"] == "1" and r["라벨보정"] in ("발행공백", "지연재등록"):
                absent_survivor += 1
    cs = snaps[compare]
    old = defaultdict(bool)
    for sid, g in zip(cs["ids"], cs["gid"]):
        old[g] = old[g] or sid in base_ids or sid in matched
    a = Counter()
    for g, (code, major, sub) in cs["rep"].items():
        if not old[g]:
            for k in keys_of(code, major, sub):
                a[k] += 1
    tn, td, ta = (sum(c[(c_, "all")] for c_ in DONGS if (c_, "all") in c) for c in (n, d, a))
    resid = snaps[compare]["groups"] - (tn - td - absent_survivor + ta)
    print(f"[{base}->{compare}] 시작 {tn:,}, 소멸 {td:,}, 신규 {ta:,}, 끝 스냅샷 점포 {snaps[compare]['groups']:,} "
          f"(검산: 시작-소멸-비존재생존({absent_survivor})+신규 와의 차이 {resid:+,})", flush=True)
    return n, a, d


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    snaps = {}
    for p in sorted(set(SNAPS) | {x for w in WINDOWS.values() for x in w}):
        snaps[p] = load_snapshot(p)
        print(f"  스냅샷 {p}: 행 {snaps[p]['raw_n']:,}, 점포(중복 묶음 1개) {snaps[p]['groups']:,}", flush=True)

    # 분기 스냅샷이 앞뒤 12월을 이은 선보다 얼마나 적은가
    flags, devs = {}, {}
    # 2023~2024는 2022-12와 2024-12 사이를 한 선으로 본다
    a0, a1 = snaps["202212"]["groups"], snaps["202412"]["groups"]
    for i, p in enumerate(["202303", "202306", "202309", "202312", "202403", "202406", "202409"], start=1):
        line = a0 + (a1 - a0) * i / 8
        devs[p] = snaps[p]["groups"] / line - 1
    for p in SNAPS:
        if p in devs:
            flags[p] = devs[p] < -FLAG_DEV
        else:
            flags[p] = False
    print("자료 누락 가능 분기:", {p: f"{devs[p]:+.1%}" for p in devs if flags[p]}, flush=True)

    # 창별 N, A, D
    win = {}
    for name, (b, c) in WINDOWS.items():
        win[name] = pair_stats(b, c, snaps)

    # 분기별 점포 수 차이
    prev = {QUARTERS[y][0]: ("%d12" % (y - 1)) for y in QUARTERS}
    qnet = {}
    for y in sorted(QUARTERS):
        for i, q in enumerate(QUARTERS[y]):
            pq = prev[q] if i == 0 else QUARTERS[y][i - 1]
            qnet[q] = (pq, {k: snaps[q]["counts"][k] - snaps[pq]["counts"][k] for k in set(snaps[q]["counts"]) | set(snaps[pq]["counts"])})

    # 지속성: 전 창 증감률 순위 vs 다음 창 증감률 순위, 점포 30곳 이상인 동만
    def rates(name, ind):
        n, a, d = win[name]
        return {c: (a[(c, ind)] - d[(c, ind)]) / n[(c, ind)] for c in DONGS if n[(c, ind)] >= MIN_SAMPLE}, n, a, d

    persist = {}
    for ind in INDS:
        rows = []
        for prev_w, next_w in (("2021", "2022"), ("2022", "2023-24"), ("2023-24", "2025")):
            r0, _, _, _ = rates(prev_w, ind)
            r1, n1, a1_, d1 = rates(next_w, ind)
            common = [c for c in r0 if c in r1]
            if len(common) < 20:
                rows.append({"from": prev_w, "to": next_w, "n": len(common), "rho": None})
                continue
            x = np.array([r0[c] for c in common]); y = np.array([r1[c] for c in common])
            rho = float(spearmanr(x, y)[0])
            order = np.argsort(x)
            k = len(common) // 3
            low, high = [common[i] for i in order[:k]], [common[i] for i in order[-k:]]
            def pooled(cs):
                nn = sum(n1[(c, ind)] for c in cs)
                return (sum(a1_[(c, ind)] - d1[(c, ind)] for c in cs) / nn) if nn else None
            rows.append({"from": prev_w, "to": next_w, "n": len(common), "rho": round(rho, 3),
                         "top_third_next": round(pooled(high), 4), "bottom_third_next": round(pooled(low), 4),
                         "top_third_next_median": round(float(np.median([r1[c] for c in high])), 4),
                         "bottom_third_next_median": round(float(np.median([r1[c] for c in low])), 4)})
        persist[ind] = rows
    mean_rho = float(np.mean([r["rho"] for r in persist["all"] if r["rho"] is not None]))
    trend_title = "뜨는/지는 상권" if mean_rho >= 0.3 else "점포 증감 추세"
    print("\n[지속성 검증, 행정동, 전 창 증감률 순위 vs 다음 창 순위 (Spearman)]")
    for ind in INDS:
        for r in persist[ind]:
            if r["rho"] is None:
                print(f"  {ind:4s} {r['from']}->{r['to']}: 동 {r['n']}곳(표본 부족)")
            else:
                print(f"  {ind:4s} {r['from']:>7s}->{r['to']:<7s} 동 {r['n']:3d}곳  rho {r['rho']:+.3f}  상위1/3 다음 성장률 {r['top_third_next']:+.2%} (중앙값 {r['top_third_next_median']:+.2%})  "
                      f"하위1/3 {r['bottom_third_next']:+.2%} (중앙값 {r['bottom_third_next_median']:+.2%})")
    print(f"  전체 업종 평균 rho {mean_rho:+.3f} -> 제목 '{trend_title}'")

    # 출력
    qlist = [q for y in sorted(QUARTERS) for q in QUARTERS[y]]
    dongs_out = []
    for code, d in sorted(DONGS.items()):
        entry = {"code": code, "gu": d["gu"], "dong": d["dong"], "d": {}}
        for ind in INDS:
            w = [[win[name][0][(code, ind)], win[name][1][(code, ind)], win[name][2][(code, ind)]] for name in WINDOWS]
            q = [qnet[p][1].get((code, ind), 0) for p in qlist]
            entry["d"][ind] = {"w": w, "q": q}
        dongs_out.append(entry)
    meta = {
        "unit": "행정동", "unit_reason": "부산 상권 영역 SHP(data.go.kr 15117350)는 내려받기에 보안문자 확인이 있어 자동으로 받지 못했고, 가진 행정동 경계는 점포 매칭이 100%라서 행정동 단위로 한다",
        "windows": {k: {"from": v[0], "to": v[1]} for k, v in WINDOWS.items()}, "window_order": list(WINDOWS), "year_to_window": YEAR_TO_WINDOW,
        "quarters": qlist, "quarter_prev": {q: qnet[q][0] for q in qlist}, "quarters_by_year": QUARTERS,
        "industries": [{"key": "all", "label": "전체 업종", "group": None, "stores": snaps["202412"]["groups"]}]
        + [{"key": g, "label": g, "group": g, "stores": sum(snaps["202412"]["counts"][(c, g)] for c in DONGS)} for g in GROUPS]
        + [{"key": s, "label": s, "group": GROUP_OF.get(SUB_INFO[s][0], "서비스업"), "major": SUB_INFO[s][0], "mid": SUB_INFO[s][1],
            "stores": sum(snaps["202412"]["counts"][(c, s)] for c in DONGS)} for s in INDS[1 + len(GROUPS):]],
        "group_rule": "외식업=음식, 소매업=소매, 서비스업=수리·개인·과학·기술·교육·예술·스포츠·부동산·시설관리·임대·숙박·보건의료. 세부 업종은 2024-12 점포 1,000곳 이상 소분류(4업종은 항상 포함)",
        "min_sample": MIN_SAMPLE, "fields": {"w": "창별 [시작 점포 수 N, 신규 A, 소멸 D]", "q": "분기별 점포 수 차이(순증감)"},
        "snapshot_flags": {p: {"stores": snaps[p]["groups"], "vs_line": (round(devs[p], 4) if p in devs else None), "flag": flags[p]} for p in SNAPS},
        "flag_rule": "2022-12와 2024-12 점포 수를 이은 선보다 3% 넘게 적은 분기 스냅샷",
        "persistence": persist, "persistence_mean_rho": round(mean_rho, 3), "title": trend_title,
        "grades": mean_rho >= 0.3,
        "source": "상가(상권)정보 부산 분기 스냅샷, build_labels.py 이어 붙이기 규칙",
    }
    OUT.write_text(json.dumps({"meta": meta, "dongs": dongs_out}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"\n저장 {OUT} {OUT.stat().st_size/1e6:.2f}MB, 동 {len(dongs_out)}곳")


if __name__ == "__main__":
    main()
