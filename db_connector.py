"""
db_connector.py — IR 대시보드 DB 조회 모듈
버전: v1  2026-02-21

v_core_indicators 뷰 및 참조 테이블 조회 기능 제공.
app.py에서 직접 import하여 사용.

사용 예:
    from db_connector import DBConnector
    db = DBConnector("./ir_dashboard.db")
    df = db.get_core_indicators(year=2024)
"""

import sqlite3
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

import pandas as pd

DB_DEFAULT = os.environ.get("IR_DB_PATH", "./ir_dashboard.db")


class DBConnector:
    """
    SQLite IR 데이터 웨어하우스 조회 클래스.

    Parameters
    ----------
    db_path : str
        SQLite DB 파일 경로
    """

    def __init__(self, db_path: str = DB_DEFAULT):
        self.db_path = db_path

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def db_exists(self) -> bool:
        return Path(self.db_path).exists()

    # ── 핵심 지표 ──────────────────────────────────────────────────

    def get_core_indicators(
        self,
        year: int = None,
        univ_code: str = None,
    ) -> pd.DataFrame:
        """
        v_core_indicators 뷰 조회.

        Returns
        -------
        DataFrame: 핵심 지표 전체 컬럼
        """
        if not self.db_exists():
            return pd.DataFrame()

        query = "SELECT * FROM v_core_indicators WHERE 1=1"
        params = []
        if year:
            query += " AND year = ?"
            params.append(year)
        if univ_code:
            query += " AND univ_code = ?"
            params.append(univ_code)
        query += " ORDER BY year DESC"

        with self._conn() as conn:
            return pd.read_sql_query(query, conn, params=params)

    def get_latest_indicators(self, univ_code: str = None) -> pd.Series:
        """최신 연도 핵심 지표 1행 반환."""
        df = self.get_core_indicators(univ_code=univ_code)
        if df.empty:
            return pd.Series(dtype=float)
        return df.sort_values("year", ascending=False).iloc[0]

    def get_indicator_trend(
        self,
        indicator_col: str,
        univ_code: str = None,
        years: int = 5,
    ) -> pd.DataFrame:
        """특정 지표의 연도별 추이 반환 (최근 N년)."""
        df = self.get_core_indicators(univ_code=univ_code)
        if df.empty or indicator_col not in df.columns:
            return pd.DataFrame()
        cols = ["year", indicator_col]
        result = df[cols].dropna(subset=[indicator_col]).sort_values("year", ascending=False).head(years)
        return result.sort_values("year")

    # ── 준거 기준 참조 데이터 ──────────────────────────────────────

    def get_criteria(self, domain_no: int = None) -> pd.DataFrame:
        """ref_criteria 조회."""
        if not self.db_exists():
            return pd.DataFrame()
        query = "SELECT * FROM ref_criteria"
        params = []
        if domain_no:
            query += " WHERE domain_no = ?"
            params.append(domain_no)
        query += " ORDER BY criterion_id"
        with self._conn() as conn:
            return pd.read_sql_query(query, conn, params=params)

    def get_indicator_mapping(self, criterion_id: str = None) -> pd.DataFrame:
        """ref_indicator_mapping 조회."""
        if not self.db_exists():
            return pd.DataFrame()
        query = """
            SELECT m.*, c.domain_name, c.criterion_name, c.criterion_type
            FROM ref_indicator_mapping m
            JOIN ref_criteria c ON m.criterion_id = c.criterion_id
        """
        params = []
        if criterion_id:
            query += " WHERE m.criterion_id = ?"
            params.append(criterion_id)
        with self._conn() as conn:
            return pd.read_sql_query(query, conn, params=params)

    # ── 달성률 계산 ─────────────────────────────────────────────────

    def calc_criterion_achievement(
        self,
        year: int = None,
        univ_code: str = None,
    ) -> pd.DataFrame:
        """
        준거별 달성률 계산.

        Returns
        -------
        DataFrame: [criterion_id, domain_no, domain_name, criterion_name,
                    achievement_rate, status, indicator_count, achieved_count]
        """
        indicators = self.get_latest_indicators(univ_code)
        mapping    = self.get_indicator_mapping()
        criteria   = self.get_criteria()

        if mapping.empty or criteria.empty:
            return pd.DataFrame()

        rows = []
        for _, crit in criteria.iterrows():
            crit_id  = crit["criterion_id"]
            crit_map = mapping[mapping["criterion_id"] == crit_id]

            # 정성 지표는 별도 처리 (DB에 값 없을 수 있음)
            if crit["criterion_type"] == "정성":
                rows.append({
                    "criterion_id":     crit_id,
                    "domain_no":        crit["domain_no"],
                    "domain_name":      crit["domain_name"],
                    "criterion_name":   crit["criterion_name"],
                    "criterion_type":   crit["criterion_type"],
                    "weight":           crit["weight"],
                    "achievement_rate": None,
                    "status":           "정성평가",
                    "indicator_count":  0,
                    "achieved_count":   0,
                })
                continue

            if crit_map.empty:
                continue

            achieved = 0
            total    = 0
            for _, ind in crit_map.iterrows():
                col = ind["indicator_code"]
                val = indicators.get(col)
                if val is None or pd.isna(val):
                    continue
                total += 1
                target  = ind["target_value"]
                warning = ind["warning_value"]
                h_better = bool(ind["higher_better"])

                if target is not None:
                    if h_better:
                        if val >= target:
                            achieved += 1
                        elif warning and val >= warning:
                            achieved += 0.5
                    else:
                        if val <= target:
                            achieved += 1
                        elif warning and val <= warning:
                            achieved += 0.5

            rate   = (achieved / total * 100) if total > 0 else None
            status = "달성" if (rate or 0) >= 80 else ("주의" if (rate or 0) >= 50 else "미달")

            rows.append({
                "criterion_id":     crit_id,
                "domain_no":        crit["domain_no"],
                "domain_name":      crit["domain_name"],
                "criterion_name":   crit["criterion_name"],
                "criterion_type":   crit["criterion_type"],
                "weight":           crit["weight"],
                "achievement_rate": rate,
                "status":           status if rate is not None else "데이터없음",
                "indicator_count":  total,
                "achieved_count":   achieved,
            })

        return pd.DataFrame(rows)

    def calc_domain_achievement(self, year: int = None, univ_code: str = None) -> pd.DataFrame:
        """영역별 평균 달성률."""
        df = self.calc_criterion_achievement(year, univ_code)
        if df.empty:
            return pd.DataFrame()
        df_q = df[df["achievement_rate"].notna()]
        if df_q.empty:
            return pd.DataFrame()
        return (
            df_q.groupby(["domain_no", "domain_name"])
            .agg(avg_achievement=("achievement_rate", "mean"),
                 criterion_count=("criterion_id", "count"))
            .reset_index()
            .sort_values("domain_no")
        )

    # ── 업로드 이력 ────────────────────────────────────────────────

    def get_upload_log(self, template_code: str = None, limit: int = 50) -> pd.DataFrame:
        """upload_log 조회."""
        if not self.db_exists():
            return pd.DataFrame()
        query = "SELECT * FROM upload_log"
        params = []
        if template_code:
            query += " WHERE template_code = ?"
            params.append(template_code)
        query += f" ORDER BY uploaded_at DESC LIMIT {limit}"
        with self._conn() as conn:
            return pd.read_sql_query(query, conn, params=params)

    def get_collection_log(self, package_key: str = None, limit: int = 50) -> pd.DataFrame:
        """collection_log 조회."""
        if not self.db_exists():
            return pd.DataFrame()
        query = "SELECT * FROM collection_log"
        params = []
        if package_key:
            query += " WHERE package_key = ?"
            params.append(package_key)
        query += f" ORDER BY collected_at DESC LIMIT {limit}"
        with self._conn() as conn:
            return pd.read_sql_query(query, conn, params=params)

    # ── 내부 파일 업로드 저장 ──────────────────────────────────────

    def save_upload(
        self,
        template_code: str,
        template_name: str,
        filename: str,
        df: pd.DataFrame,
        year: int,
        table_name: str,
    ) -> int:
        """
        업로드된 DataFrame을 지정 테이블에 저장하고 upload_log 기록.

        Returns
        -------
        int : 삽입된 행 수
        """
        if not self.db_exists():
            return 0

        rows_inserted = 0
        now = datetime.now().isoformat()

        with sqlite3.connect(self.db_path) as conn:
            try:
                # 데이터 저장
                df["year"] = year
                df.to_sql(table_name, conn, if_exists="append", index=False)
                rows_inserted = len(df)

                # 업로드 이력 기록
                conn.execute(
                    """
                    INSERT INTO upload_log
                        (template_code, template_name, filename, rows_inserted,
                         year, status, message, uploaded_at)
                    VALUES (?,?,?,?,?,?,?,?)
                    """,
                    (template_code, template_name, filename,
                     rows_inserted, year, "success", "", now),
                )
                conn.commit()
            except Exception as e:
                conn.execute(
                    """
                    INSERT INTO upload_log
                        (template_code, template_name, filename, rows_inserted,
                         year, status, message, uploaded_at)
                    VALUES (?,?,?,?,?,?,?,?)
                    """,
                    (template_code, template_name, filename,
                     0, year, "error", str(e), now),
                )
                conn.commit()
                raise

        return rows_inserted

    # ── DB 상태 요약 ───────────────────────────────────────────────

    def get_db_summary(self) -> dict:
        """DB 상태 요약 반환."""
        if not self.db_exists():
            return {"exists": False}

        summary = {"exists": True, "path": self.db_path}
        summary["size_kb"] = Path(self.db_path).stat().st_size // 1024

        tables = [
            "fact_faculty", "fact_finance", "fact_student", "fact_industry",
            "collection_log", "upload_log",
        ]
        with self._conn() as conn:
            for t in tables:
                try:
                    cnt = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    summary[t] = cnt
                except Exception:
                    summary[t] = -1

            # 최근 수집 시각
            row = conn.execute(
                "SELECT MAX(collected_at) FROM collection_log WHERE status='success'"
            ).fetchone()
            summary["last_collected"] = row[0] if row else None

            # 최근 업로드 시각
            row = conn.execute(
                "SELECT MAX(uploaded_at) FROM upload_log WHERE status='success'"
            ).fetchone()
            summary["last_uploaded"] = row[0] if row else None

        return summary

    def get_available_years(self) -> list:
        """데이터가 있는 연도 목록 반환."""
        if not self.db_exists():
            return []
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT DISTINCT year FROM v_core_indicators ORDER BY year DESC"
            ).fetchall()
        return [r[0] for r in rows]
