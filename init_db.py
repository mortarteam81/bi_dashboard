"""
init_db.py — IR 대시보드 DB 초기화·검증 스크립트
버전: v1  2026-02-21

실행:
    python init_db.py                   # DB 초기화 (기본 경로: ./ir_dashboard.db)
    python init_db.py --db ./custom.db  # 경로 직접 지정
    python init_db.py --validate        # 스키마 검증만 수행
    python init_db.py --seed            # 기준 데이터(ref_criteria 등) 시드 삽입
    python init_db.py --reset           # 기존 DB 삭제 후 재생성 (⚠️ 데이터 소실)
"""

import argparse
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

DB_DEFAULT  = os.environ.get("IR_DB_PATH", "./ir_dashboard.db")
SCHEMA_FILE = Path(__file__).parent / "schema.sql"

# ── 4주기 준거 기준 데이터 ─────────────────────────────────────────
REF_CRITERIA = [
    # (criterion_id, domain_no, domain_name, criterion_name, type, weight, source, note)
    # 1영역: 대학경영
    ("1-1", 1, "대학경영", "발전계획 및 특성화",        "정성", 1.0, "🅔",    None),
    ("1-2", 1, "대학경영", "교육의 질 관리 체계",        "혼합", 1.0, "🅔",    None),
    ("1-3", 1, "대학경영", "재정 확보 및 운영",          "혼합", 1.2, "🅐🅑",  None),
    ("1-4", 1, "대학경영", "대학 규칙 및 법령 준수",     "정성", 1.0, "🅔",    None),
    ("1-5", 1, "대학경영", "대학 정보 공개",             "정량", 1.0, "🅐",    "대학정보공시"),
    ("1-6", 1, "대학경영", "구성원 참여·협력",           "정성", 1.0, "🅔",    None),
    # 2영역: 교육
    ("2-1", 2, "교육",    "교육과정 설계·운영",          "혼합", 1.0, "🅔",    None),
    ("2-2", 2, "교육",    "비교과 교육과정",             "정성", 1.0, "🅔",    None),
    ("2-3", 2, "교육",    "신입생 선발 및 충원",         "정량", 1.2, "🅐",    "신입생충원율"),
    ("2-4", 2, "교육",    "학습 지원",                   "혼합", 1.0, "🅔",    None),
    ("2-5", 2, "교육",    "진로·취업 지원",              "정량", 1.2, "🅐",    "취업률"),
    ("2-6", 2, "교육",    "사회봉사",                    "정성", 1.0, "🅐",    None),
    # 3영역: 교수·학생 지원
    ("3-1", 3, "교수·학생 지원", "교원 확보 및 관리",    "정량", 1.5, "🅐",    "전임교원확보율"),
    ("3-2", 3, "교수·학생 지원", "교원 교육·연구 지원",  "혼합", 1.2, "🅐",    "교외연구비"),
    ("3-3", 3, "교수·학생 지원", "강의 지원",            "정량", 1.0, "🅐🅔",  "강의담당비율·강사강의료"),
    ("3-4", 3, "교수·학생 지원", "학생 상담·지원",       "정성", 1.0, "🅔",    None),
    ("3-5", 3, "교수·학생 지원", "장학금 지원",          "정량", 1.2, "🅐",    "장학금수혜율"),
    ("3-6", 3, "교수·학생 지원", "생활 지원",            "정량", 1.0, "🅐🅔",  "기숙사수용률"),
    # 4영역: 교육성과
    ("4-1", 4, "교육성과", "교육만족도",                 "혼합", 1.0, "🅔",    None),
    ("4-2", 4, "교육성과", "취업·진학 성과",             "정량", 1.5, "🅐",    "취업률"),
    ("4-3", 4, "교육성과", "학생 핵심역량 강화",         "혼합", 1.0, "🅔",    None),
    ("4-4", 4, "교육성과", "산학협력·사회공헌",          "정량", 1.2, "🅐🅔",  "기술이전·특허"),
    ("4-5", 4, "교육성과", "교육성과 환류 체계",         "정성", 1.0, "🅔",    None),
    ("4-6", 4, "교육성과", "질 관리 및 개선",            "정성", 1.0, "🅔",    None),
]

REF_INDICATOR_MAPPING = [
    # (criterion_id, indicator_code, name, unit, target, warning, higher_better)
    ("1-3", "edu_return_rate",          "교육비 환원율",         "%",  100.0, 80.0,  1),
    ("1-3", "edu_cost_per_student",     "학생 1인당 교육비",    "만원", None, None,  1),
    ("2-3", "freshman_enroll_rate",     "신입생 충원율",         "%",  100.0, 90.0,  1),
    ("2-3", "retention_rate",           "재학생 충원율",         "%",  100.0, 90.0,  1),
    ("2-5", "employment_rate",          "취업률",                "%",   70.0, 55.0,  1),
    ("3-1", "faculty_ratio",            "전임교원 확보율",       "%",  100.0, 90.0,  1),
    ("3-1", "student_per_faculty",      "전임교원 1인당 학생수", "명",  25.0, 30.0,  0),
    ("3-2", "research_fund",            "교원 1인당 교외연구비", "백만원", None, None, 1),
    ("3-3", "lecture_ratio",            "전임교원 강의담당 비율","%",   60.0, 50.0,  1),
    ("3-3", "avg_lecturer_fee_per_hour","시간당 강사강의료",    "원", None,  None,   1),
    ("3-5", "scholarship_rate",         "장학금 수혜율",         "%",   30.0, 20.0,  1),
    ("3-6", "dormitory_rate",           "기숙사 수용률",         "%",   20.0, 10.0,  1),
    ("4-2", "employment_rate",          "취업률 (4영역)",        "%",   70.0, 55.0,  1),
    ("4-4", "tech_transfer_revenue",    "기술이전 수입",        "백만원", None, None, 1),
    ("4-4", "patent_count",             "특허 출원·등록 수",    "건",  None, None,   1),
]


