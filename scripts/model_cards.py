"""
버전별 정리 문서(모델 카드)를 만든다. 어떤 피처가 들어갔는지, 시점·누수·결측·서비스 주의사항, 성능을 버전마다 md로 쓴다.
xgboost 필요 (성능을 같은 조건으로 다시 잰다). 실행: python model_cards.py
입력: data/processed/versions/*/features.json, docs/data/feature_groups.json, data/processed/*.parquet
출력: docs/data/models/{버전}.md, docs/data/models/README.md (인덱스와 한눈 비교)
"""
import json
import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import roc_auc_score

from build_dataset import FEATURE_GROUPS, PERCENTILE_BY_YEAR
from make_versions import DEFAULT_PARAMS, HOUSE, OUT_DIR, SIZE_VERSIONS, VERSIONS, VERSION_PARAMS

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs" / "data"
CARD_DIR = DOCS / "models"
SERVING_OK = set(FEATURE_GROUPS["core"]) | {"인허가_영업연수", "인허가_시설면적", "인허가_매칭"}

# 피처 그룹별 설명과 주의사항 (그룹 이름은 build_dataset.FEATURE_GROUPS)
GROUP_INFO = {
    "core": ("핵심", "T 시점 스냅샷·인구·추세 (PRD 7.3).",
             "추세 2개(동점포증감률, 업종점포증감률)는 2023-12 원본 누락 때문에 **연도 안 백분위로 바꿔** 써야 한다. "
             "역이용객수는 12%가 결측(동해선·경전철 역). 서비스 모듈이 계산한다."),
    "house": ("가구", "T 시점(12월) 인구통계.",
             "2020·2021 스플릿에서 전부 결측이라 모델이 **코로나 시기 표시**로 쓴다. 서비스에서는 항상 값이 있다."),
    "license_basic": ("인허가 영업연수·면적", "T 시점 영업 중인 인허가만 매칭. 폐업일자 값은 쓰지 않음.",
                    "**인허가에 매칭된 점포만 값이 있다** (카페·치킨·미용실 62~71%, 편의점 74~76%). 서비스 입력은 영업연수 0, 면적은 입력값/업종 중앙값. "
                    "시설총규모는 인허가 원본의 최신값이라 T 이후 변경이 섞일 수 있다(드묾)."),
    "license_size": ("인허가 규모", "인허가 원본 값.", "다중이용업소(음식점), 의자수·1층(미용업만). 매칭 점포만, 대부분 결측."),
    "anchor_poi": ("앵커·병의원·학원", "T 스냅샷 기반.", "스타벅스는 2024-12에만 원본에 있어 제외(파리바게뜨·투썸·롯데리아). 효과 거의 없음."),
    "floor": ("상가 1층여부", "T 스냅샷 `층정보`.", "40~48% 결측이고 결측 점포의 폐업률이 해마다 방향이 바뀐다."),
    "past_closure": ("과거 폐업(상가정보)", "T-1 -> T 스냅샷만 사용.", "발행 공백 보정은 T+1이 필요해 생략 -> val(2023-12) 값이 약 2배로 부풀려 있어 백분위로 써야 한다. 효과 없음."),
    "spot_history": ("자리 장기 이력", "인허가 T 이전 날짜만.", "반경 10m의 10년·3년 폐업 수. 효과 없음, 일부 버전에서는 오히려 성능이 내려간다."),
    "flow": ("동종 흐름", "인허가 T 이전 날짜만.", "반경 300m 동종 신규허가·폐업신고·순증률. 효과 없음."),
    "land_price": ("공시지가", "**2026 한 장**을 모든 시점에 사용.", "**누수 성격**: T 이후 가격 변동이 섞인다. 효과 없음."),
    "mobility": ("시간대 유동(이동)", "**2022-04~06 3개월 한 장**을 모든 시점에 사용.",
               "T=2020·2021 점포에 미래 정보가 섞인다. 시간대별 비중이 거의 같아 시간대 구분력이 약하다. 동 단위 값."),
    "sales_proxy": ("대략적 매출 조합", "**2023년 평균 한 장**(부산 카드 소비매출)을 모든 시점에 사용.",
                  "T=2020~2022 점포에 미래 정보가 섞인다. 동×업종대분류 값이라 카페와 치킨이 같은 값(음식/주점), 편의점은 유통(마트 등과 섞임)."),
    "hourly_sales": ("시간대 소비매출", "**2023년 평균 한 장**.", "동 단위, 업종 구분 없음. 미래 정보 혼입."),
    "living_pop": ("생활인구(주거·직장·방문)", "**2023년 평균 한 장**.", "오후 방문인구 비중 등 상권성을 보여준다. 동 단위, 미래 정보 혼입."),
    "hourly_combo": ("시간대 조합", "**2023년 평균 한 장**.", "업종별 관련 시간대 유동·매출 조합. 미래 정보 혼입."),
    "rent": ("상권 임대료", "한국부동산원 소규모 상가 임대료, **시점별**(2020Q4~2024Q4, 그 해 4분기).",
           "상권 20곳 단위 값. 상권 중심 좌표는 근사치(역·대략 좌표), 사직야구장·수영역은 2020년에 없음. 일임대료 추정은 면적이 있는 점포만."),
    "industry_index": ("업종 경기", "통계청 서비스업생산지수 **시점별**(T까지의 12개월).",
                     "전국 지수라 값이 (업종, 연도) 20가지뿐 -> **연도 구분 표시처럼 쓰일 수 있다.** 2020 시점은 전년비가 결측."),
    "brand": ("공정위 브랜드 통계", "**전년도 기준** 통계(정보공개서가 다음 해 공개). 시점 문제 없음.",
            "**프랜차이즈 점포만 값이 있다**(전체의 약 28%, 프랜차이즈 판정 점포의 74%). 상호명 접두 일치라 지점명이 앞에 오면 못 잇는다. "
            "창업비용에는 인테리어·임대 보증금이 빠져 있고 연도 간 값이 크게 바뀌는 브랜드가 있다(CU 2023 22,700 -> 2024 72,700천원). "
            "본사_* 5개(업력·브랜드수·계열사수·규모·법인구분)는 효과가 없어 J_best에서는 제외."),
    "suspension": ("인허가 휴업 이력", "T 이전에 시작한 휴업만 사용.", "담배소매업(편의점) 매칭 점포의 1~2%에만 값이 있고 방향이 일관되지 않는다. 효과 없음."),
    "grid": ("500m 격자 통계", "SGIS 격자 인구·가구·사업체·종사자 **시점별**(T 연도).",
             "점포 좌표가 속한 500m 격자 값과 3x3 주변 합. 단독으로는 효과가 없었다 (HISTORY.md §4)."),
    "license_kind": ("인허가 업태", "인허가 원본 값.", "커피숍·일반조리판매·호프/통닭 등 범주형. 매칭 점포만."),
}
FEATURE_GROUP = {f: g for g, fs in FEATURE_GROUPS.items() for f in fs}
FEATURE_GROUP.update({f: "house" for f in HOUSE})

