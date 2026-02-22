"""
setup_api.py — 대학알리미 API 초기 설정 & P11 진단 스크립트
==============================================================
실행 방법:
    python setup_api.py                    # 대화형 전체 설정
    python setup_api.py --discover         # 엔드포인트 필드명 자동 발견
    python setup_api.py --search 연세      # 대학명으로 코드 조회
    python setup_api.py --validate         # API 키만 검증
    python setup_api.py --e2e              # E2E 전체 테스트 실행
    python setup_api.py --year 2023        # 특정 연도 데이터 조회

작성: 2026-02-22  |  IR 대시보드 v12 — P11 후속작업
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

# ── 로깅 설정 ──────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("setup_api")

# ── 경로 설정 ──────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
sys.path.insert(0, str(BASE_DIR))

SECRETS_PATH = BASE_DIR / ".streamlit" / "secrets.toml"

# ── 색상 출력 (터미널) ─────────────────────────────────────────────
def _c(text, code): return f"\033[{code}m{text}\033[0m"
RED    = lambda t: _c(t, "91")
GREEN  = lambda t: _c(t, "92")
YELLOW = lambda t: _c(t, "93")
BLUE   = lambda t: _c(t, "94")
BOLD   = lambda t: _c(t, "1")
DIM    = lambda t: _c(t, "2")


# ════════════════════════════════════════════════════════════════════
#  설정 로드
# ════════════════════════════════════════════════════════════════════
def load_config() -> dict:
    """secrets.toml 또는 환경변수에서 설정 로드."""
    cfg = {
        "api_key":    os.environ.get("IR_API_KEY", ""),
        "univ_code":  os.environ.get("IR_UNIV_CODE", ""),
        "univ_name":  os.environ.get("IR_UNIV_NAME", ""),
    }
    if not cfg["api_key"] and SECRETS_PATH.exists():
        try:
            import toml
            s = toml.loads(SECRETS_PATH.read_text(encoding="utf-8"))
            cfg["api_key"]   = s.get("academyinfo", {}).get("api_key", "")
            cfg["univ_code"] = s.get("app", {}).get("university_code", "")
            cfg["univ_name"] = s.get("app", {}).get("university_name", "")
        except Exception as e:
            logger.warning(f"secrets.toml 로드 실패: {e}")
    return cfg


def save_secrets(api_key: str, univ_code: str, univ_name: str) -> None:
    """secrets.toml 업데이트."""
    SECRETS_PATH.parent.mkdir(exist_ok=True)
    content = f"""[academyinfo]
api_key = "{api_key}"

