-- schema.sql — IR 대시보드 SQLite 데이터 웨어하우스 DDL
-- 버전: v1  2026-02-21
-- ────────────────────────────────────────────────────────────────

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- ── 1. 수집 이력 ──────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS collection_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    package_key     TEXT    NOT NULL,          -- faculty | finance | student | industry | basic
    status          TEXT    NOT NULL,          -- success | error | partial | skipped
    rows_collected  INTEGER NOT NULL DEFAULT 0,
    message         TEXT,
    year            INTEGER,
    raw_response    TEXT,                      -- 임시 raw JSON (P11 이후 제거)
    collected_at    TEXT    NOT NULL           -- ISO 8601
);

CREATE INDEX IF NOT EXISTS idx_clog_pkg_at ON collection_log(package_key, collected_at DESC);

-- ── 2. 내부 파일 업로드 이력 ───────────────────────────────────────

CREATE TABLE IF NOT EXISTS upload_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    template_code   TEXT    NOT NULL,          -- T1~T5
    template_name   TEXT    NOT NULL,
    filename        TEXT    NOT NULL,
    rows_inserted   INTEGER NOT NULL DEFAULT 0,
    year            INTEGER,
    status          TEXT    NOT NULL DEFAULT 'success',
    message         TEXT,
    uploaded_at     TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ulog_code ON upload_log(template_code, uploaded_at DESC);

-- ── 3. 교원 현황 팩트 (대학알리미: 전임교원 확보율·1인당 학생수·강의 비율 등) ──

CREATE TABLE IF NOT EXISTS fact_faculty (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    year                INTEGER NOT NULL,
    univ_code           TEXT    NOT NULL,
    total_faculty       INTEGER,               -- 전임교원 수
    required_faculty    INTEGER,               -- 법정 필요 교원 수
    faculty_ratio       REAL,                  -- 전임교원 확보율 (%)
    student_count       INTEGER,               -- 재학생 수
    student_per_faculty REAL,                  -- 전임교원 1인당 학생 수
    lecture_ratio       REAL,                  -- 전임교원 강의담당 비율 (%)
    research_fund       REAL,                  -- 교원 1인당 교외연구비 (백만원)
    source              TEXT    DEFAULT 'api', -- api | file
    collected_at        TEXT    NOT NULL,
    UNIQUE(year, univ_code)
);

-- ── 4. 재정 팩트 ──────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS fact_finance (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    year                INTEGER NOT NULL,
    univ_code           TEXT    NOT NULL,
    total_revenue       REAL,                  -- 총 수입 (백만원)
    total_expenditure   REAL,                  -- 총 지출 (백만원)
    edu_cost_per_student REAL,                 -- 학생 1인당 교육비 (만원)
    edu_return_rate     REAL,                  -- 교육비 환원율 (%)
    scholarship_rate    REAL,                  -- 장학금 수혜율 (%)
    source              TEXT    DEFAULT 'api',
    collected_at        TEXT    NOT NULL,
    UNIQUE(year, univ_code)
);

-- ── 5. 학생 현황 팩트 ──────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS fact_student (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    year                    INTEGER NOT NULL,
    univ_code               TEXT    NOT NULL,
    freshman_capacity       INTEGER,           -- 신입생 모집정원
    freshman_enrolled       INTEGER,           -- 신입생 실입학자
    freshman_enroll_rate    REAL,              -- 신입생 충원율 (%)
    current_capacity        INTEGER,           -- 재학 기준 정원
    current_enrolled        INTEGER,           -- 재학생 수
    retention_rate          REAL,              -- 재학생 충원율 (%)
    employment_rate         REAL,              -- 취업률 (%)
    source                  TEXT    DEFAULT 'api',
    collected_at            TEXT    NOT NULL,
    UNIQUE(year, univ_code)
);

-- ── 6. 산학협력 팩트 ──────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS fact_industry (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    year                INTEGER NOT NULL,
    univ_code           TEXT    NOT NULL,
    patent_count        INTEGER,               -- 특허 출원·등록 수
    tech_transfer_revenue REAL,               -- 기술이전 수입 (백만원)
    contract_count      INTEGER,               -- 기술이전 계약 건수
    social_service_score REAL,                -- 사회봉사 점수
    dormitory_capacity  INTEGER,              -- 기숙사 수용 인원
    dormitory_rate      REAL,                 -- 기숙사 수용률 (%)
    source              TEXT    DEFAULT 'api',
    collected_at        TEXT    NOT NULL,
    UNIQUE(year, univ_code)
);

-- ── 7. 내부 업로드: T1 강사강의료 ─────────────────────────────────

CREATE TABLE IF NOT EXISTS fact_internal_lecturer_fee (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    year                INTEGER NOT NULL,
    semester            TEXT,                  -- 1학기 | 2학기
    dept_code           TEXT,
    dept_name           TEXT,
    lecturer_count      INTEGER,
    total_fee           REAL,                  -- 강의료 합계 (원)
    avg_fee_per_hour    REAL,                  -- 시간당 평균 강의료 (원)
    upload_id           INTEGER REFERENCES upload_log(id),
    UNIQUE(year, semester, dept_code)
);

