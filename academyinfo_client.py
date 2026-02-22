"""
academyinfo_client.py — 대학알리미 OpenAPI Python 클라이언트
버전: v2  2026-02-21

사용 예:
    from academyinfo_client import AcademyInfoClient
    client = AcademyInfoClient(api_key="YOUR_KEY", university_code="1234567")

    # 전임교원 현황
    data = client.get_faculty_status(university_code="1234567", year=2024)

공개 API:
    - 한국대학교육협의회 (KCUE) 대학알리미 OpenAPI
    - 승인 URL: https://www.academyinfo.go.kr/openapi
    - 인증: API 키 (자동승인)
"""

import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlencode
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError

logger = logging.getLogger(__name__)

# ── API 기본 설정 ──────────────────────────────────────────────────
BASE_URL     = "https://www.academyinfo.go.kr/openapi/openapi.do"
TIMEOUT      = 30        # 초
MAX_RETRIES  = 3
RETRY_DELAY  = 2.0       # 초 (지수 백오프)
PAGE_SIZE    = 1000      # 최대 행수

# ── API 엔드포인트 패키지 정의 ────────────────────────────────────
# (disclosure_no, method_name, func_code, description)
ENDPOINTS = [
    # ── 교원·연구 ──────────────────────────────────────────────
    ("6-가",     "get_faculty_status",          "BB0101", "전임교원 현황"),
    ("6-나",     "get_faculty_student_ratio",   "BB0102", "전임교원 1인당 학생 수"),
    ("7-가",     "get_research_results",        "BB0201", "연구 실적"),
    ("12-가",    "get_research_fund",           "BB0301", "교외 연구비"),
    ("12-나-2",  "get_lecture_ratio",           "BB0302", "전임교원 강의담당 비율"),
    # ── 재정 ──────────────────────────────────────────────────
    ("8",        "get_budget_settlement",       "BB0401", "예결산 내역"),
    ("9-나",     "get_edu_cost_per_student",    "BB0402", "학생 1인당 교육비"),
    # ── 학생 ──────────────────────────────────────────────────
    ("4-라",     "get_enrollment_rate",         "BB0501", "신입생·재학생 충원율"),
    ("5-다",     "get_employment_rate",         "BB0601", "취업률"),
    ("12-다-1",  "get_scholarship_status",      "BB0701", "장학금 수혜 현황"),
    # ── 산학협력 ───────────────────────────────────────────────
    ("12-마",    "get_social_service",          "BB0801", "사회봉사 역량"),
    # ── 기본 정보 ──────────────────────────────────────────────
    ("11-가",    "get_development_plan",        "BB0901", "학교 발전계획"),
    ("14-자",    "get_eval_results",            "BB1001", "대학 평가 결과"),
    ("1-가",     "get_regulations",             "BB1101", "학교규칙·운영규정"),
    # ── 학교 조회 ──────────────────────────────────────────────
    (None,       "search_university",           "BB0001", "학교 기본정보 조회"),
    (None,       "get_university_list",         "BB0002", "전체 대학 목록"),
]

ENDPOINT_MAP = {m: (d, fc, desc) for d, m, fc, desc in ENDPOINTS}


