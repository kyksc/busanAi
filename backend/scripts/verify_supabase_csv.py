"""Supabase 에 넣은 데이터 표 5개를 원본 CSV 와 한 행씩 비교하고, 깨진 행이 있으면 고치는 SQL 을 만든다.

왜: 대시보드 "Import data from CSV" 는 큰 파일을 나눠 읽다가 한글이 몇 행씩 깨진다 (2026-11-16: stores 570행, closure_stats 23행).
행 수는 맞게 나와서 눈치채기 어렵다. 깨진 행은 글자가 U+FFFD(�)로 바뀐다.

사용 (backend/.env 의 SUPABASE_URL, SUPABASE_ANON_KEY 로 읽기만 한다):
    python backend/scripts/verify_supabase_csv.py <CSV 폴더> [--out backend/sql/_fix/supabase_fix.sql] [--tables stores ...]
결과
  - 표마다 CSV 행 수 / DB 행 수 / 깨진 행 / 빠진 행
  - 깨진 행이 있으면 --out 에 SQL: 깨진 행(� 포함) 삭제 → 원본 CSV 행 다시 넣기 → 행 수 확인 (한 트랜잭션, 수가 다르면 전체 취소)
    SQL Editor 에 붙여 실행한 뒤 이 스크립트를 다시 돌려 0 인지 확인한다
  - � 없이 다른 행이 있으면 (예전 데이터가 남아 있음 등) 고치는 SQL 을 만들지 않고 표를 다시 만들라고 안내한다
"""
import argparse
import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
ENV = ROOT / "backend" / ".env"
FFFD = "�"
PAGE = 1000
csv.field_size_limit(10**7)

# 표 → (정렬 열(기본키 순서), 숫자 열, 불리언 열). 나머지 열은 글자
TABLES = {
    "subway_stations": (["city", "name", "line", "operator", "lat", "lon"], {"lat", "lon"}, set()),
    "station_traffic": (["city", "year", "station"], {"year", "riders"}, set()),
    "dong_population": (["city", "year", "gu", "dong"],
                        {"year", "population", "age20_ratio", "age3040_ratio", "households", "single_household_ratio"}, set()),
    "closure_stats": (["city", "obs_year", "industry", "gu", "dong"], {"obs_year", "stores", "closed_within_1y"}, set()),
    "stores": (["city", "snapshot", "store_id"], {"lon", "lat"}, {"is_target"}),
}


def norm(v):
    """CSV 글자와 DB JSON 값을 같은 모양으로 ('1' == 1 == 1.0, 'True' == true, '' == null)."""
    if v is None or v == "":
        return ""
    s = str(v)
    if s.lower() in ("true", "false"):
        return s.lower()
    try:
        return repr(float(s))
    except ValueError:
        return s


def fetch(client, url, headers, table, order):
    if table == "stores":
        # offset 이 커지면 anon 시간 제한(500) → 기본키 (city, snapshot, store_id) 순서로 이어 읽는다.
        # city·snapshot 이 깨진 행은 여기서 안 읽힌다 → 전체 행 수와의 차이로 센다
        rows = []
        for city in ("부산", "서울"):
            last = None
            while True:
                params = {"select": "*", "city": f"eq.{city}", "snapshot": "eq.202512", "order": "snapshot,store_id", "limit": PAGE}
                if last is not None:
                    params["store_id"] = f"gt.{last}"
                res = client.get(f"{url}/rest/v1/stores", params=params, headers=headers)
                res.raise_for_status()
                page = res.json()
                if not page:
                    break
                rows += page
                last = page[-1]["store_id"]
        return rows
    res = client.get(f"{url}/rest/v1/{table}", params={"select": "city", "limit": 1},
                     headers={**headers, "Prefer": "count=exact", "Range": "0-0"})
    res.raise_for_status()
    total = int(res.headers["content-range"].split("/")[1])

    def page(start):
        r = client.get(f"{url}/rest/v1/{table}", params={"select": "*", "order": ",".join(order)},
                       headers={**headers, "Range": f"{start}-{start + PAGE - 1}"})
        r.raise_for_status()
        return r.json()

    with ThreadPoolExecutor(8) as pool:
        return [row for p in pool.map(page, range(0, total, PAGE)) for row in p]


def count(client, url, headers, table):
    res = client.get(f"{url}/rest/v1/{table}", params={"select": "city", "limit": 1},
                     headers={**headers, "Prefer": "count=exact", "Range": "0-0"})
    res.raise_for_status()
    return int(res.headers["content-range"].split("/")[1])


