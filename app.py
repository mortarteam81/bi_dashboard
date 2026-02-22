"""
app.py — IR 대시보드 (대학기관평가인증 4주기 준비)
버전: v3  2026-02-21

실행:
    streamlit run app.py

탭 구성:
    탭1  📊 준거별 현황     — 4개 영역 × 24개 준거 모니터링
    탭2  📈 지표 상세       — 개별 지표 게이지·추이
    탭3  📁 데이터 업로드   — 내부 파일 업로드 (T1~T5)
    탭4  📅 평가 일정       — D-day, Gantt
    탭5  🔧 API 설정·검증   — 대학알리미 API 키 설정
    탭6  ℹ️ 시스템 정보     — 버전 이력, DB 상태
    탭7  🏫 대학 비교분석   — 동종 대학 벤치마킹 (P13)
"""

import os
import io
import sqlite3
from datetime import datetime, date
from pathlib import Path

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots

from db_connector import DBConnector
from academyinfo_client import AcademyInfoClient

# ── P13 비교분석 탭 ───────────────────────────────────────
from tab_comparison import render_comparison_tab
# ─────────────────────────────────────────────────────────

# ── 설정 ──────────────────────────────────────────────────────────
APP_VERSION = "v3.0"

def _resolve_db_path() -> str:
    """
    DB 경로 자동 탐색 (우선순위):
    1. 환경변수 IR_DB_PATH
    2. 스크립트와 같은 디렉터리 (정상 파일만)
    3. 상위 디렉터리 (샌드박스/배포 환경)
    4. 현재 작업 디렉터리

    손상된 DB(0바이트 또는 SQLite 헤더 불량)는 자동 건너뜀.
    """
    import sqlite3 as _sqlite3
    from pathlib import Path
    env_path = os.environ.get("IR_DB_PATH")
    if env_path:
        return env_path
    candidates = [
        Path(__file__).parent / "ir_dashboard.db",
        Path(__file__).parent.parent / "ir_dashboard.db",
        Path.cwd() / "ir_dashboard.db",
    ]
    for c in candidates:
        if not c.exists() or c.stat().st_size < 4096:
            continue
        try:
            conn = _sqlite3.connect(str(c), timeout=2)
            conn.execute("SELECT 1 FROM ref_criteria LIMIT 1")
            conn.close()
            return str(c)
        except Exception:
            continue
    # 존재하는 경로가 없으면 기본값 반환 (최초 생성 대비)
    return str(candidates[0])

DB_PATH = _resolve_db_path()
EVAL_START  = date(2026, 3, 31)   # 1차 보고서 제출 마감
EVAL_YEAR   = 2026

# ── 내부 업로드 템플릿 정의 ─────────────────────────────────────
UPLOAD_TEMPLATES = {
    "T1": {
        "name": "강사강의료",
        "table": "fact_internal_lecturer_fee",
        "columns": ["연도", "학기", "학과코드", "학과명", "강사수", "강의료합계", "시간당평균강의료"],
        "required": ["연도", "학기", "학과명"],
        "file": "T1_강사강의료.xlsx",
    },
    "T2": {
        "name": "직원현황",
        "table": "fact_internal_staff",
        "columns": ["연도", "부서코드", "부서명", "직원유형", "성별", "인원수"],
        "required": ["연도", "부서명", "직원유형"],
        "file": "T2_직원현황.xlsx",
    },
    "T3": {
        "name": "기술이전수입계약",
        "table": "fact_internal_tech_transfer",
        "columns": ["연도", "계약일", "기술명", "거래처명", "계약금액", "실수령액"],
        "required": ["연도", "기술명", "계약금액"],
        "file": "T3_기술이전수입계약.xlsx",
    },
    "T4": {
        "name": "특허출원등록",
        "table": "fact_internal_patent",
        "columns": ["연도", "특허유형", "특허번호", "발명의명칭", "발명자", "출원일", "등록일"],
        "required": ["연도", "특허유형", "발명의명칭"],
        "file": "T4_특허출원등록.xlsx",
    },
    "T5": {
        "name": "기숙사수용현황",
        "table": "fact_internal_dormitory",
        "columns": ["연도", "기숙사명", "총실수", "수용인원", "현입주자수", "점유율"],
        "required": ["연도", "기숙사명", "수용인원"],
        "file": "T5_기숙사수용현황.xlsx",
    },
}