class AcademyInfoClient:
    """
    대학알리미 OpenAPI 클라이언트.

    Parameters
    ----------
    api_key : str
        대학알리미 API 인증키
    university_code : str
        기본 대학코드 (7자리)
    timeout : int
        HTTP 타임아웃 (초)
    """

    def __init__(
        self,
        api_key: str = "",
        university_code: str = "",
        timeout: int = TIMEOUT,
    ):
        self.api_key          = api_key
        self.university_code  = university_code
        self.timeout          = timeout
        self._last_call_ts    = 0.0
        self._call_interval   = 0.3   # 초 (rate limit 방지)

    # ── 내부 HTTP 헬퍼 ──────────────────────────────────────────────

    def _call(
        self,
        func_code: str,
        params: dict,
        retry: int = 0,
    ) -> Optional[dict]:
        """
        API 호출 공통 래퍼.
        rate-limit 보호, 재시도, 오류 처리 포함.
        """
        # rate limit
        elapsed = time.time() - self._last_call_ts
        if elapsed < self._call_interval:
            time.sleep(self._call_interval - elapsed)

        query = {
            "apiKey":       self.api_key,
            "svcType":      "api",
            "svcCode":      func_code,
            "contentType":  "json",
            "gubun":        "univ_all",
            "perPage":      PAGE_SIZE,
            **params,
        }
        url = f"{BASE_URL}?{urlencode(query)}"
        logger.debug(f"API 호출: {func_code} | 파라미터: {params}")

        try:
            req  = Request(url, headers={"Accept": "application/json"})
            with urlopen(req, timeout=self.timeout) as resp:
                raw  = resp.read().decode("utf-8")
                self._last_call_ts = time.time()
                return json.loads(raw)
        except HTTPError as e:
            logger.error(f"HTTP 오류 {e.code}: {func_code}")
        except URLError as e:
            logger.error(f"URL 오류: {func_code} — {e.reason}")
        except json.JSONDecodeError as e:
            logger.error(f"JSON 파싱 오류: {func_code} — {e}")
        except Exception as e:
            logger.error(f"예외: {func_code} — {e}")

        # 재시도
        if retry < MAX_RETRIES:
            wait = RETRY_DELAY * (2 ** retry)
            logger.info(f"재시도 {retry+1}/{MAX_RETRIES} ({wait:.1f}초 후)...")
            time.sleep(wait)
            return self._call(func_code, params, retry + 1)

        return None

    def _extract_items(self, response: Optional[dict], key: str = "list") -> list:
        """API 응답에서 데이터 목록 추출."""
        if response is None:
            return []
        # 응답 구조: {"result": {"list": [...]}} 또는 {"list": [...]}
        result = response.get("result", response)
        items = result.get(key, result.get("data", []))
        # 일부 API는 {"response":{"body":{"items":{"item":[...]}}}} 구조 사용
        if not items and "response" in response:
            try:
                items = (response["response"]["body"]["items"].get("item", []))
                if isinstance(items, dict):   # 단건 응답은 dict로 올 수 있음
                    items = [items]
            except (KeyError, AttributeError, TypeError):
                pass
        return items if isinstance(items, list) else []

    def _warn_missing_fields(self, method: str, raw: dict, expected: list) -> None:
        """기대 필드가 실제 응답에 없을 때 경고 로깅 (P11 디버깅용)."""
        actual_keys = set(raw.keys())
        missing = [f for f in expected if f not in actual_keys]
        if missing:
            logger.warning(
                f"[{method}] 예상 필드 없음: {missing}"
                f" | 실제 키: {sorted(actual_keys)}"
            )

    def _build_params(
        self,
        university_code: str = None,
        year: int = None,
        extra: dict = None,
    ) -> dict:
        params = {}
        if university_code or self.university_code:
            params["schulCode"] = university_code or self.university_code
        if year:
            params["thisYear"] = str(year)
        if extra:
            params.update(extra)
        return params

    # ── API 유효성 검사 ────────────────────────────────────────────

    def validate_api_key(self) -> dict:
        """API 키 유효성 확인 (대학 목록 1건 조회)."""
        if not self.api_key:
            return {"valid": False, "message": "API 키 미설정"}
        resp = self._call("BB0002", {"perPage": 1})
        if resp is not None:
            return {"valid": True, "message": "API 키 정상"}
        return {"valid": False, "message": "API 호출 실패"}

    def get_university_list(self, region: str = None) -> list:
        """전체 대학 목록 조회."""
        params = {}
        if region:
            params["region"] = region
        resp = self._call("BB0002", params)
        return self._extract_items(resp)

    def search_university(self, name: str = None, university_code: str = None) -> list:
        """대학 기본정보 조회 (이름 또는 코드)."""
        params = self._build_params(university_code=university_code)
        if name:
            params["schulNm"] = name
        resp = self._call("BB0001", params)
        return self._extract_items(resp)

    # ── 교원·연구 현황 ─────────────────────────────────────────────

    def get_faculty_status(
        self, university_code: str = None, year: int = None
    ) -> list:
        """전임교원 현황 (6-가). 확보율·법정정원·실재직 등."""
        resp = self._call("BB0101", self._build_params(university_code, year))
        items = self._extract_items(resp)
        return [self._parse_faculty_status(i) for i in items]

    def _parse_faculty_status(self, raw: dict) -> dict:
        """
        ⚠️ P11: 실제 API 응답 필드명으로 교체 필요.
        현재는 예상 필드명을 기준으로 파싱 (API 키 발급 후 setup_api.py로 확인).
        """
        self._warn_missing_fields(
            "get_faculty_status", raw,
            ["schulCode", "thisYear", "jeonimCnt", "bupjungCnt", "hwakboYul"],
        )
        return {
            "univ_code":         raw.get("schulCode",      raw.get("univ_code")),
            "univ_name":         raw.get("schulNm",        raw.get("univ_name")),
            "year":              int(raw.get("thisYear",   raw.get("year", 0)) or 0),
            "total_faculty":     int(raw.get("jeonimCnt",  raw.get("fullTimeCnt", 0)) or 0),
            "required_faculty":  int(raw.get("bupjungCnt", raw.get("legalCnt", 0)) or 0),
            "faculty_ratio":     float(raw.get("hwakboYul", raw.get("secureRate", 0)) or 0),
        }

    def get_faculty_student_ratio(
        self, university_code: str = None, year: int = None
    ) -> list:
        """전임교원 1인당 학생 수 (6-나)."""
        resp = self._call("BB0102", self._build_params(university_code, year))
        items = self._extract_items(resp)
        return [self._parse_faculty_student_ratio(i) for i in items]

    def _parse_faculty_student_ratio(self, raw: dict) -> dict:
        return {
            "univ_code":           raw.get("schulCode"),
            "year":                int(raw.get("thisYear", 0) or 0),
            "student_per_faculty": float(raw.get("stdntPerJeonim", raw.get("studentPerFaculty", 0)) or 0),
        }

    def get_research_results(
        self, university_code: str = None, year: int = None
    ) -> list:
        """연구 실적 (7-가): 논문, SCI 등."""
        resp = self._call("BB0201", self._build_params(university_code, year))
        return self._extract_items(resp)

    def get_research_fund(
        self, university_code: str = None, year: int = None
    ) -> list:
        """교외 연구비 수혜 현황 (12-가)."""
        resp = self._call("BB0301", self._build_params(university_code, year))
        items = self._extract_items(resp)
        return [self._parse_research_fund(i) for i in items]

    def _parse_research_fund(self, raw: dict) -> dict:
        return {
            "univ_code":     raw.get("schulCode"),
            "year":          int(raw.get("thisYear", 0) or 0),
            "research_fund": float(raw.get("gyooemYeongugbi", raw.get("researchFund", 0)) or 0),
        }

    def get_lecture_ratio(
        self, university_code: str = None, year: int = None
    ) -> list:
        """전임교원 강의담당 비율 (12-나-2)."""
        resp = self._call("BB0302", self._build_params(university_code, year))
        items = self._extract_items(resp)
        return [self._parse_lecture_ratio(i) for i in items]

    def _parse_lecture_ratio(self, raw: dict) -> dict:
        return {
            "univ_code":    raw.get("schulCode"),
            "year":         int(raw.get("thisYear", 0) or 0),
            "lecture_ratio": float(raw.get("gangeuiDamYul", raw.get("lectureRatio", 0)) or 0),
        }

    # ── 재정 현황 ──────────────────────────────────────────────────

    def get_budget_settlement(
        self, university_code: str = None, year: int = None
    ) -> list:
        """예결산 내역 (8)."""
        resp = self._call("BB0401", self._build_params(university_code, year))
        return self._extract_items(resp)

    def get_edu_cost_per_student(
        self, university_code: str = None, year: int = None
    ) -> list:
        """학생 1인당 교육비 (9-나)."""
        resp = self._call("BB0402", self._build_params(university_code, year))
        items = self._extract_items(resp)
        return [self._parse_edu_cost(i) for i in items]

    def _parse_edu_cost(self, raw: dict) -> dict:
        return {
            "univ_code":              raw.get("schulCode"),
            "year":                   int(raw.get("thisYear", 0) or 0),
            "edu_cost_per_student":   float(raw.get("1inNanEduBi", raw.get("eduCostPerStudent", 0)) or 0),
        }

    # ── 학생 현황 ──────────────────────────────────────────────────

    def get_enrollment_rate(
        self, university_code: str = None, year: int = None
    ) -> list:
        """신입생·재학생 충원율 (4-라)."""
        resp = self._call("BB0501", self._build_params(university_code, year))
        items = self._extract_items(resp)
        return [self._parse_enrollment(i) for i in items]

    def _parse_enrollment(self, raw: dict) -> dict:
        return {
            "univ_code":            raw.get("schulCode"),
            "year":                 int(raw.get("thisYear", 0) or 0),
            "freshman_capacity":    int(raw.get("sinipMozip",  raw.get("freshmanCapacity", 0)) or 0),
            "freshman_enrolled":    int(raw.get("sinipIphakg", raw.get("freshmanEnrolled", 0)) or 0),
            "freshman_enroll_rate": float(raw.get("sinipChungYul", raw.get("freshmanEnrollRate", 0)) or 0),
            "current_capacity":     int(raw.get("jaehakJeongWon", raw.get("currentCapacity", 0)) or 0),
            "current_enrolled":     int(raw.get("jaehakCnt",      raw.get("currentEnrolled", 0)) or 0),
            "retention_rate":       float(raw.get("jaehakChungYul", raw.get("retentionRate", 0)) or 0),
        }

    def get_employment_rate(
        self, university_code: str = None, year: int = None
    ) -> list:
        """취업률 (5-다)."""
        resp = self._call("BB0601", self._build_params(university_code, year))
        items = self._extract_items(resp)
        return [self._parse_employment(i) for i in items]

    def _parse_employment(self, raw: dict) -> dict:
        return {
            "univ_code":       raw.get("schulCode"),
            "year":            int(raw.get("thisYear", 0) or 0),
            "employment_rate": float(raw.get("chwiopYul", raw.get("employmentRate", 0)) or 0),
        }

    def get_scholarship_status(
        self, university_code: str = None, year: int = None
    ) -> list:
        """장학금 수혜 현황 (12-다-1)."""
        resp = self._call("BB0701", self._build_params(university_code, year))
        items = self._extract_items(resp)
        return [self._parse_scholarship(i) for i in items]

    def _parse_scholarship(self, raw: dict) -> dict:
        return {
            "univ_code":       raw.get("schulCode"),
            "year":            int(raw.get("thisYear", 0) or 0),
            "scholarship_rate": float(raw.get("janghakYul", raw.get("scholarshipRate", 0)) or 0),
        }

    # ── 산학협력 ───────────────────────────────────────────────────

    def get_social_service(
        self, university_code: str = None, year: int = None
    ) -> list:
        """사회봉사 역량 (12-마)."""
        resp = self._call("BB0801", self._build_params(university_code, year))
        return self._extract_items(resp)

    # ── 기본 정보 ──────────────────────────────────────────────────

    def get_development_plan(
        self, university_code: str = None, year: int = None
    ) -> list:
        """학교 발전계획 (11-가)."""
        resp = self._call("BB0901", self._build_params(university_code, year))
        return self._extract_items(resp)

    def get_eval_results(
        self, university_code: str = None, year: int = None
    ) -> list:
        """대학 평가 결과 (14-자): 기관평가인증, 재정지원 등."""
        resp = self._call("BB1001", self._build_params(university_code, year))
        return self._extract_items(resp)

    def get_regulations(
        self, university_code: str = None, year: int = None
    ) -> list:
        """학교규칙·운영규정 (1-가)."""
        resp = self._call("BB1101", self._build_params(university_code, year))
        return self._extract_items(resp)

    # ── 핵심 지표 통합 수집 ────────────────────────────────────────

    def parse_core_indicators(
        self, university_code: str = None, year: int = None
    ) -> dict:
        """
        핵심 지표 일괄 수집 및 정규화.
        ⚠️ P11: API 키 발급 후 실제 응답 필드명으로 파서 업데이트 필요.

        Returns
        -------
        dict: {indicator_code: value, ...}
        """
        univ = university_code or self.university_code
        y    = year or datetime.now().year

        indicators = {}

        # 전임교원 현황
        fac = self.get_faculty_status(univ, y)
        if fac:
            indicators["faculty_ratio"]   = fac[0].get("faculty_ratio")
            indicators["total_faculty"]   = fac[0].get("total_faculty")
            indicators["required_faculty"]= fac[0].get("required_faculty")

        # 교원 1인당 학생 수
        ratio = self.get_faculty_student_ratio(univ, y)
        if ratio:
            indicators["student_per_faculty"] = ratio[0].get("student_per_faculty")

        # 강의담당 비율
        lec = self.get_lecture_ratio(univ, y)
        if lec:
            indicators["lecture_ratio"] = lec[0].get("lecture_ratio")

        # 교외 연구비
        fund = self.get_research_fund(univ, y)
        if fund:
            indicators["research_fund"] = fund[0].get("research_fund")

        # 학생 1인당 교육비
        edu = self.get_edu_cost_per_student(univ, y)
        if edu:
            indicators["edu_cost_per_student"] = edu[0].get("edu_cost_per_student")

        # 충원율
        enroll = self.get_enrollment_rate(univ, y)
        if enroll:
            indicators["freshman_enroll_rate"] = enroll[0].get("freshman_enroll_rate")
            indicators["retention_rate"]       = enroll[0].get("retention_rate")

        # 취업률
        emp = self.get_employment_rate(univ, y)
        if emp:
            indicators["employment_rate"] = emp[0].get("employment_rate")

        # 장학금 수혜율
        sch = self.get_scholarship_status(univ, y)
        if sch:
            indicators["scholarship_rate"] = sch[0].get("scholarship_rate")

        return indicators


    # ── 필드 자동 발견 (P11 진단 도구) ───────────────────────────────

    def discover_fields(
        self,
        university_code: str = None,
        year: int = None,
        func_codes: list = None,
    ) -> dict:
        """
        각 API 엔드포인트를 호출하여 실제 응답 JSON 키를 출력합니다.
        P11 작업 시 실제 필드명 확인용으로 사용하세요.

        사용 예:
            client = AcademyInfoClient(api_key="...", university_code="1234567")
            report = client.discover_fields(year=2023)
            # → {svcCode: {"keys": [...], "sample": {...}}, ...}

        Returns
        -------
        dict: {svcCode: {"keys": [...], "sample": {첫 번째 레코드}}, ...}
        """
        targets = func_codes or [ep[2] for ep in ENDPOINTS]
        univ = university_code or self.university_code
        y    = year or datetime.now().year - 1   # 전년도 데이터가 더 안정적

        report = {}
        for _, method_name, func_code, desc in ENDPOINTS:
            if func_code not in targets:
                continue
            params = self._build_params(univ, y)
            params["perPage"] = 2          # 2건만 조회 (빠른 확인)
            raw_resp = self._call(func_code, params)
            items = self._extract_items(raw_resp)

            if items:
                sample = items[0]
                report[func_code] = {
                    "desc":   desc,
                    "method": method_name,
                    "keys":   sorted(sample.keys()),
                    "sample": sample,
                }
                print(f"\n{'='*60}")
                print(f"[{func_code}] {desc}  →  {method_name}")
                print(f"  실제 키 목록: {sorted(sample.keys())}")
                print(f"  샘플 값:      {json.dumps(sample, ensure_ascii=False, indent=4)}")
            else:
                report[func_code] = {
                    "desc":   desc,
                    "method": method_name,
                    "keys":   [],
                    "sample": None,
                    "error":  "응답 없음 (연도 변경 또는 코드 확인 필요)",
                }
                print(f"\n[{func_code}] {desc}  →  ⚠️ 응답 없음")

        return report


# ── CLI (빠른 테스트) ──────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="대학알리미 API 클라이언트 테스트")
    parser.add_argument("--key",    required=True, help="API 키")
    parser.add_argument("--code",   required=True, help="대학코드 (7자리)")
    parser.add_argument("--year",   type=int, default=datetime.now().year)
    parser.add_argument("--method", default="get_faculty_status")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    client = AcademyInfoClient(api_key=args.key, university_code=args.code)

    print(f"\n🔍 API 키 유효성 확인...")
    result = client.validate_api_key()
    print(f"  {result}")

    print(f"\n📡 {args.method} 호출 ({args.year})...")
    method = getattr(client, args.method, None)
    if method is None:
        print(f"❌ 함수 없음: {args.method}")
        sys.exit(1)

    data = method(university_code=args.code, year=args.year)
    print(json.dumps(data[:3] if isinstance(data, list) else data, ensure_ascii=False, indent=2))
