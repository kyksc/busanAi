"""점포 지정 모드의 점수 기준표: 2024-12 관측의 인허가 연결 점포(학습 때와 같은 변환)를 서비스 모델로 예측한 폐업 확률 분포.
업종별 정렬 리스트 -> store_ref.json. 서비스 모델(models_all_years)이 이 점포들을 학습에 썼으므로 분포가 약간 좁게 나온다 (참고용 기준).
먼저 build_model_ref.py를 실행한다 (model_ref.json 필요)."""
import json

import predictor as p
from build_model_ref import model_frame


def main():
    spec = p._state()["spec"]
    d = model_frame("test", spec)
    risk = p.predict_risk(d[spec["features"]])
    ref = {ind: sorted(float(r) for r in risk[(d["업종"].astype(str) == ind).values]) for ind in p.INDUSTRIES}
    p.STORE_REF_PATH.write_text(json.dumps(ref), encoding="utf-8")
    print({k: len(v) for k, v in ref.items()})


if __name__ == "__main__":
    main()
