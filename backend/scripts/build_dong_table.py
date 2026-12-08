"""부산 행정동/법정동 조회표(backend/data/busan_dongs.json)를 만든다.

원본: data/processed/sangga_labeled_202212_202312.csv (git 추적 중인 2022-12 상가 스냅샷)
  - 행정동별 구, 중심점(점포 좌표 평균), 점포 수
  - 법정동 → 행정동 대응 (예: 전포동 → 전포1동, 전포2동)

실행 (repo 루트 또는 backend/ 어디서든):
    python backend/scripts/build_dong_table.py
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "processed" / "sangga_labeled_202212_202312.csv"
DST = ROOT / "backend" / "data" / "busan_dongs.json"


def main():
    admin = defaultdict(lambda: {"gu": None, "lat_sum": 0.0, "lng_sum": 0.0, "stores": 0})
    legal = defaultdict(set)  # (구, 법정동) → {행정동}

    with SRC.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            gu, adm, leg = row["시군구명"], row["행정동명"], row["법정동명"]
            item = admin[adm]
            item["gu"] = gu
            item["lat_sum"] += float(row["위도"])
            item["lng_sum"] += float(row["경도"])
            item["stores"] += 1
            legal[(gu, leg)].add(adm)

    table = {
        "source": SRC.name,
        "admin_dongs": {
            name: {
                "gu": v["gu"],
                "lat": round(v["lat_sum"] / v["stores"], 6),
                "lng": round(v["lng_sum"] / v["stores"], 6),
                "stores": v["stores"],
            }
            for name, v in sorted(admin.items())
        },
        "legal_dongs": defaultdict(list),
    }
    for (gu, leg), adms in sorted(legal.items()):
        table["legal_dongs"][leg].append({"gu": gu, "admin_dongs": sorted(adms)})

    DST.parent.mkdir(parents=True, exist_ok=True)
    DST.write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"행정동 {len(table['admin_dongs'])}개, 법정동 {len(table['legal_dongs'])}개 → {DST}")


if __name__ == "__main__":
    main()