VERSION_NOTE = {
    "A_base": "기준 버전. 핵심 14개 + 구·업종 + 인허가 영업연수·면적. 1인가구비율·세대당인구는 코로나 결측 표시로 쓰여서 뺐다.",
    "B_prev_all": "A에 이전에 추가한 피처 그룹을 전부 넣은 버전. 피처를 많이 넣어도 성능이 오르지 않는다는 것을 보여준다.",
    "E_all": "B에 시간대 유동·매출 조합까지 더한 가장 큰 버전(57개). 4개 버전 중 가장 낮은 성능.",
    "F_compact": "A에 시간대 유동(8)과 매출 조합(9)을 더한 33개 구성. 기본 설정에서는 가장 좋은 구성이었다.",
    "G_hourly": "F에 시간대별 소비매출·생활인구(주거·직장·방문)를 더했다.",
    "H_hourly_rent": "G에 상권 임대료를 더했다 (임대료는 시점별 값으로 다시 만듦).",
    "G_best": "F 피처 + **강한 규제 설정**. 규제를 세게 걸면 모든 구성이 좋아진다는 실험(feature_selection.md)에서 나온 최고 조합.",
    "H_index": "G_best + 업종 경기(통계청 서비스업생산지수, 시점별).",
    "L_rent": "H_index + 시점별 상권 임대료.",
    "I_brand": "F 피처(이동·매출) + 업종 경기 4개 + 공정위 브랜드 통계(점수·폐점률·평균매출·창업비용·부산 점포 수) + 가맹본부 정보. **성능이 가장 크게 오른 버전.**",
    "J_best": "I_brand에서 중복(상관 0.97 이상)과 효과 없는 그룹(이동·매출 조합·본사 정보)을 빼고 업종 경기·브랜드만 남긴 정리본. "
              "피처 31개로 I_brand(53개)와 같은 성능.",
}


