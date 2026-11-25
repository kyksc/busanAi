"""fetch_license_api.py로 받은 인허가 API 파일(영문 필드)을 부산 LOCALDATA 파일과 같은 열 이름·순서·인코딩으로 바꾼다.

38업종 파이프라인(license_features.py 등)은 data/raw/license/{분야}_{업종}.csv 를 CP949로 읽고
좌표정보(X)·인허가일자·폐업일자·시설총규모·소재지면적·의자수·사용시작지상층·업태구분명·휴업시작일자 같은 한글 열을 쓴다.
대응표는 2026-11-06 부산을 같은 API로 일부 받아 부산 LOCALDATA 파일과 관리번호로 맞춰 값이 같은 열을 찾고,
값이 전부 0·빈칸이라 애매한 열(여성/남성종사자수, 위생업태명, 의료기관종별명, 안경업 기기 수 등)은 필드 이름 뜻으로 정했다.
날짜(YYYY-MM-DD)·좌표(EPSG:5174)·코드 값 형식은 두 원천이 같아 값은 그대로 둔다.

입력: data/raw/license_{시도 영문}/{분야}_{업종}.csv (API 응답 그대로, utf-8-sig), data/raw/license/{같은 이름}.csv (열 순서 기준)
출력: data/raw/license_{시도}/{분야}_{업종}.csv (CP949. 부산 파일 열 순서, 부산에 없는 필드는 영문 이름 그대로 뒤에 붙임)
실행: .venv/Scripts/python.exe scripts/convert_license_api.py 서울
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
SUFFIX = {"서울": "seoul", "부산": "busan"}

COLS = {
    # 공통
    "OPN_ATMY_GRP_CD": "개방자치단체코드", "MNG_NO": "관리번호", "LCPMT_YMD": "인허가일자", "LCPMT_RTRCN_YMD": "인허가취소일자",
    "SALS_STTS_CD": "영업상태코드", "SALS_STTS_NM": "영업상태명", "DTL_SALS_STTS_CD": "상세영업상태코드",
    "DTL_SALS_STTS_NM": "상세영업상태명", "CLSBIZ_YMD": "폐업일자", "TCBIZ_BGNG_YMD": "휴업시작일자", "TCBIZ_END_YMD": "휴업종료일자",
    "TELNO": "전화번호", "LCTN_AREA": "소재지면적", "LCTN_ZIP": "소재지우편번호", "LOTNO_ADDR": "지번주소",
    "ROAD_NM_ADDR": "도로명주소", "ROAD_NM_ZIP": "도로명우편번호", "BPLC_NM": "사업장명", "LAST_MDFCN_PNT": "최종수정시점",
    "DAT_UPDT_SE": "데이터갱신구분", "DAT_UPDT_PNT": "데이터갱신시점", "BZSTAT_SE_NM": "업태구분명",
    "CRD_INFO_X": "좌표정보(X)", "CRD_INFO_Y": "좌표정보(Y)",
    # 식품
    "SNTTN_BZSTAT_NM": "위생업태명", "ML_PRCTR_CNT": "남성종사자수", "FML_PRCTR_CNT": "여성종사자수",
    "BIZPLC_SURRND_SE_NM": "영업장주변구분명", "GRD_SE_NM": "등급구분명", "WTRSPPL_FCLT_SE_NM": "급수시설구분명",
    "HDOFC_EMP_CNT": "본사직원수", "FCTRY_OFJB_EMP_CNT": "공장사무직직원수", "FCTRY_SLSPOS_EMP_CNT": "공장판매직직원수",
    "FCTRY_PRODWK_EMP_CNT": "공장생산직직원수", "BLDG_PSN_SE_NM": "건물소유구분명", "GRNAMT": "보증액", "MRNT_AMOUNT": "월세액",
    "MLT_UTZTN_BSNSSP_YN": "다중이용업소여부", "FCLT_TOTAL_SCL": "시설총규모", "TRDTN_BSNSSP_DSGN_NO": "전통업소지정번호",
    "TRDTN_BSNSSP_PRINC_FD": "전통업소주된음식", "HPG": "홈페이지",
    # 미용·목욕·숙박
    "BLDG_GRND_FLR_CNT": "건물지상층수", "BLDG_UDGD_FLR_CNT": "건물지하층수", "USE_BGNG_GRND_FLR": "사용시작지상층",
    "USE_BGNG_UDGD_FLR": "사용시작지하층", "USE_ED_GRND_FLR": "사용끝지상층", "USE_ED_UDGD_FLR": "사용끝지하층",
    "CHAI_CNT": "의자수", "BED_CNT": "침대수", "CNDNAL_PRMSN_BGNG_YMD": "조건부허가시작일자",
    "CNDNAL_PRMSN_DCLR_RSN": "조건부허가신고사유", "CNDNAL_PRMSN_END_YMD": "조건부허가종료일자", "BTHRM_CNT": "욕실수",
    "SWEATRM_YN": "발한실여부", "WSRM_CNT": "양실수", "KSRM_CNT": "한실수",
    # 담배·약국
    "DSGN_YMD": "지정일자", "CVLCPT_KND_NM": "민원종류명", "PMCY_SALS_AREA": "약국영업면적",
    # 의원·병원
    "MDLCR_INST_BTP_NM": "의료기관종별명", "GFA": "총면적", "HCWKR_CNT": "의료인수", "HSPTLZRM_CNT": "입원실수",
    "SCKBD_CNT": "병상수", "MDEXM_SBJCT_CN": "진료과목내용", "MDEXM_SBJCT_CN_NM": "진료과목내용명", "MNATH": "관리주체",
    # 안경업
    "HTR_CNT": "가열기수", "PPL_DSTNC_MEINS_CNT": "동공거리측정기수", "LNS_CTTMCHN_CNT": "렌즈절단기수", "EYCHRT_CNT": "시력표수",
    "GLSSS_WASHMCHN_CNT": "안경세척기수", "VRTX_RFRCTMTR_CNT": "정점굴절계기수", "DSPNS_POLMCHN_CNT": "조제용연마기수",
    "MSRMT_CHAI_CNT": "측정의자수", "SMPLLNS_CNT": "표본렌즈수",
    # 의료기기
    "TOTAL_SCL": "총규모",
    # 당구장·체력단련장
    "BDST_BICOU": "건축물동수", "BDST_TFA": "건축물연면적", "PBP_SE_NM": "공사립구분명", "CULTR_SPTS_TPBIZ_NM": "문화체육업종명",
    "CORP_NM": "법인명", "INSRNC_JOIN_YN_CD": "보험가입여부코드", "LDER_CNT": "지도자수", "MBR_RCRT_TOTAL_PERNE": "회원모집총인원",
    "OFC_AREA": "사무실면적", "CHARM_AREA": "탈의실면적", "LNGE_AREA": "휴게실면적",
    # 노래연습장·PC방
    "BLDG_USG_NM": "건물용도명", "EXS_GAMBIZ_ADDT_TPBIZ_NM": "기존게임업외업종명", "KAROOM_RM_CNT": "노래방실수",
    "CULTR_BZMN_SE_NM": "문화사업자구분명", "SNDPRF_FCLT_YN": "방음시설여부", "VIDEO_PLYR_NM": "비디오재생기명",
    "EMSTC_YN": "비상계단여부", "EMEXIT_YN": "비상구여부", "FRFGT_FCLT_YN": "소방시설여부", "FCAR": "시설면적",
    "SOND_FCLT_YN": "음향시설여부", "AUTO_VNTLTN_YN": "자동환기여부", "PVSN_VG_NM": "제공게임물명",
    "FBCTN_HNDL_ITEM_CN": "제작취급품목내용", "LTG_FCLT_EN": "조명시설유무", "LTG_FCLT_ILLMNT": "조명시설조도",
    "SURRND_ENVRNMNT_NM": "주변환경명", "GRND_NOFL": "지상층수", "RGN_SE_NM": "지역구분명", "UDGD_NOFL": "지하층수",
    "JVNILE_RM_CNT": "청소년실수", "JVNILE_RM_YN": "청소년실여부", "TOTAL_GMCON_CNT": "총게임기수", "TOTAL_NOFL": "총층수",
    "PASSG_WIDTH": "통로너비", "SPCL_LTG_YN": "특수조명여부", "CVNFCL_YN": "편의시설여부", "ETC_DSCTN_2": "기타내역2",
}
# 부산 파일에는 있는데 API에 같은 필드가 없을 때 값을 가져올 열 (병원은 API에 소재지면적이 없고, 부산에서는 총면적과 값이 같다)
FILL = {"소재지면적": "총면적"}


def main(city):
    src_dir, out_dir = RAW / f"license_{SUFFIX[city]}", RAW / f"license_{city}"
    out_dir.mkdir(exist_ok=True)
    for name in json.loads((RAW / "_license_api_urls.json").read_text(encoding="utf-8")):
        if not (src_dir / f"{name}.csv").exists():
            print(f"{name}: 아직 안 받음, 건너뜀", flush=True)
            continue
        d = pd.read_csv(src_dir / f"{name}.csv", dtype=str, encoding="utf-8-sig", keep_default_na=False, low_memory=False)
        d = d.rename(columns=COLS)
        busan = list(pd.read_csv(RAW / "license" / f"{name}.csv", encoding="cp949", nrows=0).columns)
        for col, src in FILL.items():
            if col in busan and col not in d and src in d:
                d[col] = d[src]
        missing = [c for c in busan if c not in d]
        extra = [c for c in d if c not in busan]
        for c in missing:
            d[c] = ""
        d = d[busan + extra]
        d.to_csv(out_dir / f"{name}.csv", index=False, encoding="cp949", errors="replace")
        closed = (d["영업상태명"] == "폐업").mean()
        print(f"{name}: {len(d):,}행, 폐업 {closed:.1%} | 부산에만 있는 열 {missing} | API에만 있는 열 {extra}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "서울")