# ── 준거 도메인 색상 ────────────────────────────────────────────
DOMAIN_COLORS = {1: "#4C72B0", 2: "#DD8452", 3: "#55A868", 4: "#C44E52"}
STATUS_COLORS = {"달성": "#55A868", "주의": "#DD8452", "미달": "#C44E52",
                 "정성평가": "#8172B2", "데이터없음": "#AAAAAA"}


# ════════════════════════════════════════════════════════════════
#  페이지 설정
# ════════════════════════════════════════════════════════════════
st.set_page_config(
    page_title="IR 대시보드 — 기관평가인증 4주기",
    page_icon="🏫",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── CSS 인젝션 ───────────────────────────────────────────────────
st.markdown("""
<style>
.metric-card {
    background: #f8f9fa; border-radius: 8px;
    padding: 12px 16px; margin: 4px;
    border-left: 4px solid #4C72B0;
}
.status-badge {
    display: inline-block; padding: 2px 8px;
    border-radius: 12px; font-size: 12px; font-weight: 600;
}
.badge-달성 { background: #d4edda; color: #155724; }
.badge-주의 { background: #fff3cd; color: #856404; }
.badge-미달 { background: #f8d7da; color: #721c24; }
.section-header { font-size: 1.1em; font-weight: 700; color: #333; margin-top: 1rem; }
</style>
""", unsafe_allow_html=True)


# ════════════════════════════════════════════════════════════════
#  세션 상태 초기화
# ════════════════════════════════════════════════════════════════
def _init_session():
    defaults = {
        "api_key":     "",
        "univ_code":   "",
        "univ_name":   "우리 대학",
        "api_client":  None,
        "db_path":     DB_PATH,
        "selected_year": datetime.now().year,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

    # secrets.toml 자동 로드
    if not st.session_state["api_key"]:
        try:
            s = st.secrets
            st.session_state["api_key"]   = s.get("academyinfo", {}).get("api_key", "")
            st.session_state["univ_code"] = s.get("app", {}).get("university_code", "")
            st.session_state["univ_name"] = s.get("app", {}).get("university_name", "우리 대학")
            if st.session_state["api_key"] and st.session_state["univ_code"]:
                st.session_state["api_client"] = AcademyInfoClient(
                    api_key=st.session_state["api_key"],
                    university_code=st.session_state["univ_code"],
                )
        except Exception:
            pass


_init_session()
db = DBConnector(st.session_state["db_path"])


# ════════════════════════════════════════════════════════════════
#  헤더
# ════════════════════════════════════════════════════════════════
def _render_header():
    col1, col2, col3 = st.columns([4, 2, 2])
    with col1:
        st.markdown(f"## 🏫 {st.session_state['univ_name']} IR 대시보드")
        st.caption(f"대학기관평가인증 4주기 준비 시스템 · {APP_VERSION}")
    with col2:
        days_left = (EVAL_START - date.today()).days
        color = "🔴" if days_left < 30 else ("🟡" if days_left < 90 else "🟢")
        st.metric(f"{color} 1차 제출 D-day", f"D-{days_left}" if days_left > 0 else "기한 경과")
    with col3:
        summary = db.get_db_summary()
        if summary.get("exists"):
            last = summary.get("last_collected", "없음")
            st.metric("마지막 데이터 수집", str(last)[:10] if last else "없음")
        else:
            st.warning("DB 미초기화 — init_db.py 실행 필요")

    st.divider()


_render_header()


# ════════════════════════════════════════════════════════════════
#  탭 정의 (P13 포함)
# ════════════════════════════════════════════════════════════════
tab1, tab2, tab3, tab4, tab5, tab6, tab_comparison = st.tabs([
    "📊 준거별 현황",
    "📈 지표 상세",
    "📁 데이터 업로드",
    "📅 평가 일정",
    "🔧 API 설정·검증",
    "ℹ️ 시스템 정보",
    "🏫 대학 비교분석",
])


# ════════════════════════════════════════════════════════════════
#  탭 1 — 📊 준거별 현황
# ════════════════════════════════════════════════════════════════
with tab1:
    st.subheader("📊 4주기 평가인증 준거별 현황")
    st.caption("4개 영역 × 24개 준거 달성률 모니터링")

    # 연도 선택
    years = db.get_available_years()
    if years:
        sel_year = st.selectbox("기준 연도", years, index=0, key="tab1_year")
    else:
        sel_year = None
        st.info("💡 데이터가 없습니다. 'API 설정·검증' 탭에서 데이터를 수집하거나 파일을 업로드하세요.")

    ach_df = db.calc_criterion_achievement(year=sel_year)
    domain_df = db.calc_domain_achievement(year=sel_year)

    # ── 영역별 요약 카드 ─────────────────────────────────────────
    st.markdown('<p class="section-header">■ 영역별 달성 현황</p>', unsafe_allow_html=True)
    cols = st.columns(4)
    domain_names = {1: "1영역\n대학경영", 2: "2영역\n교육", 3: "3영역\n교수·학생지원", 4: "4영역\n교육성과"}

    for i, (dn, dname) in enumerate(domain_names.items()):
        with cols[i]:
            if not domain_df.empty:
                row = domain_df[domain_df["domain_no"] == dn]
                rate = float(row["avg_achievement"].values[0]) if not row.empty else 0
                cnt  = int(row["criterion_count"].values[0]) if not row.empty else 0
                color_class = "달성" if rate >= 80 else ("주의" if rate >= 50 else "미달")
                st.metric(
                    label=dname.replace("\n", " — "),
                    value=f"{rate:.1f}%",
                    delta=f"준거 {cnt}개",
                )
            else:
                st.metric(label=dname.replace("\n", " — "), value="—")

    # ── 영역별 진행률 바 차트 ─────────────────────────────────────
    if not domain_df.empty:
        fig_domain = go.Figure()
        for _, row in domain_df.iterrows():
            dn  = int(row["domain_no"])
            fig_domain.add_trace(go.Bar(
                x=[row["avg_achievement"]],
                y=[row["domain_name"]],
                orientation="h",
                marker_color=DOMAIN_COLORS.get(dn, "#888"),
                name=row["domain_name"],
                text=f"{row['avg_achievement']:.1f}%",
                textposition="outside",
            ))
        fig_domain.update_layout(
            title="영역별 평균 달성률",
            xaxis=dict(range=[0, 120], title="달성률 (%)"),
            yaxis=dict(title=""),
            height=200,
            showlegend=False,
            margin=dict(l=0, r=60, t=40, b=20),
        )
        fig_domain.add_vline(x=80, line_dash="dash", line_color="green",
                             annotation_text="목표 80%")
        st.plotly_chart(fig_domain, use_container_width=True)

    # ── 24개 준거 카드 ─────────────────────────────────────────────
    st.markdown('<p class="section-header">■ 준거별 상세 현황</p>', unsafe_allow_html=True)

    if not ach_df.empty:
        for domain_no in [1, 2, 3, 4]:
            d_df = ach_df[ach_df["domain_no"] == domain_no]
            if d_df.empty:
                continue
            domain_label = d_df.iloc[0]["domain_name"]
            with st.expander(f"**{domain_no}영역 — {domain_label}** ({len(d_df)}개 준거)", expanded=True):
                cols_crit = st.columns(3)
                for j, (_, row) in enumerate(d_df.iterrows()):
                    with cols_crit[j % 3]:
                        rate = row["achievement_rate"]
                        status = row["status"]
                        color  = STATUS_COLORS.get(status, "#888")
                        st.markdown(f"""
                        <div style='border-left:4px solid {color}; padding:8px; margin:4px 0;
                                    background:#fafafa; border-radius:4px;'>
                            <b>{row['criterion_id']} {row['criterion_name']}</b><br>
                            <small>{row['criterion_type']}</small><br>
                            <span style='font-size:1.3em; font-weight:700; color:{color};'>
                                {'%.1f%%' % rate if rate is not None else '—'}
                            </span>
                            &nbsp;<span class='status-badge badge-{status}'>{status}</span>
                        </div>
                        """, unsafe_allow_html=True)
    else:
        st.info("준거 기준 데이터를 불러오는 중... DB 초기화(init_db.py --seed) 후 새로고침하세요.")

    # ── 레이더 차트 ───────────────────────────────────────────────
    if not domain_df.empty:
        st.markdown('<p class="section-header">■ 영역별 레이더 차트</p>', unsafe_allow_html=True)
        cats   = list(domain_df["domain_name"]) + [domain_df["domain_name"].iloc[0]]
        values = list(domain_df["avg_achievement"]) + [domain_df["avg_achievement"].iloc[0]]
        fig_radar = go.Figure(go.Scatterpolar(
            r=values, theta=cats, fill="toself",
            fillcolor="rgba(76,114,176,0.2)", line_color="#4C72B0",
        ))
        fig_radar.update_layout(
            polar=dict(radialaxis=dict(range=[0, 110], ticksuffix="%")),
            height=320, margin=dict(l=40, r=40, t=20, b=20),
        )
        st.plotly_chart(fig_radar, use_container_width=True)


# ════════════════════════════════════════════════════════════════
#  탭 2 — 📈 지표 상세
# ════════════════════════════════════════════════════════════════
with tab2:
    st.subheader("📈 핵심 지표 상세 분석")

    # 지표 선택 목록
    INDICATORS_META = [
        {"code": "faculty_ratio",         "name": "전임교원 확보율",         "unit": "%",   "target": 100, "warning": 90,  "higher": True},
        {"code": "student_per_faculty",   "name": "전임교원 1인당 학생수",   "unit": "명",  "target": 25,  "warning": 30,  "higher": False},
        {"code": "lecture_ratio",         "name": "전임교원 강의담당 비율",  "unit": "%",   "target": 60,  "warning": 50,  "higher": True},
        {"code": "research_fund",         "name": "교원 1인당 교외연구비",   "unit": "백만원", "target": None, "warning": None, "higher": True},
        {"code": "edu_cost_per_student",  "name": "학생 1인당 교육비",       "unit": "만원","target": None, "warning": None, "higher": True},
        {"code": "edu_return_rate",       "name": "교육비 환원율",           "unit": "%",   "target": 100, "warning": 80,  "higher": True},
        {"code": "freshman_enroll_rate",  "name": "신입생 충원율",           "unit": "%",   "target": 100, "warning": 90,  "higher": True},
        {"code": "retention_rate",        "name": "재학생 충원율",           "unit": "%",   "target": 100, "warning": 90,  "higher": True},
        {"code": "employment_rate",       "name": "취업률",                  "unit": "%",   "target": 70,  "warning": 55,  "higher": True},
        {"code": "scholarship_rate",      "name": "장학금 수혜율",           "unit": "%",   "target": 30,  "warning": 20,  "higher": True},
        {"code": "dormitory_rate",        "name": "기숙사 수용률",           "unit": "%",   "target": 20,  "warning": 10,  "higher": True},
    ]

    ind_options = {m["name"]: m for m in INDICATORS_META}
    col_sel1, col_sel2 = st.columns([2, 1])
    with col_sel1:
        selected_ind_name = st.selectbox("지표 선택", list(ind_options.keys()))
    with col_sel2:
        compare_mode = st.checkbox("복수 지표 비교", value=False)

    meta = ind_options[selected_ind_name]
    latest = db.get_latest_indicators()
    trend_df = db.get_indicator_trend(meta["code"], years=5)

    col_gauge, col_trend = st.columns([1, 2])

    with col_gauge:
        val = latest.get(meta["code"])
        if val is not None and not pd.isna(val):
            target  = meta["target"]  or (val * 1.2)
            warning = meta["warning"] or (val * 0.9)

            if meta["higher"]:
                gauge_steps = [
                    {"range": [0, warning],  "color": "#f8d7da"},
                    {"range": [warning, target], "color": "#fff3cd"},
                    {"range": [target, target * 1.2], "color": "#d4edda"},
                ]
                gauge_max = target * 1.2
            else:
                gauge_steps = [
                    {"range": [0, target],   "color": "#d4edda"},
                    {"range": [target, warning], "color": "#fff3cd"},
                    {"range": [warning, warning * 1.5], "color": "#f8d7da"},
                ]
                gauge_max = warning * 1.5

            fig_gauge = go.Figure(go.Indicator(
                mode="gauge+number+delta",
                value=float(val),
                number={"suffix": meta["unit"]},
                delta={"reference": meta["target"] or float(val),
                       "increasing": {"color": "#55A868" if meta["higher"] else "#C44E52"},
                       "decreasing": {"color": "#C44E52" if meta["higher"] else "#55A868"}},
                gauge={
                    "axis": {"range": [0, gauge_max], "ticksuffix": meta["unit"]},
                    "bar":  {"color": "#4C72B0"},
                    "steps": gauge_steps,
                    "threshold": {
                        "line": {"color": "red", "width": 3},
                        "thickness": 0.85,
                        "value": meta["target"] or float(val),
                    },
                },
            ))
            fig_gauge.update_layout(
                title=f"{meta['name']} (최신)",
                height=280,
                margin=dict(l=20, r=20, t=50, b=10),
            )
            st.plotly_chart(fig_gauge, use_container_width=True)
        else:
            st.info(f"'{meta['name']}' 데이터 없음 — API 수집 또는 파일 업로드 필요")

    with col_trend:
        if not trend_df.empty:
            fig_trend = go.Figure()
            fig_trend.add_trace(go.Scatter(
                x=trend_df["year"], y=trend_df[meta["code"]],
                mode="lines+markers+text",
                text=[f"{v:.1f}{meta['unit']}" for v in trend_df[meta["code"]]],
                textposition="top center",
                line=dict(color="#4C72B0", width=2),
                marker=dict(size=8),
                name=meta["name"],
            ))
            if meta["target"]:
                fig_trend.add_hline(
                    y=meta["target"], line_dash="dash", line_color="green",
                    annotation_text=f"목표 {meta['target']}{meta['unit']}",
                )
            if meta["warning"]:
                fig_trend.add_hline(
                    y=meta["warning"], line_dash="dot", line_color="orange",
                    annotation_text=f"경고 {meta['warning']}{meta['unit']}",
                )
            fig_trend.update_layout(
                title=f"{meta['name']} 연도별 추이",
                xaxis_title="연도",
                yaxis_title=f"{meta['unit']}",
                height=280,
                margin=dict(l=0, r=0, t=50, b=20),
            )
            st.plotly_chart(fig_trend, use_container_width=True)
        else:
            st.info("추이 데이터 없음 (최소 1개 연도 데이터 필요)")

    # ── 복수 지표 비교 ────────────────────────────────────────────
    if compare_mode:
        st.divider()
        st.markdown("**복수 지표 비교 (최신 연도 달성률)**")
        comp_df_rows = []
        for m in INDICATORS_META:
            v = latest.get(m["code"])
            if v is not None and not pd.isna(v) and m["target"]:
                rate = (float(v) / m["target"] * 100) if m["higher"] else (m["target"] / float(v) * 100)
                comp_df_rows.append({
                    "지표": m["name"],
                    "현재값": f"{float(v):.1f}{m['unit']}",
                    "목표대비(%)": min(rate, 150),
                    "상태": "달성" if rate >= 100 else ("주의" if rate >= 80 else "미달"),
                })
        if comp_df_rows:
            comp_df = pd.DataFrame(comp_df_rows)
            fig_comp = go.Figure()
            colors = [STATUS_COLORS.get(s, "#888") for s in comp_df["상태"]]
            fig_comp.add_trace(go.Bar(
                x=comp_df["목표대비(%)"], y=comp_df["지표"],
                orientation="h",
                marker_color=colors,
                text=[f"{v:.1f}%" for v in comp_df["목표대비(%)"]],
                textposition="outside",
            ))
            fig_comp.add_vline(x=100, line_dash="dash", line_color="navy",
                               annotation_text="목표 100%")
            fig_comp.update_layout(
                xaxis=dict(range=[0, 160], title="목표 대비 달성률 (%)"),
                height=350, margin=dict(l=0, r=60, t=20, b=20),
            )
            st.plotly_chart(fig_comp, use_container_width=True)
            st.dataframe(comp_df, use_container_width=True, hide_index=True)


# ════════════════════════════════════════════════════════════════
#  탭 3 — 📁 데이터 업로드
# ════════════════════════════════════════════════════════════════
with tab3:
    st.subheader("📁 내부 데이터 파일 업로드")
    st.caption("IT 부서 협조 없이 Excel 템플릿 기반으로 즉시 업로드 가능")

    sub_up, sub_log, sub_db = st.tabs(["📤 파일 업로드", "📋 업로드 이력", "🗄️ DB 조회"])

    # ── 파일 업로드 서브탭 ─────────────────────────────────────────
    with sub_up:
        col_tpl, col_up = st.columns([1, 2])

        with col_tpl:
            st.markdown("**템플릿 선택**")
            tpl_code = st.selectbox(
                "업로드 유형",
                list(UPLOAD_TEMPLATES.keys()),
                format_func=lambda k: f"{k} — {UPLOAD_TEMPLATES[k]['name']}",
            )
            tpl = UPLOAD_TEMPLATES[tpl_code]
            upload_year = st.number_input("데이터 기준 연도", min_value=2020,
                                          max_value=2030, value=2024)
            st.markdown(f"📥 템플릿 파일: `{tpl['file']}`")
            st.markdown("**필수 컬럼:**")
            for col in tpl["required"]:
                st.markdown(f"- {col}")

        with col_up:
            st.markdown("**파일 업로드**")
            uploaded = st.file_uploader(
                f"{tpl['name']} 파일 업로드 (.xlsx)",
                type=["xlsx"],
                key=f"up_{tpl_code}",
            )
            if uploaded:
                try:
                    df_up = pd.read_excel(uploaded)
                    st.success(f"✅ 파일 로드 완료: {len(df_up)}행 × {len(df_up.columns)}열")
                    st.dataframe(df_up.head(5), use_container_width=True)

                    # 컬럼 매핑 검증
                    missing = [c for c in tpl["required"] if c not in df_up.columns]
                    if missing:
                        st.error(f"❌ 필수 컬럼 없음: {', '.join(missing)}")
                    else:
                        if st.button(f"💾 DB에 저장 ({len(df_up)}행)", type="primary"):
                            if not db.db_exists():
                                st.error("❌ DB가 초기화되지 않았습니다. init_db.py를 먼저 실행하세요.")
                            else:
                                try:
                                    rows = db.save_upload(
                                        template_code=tpl_code,
                                        template_name=tpl["name"],
                                        filename=uploaded.name,
                                        df=df_up,
                                        year=upload_year,
                                        table_name=tpl["table"],
                                    )
                                    st.success(f"✅ {rows}행 저장 완료!")
                                    st.balloons()
                                except Exception as e:
                                    st.error(f"❌ 저장 실패: {e}")
                except Exception as e:
                    st.error(f"❌ 파일 파싱 오류: {e}")

    # ── 업로드 이력 서브탭 ─────────────────────────────────────────
    with sub_log:
        log_df = db.get_upload_log()
        if not log_df.empty:
            st.dataframe(log_df, use_container_width=True, hide_index=True)
        else:
            st.info("업로드 이력 없음")

    # ── DB 조회 서브탭 ─────────────────────────────────────────────
    with sub_db:
        st.markdown("**v_core_indicators 뷰 조회**")
        df_view = db.get_core_indicators()
        if not df_view.empty:
            st.dataframe(df_view, use_container_width=True, hide_index=True)

            # Excel 다운로드
            buf = io.BytesIO()
            df_view.to_excel(buf, index=False, engine="openpyxl")
            st.download_button(
                label="📥 Excel 다운로드",
                data=buf.getvalue(),
                file_name=f"core_indicators_{datetime.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        else:
            st.info("데이터 없음")


# ════════════════════════════════════════════════════════════════
#  탭 4 — 📅 평가 일정
# ════════════════════════════════════════════════════════════════
with tab4:
    st.subheader("📅 4주기 평가인증 일정 관리")

    # ── D-day 메트릭 ─────────────────────────────────────────────
    today = date.today()
    milestones = [
        ("1차 보고서 제출",      date(2026, 3, 31)),
        ("현장 방문 평가",       date(2026, 6, 15)),
        ("최종 결과 통보",       date(2026, 9, 30)),
        ("2차 보고서 제출",      date(2027, 3, 31)),
    ]
    ms_cols = st.columns(len(milestones))
    for i, (label, d) in enumerate(milestones):
        with ms_cols[i]:
            days = (d - today).days
            st.metric(
                label=label,
                value=f"D-{days}" if days > 0 else "완료",
                delta=d.strftime("%Y.%m.%d"),
                delta_color="off",
            )

    st.divider()

    # ── Gantt 타임라인 ────────────────────────────────────────────
    st.markdown("**■ 평가인증 준비 Gantt 타임라인**")
    tasks = [
        {"task": "데이터 수집 (API)", "start": "2026-01-01", "end": "2026-02-28", "domain": "준비"},
        {"task": "자체평가 보고서 작성", "start": "2026-01-15", "end": "2026-03-25", "domain": "준비"},
        {"task": "증빙자료 취합·정리", "start": "2026-02-01", "end": "2026-03-28", "domain": "준비"},
        {"task": "1차 보고서 제출",    "start": "2026-03-30", "end": "2026-03-31", "domain": "제출"},
        {"task": "현장 방문 준비",     "start": "2026-04-01", "end": "2026-06-10", "domain": "현장"},
        {"task": "현장 방문 평가",     "start": "2026-06-11", "end": "2026-06-15", "domain": "현장"},
        {"task": "보완 자료 제출",     "start": "2026-06-16", "end": "2026-07-31", "domain": "보완"},
        {"task": "결과 통보",          "start": "2026-09-30", "end": "2026-10-01", "domain": "결과"},
    ]

    color_map = {"준비": "#4C72B0", "제출": "#DD8452", "현장": "#55A868",
                 "보완": "#C44E52", "결과": "#8172B2"}

    gantt_df = pd.DataFrame(tasks)
    fig_gantt = px.timeline(
        gantt_df, x_start="start", x_end="end", y="task",
        color="domain", color_discrete_map=color_map,
        title="2026년 기관평가인증 준비 일정",
    )
    fig_gantt.update_yaxes(autorange="reversed")
    fig_gantt.add_vline(
        x=today.isoformat(),
        line_dash="dash", line_color="red",
        annotation_text=f"오늘 ({today})",
    )
    fig_gantt.update_layout(height=380, margin=dict(l=0, r=0, t=50, b=20))
    st.plotly_chart(fig_gantt, use_container_width=True)

    # ── 연간 업로드 일정 ──────────────────────────────────────────
    st.markdown("**■ 내부 데이터 연간 업로드 권장 일정**")
    upload_schedule = pd.DataFrame([
        {"템플릿": "T1 강사강의료",         "업로드 시기": "매학기 종료 후 (1월, 8월)", "주기": "학기"},
        {"템플릿": "T2 직원현황",            "업로드 시기": "매년 4월 (정보공시 직후)",   "주기": "연 1회"},
        {"템플릿": "T3 기술이전수입계약",    "업로드 시기": "매년 12월 (산학협력단 확인)", "주기": "연 1회"},
        {"템플릿": "T4 특허출원등록",        "업로드 시기": "매년 12월 (산학협력단 확인)", "주기": "연 1회"},
        {"템플릿": "T5 기숙사수용현황",      "업로드 시기": "매년 4월 (정보공시 직후)",   "주기": "연 1회"},
    ])
    st.dataframe(upload_schedule, use_container_width=True, hide_index=True)


# ════════════════════════════════════════════════════════════════
#  탭 5 — 🔧 API 설정·검증
# ════════════════════════════════════════════════════════════════
with tab5:
    st.subheader("🔧 대학알리미 API 설정·검증")

    col_cfg, col_val = st.columns([1, 1])

    with col_cfg:
        st.markdown("**API 키 설정**")
        api_key_input = st.text_input(
            "API 키",
            value=st.session_state["api_key"],
            type="password",
            placeholder="발급받은 API 키를 입력하세요",
        )
        univ_code_input = st.text_input(
            "대학코드 (7자리)",
            value=st.session_state["univ_code"],
            placeholder="예: 1234567",
        )
        univ_name_input = st.text_input(
            "대학명",
            value=st.session_state["univ_name"],
        )

        if st.button("💾 설정 저장", type="primary"):
            st.session_state["api_key"]   = api_key_input
            st.session_state["univ_code"] = univ_code_input
            st.session_state["univ_name"] = univ_name_input
            if api_key_input and univ_code_input:
                st.session_state["api_client"] = AcademyInfoClient(
                    api_key=api_key_input,
                    university_code=univ_code_input,
                )
            st.success("✅ 설정 저장 완료! 새로고침하면 대학명이 헤더에 반영됩니다.")

    with col_val:
        st.markdown("**연결 검증**")
        if st.button("🔍 API 키 유효성 확인"):
            client = st.session_state.get("api_client")
            if not client:
                st.error("❌ API 키를 먼저 입력하고 저장하세요.")
            else:
                with st.spinner("API 호출 중..."):
                    result = client.validate_api_key()
                if result["valid"]:
                    st.success(f"✅ {result['message']}")
                else:
                    st.error(f"❌ {result['message']}")

        if st.button("🏫 대학코드로 학교 조회"):
            client = st.session_state.get("api_client")
            if not client:
                st.error("❌ API 키를 먼저 설정하세요.")
            elif not st.session_state["univ_code"]:
                st.error("❌ 대학코드를 입력하세요.")
            else:
                with st.spinner("조회 중..."):
                    result = client.search_university(
                        university_code=st.session_state["univ_code"]
                    )
                if result:
                    st.json(result[0] if isinstance(result, list) else result)
                else:
                    st.warning("조회 결과 없음 — 대학코드를 확인하세요.")

        st.divider()
        st.markdown("**secrets.toml 설정 템플릿**")
        secrets_template = f"""[academyinfo]
api_key = "{st.session_state['api_key'] or 'YOUR_API_KEY'}"

[app]
university_code = "{st.session_state['univ_code'] or 'YOUR_UNIV_CODE'}"
university_name = "{st.session_state['univ_name']}"
"""
        st.code(secrets_template, language="toml")
        st.download_button(
            label="📥 secrets.toml 다운로드",
            data=secrets_template,
            file_name="secrets.toml",
            mime="text/plain",
        )
        st.caption("다운로드 후 `.streamlit/secrets.toml` 경로에 저장하세요.")

    # ── 수동 수집 트리거 ──────────────────────────────────────────
    st.divider()
    st.markdown("**API 즉시 수집 (scheduler.py 연동)**")
    st.info("아래는 scheduler.py를 통한 수집 명령입니다. 터미널에서 실행하세요.")
    st.code("python scheduler.py --now              # 전체 수집\n"
            "python scheduler.py --now --packages faculty student  # 지정 패키지\n"
            "python scheduler.py --status           # 수집 이력 확인\n"
            "python scheduler.py --daemon           # 자동 스케줄 데몬 시작",
            language="bash")


# ════════════════════════════════════════════════════════════════
#  탭 6 — ℹ️ 시스템 정보
# ════════════════════════════════════════════════════════════════
with tab6:
    st.subheader("ℹ️ 시스템 정보")

    col_ver, col_db = st.columns([1, 1])

    with col_ver:
        st.markdown("**버전 이력**")
        version_history = [
            {"버전": "v3.0 (현재)", "날짜": "2026-02-21",
             "주요 변경": "P13 비교분석 탭 통합, 전체 아키텍처 확정"},
            {"버전": "v2.0",         "날짜": "2026-02-15",
             "주요 변경": "P9 DB 연동(db_connector), P10 배포 가이드"},
            {"버전": "v1.0",         "날짜": "2026-02-10",
             "주요 변경": "초기 버전: 4개 탭 + 기본 UI"},
        ]
        st.dataframe(pd.DataFrame(version_history), use_container_width=True, hide_index=True)

        st.divider()
        st.markdown("**진행 현황 (P1~P15)**")
        progress_items = [
            {"단계": "P1~P10", "작업": "4주기 분석~배포 가이드",       "상태": "✅ 완료"},
            {"단계": "P11",    "작업": "API 필드명 업데이트",           "상태": "⬜ API 키 필요"},
            {"단계": "P12",    "작업": "자동 수집 스케줄러",            "상태": "✅ 완료"},
            {"단계": "P13",    "작업": "비교분석 탭",                   "상태": "✅ 완료"},
            {"단계": "P14",    "작업": "P13 탭 통합 (이 app.py에 반영)", "상태": "✅ 완료"},
            {"단계": "P15",    "작업": "실데이터 E2E 테스트",           "상태": "⬜ API 키 필요"},
        ]
        st.dataframe(pd.DataFrame(progress_items), use_container_width=True, hide_index=True)

    with col_db:
        st.markdown("**DB 상태**")
        summary = db.get_db_summary()
        if summary.get("exists"):
            st.success(f"✅ DB 연결됨: `{summary['path']}`")
            st.metric("DB 크기", f"{summary['size_kb']} KB")
            for k in ["fact_faculty", "fact_finance", "fact_student",
                      "fact_industry", "collection_log", "upload_log"]:
                cnt = summary.get(k, "—")
                st.markdown(f"- `{k}`: {cnt}행")
            st.markdown(f"- 마지막 수집: `{summary.get('last_collected', '없음')}`")
            st.markdown(f"- 마지막 업로드: `{summary.get('last_uploaded', '없음')}`")
        else:
            st.error("❌ DB가 초기화되지 않았습니다.")
            st.code("python init_db.py --seed", language="bash")

        st.divider()
        st.markdown("**Gap 지표 안내**")
        st.info(
            "API 키 미발급 상태에서는 실제 데이터 없이 대시보드 UI만 확인 가능합니다.\n\n"
            "**즉시 진행 가능한 작업:**\n"
            "- 내부 파일 업로드(T1~T5) → '데이터 업로드' 탭\n"
            "- secrets.toml 작성 → 'API 설정·검증' 탭\n\n"
            "**API 키 발급 후:**\n"
            "- `python scheduler.py --now` 실행 → 실데이터 수집\n"
            "- P11: parse_core_indicators() 필드명 업데이트"
        )


# ════════════════════════════════════════════════════════════════
#  탭 7 — 🏫 대학 비교분석 (P13)
# ════════════════════════════════════════════════════════════════
with tab_comparison:
    render_comparison_tab(
        client=st.session_state.get("api_client"),
        db_path=st.session_state["db_path"],
    )