def note(version):
    if version == "N_allfeat":
        return ("비교용 전체 피처 버전. 만들어 둔 후보 피처를 전부 넣었다 (정적 피처, 지역 단위 피처, 효과 없던 피처 포함). 피처가 많을수록 과적합 차이가 커지는지 확인하는 용도이고 서비스에는 쓰지 않는다.")
    if version == "K_robust":
        return ("과적합 점검 버전. 검증 연도(val)를 쓰지 않고 학습 연도 안의 시간 순서 폴드로만 피처를 골랐다 (상관 0.90 이상 제거, 후진 제거, 정적 피처 제외). "
                "val 점수가 선택에 쓰이지 않아 낙관이 없는 값이다.")
    if version in SIZE_VERSIONS:
        n = len(VERSIONS[version])
        return (f"피처 수를 {n}개로 정했을 때의 최고 조합 (`select_by_size.py`). 중복 제거 후 후보 101개에서 후진 제거·전진 선택 중 "
                f"2개 폴드 평균 AUC가 높은 쪽. 조합 선택에 val이 쓰였으므로 val 성능은 약간 낙관적이다.")
    return VERSION_NOTE[version]


def load(split):
    d = pd.read_parquet(ROOT / "data" / "processed" / f"{split}.parquet")
    for c in PERCENTILE_BY_YEAR:
        d[c] = d[c].rank(pct=True)
    return d


def prd_metrics(feats, version, tr, va):
    p = {**DEFAULT_PARAMS, **VERSION_PARAMS.get(version, {})}
    preds = []
    for seed in (0, 1, 2):
        m = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=seed, **p)
        m.fit(tr[feats], 1 - tr["survived"])
        preds.append(m.predict_proba(va[feats])[:, 1])
    pr = np.mean(preds, axis=0)
    y = 1 - va["survived"].to_numpy()
    mk = (va["인허가_매칭"] == 1).to_numpy()
    ind = va["업종"].astype(str).to_numpy()
    names = ("카페", "치킨", "미용실", "편의점")
    per = {i: roc_auc_score(y[ind == i], pr[ind == i]) for i in names}  # 전체 점포로 평가 (PRD 지표 기준, 인허가 미연결 점포 포함)
    per_m = {i: roc_auc_score(y[mk & (ind == i)], pr[mk & (ind == i)]) for i in names}  # 인허가 연결 점포만 평가 (서비스 기준)
    within = float(np.average([per_m[i] for i in names], weights=[(mk & (ind == i)).sum() for i in names]))
    return roc_auc_score(y, pr), roc_auc_score(y[mk], pr[mk]), per, per_m, within


def parse_table(path):
    out = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\|\s*(\w+)\s*\|\s*[^|]+\|\s*([0-9.]+)\s*\|", line)
            if m:
                out[m.group(1)] = float(m.group(2))
    return out


