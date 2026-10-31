"""점수 기준표 만들기: 부산 모든 동 x 4업종의 폐업 확률 중앙값 (브랜드 없음, 개인 가게). 20분쯤 걸린다.
실행: python build_service_ref.py  -> backend/service_ref.json
"""
import json
import time

import predictor as p


def main():
    fb = p._state()["fb"]
    admin = sorted({(g, hd) for g, hd in fb.dong_of})  # (구, 행정동명). 법정동이 아니라 행정동 단위 기준표
    ref = {ind: {} for ind in p.INDUSTRIES}
    t0 = time.time()
    for n, (gu, dong) in enumerate(admin, 1):
        for ind in p.INDUSTRIES:
            try:
                _, _, risk = p.risk_of_dong(ind, dong, gu=gu)
            except Exception as e:
                print("건너뜀", gu, dong, ind, e)
                continue
            ref[ind][f"{gu} {dong}"] = float(sorted(risk)[len(risk) // 2])
        if n % 20 == 0:
            print(f"{n}/{len(admin)} 행정동 ({time.time() - t0:.0f}초)", flush=True)
    p.REF_PATH.write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    print({k: len(v) for k, v in ref.items()})


if __name__ == "__main__":
    main()
