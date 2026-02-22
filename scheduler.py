"""
scheduler.py — 대학알리미 API 자동 수집 스케줄러 (P12)

실행 방법:
    # 1회 즉시 수집
    python scheduler.py --now

    # 스케줄 데몬 시작 (백그라운드)
    python scheduler.py --daemon

    # 수집 상태 확인
    python scheduler.py --status

    # 특정 패키지만 수집
    python scheduler.py --now --packages faculty finance

변경 이력:
    v1  2026-02-21  최초 작성 (P12)
"""

import os
import sys
import json
import logging
import argparse
import sqlite3
import time
import signal
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

# APScheduler (pip install apscheduler)
try:
    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
    HAS_SCHEDULER = True
except ImportError:
    HAS_SCHEDULER = False

# ── 로깅 설정 ─────────────────────────────────────────────────────
LOG_DIR = Path(os.environ.get("IR_LOG_DIR", "./logs"))
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_DIR / "scheduler.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger("ir_scheduler")

# ── 환경 설정 ─────────────────────────────────────────────────────
def _resolve_db_path() -> str:
    """
    DB 경로 자동 탐색 (우선순위):
      1. 환경변수 IR_DB_PATH
      2. 후보 경로 중 실제로 SQLite 연결에 성공하는 첫 번째 경로
      3. 기본 경로 (신규 생성용)
    0바이트·손상 파일은 SQLite 연결 시도로 걸러냅니다.
    """
    env_path = os.environ.get("IR_DB_PATH")
    if env_path:
        return env_path
    from pathlib import Path
    import sqlite3 as _sqlite3
    candidates = [
        Path(__file__).parent / "ir_dashboard.db",          # 프로젝트 폴더
        Path(__file__).parent.parent / "ir_dashboard.db",   # 상위 폴더 (샌드박스)
        Path.cwd() / "ir_dashboard.db",                     # 현재 작업 디렉터리
    ]
    for c in candidates:
        if not c.exists() or c.stat().st_size < 4096:       # 최소 SQLite 헤더 크기
            continue
        try:
            conn = _sqlite3.connect(str(c), timeout=2)
            conn.execute("SELECT 1 FROM ref_criteria LIMIT 1")
            conn.close()
            return str(c)
        except Exception:
            continue
    return str(candidates[0])   # 신규 생성 기본 경로

DB_PATH = _resolve_db_path()
API_KEY     = os.environ.get("IR_API_KEY", "")
UNIV_CODE   = os.environ.get("IR_UNIV_CODE", "")
UNIV_NAME   = os.environ.get("IR_UNIV_NAME", "")

# Streamlit secrets.toml에서 설정 로드 (fallback)
def _load_secrets() -> dict:
    """
    .streamlit/secrets.toml에서 API 키와 학교코드 로드.
    환경변수가 이미 설정된 경우 환경변수 우선.
    """
    secrets_path = Path(".streamlit/secrets.toml")
    if not secrets_path.exists():
        return {}
    try:
        import toml
        return toml.loads(secrets_path.read_text(encoding="utf-8"))
    except Exception:
        return {}

def get_config() -> dict:
    """API 키 및 학교코드 설정 반환."""
    cfg = {
        "api_key":     API_KEY,
        "univ_code":   UNIV_CODE,
        "univ_name":   UNIV_NAME,
        "db_path":     DB_PATH,
    }
    if not cfg["api_key"]:
        secrets = _load_secrets()
        cfg["api_key"]   = secrets.get("academyinfo", {}).get("api_key", "")
        cfg["univ_code"] = secrets.get("app", {}).get("university_code", "")
        cfg["univ_name"] = secrets.get("app", {}).get("university_name", "")
    return cfg