def main():
    CARD_DIR.mkdir(parents=True, exist_ok=True)
    splits = ["train_2020", "train_2021", "train"]
    tr = pd.concat([load(s) for s in splits], ignore_index=True)
    va = load("val")
    allf = list(dict.fromkeys(f for fs in VERSIONS.values() for f in fs))
    for c in ["업종", "구", "인허가_업태", "행정동명", "인허가_위생업태", "인허가_영업장주변"]:
        cats = sorted(set(tr[c].dropna().astype(str)) | set(va[c].dropna().astype(str)))
        for d in (tr, va):
            d[c] = pd.Categorical(d[c].astype(str).where(d[c].notna()), categories=cats)
    missing_rate = va[allf].isna().mean()
    matched_cmp = parse_table(DOCS / "version_comparison.md")
    allyears_cmp = parse_table(DOCS / "version_comparison_all_years.md")

    rows = []
    for version, feats in VERSIONS.items():
        spec = json.loads((OUT_DIR / version / "features.json").read_text(encoding="utf-8"))
        all_auc, matched_auc, per, per_m, within = prd_metrics(feats, version, tr, va)
        by_group = {}
        for f in feats:
            by_group.setdefault(FEATURE_GROUP.get(f, "core"), []).append(f)
        params = spec["xgb_params"]
        pct = [f for f in PERCENTILE_BY_YEAR if f in feats]
        not_served = [f for f in feats if f not in SERVING_OK]
        high_missing = [(f, missing_rate[f]) for f in feats if missing_rate[f] >= 0.4]
        leak_groups = [g for g in by_group if g in ("land_price", "mobility", "sales_proxy", "hourly_sales", "living_pop", "hourly_combo")]
        lines = [f"# 모델 버전 `{version}`", "", note(version), "",
                 "## 한눈에", "",
                 "| 항목 | 값 |", "|---|---|",
                 f"| 피처 수 | {len(feats)}개 |",
                 f"| val AUC (전체 점포로 학습, 전체 점포 평가: PRD 지표) | **{all_auc:.3f}** |",
                 f"| 〃 인허가 매칭 점포만 평가 | {matched_auc:.3f} |",
                 f"| 업종별 AUC, **전체 점포 평가** (PRD 지표 기준, 미연결 점포 포함이라 부풀려짐) | " + " / ".join(f"{k} {v:.3f}" for k, v in per.items()) + " |",
                 f"| 업종별 AUC, **인허가 매칭 점포만 평가** (서비스 기준) | " + " / ".join(f"{k} {v:.3f}" for k, v in per_m.items()) + f" (가중평균 {within:.3f}) |",
                 f"| val AUC (매칭 점포만 학습·평가, `version_comparison.md`) | {matched_cmp.get(version, float('nan')):.3f} |",
                 f"| 〃 전체 연도 학습(참고, 학습 데이터 점수라 부풀려짐) | {allyears_cmp.get(version, float('nan')):.3f} |",
                 f"| 모델 | XGBoost depth {params['max_depth']}, lr {params['learning_rate']}, {params['n_estimators']}개, "
                 f"colsample {params['colsample_bytree']}, subsample {params['subsample']}, min_child_weight {params.get('min_child_weight', 1)}, 시드 3개 평균 |",
                 "| 학습 / 검증 | 학습 2020~2022 관측, 검증 2023 관측 (테스트 2024는 쓰지 않음) |",
                 "| 라벨 | `survived` (1 = 1년 뒤에도 영업, 0 = 폐업) |", "",
                 "## 들어간 피처", ""]
        for g, fs in by_group.items():
            label = GROUP_INFO[g][0] if g in GROUP_INFO else g
            lines += [f"### {label} ({len(fs)}개)", ", ".join(f"`{f}`" for f in fs), ""]
        lines += ["## 주의사항", ""]
        lines += ["### 학습 전에 반드시 할 것",
                  f"- 연도 안 백분위로 바꿀 컬럼 {len(pct)}개: " + (", ".join(f"`{f}`" for f in pct) if pct else "없음") +
                  " (스플릿 안에서 `rank(pct=True)`)",
                  "- 범주형: " + ", ".join(f"`{c}`" for c in spec["categorical"]),
                  "- 결측은 채우지 않고 NaN으로 둔다 (XGBoost가 처리).",
                  "- 학습에 쓰면 안 되는 컬럼: `상가업소번호, 상호명, 지점명, 행정동명, 도로명주소, 경도, 위도, 최근접역명, 라벨보정, 인허가_관리번호, 신규개업, 관측시점, 생존판정시점, 인허가_매칭`(필터용). "
                  "특히 `라벨보정`은 누수다.", ""]
        lines += ["### 피처 그룹별 주의"]
        for g in by_group:
            if g in GROUP_INFO:
                label, rule, caution = GROUP_INFO[g]
                lines += [f"- **{label}**: {rule} {caution}"]
        lines += [""]
        if leak_groups:
            lines += ["### 시점(누수) 경고", "- 이 버전에는 **2022~2026년 값 한 장을 모든 시점에 쓰는 정적 피처**가 있다: "
                      + ", ".join(GROUP_INFO[g][0] for g in leak_groups) +
                      ". 2020~2022 학습 점포에는 미래 정보가 섞여 성능이 낙관적일 수 있고, 서비스(현재 값)에서는 문제가 없다.", ""]
        else:
            lines += ["### 시점(누수) 경고", "- 정적 한 장짜리 피처는 없다. 모든 피처가 시점 T 이전 정보 또는 시점별 값이다 "
                      "(업종 경기·임대료·브랜드 통계는 시점별 값, 단 업종 경기는 연도 구분 표시로 쓰일 위험이 있다).", ""]
        if high_missing:
            lines += ["### 결측이 많은 피처 (val 기준 40% 이상)",
                      ", ".join(f"`{f}` {r:.0%}" for f, r in high_missing), ""]
        lines += ["### 서비스에서 쓸 때",
                  f"- `scripts/serving_features.py`가 지금 계산하는 피처: 핵심 16개 + 인허가 영업연수·면적. 이 버전의 피처 중 **아직 서비스에서 계산하지 못하는 것 {len(not_served)}개**."]
        if not_served:
            lines += ["  " + ", ".join(f"`{f}`" for f in not_served)]
        lines += ["- 서비스 입력은 새로 열 가게라서 `인허가_영업연수 = 0`, `인허가_시설면적`은 입력값 또는 업종 중앙값으로 넣는다.",
                  "- 브랜드 계열 피처는 프랜차이즈 점포만 값이 있다. 개인 점포를 묻는 질문에서는 모두 결측이 된다.",
                  "- 동 단위 점수는 모델 설정에 민감해 버전 간 순위 일치도가 낮다(`version_comparison.md`). 숫자보다 등급으로 보여주는 것을 권장한다.", "",
                  "## 파일", "",
                  f"- 학습용 parquet: `data/processed/versions/{version}/{{train_2020,train_2021,train,val,test}}.parquet`, `features.json`",
                  f"- 학습된 모델: `data/processed/versions/{version}/models/xgb_s{{0,1,2}}.json` (2020~2022 학습), `models_all_years/` (2020~2024 관측 전체 학습, 서비스용)", ""]
        (CARD_DIR / f"{version}.md").write_text("\n".join(lines), encoding="utf-8")
        rows.append((version, len(feats), all_auc, matched_auc, per, per_m, within))
        print(f"{version}: {len(feats)}개, 전체 {all_auc:.3f}, 매칭 {matched_auc:.3f}", flush=True)

    idx = ["# 모델 버전 정리", "",
           "버전마다 피처 구성, 주의사항, 성능을 `{버전}.md`에 정리했다. 학습은 **전체 점포**(인허가 미연결 포함, 2020~2022 관측), 평가는 val(2023 관측)이다. 테스트셋은 쓰지 않았다.", "",
           "- **서비스 기준 = 인허가 매칭 점포만 평가**한 값. 서비스는 인허가 연결 점포만 다룬다.",
           "- **전체 점포 평가 = PRD 지표**. 인허가 미연결 점포(폐업률 17.7%, 연결 점포 7.6%)를 가려내는 몫이 섞여 AUC가 약 0.03 높다. 서비스 성능이 아니다.",
           "- 같은 버전이 `version_comparison.md`(매칭 점포만 학습)와 값이 조금 다른 것은 설정이 아니라 **학습 모집단** 차이다.",
           "- 신뢰구간은 약 ±0.017이라 그보다 작은 버전 차이는 구분되지 않는다 (`HISTORY.md` §6).", "",
           "## 1. 버전별 성능", "",
           "| 버전 | 피처 수 | val AUC (전체 점포, PRD 지표) | val AUC (매칭 점포, **서비스 기준**) | 업종 안 가중평균 (매칭) | 한 줄 설명 |",
           "|---|---:|---:|---:|---:|---|"]
    for v, n, a, m, per, per_m, within in rows:
        idx.append(f"| [{v}]({v}.md) | {n} | {a:.3f} | {m:.3f} | {within:.3f} | {note(v)[:60]}... |")
    idx += ["", "## 2. 업종별 AUC: 평가 모집단에 따라 다르다", "",
            "| 버전 | 카페 (전체) | 치킨 (전체) | 미용실 (전체) | 편의점 (전체) | 카페 (**매칭**) | 치킨 (**매칭**) | 미용실 (**매칭**) | 편의점 (**매칭**) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for v, n, a, m, per, per_m, within in rows:
        idx.append(f"| {v} | {per['카페']:.3f} | {per['치킨']:.3f} | {per['미용실']:.3f} | {per['편의점']:.3f} | "
                   f"**{per_m['카페']:.3f}** | **{per_m['치킨']:.3f}** | **{per_m['미용실']:.3f}** | **{per_m['편의점']:.3f}** |")
    idx += ["", "(전체) 열은 인허가 미연결 점포를 포함해 부풀려진 값이다. 서비스 성능으로는 (매칭) 열을 쓴다.",
            "더 이른 판의 표는 업종별 열이 전체 점포 기준인데도 표 머리말이 \"매칭 점포\"로 읽혀 오해하기 쉬웠다 (2026-10-14 수정)."]
    idx += ["", "공통 주의: 점수는 숫자보다 등급으로 보여주고, 정적 한 장짜리 피처(공시지가·이동·시간 매출·생활인구)가 있는 버전은 과거 시점 성능이 낙관적이다."]
    (CARD_DIR / "README.md").write_text("\n".join(idx) + "\n", encoding="utf-8")
    print("-> docs/data/models/")


if __name__ == "__main__":
    main()
