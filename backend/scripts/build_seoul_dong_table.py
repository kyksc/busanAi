"""서울 행정동/법정동 조회표(backend/data/seoul_dongs.json)를 만든다.

부산 표(build_dong_table.py)는 git 에 있는 상가 CSV 로 만들지만, 서울 원본은 git 에 없어서
Supabase stores 표(city='서울', snapshot 202512, 상철님 supabase_busan_seoul zip 적재분)에서 읽는다.
  - 행정동 목록: 모델 점수표 기준 model/t_bc3h_seoul/seoul/dongs.json (구별 행정동, 관측 2024-12)
  - 행정동별 중심점(점포 좌표 평균)·점포 수, 법정동 → 행정동 대응: stores 표
서울은 같은 행정동 이름이 여러 구에 있어서 (신사동: 강남구·관악구) 행정동을 (구, 동) 으로 구분한다.

실행 (backend/.env 의 SUPABASE_URL, SUPABASE_ANON_KEY 필요. 읽기만 한다):
    python backend/scripts/build_seoul_dong_table.py
"""
import json
from collections import defaultdict
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
ENV = ROOT / "backend" / ".env"
MODEL_DONGS = ROOT / "model" / "t_bc3h_seoul" / "seoul" / "dongs.json"
DST = ROOT / "backend" / "data" / "seoul_dongs.json"
SNAPSHOT = "202512"
PAGE = 1000
# stores 의 예전 행정동 이름 → 모델(2024-12) 행정동. 동대문구 용신동은 신설동·용두동을 합친 동이라 점포가 아직 예전 이름으로 남아 있다
RENAMED = {("동대문구", "신설동"): "용신동", ("동대문구", "용두동"): "용신동"}


def fetch_stores():
    env = dotenv_values(ENV)
    url, key = env.get("SUPABASE_URL"), env.get("SUPABASE_ANON_KEY")
    if not url or not key:
        raise SystemExit("backend/.env 에 SUPABASE_URL, SUPABASE_ANON_KEY 가 필요합니다")
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    rows, last = [], None
    with httpx.Client(timeout=60) as client:
        while True:
            # 기본키 (city, snapshot, store_id) 순서로 걸어야 인덱스를 탄다 (anon 시간 제한)
            params = {"select": "store_id,gu,dong,legal_dong,lat,lon", "city": "eq.서울", "snapshot": f"eq.{SNAPSHOT}",
                      "order": "snapshot,store_id", "limit": PAGE}
            if last is not None:
                params["store_id"] = f"gt.{last}"
            res = client.get(f"{url}/rest/v1/stores", params=params, headers=headers)
            res.raise_for_status()
            page = res.json()
            if not page:
                return rows
            rows += page
            last = page[-1]["store_id"]
            if len(rows) % 50000 < PAGE:
                print(f"  stores {len(rows):,}행 읽음", flush=True)


def main():
    model = json.loads(MODEL_DONGS.read_text(encoding="utf-8"))
    official = {(gu, dong) for gu, dongs in model["by_gu"].items() for dong in dongs}

    stores = fetch_stores()
    print(f"stores 서울 {len(stores):,}행")
    admin = defaultdict(lambda: {"lat_sum": 0.0, "lng_sum": 0.0, "stores": 0})
    legal = defaultdict(set)  # (구, 법정동) → {행정동}
    for r in stores:
        if not (r["gu"] and r["dong"]):
            continue
        key = (r["gu"], RENAMED.get((r["gu"], r["dong"]), r["dong"]))
        if r["lat"] is not None and r["lon"] is not None:
            item = admin[key]
            item["lat_sum"] += r["lat"]
            item["lng_sum"] += r["lon"]
            item["stores"] += 1
        if r["legal_dong"] and key in official:
            legal[(r["gu"], r["legal_dong"])].add(key[1])

    missing = sorted(official - set(admin))
    extra = sorted(set(admin) - official)
    admin_dongs = []
    for gu, dong in sorted(official):
        item = admin.get((gu, dong))
        entry = {"gu": gu, "dong": dong, "stores": item["stores"] if item else 0}
        if item and item["stores"]:
            entry["lat"] = round(item["lat_sum"] / item["stores"], 6)
            entry["lng"] = round(item["lng_sum"] / item["stores"], 6)
        admin_dongs.append(entry)

    legal_dongs = defaultdict(list)
    for (gu, name), dongs in sorted(legal.items()):
        legal_dongs[name].append({"gu": gu, "admin_dongs": sorted(dongs)})

    table = {
        "city": "서울",
        "source": f"행정동: {MODEL_DONGS.relative_to(ROOT).as_posix()} / 좌표·점포 수·법정동: Supabase stores (서울, {SNAPSHOT})",
        "admin_dongs": admin_dongs,
        "legal_dongs": dict(sorted(legal_dongs.items())),
    }
    DST.write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {DST.relative_to(ROOT)} (행정동 {len(admin_dongs)}개, 법정동 {len(legal_dongs)}개)")
    print(f"점포가 없는 모델 행정동 {len(missing)}개: {missing[:10]}")
    print(f"모델 목록에 없는 stores 행정동 {len(extra)}개 (경계 변경 등, 표에서 제외): {extra[:10]}")


if __name__ == "__main__":
    main()
