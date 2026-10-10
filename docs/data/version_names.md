# 버전 이름 대응표 (2026-10-08 변경)

f까지(A, B, E, F)는 그대로 두고, 그 뒤 버전만 G부터 순서대로 다시 붙였다. 옛 문서(`extra_features.md`, `leakage_checklist.md`, `experiments_A_to_F.md`, 발표 자료)에는 옛 이름이 남아 있다.

| 옛 이름 | 새 이름 | 구성 |
|---|---|---|
| A_base | A_base | 핵심 16개 (기준) |
| B_prev_all | B_prev_all | A + 이전 후보 전부 (40개) |
| E_all | E_all | B + 이동·매출 (57개) |
| F_compact | F_compact | A + 이동·매출 (33개) |
| J_best | **G_best** | F 피처 + 강한 규제, 행정동명 |
| K_index | **H_index** | G + 업종 경기 4개 |
| M_brand | **I_brand** | H + 브랜드·본사 통계 16개 (54개) |
| N_best | **J_best** | 중복·불필요 제거 정리본 (32개). 서비스용 권장 |
| O_robust | **K_robust** | val을 쓰지 않고 고른 피처 (51개) |
| 30피처 | **L_30feat** | 피처 수 30개 최고 조합 (31개) |
| I_ensemble | **M_ensemble** | 9개 버전 평균 |

정리되어 더 이상 만들지 않는 버전(정의는 `make_versions.py`의 `ARCHIVED_VERSIONS`에 보관): G_hourly, H_hourly_rent, L_rent, 15~100피처 버전 17개(30피처 제외). 이 이름들은 새 G_best, H_index, L_30feat과 다르다.

## 2026-10-10 정리

F 이후는 **I_brand, J_best, K_robust, N_allfeat** 4개만 남긴다. G_best(0.656), H_index(0.658), L_30feat(0.670), M_ensemble(0.670)은 더 이상 만들지 않고 폴더·모델 카드를 지웠다 (G, H 정의는 `make_versions.py`의 `ARCHIVED_VERSIONS`에 남김). 남긴 버전의 AUC는 그대로다. 위 표의 옛 이름 대응은 옛 문서를 읽을 때만 쓴다.
