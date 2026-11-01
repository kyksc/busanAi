"""
부산 인허가 원본 전체(data/raw/license/*.csv, 195종)의 카탈로그를 만든다.
새 업종·피처에 쓸 인허가 파일을 고를 때 이 문서를 먼저 본다.

원본: https://file.localdata.go.kr (행정안전부 지방행정 인허가, 부산광역시 전체 업종)
      파일명 = "{분야}_{업종}.csv", CP949(일부 UTF-8), 폐업 업소 포함 전체 이력
출력: docs/data/license_catalog.md
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
LICENSE_DIR = ROOT / "data" / "raw" / "license"
OUT_PATH = ROOT / "docs" / "data" / "license_catalog.md"

# 프로젝트에서 쓰는/쓸 만한 파일과 용도. 새로 쓰기 시작하면 여기에 추가한다.
USAGE = {
    "식품_휴게음식점": "카페·치킨 매칭 (`license_features.py`). 업태에 커피숍·패스트푸드·편의점 포함",
    "식품_일반음식점": "카페·치킨 매칭 (`license_features.py`). 업태에 호프/통닭·통닭(치킨)·경양식 포함",
    "생활_미용업": "미용실 매칭 (`license_features.py`). 의자수·사용층 컬럼 있음",
    "기타_담배소매업": "편의점 매칭 (`license_features.py`, 매칭률 74~76%). 면적 없음",
    "식품_제과점영업": "베이커리 카페 후보",
    "건강_의원": "주변 인프라(병의원) 후보 — 상가정보 기반 병의원수는 효과 없었음",
    "건강_병원": "주변 인프라(병의원) 후보",
    "건강_약국": "주변 인프라 후보",
}


def read(path):
    for enc in ("cp949", "utf-8-sig"):
        try:
            return pd.read_csv(path, dtype=str, encoding=enc, low_memory=False), enc
        except UnicodeDecodeError:
            continue
    raise ValueError(f"인코딩 판별 실패: {path.name}")


def summarize(path):
    d, enc = read(path)
    status = d.get("영업상태명", pd.Series(dtype=str))
    opened = pd.to_datetime(d.get("인허가일자"), errors="coerce") if "인허가일자" in d else pd.Series(dtype="datetime64[ns]")
    has_xy = d["좌표정보(X)"].fillna("").str.strip().ne("").mean() if "좌표정보(X)" in d else 0.0
    area_col = next((c for c in ("시설총규모", "소재지면적") if c in d), None)
    has_area = pd.to_numeric(d[area_col], errors="coerce").gt(0).mean() if area_col else 0.0
    return {
        "분야": path.stem.split("_", 1)[0],
        "파일": path.stem,
        "행": len(d),
        "영업": int(status.str.contains("영업|정상", na=False).sum()),
        "폐업": int((status == "폐업").sum()),
        "인허가일자": f"{opened.min():%Y}~{opened.max():%Y}" if opened.notna().any() else "",
        "좌표": f"{has_xy:.0%}",
        "면적": f"{has_area:.0%}" if area_col else "",
        "인코딩": enc,
        "컬럼수": d.shape[1],
    }


def main():
    rows = [summarize(p) for p in sorted(LICENSE_DIR.glob("*.csv"))]
    df = pd.DataFrame(rows).sort_values(["분야", "행"], ascending=[True, False])
    lines = [
        "# 부산 인허가 데이터 카탈로그",
        "",
        f"`scripts/license_catalog.py`로 생성. 원본 `data/raw/license/` ({len(df)}종, git 미추적).",
        "출처 https://file.localdata.go.kr — 행정안전부 지방행정 인허가, 부산광역시, 폐업 업소 포함 전체 이력.",
        "",
        "- 좌표: `좌표정보(X)`,`(Y)` = EPSG:5174 (중부원점 TM, Bessel). 비율은 좌표가 채워진 행 비율",
        "- 면적: `시설총규모`(식품) 또는 `소재지면적`(그 외)이 0보다 큰 행 비율",
        "- 공통 컬럼: 관리번호, 인허가일자, 영업상태명, 폐업일자, 사업장명, 도로명주소, 지번주소, 좌표정보(X/Y)",
        "",
        "## 1. 프로젝트에서 쓰는/쓸 만한 파일",
        "",
        "| 파일 | 행 | 영업 | 폐업 | 인허가일자 | 좌표 | 면적 | 용도 |",
        "|---|---:|---:|---:|---|---:|---:|---|",
    ]
    for name, usage in USAGE.items():
        r = df[df.파일 == name]
        if r.empty:
            lines.append(f"| {name} | (파일 없음) | | | | | | {usage} |")
            continue
        r = r.iloc[0]
        lines.append(f"| {name} | {r.행:,} | {r.영업:,} | {r.폐업:,} | {r.인허가일자} | {r.좌표} | {r.면적} | {usage} |")
    lines += ["", "## 2. 전체 목록 (분야별, 행 수 순)", "",
              "| 분야 | 파일 | 행 | 영업 | 폐업 | 인허가일자 | 좌표 | 면적 | 인코딩 |",
              "|---|---|---:|---:|---:|---|---:|---:|---|"]
    for r in df.itertuples():
        lines.append(f"| {r.분야} | {r.파일} | {r.행:,} | {r.영업:,} | {r.폐업:,} | {r.인허가일자} | {r.좌표} | {r.면적} | {r.인코딩} |")
    OUT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(df)}종 -> {OUT_PATH}")
    print(df[df.파일.isin(USAGE)].to_string(index=False))


if __name__ == "__main__":
    main()