def get_conn(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection, schema_path: Path) -> None:
    """schema.sql DDL 실행."""
    if not schema_path.exists():
        print(f"❌ schema.sql 없음: {schema_path}")
        sys.exit(1)
    sql = schema_path.read_text(encoding="utf-8")
    conn.executescript(sql)
    conn.commit()
    print("  ✅ 스키마 생성 완료")


def seed_ref_data(conn: sqlite3.Connection) -> None:
    """기준 데이터 삽입 (ref_criteria, ref_indicator_mapping)."""
    # 기존 데이터 삭제 후 재삽입
    conn.execute("DELETE FROM ref_indicator_mapping")
    conn.execute("DELETE FROM ref_criteria")

    conn.executemany(
        """
        INSERT INTO ref_criteria
            (criterion_id, domain_no, domain_name, criterion_name,
             criterion_type, weight, data_source, note)
        VALUES (?,?,?,?,?,?,?,?)
        """,
        REF_CRITERIA,
    )

    conn.executemany(
        """
        INSERT INTO ref_indicator_mapping
            (criterion_id, indicator_code, indicator_name, unit,
             target_value, warning_value, higher_better)
        VALUES (?,?,?,?,?,?,?)
        """,
        REF_INDICATOR_MAPPING,
    )

    conn.commit()
    print(f"  ✅ 기준 데이터 삽입: 준거 {len(REF_CRITERIA)}개, 지표 매핑 {len(REF_INDICATOR_MAPPING)}개")


def validate_schema(conn: sqlite3.Connection) -> bool:
    """필수 테이블·뷰 존재 여부 검증."""
    required_tables = [
        "collection_log", "upload_log",
        "fact_faculty", "fact_finance", "fact_student", "fact_industry",
        "fact_internal_lecturer_fee", "fact_internal_staff",
        "fact_internal_tech_transfer", "fact_internal_patent",
        "fact_internal_dormitory",
        "ref_criteria", "ref_indicator_mapping",
    ]
    required_views = ["v_core_indicators"]

    ok = True
    for t in required_tables:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)
        ).fetchone()
        if exists:
            cnt = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            print(f"  ✅ 테이블 {t:<45} ({cnt}행)")
        else:
            print(f"  ❌ 테이블 없음: {t}")
            ok = False

    for v in required_views:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='view' AND name=?", (v,)
        ).fetchone()
        if exists:
            print(f"  ✅ 뷰     {v}")
        else:
            print(f"  ❌ 뷰 없음: {v}")
            ok = False

    return ok


def print_summary(db_path: str, conn: sqlite3.Connection) -> None:
    """DB 요약 출력."""
    size_kb = Path(db_path).stat().st_size // 1024 if Path(db_path).exists() else 0
    print(f"\n📊 DB 요약")
    print(f"  경로   : {Path(db_path).resolve()}")
    print(f"  크기   : {size_kb} KB")
    rows = conn.execute("SELECT COUNT(*) FROM collection_log").fetchone()[0]
    print(f"  수집이력: {rows}건")
    rows = conn.execute("SELECT COUNT(*) FROM upload_log").fetchone()[0]
    print(f"  업로드 : {rows}건")


def main():
    parser = argparse.ArgumentParser(description="IR 대시보드 DB 초기화")
    parser.add_argument("--db",       default=DB_DEFAULT, help=f"DB 경로 (기본: {DB_DEFAULT})")
    parser.add_argument("--validate", action="store_true",  help="스키마 검증만 수행")
    parser.add_argument("--seed",     action="store_true",  help="기준 데이터 시드 삽입")
    parser.add_argument("--reset",    action="store_true",  help="⚠️ DB 삭제 후 재생성")
    args = parser.parse_args()

    db_path = args.db

    if args.reset:
        if Path(db_path).exists():
            Path(db_path).unlink()
            print(f"🗑️  기존 DB 삭제: {db_path}")

    print(f"\n🔧 IR 대시보드 DB 초기화")
    print(f"  대상 DB: {db_path}")
    print(f"  스키마 : {SCHEMA_FILE}\n")

    conn = get_conn(db_path)

    if args.validate:
        print("🔍 스키마 검증:")
        ok = validate_schema(conn)
        print("\n" + ("✅ 검증 통과" if ok else "❌ 검증 실패"))
        conn.close()
        sys.exit(0 if ok else 1)

    # 스키마 생성
    print("📐 스키마 생성:")
    init_schema(conn, SCHEMA_FILE)

    # 기준 데이터 삽입
    if args.seed or True:   # 항상 seed 삽입 (초기화 시 필수)
        print("\n🌱 기준 데이터 삽입:")
        seed_ref_data(conn)

    # 검증
    print("\n🔍 스키마 검증:")
    validate_schema(conn)

    print_summary(db_path, conn)
    conn.close()

    print(f"\n✅ DB 초기화 완료: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("   다음 실행: streamlit run app.py")


if __name__ == "__main__":
    main()