-- ── 8. 내부 업로드: T2 직원 현황 ─────────────────────────────────

CREATE TABLE IF NOT EXISTS fact_internal_staff (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    year                INTEGER NOT NULL,
    dept_code           TEXT,
    dept_name           TEXT,
    staff_type          TEXT,                  -- 정규직 | 계약직
    gender              TEXT,                  -- 남 | 여
    count               INTEGER,
    upload_id           INTEGER REFERENCES upload_log(id),
    UNIQUE(year, dept_code, staff_type, gender)
);

-- ── 9. 내부 업로드: T3 기술이전 수입 계약 ────────────────────────

CREATE TABLE IF NOT EXISTS fact_internal_tech_transfer (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    year                INTEGER NOT NULL,
    contract_date       TEXT,
    tech_name           TEXT,
    partner_name        TEXT,
    contract_amount     REAL,                  -- 계약금 (원)
    royalty_amount      REAL,                  -- 당해연도 실수령액 (원)
    upload_id           INTEGER REFERENCES upload_log(id)
);

-- ── 10. 내부 업로드: T4 특허 출원·등록 ──────────────────────────

CREATE TABLE IF NOT EXISTS fact_internal_patent (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    year                INTEGER NOT NULL,
    patent_type         TEXT,                  -- 출원 | 등록
    patent_no           TEXT,
    title               TEXT,
    inventor            TEXT,
    application_date    TEXT,
    registration_date   TEXT,
    upload_id           INTEGER REFERENCES upload_log(id)
);

-- ── 11. 내부 업로드: T5 기숙사 수용 현황 ──────────────────────────

CREATE TABLE IF NOT EXISTS fact_internal_dormitory (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    year                INTEGER NOT NULL,
    dorm_name           TEXT,
    total_rooms         INTEGER,
    capacity_persons    INTEGER,               -- 수용 인원
    current_residents   INTEGER,               -- 현재 입주자
    occupancy_rate      REAL,                  -- 점유율 (%)
    upload_id           INTEGER REFERENCES upload_log(id),
    UNIQUE(year, dorm_name)
);

-- ── 12. 핵심 지표 통합 뷰 (v_core_indicators) ────────────────────
-- app.py의 준거별 현황 탭에서 직접 사용하는 핵심 뷰

CREATE VIEW IF NOT EXISTS v_core_indicators AS
SELECT
    f.year,
    f.univ_code,
    -- 교원 지표
    f.faculty_ratio,
    f.student_per_faculty,
    f.lecture_ratio,
    f.research_fund,
    -- 재정 지표
    fn.edu_cost_per_student,
    fn.edu_return_rate,
    fn.scholarship_rate,
    -- 학생 지표
    s.freshman_enroll_rate,
    s.retention_rate,
    s.employment_rate,
    -- 산학협력 지표
    i.dormitory_rate,
    i.tech_transfer_revenue,
    i.patent_count,
    -- 내부 강사강의료 지표
    (
        SELECT AVG(avg_fee_per_hour)
        FROM fact_internal_lecturer_fee lf
        WHERE lf.year = f.year
    ) AS avg_lecturer_fee_per_hour
FROM fact_faculty f
LEFT JOIN fact_finance fn  ON f.year = fn.year AND f.univ_code = fn.univ_code
LEFT JOIN fact_student s   ON f.year = s.year  AND f.univ_code = s.univ_code
LEFT JOIN fact_industry i  ON f.year = i.year  AND f.univ_code = i.univ_code;

-- ── 13. 4주기 준거 기준 테이블 (정적 참조 데이터) ─────────────────

CREATE TABLE IF NOT EXISTS ref_criteria (
    criterion_id    TEXT    PRIMARY KEY,       -- 예: "1-1"
    domain_no       INTEGER NOT NULL,          -- 영역 번호 1~4
    domain_name     TEXT    NOT NULL,
    criterion_name  TEXT    NOT NULL,
    criterion_type  TEXT    NOT NULL,          -- 정량 | 정성 | 혼합
    weight          REAL    DEFAULT 1.0,
    data_source     TEXT,                      -- 데이터 소스 코드
    note            TEXT
);

CREATE TABLE IF NOT EXISTS ref_indicator_mapping (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    criterion_id    TEXT    REFERENCES ref_criteria(criterion_id),
    indicator_code  TEXT    NOT NULL,          -- v_core_indicators 컬럼명
    indicator_name  TEXT    NOT NULL,
    unit            TEXT,
    target_value    REAL,
    warning_value   REAL,
    higher_better   INTEGER DEFAULT 1         -- 1=높을수록 좋음, 0=낮을수록 좋음
);