[app]
university_code = "{univ_code}"
university_name = "{univ_name}"
"""
    SECRETS_PATH.write_text(content, encoding="utf-8")
    print(GREEN(f"  ✅ secrets.toml 저장 완료: {SECRETS_PATH}"))


def get_client(cfg: dict):
    """AcademyInfoClient 인스턴스 생성."""
    from academyinfo_client import AcademyInfoClient
    return AcademyInfoClient(
        api_key=cfg["api_key"],
        university_code=cfg["univ_code"],
    )


# ════════════════════════════════════════════════════════════════════
#  기능 1: API 키 검증
# ════════════════════════════════════════════════════════════════════
def cmd_validate(cfg: dict) -> bool:
    print(BOLD("\n🔑 API 키 유효성 검증"))
    print(f"  API 키: {cfg['api_key'][:12]}...{'*' * 20}")

    if not cfg["api_key"]:
        print(RED("  ❌ API 키가 설정되지 않았습니다."))
        print(f"     {SECRETS_PATH} 파일을 확인하거나 --setup을 실행하세요.")
        return False

    client = get_client(cfg)
    result = client.validate_api_key()

    if result["valid"]:
        print(GREEN(f"  ✅ {result['message']}"))
        return True
    else:
        print(RED(f"  ❌ {result['message']}"))
        print(f"     academyinfo.go.kr 접속 후 API 키를 재확인하세요.")
        return False


# ════════════════════════════════════════════════════════════════════
#  기능 2: 대학 코드 조회
# ════════════════════════════════════════════════════════════════════
def cmd_search_univ(cfg: dict, keyword: str) -> None:
    print(BOLD(f"\n🔍 대학 검색: '{keyword}'"))

    if not cfg["api_key"]:
        print(RED("  ❌ API 키가 필요합니다."))
        return

    client = get_client(cfg)

    # 전체 목록에서 이름으로 필터링
    print("  전체 대학 목록 조회 중...")
    all_univs = client.get_university_list()

    if not all_univs:
        print(RED("  ❌ 대학 목록 조회 실패 (API 응답 없음)"))
        return

    # 대학명 필드 자동 감지
    FIELD_CANDIDATES = ["schulNm", "schNm", "univ_name", "univNm", "name"]
    CODE_CANDIDATES  = ["schulCode", "schCode", "univ_code", "univCode", "code"]

    first = all_univs[0] if all_univs else {}
    name_field = next((f for f in FIELD_CANDIDATES if f in first), None)
    code_field = next((f for f in CODE_CANDIDATES if f in first), None)

    if not name_field or not code_field:
        print(YELLOW(f"  ⚠️  대학명/코드 필드를 자동 감지하지 못함."))
        print(f"     실제 응답 키: {sorted(first.keys())}")
        print(f"     원시 응답 샘플: {json.dumps(first, ensure_ascii=False, indent=4)}")
        return

    # 키워드 매칭
    matches = [
        u for u in all_univs
        if keyword in str(u.get(name_field, ""))
    ]

    if not matches:
        print(YELLOW(f"  '{keyword}' 포함 대학 없음 (전체 {len(all_univs)}개 조회됨)"))
        return

    print(f"\n  {'대학명':<20} {'대학코드':<12} {'지역'}")
    print("  " + "-" * 55)
    for u in matches[:20]:
        name = u.get(name_field, "-")
        code = u.get(code_field, "-")
        area = u.get("areaNm", u.get("region", "-"))
        print(f"  {name:<20} {code:<12} {area}")

    if len(matches) > 20:
        print(f"  ... 외 {len(matches)-20}개")


# ════════════════════════════════════════════════════════════════════
#  기능 3: 엔드포인트 필드 자동 발견 (P11 핵심)
# ════════════════════════════════════════════════════════════════════
def cmd_discover(cfg: dict, year: int = None) -> dict:
    """
    모든 엔드포인트를 호출하여 실제 JSON 키를 출력합니다.
    _parse_*() 메서드의 필드명 업데이트에 사용하세요.
    """
    print(BOLD("\n🔬 P11 — 엔드포인트 필드명 자동 발견"))

    if not cfg["api_key"]:
        print(RED("  ❌ API 키가 필요합니다."))
        return {}

    if not cfg["univ_code"]:
        print(YELLOW("  ⚠️  대학 코드 미설정 — 전체 대학 조회로 진행합니다."))
        print(f"     --search <대학명> 으로 코드를 먼저 확인하세요.")

    target_year = year or (datetime.now().year - 1)
    print(f"  기준 연도: {target_year}  |  대학 코드: {cfg['univ_code'] or '(미설정)'}")

    client = get_client(cfg)
    report = client.discover_fields(
        university_code=cfg["univ_code"] or None,
        year=target_year,
    )

    # ── P11 필드명 비교 리포트 ────────────────────────────────────
    EXPECTED_FIELDS = {
        "BB0101": ["schulCode", "thisYear", "jeonimCnt", "bupjungCnt", "hwakboYul"],
        "BB0102": ["schulCode", "thisYear", "stdntPerJeonim"],
        "BB0301": ["schulCode", "thisYear", "gyooemYeongugbi"],
        "BB0302": ["schulCode", "thisYear", "gangeuiDamYul"],
        "BB0402": ["schulCode", "thisYear", "1inNanEduBi"],
        "BB0501": ["schulCode", "thisYear", "sinipMozip", "sinipIphakg",
                   "sinipChungYul", "jaehakJeongWon", "jaehakCnt", "jaehakChungYul"],
        "BB0601": ["schulCode", "thisYear", "chwiopYul"],
        "BB0701": ["schulCode", "thisYear", "janghakYul"],
    }

    print(BOLD("\n" + "=" * 70))
    print(BOLD("  📋 P11 파서 필드명 비교 리포트"))
    print("=" * 70)
    needs_update = []

    for code, expected in EXPECTED_FIELDS.items():
        info = report.get(code, {})
        actual_keys = set(info.get("keys", []))
        ok  = [f for f in expected if f in actual_keys]
        bad = [f for f in expected if f not in actual_keys]

        status = GREEN("✅ OK") if not bad else RED("❌ 불일치")
        print(f"\n  [{code}] {info.get('desc', '')}  →  {status}")

        if ok:
            print(f"    일치: {GREEN(str(ok))}")
        if bad:
            print(f"    없음: {RED(str(bad))}")
            print(f"    실제: {YELLOW(str(sorted(actual_keys)))}")
            needs_update.append(code)

    if not needs_update:
        print(GREEN("\n  ✅ 모든 파서 필드명이 실제 API 응답과 일치합니다."))
        print(GREEN("     P11 추가 작업 불필요 — P15 E2E 테스트로 진행 가능합니다."))
    else:
        print(YELLOW(f"\n  ⚠️  {len(needs_update)}개 코드에서 필드명 불일치 발견."))
        print(f"     academyinfo_client.py의 해당 _parse_*() 메서드를 실제 키로 업데이트하세요.")
        print(f"     위 '실제:' 키 목록을 참고하여 raw.get('실제필드명') 으로 교체합니다.")

        # 자동 업데이트 제안 스크립트 생성
        _generate_patch_hints(report, EXPECTED_FIELDS, needs_update)

    return report


def _generate_patch_hints(report, expected_fields, needs_update):
    """P11 패치 힌트 파일 생성."""
    hint_path = Path(__file__).parent / "p11_patch_hints.txt"
    lines = ["# P11 파서 필드명 패치 힌트\n",
             f"# 생성: {datetime.now().isoformat()}\n\n"]

    for code in needs_update:
        info = report.get(code, {})
        method = info.get("method", "")
        actual = info.get("keys", [])
        expected = expected_fields.get(code, [])
        missing = [f for f in expected if f not in actual]
        sample = info.get("sample", {})

        lines.append(f"# === [{code}] {info.get('desc', '')} ===\n")
        lines.append(f"# 메서드: _{method}() → _parse_{method[4:]}()\n")
        lines.append(f"# 누락된 예상 필드: {missing}\n")
        lines.append(f"# 실제 필드 목록:   {sorted(actual)}\n")
        if sample:
            lines.append("# 샘플 값:\n")
            for k, v in sample.items():
                lines.append(f"#   {k}: {v}\n")
        lines.append("\n")

    hint_path.write_text("".join(lines), encoding="utf-8")
    print(f"\n  📄 패치 힌트 파일 저장: {hint_path}")


# ════════════════════════════════════════════════════════════════════
#  기능 4: E2E 테스트 (P15)
# ════════════════════════════════════════════════════════════════════
def cmd_e2e(cfg: dict, year: int = None) -> None:
    print(BOLD("\n🚀 P15 — E2E 실데이터 테스트"))

    if not cfg["api_key"]:
        print(RED("  ❌ API 키가 필요합니다."))
        return
    if not cfg["univ_code"]:
        print(RED("  ❌ 대학 코드(university_code)가 secrets.toml에 없습니다."))
        print(f"     python setup_api.py --search <대학명> 으로 코드를 찾으세요.")
        return

    target_year = year or (datetime.now().year - 1)
    print(f"  대학: {cfg.get('univ_name') or cfg['univ_code']}")
    print(f"  연도: {target_year}")

    # ── Step 1: API 키 검증 ────────────────────────────────────────
    print(BOLD("\n  [Step 1] API 키 검증"))
    if not cmd_validate(cfg):
        return

    # ── Step 2: 핵심 지표 수집 ─────────────────────────────────────
    print(BOLD(f"\n  [Step 2] 핵심 지표 API 수집 ({target_year})"))
    from academyinfo_client import AcademyInfoClient
    client = AcademyInfoClient(api_key=cfg["api_key"], university_code=cfg["univ_code"])

    results_summary = {}
    test_methods = [
        ("get_faculty_status",        "전임교원 현황"),
        ("get_faculty_student_ratio", "전임교원 1인당 학생수"),
        ("get_lecture_ratio",         "강의담당 비율"),
        ("get_research_fund",         "교외연구비"),
        ("get_edu_cost_per_student",  "학생 1인당 교육비"),
        ("get_enrollment_rate",       "신입생·재학생 충원율"),
        ("get_employment_rate",       "취업률"),
        ("get_scholarship_status",    "장학금 수혜율"),
    ]

    for method_name, desc in test_methods:
        method = getattr(client, method_name)
        data = method(university_code=cfg["univ_code"], year=target_year)
        ok = bool(data) and len(data) > 0
        status = GREEN("✅") if ok else RED("❌")
        count = len(data) if isinstance(data, list) else (1 if data else 0)
        results_summary[method_name] = {"ok": ok, "count": count, "data": data}
        print(f"    {status} {desc:<25} — {count}건")
        if ok and data:
            first = data[0] if isinstance(data, list) else data
            # 값이 0인 필드 경고
            zero_fields = [k for k, v in first.items()
                           if v == 0 and k not in ("year",)]
            if zero_fields:
                print(YELLOW(f"       ⚠️ 값이 0인 필드 (필드명 불일치 가능): {zero_fields}"))

    # ── Step 3: DB 저장 ────────────────────────────────────────────
    print(BOLD("\n  [Step 3] DB 저장 (scheduler 직접 호출)"))
    try:
        import scheduler as sch
        sch.DB_PATH = str(BASE_DIR / "ir_dashboard.db")

        for method_name, desc in test_methods:
            data = results_summary[method_name]["data"]
            if not data:
                print(f"    ⏭  {desc} — 데이터 없음")
                continue
            rows = sch._save_to_db(
                package_key="e2e_test",
                method_name=method_name,
                data=data,
                year=target_year,
                univ_code=cfg["univ_code"],
            )
            status = GREEN("✅") if rows > 0 else YELLOW("⚠️")
            print(f"    {status} {desc:<25} — {rows}행 저장")

    except Exception as e:
        print(RED(f"    ❌ DB 저장 오류: {e}"))

    # ── Step 4: DB 내용 확인 ──────────────────────────────────────
    print(BOLD("\n  [Step 4] DB 저장 결과 확인"))
    import sqlite3
    db_path = BASE_DIR / "ir_dashboard.db"
    try:
        conn = sqlite3.connect(str(db_path))
        tables = ["fact_faculty", "fact_finance", "fact_student", "fact_industry"]
        for tbl in tables:
            row = conn.execute(
                f"SELECT * FROM {tbl} WHERE year=? ORDER BY collected_at DESC LIMIT 1",
                (target_year,)
            ).fetchone()
            if row:
                cols = [d[0] for d in conn.execute(f"PRAGMA table_info({tbl})").fetchall()]
                rec = dict(zip(cols, row))
                # None/0이 아닌 지표만 출력
                filled = {k: v for k, v in rec.items()
                          if v is not None and v != 0
                          and k not in ("id", "univ_code", "year", "source", "collected_at")}
                print(f"    {GREEN('✅')} {tbl}: {filled}")
            else:
                print(f"    {YELLOW('⚠️')} {tbl}: {target_year}년 데이터 없음")
        conn.close()
    except Exception as e:
        print(RED(f"    ❌ DB 확인 오류: {e}"))

    print(BOLD("\n  ✅ E2E 테스트 완료."))
    print("  다음 단계: streamlit run app.py → '준거별 현황' 탭에서 실데이터 확인")


# ════════════════════════════════════════════════════════════════════
#  기능 5: 대화형 초기 설정
# ════════════════════════════════════════════════════════════════════
def cmd_setup_interactive(cfg: dict) -> None:
    print(BOLD("\n🔧 IR 대시보드 API 초기 설정"))
    print(f"  현재 설정: {SECRETS_PATH}")
    print(f"  API 키:    {'설정됨' if cfg['api_key'] else RED('미설정')}")
    print(f"  대학 코드: {cfg['univ_code'] or RED('미설정')}")
    print()

    # API 키 확인/업데이트
    if cfg["api_key"]:
        ans = input("  API 키가 이미 설정되어 있습니다. 변경하시겠습니까? (y/N) ").strip().lower()
        if ans == "y":
            cfg["api_key"] = input("  새 API 키 입력: ").strip()
    else:
        cfg["api_key"] = input("  API 키 입력: ").strip()

    if not cfg["api_key"]:
        print(RED("  API 키가 입력되지 않았습니다."))
        return

    # API 키 검증
    if not cmd_validate(cfg):
        return

    # 대학 검색
    print()
    keyword = input("  대학 이름(일부)을 입력하여 코드를 조회하세요 (예: 연세): ").strip()
    if keyword:
        cmd_search_univ(cfg, keyword)
        cfg["univ_code"] = input("\n  위 목록에서 대학 코드를 입력하세요: ").strip()
        cfg["univ_name"] = input("  대학 이름 입력 (표시용): ").strip()

    if cfg["univ_code"]:
        save_secrets(cfg["api_key"], cfg["univ_code"], cfg["univ_name"])
        print(GREEN("\n  ✅ 설정 완료!"))
        print(f"  다음 단계: python setup_api.py --discover --year 2023")
    else:
        print(YELLOW("  대학 코드 미입력 — secrets.toml이 업데이트되지 않았습니다."))


# ════════════════════════════════════════════════════════════════════
#  CLI 진입점
# ════════════════════════════════════════════════════════════════════
def main():
    parser = argparse.ArgumentParser(
        description="IR 대시보드 API 초기 설정 & P11 진단 도구"
    )
    parser.add_argument("--validate",  action="store_true", help="API 키 유효성 검증")
    parser.add_argument("--discover",  action="store_true", help="엔드포인트 필드명 자동 발견 (P11)")
    parser.add_argument("--search",    metavar="키워드",    help="대학명으로 코드 조회 (예: --search 연세)")
    parser.add_argument("--e2e",       action="store_true", help="E2E 실데이터 테스트 (P15)")
    parser.add_argument("--setup",     action="store_true", help="대화형 초기 설정")
    parser.add_argument("--year",      type=int, default=None, help="기준 연도 (기본: 전년도)")
    args = parser.parse_args()

    cfg = load_config()

    print(BOLD("━" * 60))
    print(BOLD("  IR 대시보드 — 대학알리미 API 설정 & 진단 도구"))
    print(BOLD("━" * 60))

    if args.setup or (not any([args.validate, args.discover, args.search, args.e2e])):
        cmd_setup_interactive(cfg)
        return

    if args.validate:
        cmd_validate(cfg)

    if args.search:
        cmd_search_univ(cfg, args.search)

    if args.discover:
        cmd_discover(cfg, year=args.year)

    if args.e2e:
        cmd_e2e(cfg, year=args.year)


if __name__ == "__main__":
    main()