# ── 수집 패키지 정의 ───────────────────────────────────────────────
COLLECTION_PACKAGES = [
    {
        "key":         "faculty",
        "name":        "교원·연구 현황",
        "description": "전임교원 확보율, 1인당 학생수, 연구실적, 교외연구비",
        "api_class":   "EducationResearchService",
        "methods": [
            ("get_faculty_status",         "전임교원 현황",         "6-가"),
            ("get_faculty_student_ratio",  "전임교원 1인당 학생수",  "6-나"),
            ("get_research_results",       "연구실적",              "7-가"),
            ("get_research_fund",          "교외연구비",            "12-가"),
            ("get_lecture_ratio",          "전임교원 강의담당 비율", "12-나-2"),
        ],
        "schedule": "0 3 1 5 *",   # 매년 5월 1일 03:00
    },
    {
        "key":         "finance",
        "name":        "재정 현황",
        "description": "예결산, 학생 1인당 교육비, 교육비 환원율",
        "api_class":   "FinancesService",
        "methods": [
            ("get_budget_settlement",      "예결산 내역",           "8"),
            ("get_edu_cost_per_student",   "학생 1인당 교육비",     "9-나"),
        ],
        "schedule": "0 4 1 5 *",
    },
    {
        "key":         "student",
        "name":        "학생 현황",
        "description": "충원율, 취업률, 장학금",
        "api_class":   "StudentService",
        "methods": [
            ("get_enrollment_rate",        "신입생·재학생 충원율",   "4-라"),
            ("get_employment_rate",        "취업률",                "5-다"),
            ("get_scholarship_status",     "장학금 수혜 현황",       "12-다-1"),
        ],
        "schedule": "0 5 1 5 *",
    },
    {
        "key":         "industry",
        "name":        "산학협력 현황",
        "description": "기술이전, 특허, 기숙사 (파일 다운로드 병행)",
        "api_class":   "IndustryAcademicCooperationService",
        "methods": [
            ("get_social_service",         "사회봉사 역량",          "12-마"),
        ],
        "schedule": "0 6 1 5 *",
    },
    {
        "key":         "basic",
        "name":        "기본 정보",
        "description": "학교 발전계획, 대학 평가결과",
        "api_class":   "BasicInformationService",
        "methods": [
            ("get_development_plan",       "학교 발전계획",          "11-가"),
            ("get_eval_results",           "대학 평가 결과",          "14-자"),
            ("get_regulations",            "학교규칙·운영규정",       "1-가"),
        ],
        "schedule": "0 7 1 5 *",
    },
]

PKG_MAP = {p["key"]: p for p in COLLECTION_PACKAGES}


# ── DB 수집 이력 관리 ──────────────────────────────────────────────
def _get_last_run(package_key: str) -> Optional[datetime]:
    """collection_log에서 최근 성공 수집 시각 조회."""
    try:
        conn = sqlite3.connect(DB_PATH)
        row = conn.execute(
            """
            SELECT collected_at FROM collection_log
            WHERE package_key = ? AND status = 'success'
            ORDER BY collected_at DESC LIMIT 1
            """,
            (package_key,),
        ).fetchone()
        conn.close()
        if row:
            return datetime.fromisoformat(row[0])
    except Exception:
        pass
    return None


