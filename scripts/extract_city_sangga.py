"""전국 상가정보 원본(data/raw/전국상가원본/)에서 한 시도의 분기 CSV를 뽑아 data/raw/에 둔다.

원본 구성: 분기 zip(안에 zip 한 겹 더 있는 것도 있음), 연말 폴더(zip 또는 시도별 CSV). 시도 CSV는 바이트 그대로 복사한다
(부산 파일 `상가(상권)정보_부산_{YYYYMM}.csv`도 이렇게 만든 것과 같다).
출력: data/raw/상가(상권)정보_{시도}_{YYYYMM}.csv. 이미 있으면 건너뛴다
실행: .venv/Scripts/python.exe scripts/extract_city_sangga.py 서울
"""
import io
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
SRC = RAW / "전국상가원본"


def names(z):
    """zip 항목 이름. UTF-8 표시가 없는 항목(2023-06·09 zip)은 cp949로 다시 읽는다."""
    for info in z.infolist():
        n = info.filename
        if not info.flag_bits & 0x800:
            try:
                n = n.encode("cp437").decode("cp949")
            except UnicodeError:
                pass
        yield info, n.split("/")[-1]


def members(path):
    """원본 파일 하나 안의 (CSV 이름, 바이트 읽기 함수)를 낸다. zip 안 zip도 연다."""
    if path.suffix == ".csv":
        yield path.name, path.read_bytes
        return
    z = zipfile.ZipFile(path)
    for info, n in names(z):
        if n.lower().endswith(".csv"):
            yield n, (lambda info=info: z.read(info))
        elif n.lower().endswith(".zip"):
            inner = zipfile.ZipFile(io.BytesIO(z.read(info)))
            for info2, m in names(inner):
                if m.lower().endswith(".csv"):
                    yield m, (lambda info2=info2, inner=inner: inner.read(info2))


def main(city):
    done = []
    for path in sorted(p for p in SRC.rglob("*") if p.suffix in (".zip", ".csv")):
        for name, read in members(path):
            m = re.search(rf"_{city}_(\d{{6}})\.csv$", name)
            if not m:
                continue
            out = RAW / f"상가(상권)정보_{city}_{m.group(1)}.csv"
            if not out.exists():
                out.write_bytes(read())
            done.append(m.group(1))
    print(f"{city} {len(done)}개: {sorted(done)}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "서울")
