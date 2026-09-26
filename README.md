# 부산 상권분석 AI

부산에서 창업하려는 자영업자가 자연어로 입지를 물으면,
**입지별 생존 확률을 예측하고 그 근거를 설명하는** 대화형 상권분석 서비스.

> 판단은 XGBoost, 말하기는 Gemini.

상세 기획은 `prd.md` 참고. (과목: 인공지능 / 팀 4명 / 10주)

---

## 디렉터리 구조 (PRD 7.5)

```
data/raw/         원본 공공데이터. 수정 금지. (git 추적 안 함)
data/interim/     부산 필터링·인코딩 정리 중간본. (git 추적 안 함)
data/processed/   최종 학습셋. (git 추적 안 함 — 아래 예외 1건)
model/            xgb_survival.pkl (추적 안 함), features.json (추적함)
backend/          FastAPI
frontend/         React + Vite
notebooks/        실험용. 머지 충돌 방지를 위해 1인 1파일
scripts/          데이터 파이프라인 스크립트
```

### 데이터 취급 규칙

- **대용량 파일은 git에 넣지 않는다.** 팀 공유는 외부 스토리지로.
  재현성은 데이터가 아니라 `scripts/`로 보장한다.
- 예외: `data/processed/sangga_labeled_202212_202312.csv`
  (2022-12 / 2023-12 스냅샷 대조로 만든 생존·폐업 라벨셋.
  이미 이력에 있고 고정 산출물이라 추적을 유지한다.)
- `.env`는 절대 커밋하지 않는다. `.env.example`만 올린다.
- `notebooks/*.ipynb`는 JSON이라 머지 충돌 복구가 어렵다.
  파일명에 담당자를 넣어 1인 1파일로 쓴다. (예: `03_model_홍길동.ipynb`)

### 데이터 파이프라인

`data/raw/`에 필요한 원본(모두 data.go.kr, 각 스크립트 docstring에 파일명 명시):
상가(상권)정보 부산 2020-12 ~ 2025-12, 주민등록 성별연령별 인구·세대원수별 세대수(2022~2024 12월),
도시철도역사정보 표준데이터, 부산교통공사 역별 수송실적(2022~2024).

```
pip install -r requirements.txt
cd scripts
python build_labels.py         # 생존/폐업 라벨 (학습·검증·테스트 3쌍)
python filter_industries.py    # 4업종 필터
python spatial_features.py     # 반경 300m 경쟁 피처
python franchise_features.py   # 프랜차이즈 여부 + 수작업 검수 샘플
python trend_features.py       # 동/업종 점포 증감률 (T-1 -> T)
python population_features.py  # 인구 피처 5종
python access_features.py      # 최근접역거리·역이용객수·대로변여부
python build_dataset.py        # data/processed/{train,val,test}.parquet
```

---

## 브랜치 전략

```
master   ── 안정본. 마일스톤(4주차/7주차/9주차)에만 머지
develop  ── 통합·오류 검사 자리. 주 1회 통합
  └─ data/*, model/*, api/*, web/*   ── 역할별 작업 브랜치
```

| 브랜치 접두사 | 역할 | 소유 디렉터리 |
|---|---|---|
| `data/` | A. 데이터·라벨 | `data/`, `scripts/` |
| `model/` | B. 모델 | `model/`, `notebooks/` |
| `api/` | C. 백엔드·LLM | `backend/` |
| `web/` | D. 프론트 | `frontend/` |

- 작업 브랜치는 **`develop`에서** 딴다. `master`에서 따지 않는다.
- 머지 방향은 `작업 → develop → master`. 역류·건너뛰기 금지.
- `master` 직접 push 금지. PR + 리뷰 1명.
- 남의 디렉터리를 고쳐야 하면 PR을 따로 내고 소유자를 리뷰어로 지정한다.

### 참고 브랜치

- `original_resault` — 초기 Next.js 프로토타입(Kakao 지도, 상가/SGIS API 연동).
  스택이 달라 본 프로젝트에서는 쓰지 않지만, 화면 구성과 공공 API 연동 방식은 참고할 만하다.