def literal(col, v, numeric, boolean):
    if v == "":
        return "null"
    if col in numeric:
        float(v)  # 숫자가 아니면 여기서 멈춘다
        return v
    if col in boolean:
        return "true" if v.lower() in ("true", "1") else "false"
    return "'" + v.replace("'", "''") + "'"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("csv_dir", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "backend" / "sql" / "_fix" / "supabase_fix.sql")
    parser.add_argument("--tables", nargs="*", default=list(TABLES))
    args = parser.parse_args()

    env = dotenv_values(ENV)
    url, key = env.get("SUPABASE_URL"), env.get("SUPABASE_ANON_KEY")
    if not url or not key:
        raise SystemExit("backend/.env 에 SUPABASE_URL, SUPABASE_ANON_KEY 가 필요합니다")
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}

    fixes, rebuild = [], []
    with httpx.Client(timeout=60) as client:
        for table in args.tables:
            order, numeric, boolean = TABLES[table]
            with open(args.csv_dir / f"{table}.csv", encoding="utf-8", newline="") as f:
                reader = csv.reader(f)
                header = next(reader)
                raw_rows = list(reader)
            if any(FFFD in v for r in raw_rows for v in r):
                raise SystemExit(f"{table}.csv 원본에 � 가 있습니다. 원본 파일을 확인하세요")
            csv_rows = {tuple(norm(v) for v in r): r for r in raw_rows}
            db_raw = fetch(client, url, headers, table, order)
            total = count(client, url, headers, table)
            db_rows = {tuple(norm(row.get(c)) for c in header) for row in db_raw}
            broken = [r for r in db_rows - csv_rows.keys()]
            missing = [csv_rows[k] for k in csv_rows.keys() - db_rows]
            unseen = total - len(db_raw)  # stores: city·snapshot 이 깨져 못 읽은 행
            print(f"{table:16} CSV {len(raw_rows):>8,} | DB {total:>8,} | DB 에만 있는 행(깨진 행) {len(broken) + unseen:>4} | "
                  f"CSV 에만 있는 행(빠진 행) {len(missing):>4}", flush=True)
            if not broken and not missing and not unseen:
                continue
            if not all(any(FFFD in v for v in r) for r in broken):
                rebuild.append(table)  # � 없는 차이: 예전 데이터·다른 파일
                continue
            if len(broken) + unseen != len(missing):
                rebuild.append(table)
                continue
            text_cols = [c for c in header if c not in numeric and c not in boolean]
            cond = " or ".join(f"{c} like '%' || chr(65533) || '%'" for c in text_cols)
            n_delete = len(broken) + unseen
            fixes += [f"-- {table}: 깨진 행 {n_delete}개 지우고 {len(missing)}개 다시 넣기",
                      "do $$ declare n int; begin",
                      f"  delete from {table} where {cond};",
                      "  get diagnostics n = row_count;",
                      f"  if n <> {n_delete} then raise exception '{table}: 지운 행 % (예상 {n_delete})', n; end if;",
                      "end $$;",
                      f"insert into {table} ({', '.join(header)}) values",
                      ",\n".join("  (" + ", ".join(literal(c, v, numeric, boolean) for c, v in zip(header, r)) + ")"
                                 for r in missing) + ";",
                      "do $$ begin",
                      f"  if (select count(*) from {table}) <> {len(raw_rows)} then raise exception '{table}: 행 수가 {len(raw_rows)} 이 아님'; end if;",
                      "end $$;", ""]

    if rebuild:
        print(f"\n⚠️ {rebuild}: 깨진 글자(�)가 아닌 차이가 있습니다. 예전 데이터가 남았거나 다른 CSV 일 수 있어요.")
        print("   sql/supabase_2_rebuild.sql 로 표를 다시 만들고 CSV 를 다시 넣은 뒤 이 스크립트를 다시 돌리세요.")
    if fixes:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("\n".join(["-- verify_supabase_csv.py 가 만든 수정 SQL. SQL Editor 에서 실행 (한 트랜잭션)", "begin;", "", *fixes, "commit;"]) + "\n",
                            encoding="utf-8")
        print(f"\n수정 SQL: {args.out} → SQL Editor 에서 실행한 뒤 이 스크립트를 다시 돌려 0 인지 확인하세요")
    elif not rebuild:
        print("\n✅ 모든 표가 CSV 와 같습니다")
    sys.exit(1 if rebuild else 0)


if __name__ == "__main__":
    main()