def _log_collection(
    package_key: str,
    status: str,          # 'success' | 'error' | 'partial'
    rows_collected: int,
    message: str = "",
    year: int = None,
) -> None:
    """collection_log 테이블에 수집 이력 기록."""
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            """
            INSERT INTO collection_log
                (package_key, status, rows_collected, message, year, collected_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                package_key, status, rows_collected, message,
                year or datetime.now().year,
                datetime.now().isoformat(),
            ),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.warning(f"collection_log 기록 실패: {e}")


# ── 단일 패키지 수집 실행 ─────────────────────────────────────────
def collect_package(
    package_key: str,
    client,
    year: int = None,
    force: bool = False,
) -> dict:
    """
    단일 패키지 수집 실행.

    Returns
    -------
    dict: {status, rows, message, elapsed_sec}
    """
    pkg = PKG_MAP.get(package_key)
    if pkg is None:
        return {"status": "error", "message": f"알 수 없는 패키지: {package_key}"}

    cfg = get_config()
    univ_code = cfg["univ_code"]
    year = year or datetime.now().year

    logger.info(f"[{package_key}] 수집 시작 — {pkg['name']} ({year})")
    start = time.time()

    if not force:
        last_run = _get_last_run(package_key)
        if last_run and (datetime.now() - last_run).days < 30:
            msg = f"최근 수집 완료({last_run.date()}) — 스킵 (force=True로 강제 실행)"
            logger.info(f"[{package_key}] {msg}")
            return {"status": "skipped", "message": msg, "rows": 0, "elapsed_sec": 0}

    total_rows = 0
    errors = []

    for method_name, desc, disclosure_no in pkg["methods"]:
        method = getattr(client, method_name, None)
        if method is None:
            errors.append(f"{method_name} 함수 없음")
            logger.warning(f"  ⚠️  {method_name} 미구현 — 스킵")
            continue

        try:
            logger.info(f"  📡 {desc} (공시 {disclosure_no}) 수집 중...")
            result = method(university_code=univ_code, year=year)

            if result is None:
                errors.append(f"{desc}: 결과 없음")
                continue

            # 결과 저장 (dict → DB insert via client 내부 또는 직접)
            rows = _save_to_db(package_key, method_name, result, year, univ_code)
            total_rows += rows
            logger.info(f"  ✅ {desc}: {rows}행 저장")

        except Exception as e:
            err_msg = f"{desc}: {type(e).__name__}: {e}"
            errors.append(err_msg)
            logger.error(f"  ❌ {err_msg}")

    elapsed = round(time.time() - start, 2)
    status = "success" if not errors else ("partial" if total_rows > 0 else "error")
    message = "; ".join(errors) if errors else f"{total_rows}행 수집 완료"

    _log_collection(package_key, status, total_rows, message, year)
    logger.info(
        f"[{package_key}] 완료 — 상태={status}, {total_rows}행, {elapsed}초"
    )

    return {
        "status":       status,
        "rows":         total_rows,
        "message":      message,
        "elapsed_sec":  elapsed,
        "errors":       errors,
    }


def _as_list(data) -> list:
    """API 반환값을 항상 리스트로 정규화."""
    if data is None:
        return []
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return [data]
    return []


def _upsert(conn: sqlite3.Connection, table: str, year: int,
            univ_code: str, now: str, **kwargs) -> None:
    """
    팩트 테이블 UPSERT (INSERT OR IGNORE → UPDATE).

    - INSERT OR IGNORE: (year, univ_code) 행이 없으면 생성
    - UPDATE: kwargs에 있는 컬럼만 갱신 (None 값은 건너뜀)
    - collected_at은 항상 최신 시각으로 갱신
    """
    # 행 확보
    conn.execute(
        f"INSERT OR IGNORE INTO {table} (year, univ_code, collected_at)"
        f" VALUES (?, ?, ?)",
        (year, univ_code, now),
    )
    # None이 아닌 컬럼만 UPDATE
    updates = {k: v for k, v in kwargs.items() if v is not None}
    if updates:
        updates["collected_at"] = now          # 항상 갱신
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [year, univ_code]
        conn.execute(
            f"UPDATE {table} SET {set_clause}"
            f" WHERE year = ? AND univ_code = ?",
            values,
        )


def _save_to_db(
    package_key: str,
    method_name: str,
    data,
    year: int,
    univ_code: str,
) -> int:
    """
    API 응답 데이터를 해당 팩트 테이블에 UPSERT 저장. (P11 완성 버전)

    각 메서드의 파싱 결과를 올바른 팩트 테이블 컬럼에 저장하며,
    동일 (year, univ_code) 행에 여러 메서드 결과를 누적 기록합니다.
    """
    rows_list = _as_list(data)
    if not rows_list:
        logger.debug(f"  [{method_name}] 저장할 데이터 없음 — 스킵")
        return 0

    try:
        conn = sqlite3.connect(DB_PATH)
        now = datetime.now().isoformat()
        saved = 0

        # ── 교원 관련 → fact_faculty ───────────────────────────────
        if method_name == "get_faculty_status":
            for row in rows_list:
                uc = row.get("univ_code") or univ_code
                _upsert(conn, "fact_faculty", year, uc, now,
                        total_faculty    = row.get("total_faculty"),
                        required_faculty = row.get("required_faculty"),
                        faculty_ratio    = row.get("faculty_ratio"))
                saved += 1

        elif method_name == "get_faculty_student_ratio":
            for row in rows_list:
                uc = row.get("univ_code") or univ_code
                _upsert(conn, "fact_faculty", year, uc, now,
                        student_per_faculty = row.get("student_per_faculty"))
                saved += 1

        elif method_name == "get_lecture_ratio":
            for row in rows_list:
                uc = row.get("univ_code") or univ_code
                _upsert(conn, "fact_faculty", year, uc, now,
                        lecture_ratio = row.get("lecture_ratio"))
                saved += 1

        elif method_name == "get_research_fund":
            for row in rows_list:
                uc = row.get("univ_code") or univ_code
                _upsert(conn, "fact_faculty", year, uc, now,
                        research_fund = row.get("research_fund"))
                saved += 1

        # ── 연구 실적 (정성) → fact 저장 없음, 이력만 기록 ─────────
        elif method_name == "get_research_results":
            saved = len(rows_list)   # 건수만 반환

        # ── 재정 관련 → fact_finance ──────────────────────────────
        elif method_name == "get_edu_cost_per_student":
            for row in rows_list:
                uc = row.get("univ_code") or univ_code
                _upsert(conn, "fact_finance", year, uc, now,
                        edu_cost_per_student = row.get("edu_cost_per_student"))
                saved += 1

        elif method_name == "get_scholarship_status":
            for row in rows_list:
                uc = row.get("univ_code") or univ_code
                _upsert(conn, "fact_finance", year, uc, now,
                        scholarship_rate = row.get("scholarship_rate"))
                saved += 1

        elif method_name == "get_budget_settlement":
            # 예결산 원시 응답 → 수입/지출 합계 추출 (다양한 필드명 시도)
            # ⚠️ P11: 실제 API 응답 확인 후 필드명 업데이트 필요
            REVENUE_KEYS = [
                "suipHapGye", "suip", "totalRevenue", "revenue",
                "suipTot", "totRevenue",
            ]
            EXPENSE_KEYS = [
                "jiChulHapGye", "jichul", "totalExpenditure", "expenditure",
                "jichulTot", "totExpenditure",
            ]
            total_rev, total_exp = None, None
            for item in rows_list:
                if total_rev is None:
                    for k in REVENUE_KEYS:
                        v = item.get(k)
                        if v not in (None, "", 0):
                            try:
                                total_rev = float(str(v).replace(",", ""))
                            except ValueError:
                                pass
                            break
                if total_exp is None:
                    for k in EXPENSE_KEYS:
                        v = item.get(k)
                        if v not in (None, "", 0):
                            try:
                                total_exp = float(str(v).replace(",", ""))
                            except ValueError:
                                pass
                            break
                if total_rev is not None and total_exp is not None:
                    break
            if total_rev is not None or total_exp is not None:
                _upsert(conn, "fact_finance", year, univ_code, now,
                        total_revenue      = total_rev,
                        total_expenditure  = total_exp)
                saved += 1
            else:
                logger.warning(
                    f"  [get_budget_settlement] 수입/지출 필드를 찾지 못함."
                    f" 실제 키: {list(rows_list[0].keys()) if rows_list else '없음'}"
                )
                # raw JSON을 collection_log에 저장해 추후 분석 가능하게
                raw_preview = json.dumps(
                    rows_list[:2], ensure_ascii=False
                )[:2000]
                conn.execute(
                    """UPDATE collection_log SET raw_response = ?
                       WHERE package_key = ? AND year = ?
                       ORDER BY collected_at DESC LIMIT 1""",
                    (raw_preview, package_key, year),
                )

        # ── 학생 관련 → fact_student ──────────────────────────────
        elif method_name == "get_enrollment_rate":
            for row in rows_list:
                uc = row.get("univ_code") or univ_code
                _upsert(conn, "fact_student", year, uc, now,
                        freshman_capacity    = row.get("freshman_capacity"),
                        freshman_enrolled    = row.get("freshman_enrolled"),
                        freshman_enroll_rate = row.get("freshman_enroll_rate"),
                        current_capacity     = row.get("current_capacity"),
                        current_enrolled     = row.get("current_enrolled"),
                        retention_rate       = row.get("retention_rate"))
                saved += 1

        elif method_name == "get_employment_rate":
            for row in rows_list:
                uc = row.get("univ_code") or univ_code
                _upsert(conn, "fact_student", year, uc, now,
                        employment_rate = row.get("employment_rate"))
                saved += 1

        # ── 산학협력 → fact_industry ──────────────────────────────
        elif method_name == "get_social_service":
            # 사회봉사 점수 추출 (다양한 필드명 시도)
            SCORE_KEYS = [
                "bongsaScore", "socialServiceScore", "score",
                "봉사점수", "봉사활동점수",
            ]
            for item in rows_list:
                score = None
                for k in SCORE_KEYS:
                    v = item.get(k)
                    if v not in (None, "", 0):
                        try:
                            score = float(str(v).replace(",", ""))
                        except ValueError:
                            pass
                        break
                if score is not None:
                    _upsert(conn, "fact_industry", year, univ_code, now,
                            social_service_score = score)
                    saved += 1
                    break
            if saved == 0:
                logger.warning(
                    f"  [get_social_service] 점수 필드를 찾지 못함."
                    f" 실제 키: {list(rows_list[0].keys()) if rows_list else '없음'}"
                )
                raw_preview = json.dumps(
                    rows_list[:2], ensure_ascii=False
                )[:2000]
                conn.execute(
                    """UPDATE collection_log SET raw_response = ?
                       WHERE package_key = ? AND year = ?
                       ORDER BY collected_at DESC LIMIT 1""",
                    (raw_preview, package_key, year),
                )

        # ── 정성 항목 (발전계획, 평가결과, 규정) → DB 저장 없음 ────
        elif method_name in (
            "get_development_plan", "get_eval_results", "get_regulations"
        ):
            logger.info(
                f"  [{method_name}] 정성 항목 — DB 저장 생략 ({len(rows_list)}건)"
            )
            saved = len(rows_list)

        else:
            logger.warning(f"  [{method_name}] 알 수 없는 메서드 — 건너뜀")
            saved = 0

        conn.commit()
        conn.close()
        return saved

    except Exception as e:
        logger.error(f"DB 저장 오류 ({method_name}): {type(e).__name__}: {e}")
        return 0


# ── 전체 수집 실행 ────────────────────────────────────────────────
def collect_all(
    packages: list = None,
    year: int = None,
    force: bool = False,
) -> dict:
    """
    모든(또는 지정) 패키지 순차 수집.

    Parameters
    ----------
    packages : list of str, optional
        None이면 전체 패키지 수집
    year : int, optional
    force : bool
        최근 수집 이력 무시하고 강제 재수집
    """
    cfg = get_config()
    if not cfg["api_key"]:
        logger.error("❌ API 키가 설정되지 않았습니다.")
        logger.error("   .streamlit/secrets.toml 또는 IR_API_KEY 환경변수를 설정하세요.")
        return {"status": "error", "message": "API 키 없음"}

    if not cfg["univ_code"]:
        logger.error("❌ 학교코드(IR_UNIV_CODE)가 설정되지 않았습니다.")
        return {"status": "error", "message": "학교코드 없음"}

    # AcademyInfoClient 초기화
    try:
        from academyinfo_client import AcademyInfoClient
        client = AcademyInfoClient(
            api_key=cfg["api_key"],
            university_code=cfg["univ_code"],
        )
    except ImportError:
        logger.error("academyinfo_client.py를 찾을 수 없습니다.")
        return {"status": "error", "message": "academyinfo_client 없음"}
    except Exception as e:
        logger.error(f"클라이언트 초기화 실패: {e}")
        return {"status": "error", "message": str(e)}

    target_packages = packages or [p["key"] for p in COLLECTION_PACKAGES]
    year = year or datetime.now().year

    logger.info("=" * 60)
    logger.info(f"🚀 대학알리미 API 수집 시작")
    logger.info(f"   대학: {cfg.get('univ_name', cfg['univ_code'])}")
    logger.info(f"   기준연도: {year}")
    logger.info(f"   패키지: {', '.join(target_packages)}")
    logger.info("=" * 60)

    results = {}
    total_start = time.time()

    for pkg_key in target_packages:
        if pkg_key not in PKG_MAP:
            logger.warning(f"알 수 없는 패키지 키: {pkg_key} — 스킵")
            continue
        result = collect_package(pkg_key, client, year=year, force=force)
        results[pkg_key] = result
        time.sleep(0.5)  # API 호출 간격 (rate limit 방지)

    total_elapsed = round(time.time() - total_start, 2)
    success_cnt = sum(1 for r in results.values() if r.get("status") == "success")
    total_rows  = sum(r.get("rows", 0) for r in results.values())

    summary = {
        "status":        "success" if success_cnt == len(target_packages) else "partial",
        "total_packages": len(target_packages),
        "success":       success_cnt,
        "total_rows":    total_rows,
        "elapsed_sec":   total_elapsed,
        "collected_at":  datetime.now().isoformat(),
        "details":       results,
    }

    logger.info("=" * 60)
    logger.info(f"✅ 수집 완료: {success_cnt}/{len(target_packages)} 패키지")
    logger.info(f"   총 수집 행수: {total_rows}")
    logger.info(f"   소요 시간: {total_elapsed}초")
    logger.info("=" * 60)

    # 수집 결과를 JSON 파일로 저장
    result_path = LOG_DIR / f"collection_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    result_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info(f"📄 수집 결과 저장: {result_path}")

    return summary


# ── 스케줄러 설정 ─────────────────────────────────────────────────
def build_scheduler(
    year: int = None,
    force: bool = False,
) -> "BlockingScheduler":
    """APScheduler 인스턴스 생성 및 잡 등록."""
    if not HAS_SCHEDULER:
        raise ImportError(
            "apscheduler 미설치. `pip install apscheduler` 실행 후 재시도."
        )

    scheduler = BlockingScheduler(timezone="Asia/Seoul")

    for pkg in COLLECTION_PACKAGES:
        # cron 문자열 파싱 (예: "0 3 1 5 *")
        parts = pkg["schedule"].split()
        trigger = CronTrigger(
            minute=parts[0],
            hour=parts[1],
            day=parts[2],
            month=parts[3],
            day_of_week=parts[4] if parts[4] != "*" else None,
            timezone="Asia/Seoul",
        )

        # 패키지별 수집 잡 등록
        def _make_job(key):
            def job_func():
                logger.info(f"⏰ 스케줄 트리거: {key}")
                collect_all(packages=[key], year=year, force=force)
            job_func.__name__ = f"collect_{key}"
            return job_func

        scheduler.add_job(
            _make_job(pkg["key"]),
            trigger=trigger,
            id=f"collect_{pkg['key']}",
            name=f"대학알리미 수집: {pkg['name']}",
            replace_existing=True,
            misfire_grace_time=3600,   # 1시간 내 실행 누락 허용
        )
        logger.info(
            f"  📅 잡 등록: {pkg['name']} — cron({pkg['schedule']})"
        )

    # 연간 종합 수집 (매년 5월 1일 02:00)
    scheduler.add_job(
        lambda: collect_all(year=year, force=True),
        CronTrigger(month=5, day=1, hour=2, minute=0, timezone="Asia/Seoul"),
        id="collect_all_annual",
        name="연간 전체 수집",
        replace_existing=True,
    )

    return scheduler


def print_schedule() -> None:
    """등록 예정 스케줄 출력."""
    print("\n📅 수집 스케줄")
    print("=" * 70)
    print(f"{'패키지':<20} {'설명':<30} {'cron':<15}")
    print("-" * 70)
    for pkg in COLLECTION_PACKAGES:
        print(f"{pkg['key']:<20} {pkg['name']:<30} {pkg['schedule']:<15}")
    print("-" * 70)
    print("collect_all_annual   연간 전체 수집              0 2 1 5 *")
    print("=" * 70)
    print("⏰ 모든 스케줄은 KST(Asia/Seoul) 기준")
    print()


def print_status() -> None:
    """최근 수집 이력 출력."""
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            """
            SELECT package_key, status, rows_collected, message, collected_at
            FROM collection_log
            ORDER BY collected_at DESC
            LIMIT 20
            """,
        ).fetchall()
        conn.close()
    except Exception as e:
        print(f"❌ DB 조회 실패: {e}")
        return

    print("\n📊 최근 수집 이력 (최대 20건)")
    print("=" * 90)
    print(f"{'패키지':<20} {'상태':<10} {'행수':>6} {'수집 시각':<22} 메시지")
    print("-" * 90)
    for r in rows:
        status_icon = {"success": "✅", "error": "❌", "partial": "⚠️", "skipped": "⏭"}.get(r[1], "?")
        msg = (r[3] or "")[:35]
        print(f"{r[0]:<20} {status_icon} {r[1]:<8} {r[2]:>6} {r[4]:<22} {msg}")
    if not rows:
        print("(이력 없음)")
    print("=" * 90)
    print()


# ── graceful shutdown ──────────────────────────────────────────────
_scheduler_instance = None

def _handle_signal(signum, frame):
    logger.info(f"시그널 {signum} 수신 — 스케줄러 종료 중...")
    if _scheduler_instance and _scheduler_instance.running:
        _scheduler_instance.shutdown(wait=False)
    sys.exit(0)


# ── CLI 진입점 ────────────────────────────────────────────────────
def main():
    global _scheduler_instance

    parser = argparse.ArgumentParser(
        description="IR 대시보드 — 대학알리미 API 수집 스케줄러"
    )
    parser.add_argument(
        "--now",
        action="store_true",
        help="즉시 1회 수집 실행",
    )
    parser.add_argument(
        "--daemon",
        action="store_true",
        help="스케줄 데몬 시작 (블로킹)",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="최근 수집 이력 출력",
    )
    parser.add_argument(
        "--schedule",
        action="store_true",
        help="등록 예정 스케줄 출력",
    )
    parser.add_argument(
        "--packages",
        nargs="+",
        metavar="PKG",
        help=f"수집할 패키지 키. 선택 가능: {', '.join(PKG_MAP.keys())}",
    )
    parser.add_argument(
        "--year",
        type=int,
        default=None,
        help="수집 기준 연도 (기본: 현재 연도)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="최근 수집 이력 무시하고 강제 재수집",
    )

    args = parser.parse_args()

    if args.schedule:
        print_schedule()
        return

    if args.status:
        print_status()
        return

    if args.now:
        result = collect_all(
            packages=args.packages,
            year=args.year,
            force=args.force,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    if args.daemon:
        if not HAS_SCHEDULER:
            print("❌ apscheduler 미설치.")
            print("   pip install apscheduler")
            sys.exit(1)

        print_schedule()
        logger.info("🕐 스케줄러 시작 (Ctrl+C로 종료)")

        signal.signal(signal.SIGINT, _handle_signal)
        signal.signal(signal.SIGTERM, _handle_signal)

        _scheduler_instance = build_scheduler(year=args.year, force=args.force)
        _scheduler_instance.start()
        return

    # 인자 없으면 도움말 출력
    parser.print_help()
    print()
    print_schedule()
    print_status()


if __name__ == "__main__":
    main()
