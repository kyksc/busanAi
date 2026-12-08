"""모델 점수표(area_scores.json) → Supabase dong_prediction_scores 에 넣는 SQL 파일.

대시보드 CSV import 는 큰 파일에서 한글이 깨져서 (2026-11-16 확인) SQL Editor 에 붙여 넣는 SQL 로 만든다.
SQL Editor 에 한 번에 붙이기 좋게 파일 하나에 최대 --chunk 행씩 나눈다.
도시마다 첫 파일이 그 도시 행을 먼저 지우므로, 모델이 바뀌면 이 스크립트를 다시 돌려 같은 순서로 실행하면 된다.

사용:
  python scripts/build_score_sql.py ../model/t_bc3h_seoul/busan/area_scores.json ../model/t_bc3h_seoul/seoul/area_scores.json --out sql/_scores
표 정의는 sql/supabase_5_scores_table.sql
"""
import argparse
import json
from pathlib import Path


def quote(text: str):
    return "'" + text.replace("'", "''") + "'"


def load(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    city, version = data.get("city"), data.get("model_version")
    if city not in ("부산", "서울") or not version:
        raise SystemExit(f"{path}: city('부산'/'서울')·model_version 이 필요합니다 (city={city!r})")
    rows = []
    for r in data["rows"]:
        if r.get("city", city) != city:
            raise SystemExit(f"{path}: 파일 city 와 다른 행이 있습니다: {r.get('city')}")
        gu = r["구"].removeprefix(f"{city} ")  # 예전 점수표처럼 '서울 중구' 로 와도 city 열로 나눈다
        # 새 점수 공식(T_bc3h_all) 열은 있으면 넣고, 예전 점수표면 null
        rows.append((city, gu, r["행정동"], r["업종"], bool(r["프랜차이즈"]), float(r["score"]), int(r["sites"]), version,
                     r.get("폐업위험"), r.get("업종평균"), r.get("배수"), r.get("등급"), r.get("참고용"),
                     r.get("생활인구_일평균"), r.get("생활인구_수준")))
    keys = {row[:5] for row in rows}
    if len(keys) != len(rows):
        raise SystemExit(f"{path}: (city, gu, dong, industry, franchise) 중복 {len(rows) - len(keys)}개")
    return city, version, rows


COLUMNS = ("city, gu, dong, industry, franchise, score, sites, model_ver, "
           "closure_risk, industry_avg, ratio, grade, reference, live_pop, live_pop_level")


def literal(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    return quote(str(v))


def values(row):
    return "(" + ", ".join(literal(v) for v in row) + ")"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="+", type=Path, help="도시별 area_scores.json")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--chunk", type=int, default=4500)  # SQL Editor 는 약 1MB 넘는 쿼리를 거부한다 (2026-12-08, 새 열 추가 후 9000행 = 1.3MB)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    order, expected = 0, {}
    for path in args.files:
        city, version, rows = load(path)
        expected[city] = len(rows)
        chunks = [rows[i:i + args.chunk] for i in range(0, len(rows), args.chunk)]
        for n, chunk in enumerate(chunks, 1):
            order += 1
            lines = [f"-- {order}번째: {city} {n}/{len(chunks)} ({len(chunk):,}행, {version}). 파일 번호 순서대로 실행",
                     "begin;"]
            if n == 1:
                lines.append(f"delete from dong_prediction_scores where city = {quote(city)};")
            lines.append(f"insert into dong_prediction_scores ({COLUMNS}) values")
            lines.append(",\n".join(values(row) for row in chunk) + ";")
            if n == len(chunks):  # 그 도시 마지막 파일: 행 수 확인
                lines += ["do $$ begin",
                          f"  if (select count(*) from dong_prediction_scores where city = {quote(city)}) <> {len(rows)} then",
                          f"    raise exception '{city} 행 수가 {len(rows)} 이 아님';",
                          "  end if;",
                          "end $$;"]
            lines.append("commit;")
            out = args.out / f"{order}_{'busan' if city == '부산' else 'seoul'}_{n}.sql"
            out.write_text("\n".join(lines) + "\n", encoding="utf-8")
            print(f"{out}  {len(chunk):,}행  {out.stat().st_size / 1e3:.0f}KB")

    check = ["-- 마지막: 도시·프랜차이즈별 행 수 확인",
             "select city, franchise, count(*), min(score), max(score), min(sites) from dong_prediction_scores",
             "group by city, franchise order by city, franchise;",
             f"-- 기대: {', '.join(f'{c} {n:,}행 (개인·프랜차이즈 반씩)' for c, n in expected.items())}"]
    (args.out / f"{order + 1}_check.sql").write_text("\n".join(check) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
