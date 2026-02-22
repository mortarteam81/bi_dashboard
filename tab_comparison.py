"""
tab_comparison.py — 비교분석 탭 (P13)
동종 대학과 핵심 지표를 비교하는 Streamlit 탭 모듈.

사용법 (app.py에서):
    from tab_comparison import render_comparison_tab
    with tab_comparison:
        render_comparison_tab(client, db_conn)

변경 이력:
    v1  2026-02-21  최초 작성 (P13)
"""

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
from typing import Optional
import sqlite3
import os

# ── 비교 지표 정의 ─────────────────────────────────────────────────
COMPARISON_INDICATORS = [
    {
        "code":        "faculty_ratio",
        "name":        "전임교원 확보율",
        "unit":        "%",
        "api_func":    "get_faculty_status",
        "api_field":   "fullTimeRate",
        "criterion":   "3.1",
        "domain":      "3영역",
        "higher_better": True,
        "benchmark":   100.0,   # 법정기준 100%
        "warning_pct": 90.0,
    },
    {
        "code":        "student_per_faculty",
        "name":        "전임교원 1인당 학생수",
        "unit":        "명",
        "api_func":    "get_faculty_student_ratio",
        "api_field":   "studentPerFaculty",
        "criterion":   "3.1",
        "domain":      "3영역",
        "higher_better": False,
        "benchmark":   25.0,
        "warning_pct": 30.0,
    },
    {
        "code":        "enrollment_rate",
        "name":        "신입생 충원율",
        "unit":        "%",
        "api_func":    "get_enrollment_rate",
        "api_field":   "freshmanEnrollRate",
        "criterion":   "1.5",
        "domain":      "1영역",
        "higher_better": True,
        "benchmark":   100.0,
        "warning_pct": 90.0,
    },
    {
        "code":        "retention_rate",
        "name":        "재학생 충원율",
        "unit":        "%",
        "api_func":    "get_enrollment_rate",
        "api_field":   "currentEnrollRate",
        "criterion":   "1.5",
        "domain":      "1영역",
        "higher_better": True,
        "benchmark":   100.0,
        "warning_pct": 90.0,
    },
    {
        "code":        "employment_rate",
        "name":        "취업률",
        "unit":        "%",
        "api_func":    "get_employment_rate",
        "api_field":   "employmentRate",
        "criterion":   "1.5",
        "domain":      "1영역",
        "higher_better": True,
        "benchmark":   65.0,
        "warning_pct": 55.0,
    },
    {
        "code":        "edu_cost_per_student",
        "name":        "학생 1인당 교육비",
        "unit":        "만원",
        "api_func":    "get_finance_status",
        "api_field":   "eduCostPerStudent",
        "criterion":   "1.3",
        "domain":      "1영역",
        "higher_better": True,
        "benchmark":   1000.0,
        "warning_pct": 800.0,
    },
    {
        "code":        "lecture_ratio",
        "name":        "전임교원 강의담당 비율",
        "unit":        "%",
        "api_func":    "get_lecture_ratio",
        "api_field":   "fullTimeLectureRate",
        "criterion":   "2.5",
        "domain":      "2영역",
        "higher_better": True,
        "benchmark":   60.0,
        "warning_pct": 50.0,
    },
    {
        "code":        "research_fund",
        "name":        "전임교원 1인당 교외연구비",
        "unit":        "만원",
        "api_func":    "get_research_status",
        "api_field":   "externalResearchFundPerFaculty",
        "criterion":   "3.4",
        "domain":      "3영역",
        "higher_better": True,
        "benchmark":   1500.0,
        "warning_pct": 1000.0,
    },
    {
        "code":        "scholarship_rate",
        "name":        "장학금 수혜율",
        "unit":        "%",
        "api_func":    "get_scholarship_status",
        "api_field":   "scholarshipRate",
        "criterion":   "4.1",
        "domain":      "4영역",
        "higher_better": True,
        "benchmark":   40.0,
        "warning_pct": 30.0,
    },
    {
        "code":        "dormitory_rate",
        "name":        "기숙사 수용률",
        "unit":        "%",
        "api_func":    "get_dormitory_status",
        "api_field":   "dormitoryRate",
        "criterion":   "4.5",
        "domain":      "4영역",
        "higher_better": True,
        "benchmark":   20.0,
        "warning_pct": 15.0,
    },
]

INDICATOR_MAP = {ind["code"]: ind for ind in COMPARISON_INDICATORS}

# ── 동종 대학 유형 정의 ────────────────────────────────────────────
PEER_GROUPS = {
    "수도권_소규모": {
        "label": "수도권 소규모 (3,000명 미만)",
        "filter": {"region": "수도권", "size": "small"},
    },
    "수도권_중규모": {
        "label": "수도권 중규모 (3,000~10,000명)",
        "filter": {"region": "수도권", "size": "medium"},
    },
    "수도권_대규모": {
        "label": "수도권 대규모 (10,000명 이상)",
        "filter": {"region": "수도권", "size": "large"},
    },
    "지방_소규모": {
        "label": "지방 소규모 (3,000명 미만)",
        "filter": {"region": "지방", "size": "small"},
    },
    "지방_중규모": {
        "label": "지방 중규모 (3,000~10,000명)",
        "filter": {"region": "지방", "size": "medium"},
    },
    "전체_동규모": {
        "label": "전체 동규모 대학",
        "filter": {"region": "all", "size": "medium"},
    },
}

# ── 샘플 데이터 생성 (API 키 없을 때 시각화 미리보기용) ───────────────
def _generate_sample_peer_data(
    my_values: dict,
    n_peers: int = 30,
    seed: int = 42,
) -> pd.DataFrame:
    """동종 대학 샘플 데이터 생성 (개발/데모 모드)."""
    rng = np.random.default_rng(seed)
    rows = []

    for ind in COMPARISON_INDICATORS:
        code = ind["code"]
        base = my_values.get(code, ind["benchmark"])
        # 정규분포로 동종 대학 분포 생성
        spread = base * 0.15
        peer_vals = rng.normal(loc=base * 0.97, scale=spread, size=n_peers)
        peer_vals = np.clip(peer_vals, 0, base * 1.5)

        for i, val in enumerate(peer_vals):
            rows.append({
                "university_code": f"PEER_{i:03d}",
                "university_name": f"비교대학{i+1:02d}",
                "indicator_code":  code,
                "indicator_name":  ind["name"],
                "value":           round(float(val), 2),
                "unit":            ind["unit"],
                "year":            2024,
                "domain":          ind["domain"],
                "criterion":       ind["criterion"],
                "is_sample":       True,
            })

    return pd.DataFrame(rows)


# ── DB에서 내 대학 지표 로드 ───────────────────────────────────────
def _load_my_data(db_path: str, year: int = None) -> dict:
    """SQLite v_core_indicators 뷰에서 내 대학 지표값 로드."""
    if not os.path.exists(db_path):
        return {}
    try:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        if year is None:
            row = conn.execute(
                "SELECT MAX(year) FROM v_core_indicators"
            ).fetchone()
            year = row[0] if row and row[0] else 2024

        rows = conn.execute(
            "SELECT indicator_code, value FROM v_core_indicators WHERE year = ?",
            (year,),
        ).fetchall()
        conn.close()
        return {r["indicator_code"]: r["value"] for r in rows}
    except Exception:
        return {}


# ── API에서 동종 대학 데이터 수집 ─────────────────────────────────
def _fetch_peer_data_from_api(
    client,
    peer_group_key: str,
    indicators: list,
    year: int,
) -> pd.DataFrame:
    """
    AcademyInfoClient를 통해 동종 대학 데이터 수집.
    API 키 없을 경우 빈 DataFrame 반환 (샘플 폴백).
    """
    if client is None:
        return pd.DataFrame()

    try:
        # 전체 대학 목록 조회
        all_univs = client.get_all_universities(year=year)
        if all_univs.empty:
            return pd.DataFrame()

        rows = []
        for _, univ in all_univs.iterrows():
            for ind in indicators:
                func = getattr(client, ind["api_func"], None)
                if func is None:
                    continue
                try:
                    data = func(
                        university_code=univ["university_code"],
                        year=year,
                    )
                    val = data.get(ind["api_field"])
                    if val is not None:
                        rows.append({
                            "university_code": univ["university_code"],
                            "university_name": univ["university_name"],
                            "indicator_code":  ind["code"],
                            "indicator_name":  ind["name"],
                            "value":           float(val),
                            "unit":            ind["unit"],
                            "year":            year,
                            "domain":          ind["domain"],
                            "criterion":       ind["criterion"],
                            "is_sample":       False,
                        })
                except Exception:
                    continue

        return pd.DataFrame(rows)

    except Exception:
        return pd.DataFrame()


# ── 순위 및 백분위 계산 ────────────────────────────────────────────
def _calc_rank_stats(
    peer_df: pd.DataFrame,
    my_values: dict,
    my_code: str = "MY_UNIV",
) -> pd.DataFrame:
    """
    동종 대학 데이터에 내 대학을 추가하고 순위·백분위 계산.

    Returns
    -------
    pd.DataFrame: indicator별 순위 정보 포함
    """
    results = []

    for ind in COMPARISON_INDICATORS:
        code = ind["code"]
        my_val = my_values.get(code)
        if my_val is None:
            continue

        # 동종 대학 해당 지표 값 목록
        peers = peer_df[peer_df["indicator_code"] == code]["value"].dropna()
        if peers.empty:
            continue

        all_vals = pd.concat([peers, pd.Series([my_val])]).dropna()
        n_total = len(all_vals)

        if ind["higher_better"]:
            rank = int((all_vals > my_val).sum()) + 1
        else:
            rank = int((all_vals < my_val).sum()) + 1

        pct_rank = round((1 - (rank - 1) / n_total) * 100, 1)

        results.append({
            "indicator_code": code,
            "indicator_name": ind["name"],
            "unit":           ind["unit"],
            "domain":         ind["domain"],
            "criterion":      ind["criterion"],
            "my_value":       my_val,
            "peer_mean":      round(float(peers.mean()), 2),
            "peer_median":    round(float(peers.median()), 2),
            "peer_min":       round(float(peers.min()), 2),
            "peer_max":       round(float(peers.max()), 2),
            "peer_p25":       round(float(peers.quantile(0.25)), 2),
            "peer_p75":       round(float(peers.quantile(0.75)), 2),
            "rank":           rank,
            "total":          n_total,
            "pct_rank":       pct_rank,
            "benchmark":      ind["benchmark"],
            "higher_better":  ind["higher_better"],
            "n_peers":        len(peers),
            "is_sample":      bool(peer_df[peer_df["indicator_code"] == code]["is_sample"].any()),
        })

    return pd.DataFrame(results)


# ── 차트 함수들 ────────────────────────────────────────────────────

def _chart_radar(rank_df: pd.DataFrame) -> go.Figure:
    """레이더 차트: 백분위 기준 내 대학 vs 동종 대학 평균."""
    if rank_df.empty:
        return go.Figure()

    categories = rank_df["indicator_name"].tolist()
    my_pct = rank_df["pct_rank"].tolist()
    avg_pct = [50.0] * len(categories)   # 동종 평균 = 50번째 백분위

    # 레이더 닫기
    categories += [categories[0]]
    my_pct     += [my_pct[0]]
    avg_pct    += [avg_pct[0]]

    fig = go.Figure()
    fig.add_trace(go.Scatterpolar(
        r=my_pct, theta=categories,
        fill="toself",
        name="우리 대학",
        line_color="#2196F3",
        fillcolor="rgba(33, 150, 243, 0.2)",
    ))
    fig.add_trace(go.Scatterpolar(
        r=avg_pct, theta=categories,
        fill="toself",
        name="동종 대학 평균 (50th)",
        line=dict(color="#9E9E9E", dash="dash"),
        fillcolor="rgba(158, 158, 158, 0.1)",
    ))
    fig.update_layout(
        polar=dict(radialaxis=dict(visible=True, range=[0, 100])),
        showlegend=True,
        height=450,
        title=dict(text="지표별 백분위 포지션 (높을수록 상위)", x=0.5),
        margin=dict(t=60, b=20, l=40, r=40),
    )
    return fig


def _chart_box_with_marker(
    peer_df: pd.DataFrame,
    rank_df: pd.DataFrame,
    indicator_code: str,
) -> go.Figure:
    """박스플롯 + 내 대학 마커 차트."""
    ind_meta = INDICATOR_MAP.get(indicator_code)
    if ind_meta is None:
        return go.Figure()

    peers = peer_df[peer_df["indicator_code"] == indicator_code]["value"].dropna()
    row = rank_df[rank_df["indicator_code"] == indicator_code]
    if row.empty or peers.empty:
        return go.Figure()

    row = row.iloc[0]
    my_val = row["my_value"]
    benchmark = row["benchmark"]

    fig = go.Figure()

    # 박스플롯
    fig.add_trace(go.Box(
        y=peers,
        name="동종 대학",
        boxpoints="outliers",
        marker_color="#B0BEC5",
        line_color="#607D8B",
        fillcolor="rgba(176, 190, 197, 0.4)",
        showlegend=False,
    ))

    # 내 대학 산점 마커
    fig.add_trace(go.Scatter(
        x=["동종 대학"],
        y=[my_val],
        mode="markers",
        name="우리 대학",
        marker=dict(
            symbol="diamond",
            size=16,
            color="#E53935",
            line=dict(color="white", width=2),
        ),
    ))

    # 기준값 수평선
    fig.add_hline(
        y=benchmark,
        line=dict(color="#FF9800", dash="dot", width=1.5),
        annotation_text=f"기준 {benchmark}{ind_meta['unit']}",
        annotation_position="top right",
    )

    # 백분위 레이블
    pct = row["pct_rank"]
    rank = row["rank"]
    total = row["total"]
    color = "#4CAF50" if pct >= 60 else ("#FF9800" if pct >= 40 else "#F44336")

    fig.update_layout(
        title=dict(
            text=f"{ind_meta['name']}<br>"
                 f"<span style='font-size:13px; color:{color};'>"
                 f"상위 {100-pct:.0f}% (전체 {total}개교 중 {rank}위)</span>",
            x=0.5,
        ),
        yaxis_title=f"{ind_meta['name']} ({ind_meta['unit']})",
        height=380,
        margin=dict(t=80, b=40, l=60, r=40),
    )
    return fig


def _chart_bar_rank(rank_df: pd.DataFrame) -> go.Figure:
    """수평 막대 차트: 지표별 백분위."""
    if rank_df.empty:
        return go.Figure()

    df = rank_df.sort_values("domain")
    colors = []
    for pct in df["pct_rank"]:
        if pct >= 60:
            colors.append("#4CAF50")
        elif pct >= 40:
            colors.append("#FF9800")
        else:
            colors.append("#F44336")

    fig = go.Figure(go.Bar(
        x=df["pct_rank"],
        y=df["indicator_name"],
        orientation="h",
        marker_color=colors,
        text=[f"{p:.0f}th" for p in df["pct_rank"]],
        textposition="outside",
        hovertemplate=(
            "<b>%{y}</b><br>"
            "백분위: %{x:.1f}th<br>"
            "우리 값: %{customdata[0]} %{customdata[1]}<br>"
            "동종 평균: %{customdata[2]} %{customdata[1]}"
            "<extra></extra>"
        ),
        customdata=list(zip(
            df["my_value"],
            df["unit"],
            df["peer_mean"],
        )),
    ))

    fig.add_vline(x=50, line=dict(color="gray", dash="dash", width=1))
    fig.update_layout(
        title=dict(text="지표별 동종 대학 내 백분위 순위", x=0.5),
        xaxis=dict(title="백분위 (%)", range=[0, 110]),
        height=max(300, len(df) * 38 + 80),
        margin=dict(t=60, b=40, l=160, r=60),
    )
    return fig


def _chart_scatter_matrix(
    rank_df: pd.DataFrame,
) -> go.Figure:
    """지표별 우리 대학 vs 동종 평균 산점도 버블 차트."""
    if rank_df.empty:
        return go.Figure()

    # 동종 평균 대비 격차 계산
    df = rank_df.copy()
    df["gap_pct"] = ((df["my_value"] - df["peer_mean"]) / df["peer_mean"] * 100).round(1)
    df["status_color"] = df["pct_rank"].apply(
        lambda x: "#4CAF50" if x >= 60 else ("#FF9800" if x >= 40 else "#F44336")
    )

    fig = go.Figure()
    for _, row in df.iterrows():
        direction = "▲" if row["gap_pct"] >= 0 else "▼"
        fig.add_trace(go.Scatter(
            x=[row["peer_mean"]],
            y=[row["my_value"]],
            mode="markers+text",
            name=row["indicator_name"],
            text=[f"  {row['indicator_name']}"],
            textposition="middle right",
            textfont=dict(size=10),
            marker=dict(
                size=abs(row["gap_pct"]) * 0.8 + 14,
                color=row["status_color"],
                opacity=0.75,
                line=dict(color="white", width=1.5),
            ),
            hovertemplate=(
                f"<b>{row['indicator_name']}</b><br>"
                f"우리: {row['my_value']} {row['unit']}<br>"
                f"동종 평균: {row['peer_mean']} {row['unit']}<br>"
                f"격차: {direction} {abs(row['gap_pct']):.1f}%<br>"
                f"백분위: {row['pct_rank']}th"
                "<extra></extra>"
            ),
            showlegend=False,
        ))

    # 대각선 기준선 (우리=동종평균)
    all_vals = pd.concat([df["peer_mean"], df["my_value"]]).dropna()
    vmin, vmax = all_vals.min() * 0.9, all_vals.max() * 1.1
    fig.add_trace(go.Scatter(
        x=[vmin, vmax], y=[vmin, vmax],
        mode="lines",
        line=dict(color="gray", dash="dash", width=1),
        name="동종 평균선",
        hoverinfo="skip",
    ))

    fig.update_layout(
        title=dict(text="우리 대학 vs 동종 대학 평균 비교 (버블 크기 = 격차 크기)", x=0.5),
        xaxis_title="동종 대학 평균",
        yaxis_title="우리 대학 값",
        height=500,
        margin=dict(t=60, b=60, l=60, r=60),
    )
    return fig


def _chart_trend_rank(
    trend_df: pd.DataFrame,
    indicator_code: str,
) -> go.Figure:
    """연도별 백분위 추이 꺾은선 차트."""
    if trend_df.empty:
        return go.Figure()

    ind_meta = INDICATOR_MAP.get(indicator_code)
    name = ind_meta["name"] if ind_meta else indicator_code

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=trend_df["year"],
        y=trend_df["pct_rank"],
        mode="lines+markers+text",
        name="백분위",
        text=[f"{p:.0f}th" for p in trend_df["pct_rank"]],
        textposition="top center",
        line=dict(color="#2196F3", width=2.5),
        marker=dict(size=9, color="#2196F3"),
    ))
    fig.add_hline(
        y=50, line=dict(color="gray", dash="dash", width=1),
        annotation_text="동종 중앙값(50th)",
        annotation_position="bottom right",
    )
    fig.update_layout(
        title=dict(text=f"{name} — 연도별 백분위 추이", x=0.5),
        xaxis_title="연도",
        yaxis=dict(title="백분위 (%)", range=[0, 105]),
        height=320,
        margin=dict(t=60, b=40, l=60, r=40),
    )
    return fig


# ── 요약 메트릭 카드 ───────────────────────────────────────────────
def _render_summary_cards(rank_df: pd.DataFrame) -> None:
    """상단 요약 KPI 카드 4개 렌더링."""
    if rank_df.empty:
        st.warning("비교 데이터가 없습니다.")
        return

    total = len(rank_df)
    top30 = int((rank_df["pct_rank"] >= 70).sum())
    bottom30 = int((rank_df["pct_rank"] < 30).sum())
    avg_pct = round(rank_df["pct_rank"].mean(), 1)
    above_bench = int(
        (rank_df.apply(
            lambda r: (r["my_value"] >= r["benchmark"]) if r["higher_better"]
                      else (r["my_value"] <= r["benchmark"]),
            axis=1,
        )).sum()
    )

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("📊 비교 지표 수", f"{total}개")
    with c2:
        delta_color = "normal" if avg_pct >= 50 else "inverse"
        st.metric(
            "📈 평균 백분위",
            f"{avg_pct}th",
            delta=f"{'상위' if avg_pct >= 50 else '하위'} {abs(50 - avg_pct):.0f}%p",
            delta_color=delta_color,
        )
    with c3:
        st.metric("🏆 상위 30% 지표", f"{top30}개", f"전체 {total}개 중")
    with c4:
        color = "normal" if above_bench > total // 2 else "inverse"
        st.metric(
            "🎯 기준값 달성",
            f"{above_bench}개",
            f"미달성 {total - above_bench}개",
            delta_color=color,
        )


# ── 취약 지표 분석 테이블 ─────────────────────────────────────────
def _render_weakness_table(rank_df: pd.DataFrame) -> None:
    """하위 40% 미만 지표 우선 개선 테이블."""
    if rank_df.empty:
        return

    weak = rank_df[rank_df["pct_rank"] < 40].sort_values("pct_rank")
    if weak.empty:
        st.success("✅ 모든 지표가 동종 대학 하위 40% 밖에 위치합니다.")
        return

    st.warning(f"⚠️ {len(weak)}개 지표가 동종 대학 하위 40% 이내입니다. 우선 개선 필요.")

    display = weak[[
        "domain", "criterion", "indicator_name", "my_value", "unit",
        "peer_median", "benchmark", "pct_rank", "rank", "total",
    ]].copy()

    display.columns = [
        "영역", "준거", "지표명", "우리 값", "단위",
        "동종 중앙값", "기준값", "백분위", "순위", "전체",
    ]
    display["백분위"] = display["백분위"].apply(lambda x: f"{x:.1f}th")
    display["순위"] = display.apply(lambda r: f"{r['순위']}/{r['전체']}", axis=1)
    display = display.drop(columns=["전체"])

    st.dataframe(
        display,
        use_container_width=True,
        hide_index=True,
    )


# ── 메인 렌더링 함수 ───────────────────────────────────────────────
def render_comparison_tab(
    client=None,
    db_path: str = "ir_dashboard.db",
) -> None:
    """
    P13 비교분석 탭 전체 렌더링.

    Parameters
    ----------
    client : AcademyInfoClient | None
        대학알리미 API 클라이언트 (None이면 샘플 데이터 사용)
    db_path : str
        SQLite DB 경로
    """
    st.header("🏫 동종 대학 비교분석")
    st.caption(
        "동종 대학군 내에서 핵심 지표의 상대적 위치를 분석합니다. "
        "API 연동 전에는 샘플 데이터로 미리보기를 제공합니다."
    )

    # ── 사이드바 설정 ────────────────────────────────────────────
    with st.sidebar:
        st.markdown("---")
        st.subheader("🔧 비교 설정")

        year = st.selectbox(
            "기준 연도",
            options=list(range(2024, 2020, -1)),
            index=0,
            key="comp_year",
        )

        peer_group_key = st.selectbox(
            "동종 대학군",
            options=list(PEER_GROUPS.keys()),
            format_func=lambda k: PEER_GROUPS[k]["label"],
            index=0,
            key="comp_peer_group",
        )

        selected_indicators = st.multiselect(
            "비교 지표 선택",
            options=[ind["code"] for ind in COMPARISON_INDICATORS],
            default=[ind["code"] for ind in COMPARISON_INDICATORS],
            format_func=lambda c: INDICATOR_MAP[c]["name"],
            key="comp_indicators",
        )

        use_sample = client is None
        if use_sample:
            st.info("💡 API 키 미설정 → 샘플 데이터로 표시 중")
        else:
            if st.button("🔄 최신 데이터 수집", key="comp_fetch"):
                st.session_state["comp_peer_cache"] = None

    # ── 데이터 로드 ─────────────────────────────────────────────
    my_values = _load_my_data(db_path, year=year)

    # DB 데이터 없을 경우 기본값으로 폴백 (데모용)
    if not my_values:
        my_values = {
            "faculty_ratio":        95.2,
            "student_per_faculty":  28.4,
            "enrollment_rate":      96.8,
            "retention_rate":       94.1,
            "employment_rate":      61.5,
            "edu_cost_per_student": 920.0,
            "lecture_ratio":        55.3,
            "research_fund":        1120.0,
            "scholarship_rate":     38.7,
            "dormitory_rate":       18.2,
        }
        st.caption("⚠️ DB 데이터 없음 — 기본값으로 표시 중 (대학알리미 수집 후 갱신)")

    # 선택 지표 필터
    filtered_indicators = [
        ind for ind in COMPARISON_INDICATORS if ind["code"] in selected_indicators
    ]

    # 캐시 키
    cache_key = f"peer_{peer_group_key}_{year}"
    if cache_key not in st.session_state or st.session_state.get("comp_peer_cache") is None:
        if use_sample:
            peer_df = _generate_sample_peer_data(my_values)
        else:
            with st.spinner("동종 대학 데이터 수집 중..."):
                peer_df = _fetch_peer_data_from_api(
                    client, peer_group_key, filtered_indicators, year
                )
            if peer_df.empty:
                peer_df = _generate_sample_peer_data(my_values)
                st.warning("API 수집 실패 — 샘플 데이터로 대체합니다.")

        st.session_state[cache_key] = peer_df
        st.session_state["comp_peer_cache"] = cache_key
    else:
        peer_df = st.session_state[cache_key]

    # 순위 통계 계산
    rank_df = _calc_rank_stats(
        peer_df[peer_df["indicator_code"].isin(selected_indicators)],
        my_values,
    )

    # ── 요약 카드 ────────────────────────────────────────────────
    _render_summary_cards(rank_df)
    st.markdown("---")

    # ── 서브탭 ───────────────────────────────────────────────────
    sub1, sub2, sub3, sub4, sub5 = st.tabs([
        "📡 레이더",
        "📊 백분위 순위",
        "🔬 지표 상세",
        "⚠️ 취약 지표",
        "📋 원본 데이터",
    ])

    with sub1:
        st.subheader("지표별 백분위 포지션 레이더")
        if not rank_df.empty:
            st.plotly_chart(_chart_radar(rank_df), use_container_width=True)
            st.caption(
                "동종 대학 대비 백분위 위치. 100에 가까울수록 상위권. "
                "점선(50th)은 동종 대학 중앙값."
            )
        else:
            st.info("데이터 없음")

    with sub2:
        st.subheader("지표별 동종 대학 내 백분위")
        if not rank_df.empty:
            st.plotly_chart(_chart_bar_rank(rank_df), use_container_width=True)
            st.plotly_chart(_chart_scatter_matrix(rank_df), use_container_width=True)
        else:
            st.info("데이터 없음")

    with sub3:
        st.subheader("지표 상세 분포 분석")
        if not rank_df.empty:
            sel_code = st.selectbox(
                "지표 선택",
                options=[r["indicator_code"] for _, r in rank_df.iterrows()],
                format_func=lambda c: INDICATOR_MAP[c]["name"],
                key="comp_detail_sel",
            )
            if sel_code:
                col_a, col_b = st.columns([3, 2])
                with col_a:
                    st.plotly_chart(
                        _chart_box_with_marker(peer_df, rank_df, sel_code),
                        use_container_width=True,
                    )
                with col_b:
                    row = rank_df[rank_df["indicator_code"] == sel_code].iloc[0]
                    ind_meta = INDICATOR_MAP[sel_code]
                    st.markdown(f"##### {row['indicator_name']} 분포 통계")
                    stats_data = {
                        "구분": ["우리 대학", "동종 최고", "75번째 백분위",
                                 "중앙값 (50th)", "평균", "25번째 백분위",
                                 "동종 최저", "기준값"],
                        f"값 ({row['unit']})": [
                            f"**{row['my_value']}**",
                            row["peer_max"],
                            row["peer_p75"],
                            row["peer_median"],
                            row["peer_mean"],
                            row["peer_p25"],
                            row["peer_min"],
                            f"≥{row['benchmark']}" if ind_meta["higher_better"]
                                                    else f"≤{row['benchmark']}",
                        ],
                    }
                    st.dataframe(
                        pd.DataFrame(stats_data),
                        use_container_width=True,
                        hide_index=True,
                    )
                    pct = row["pct_rank"]
                    color = "green" if pct >= 60 else ("orange" if pct >= 40 else "red")
                    st.markdown(
                        f"<div style='text-align:center; padding:12px; "
                        f"background:{'#E8F5E9' if pct>=60 else ('#FFF3E0' if pct>=40 else '#FFEBEE')}; "
                        f"border-radius:8px; margin-top:12px;'>"
                        f"<span style='font-size:28px; font-weight:700; color:{color};'>"
                        f"{pct:.1f}th</span><br>"
                        f"<span style='font-size:13px; color:#666;'>"
                        f"동종 {row['total']}개교 중 {row['rank']}위</span>"
                        f"</div>",
                        unsafe_allow_html=True,
                    )
        else:
            st.info("데이터 없음")

    with sub4:
        st.subheader("⚠️ 우선 개선 필요 지표")
        _render_weakness_table(rank_df)

        if not rank_df.empty:
            st.markdown("#### 📌 개선 우선순위 매트릭스")
            # 영향도(평가 배점 추정) vs 현재 백분위 → 버블
            priority = rank_df.copy()
            priority["urgency"] = 100 - priority["pct_rank"]
            domain_weight = {
                "1영역": 30, "2영역": 25, "3영역": 25, "4영역": 20
            }
            priority["weight"] = priority["domain"].map(domain_weight).fillna(20)

            fig_priority = px.scatter(
                priority,
                x="urgency",
                y="pct_rank",
                size="weight",
                color="domain",
                text="indicator_name",
                title="개선 우선순위 매트릭스 (오른쪽 하단 = 최우선)",
                labels={"urgency": "개선 긴급도 (낮은 백분위)", "pct_rank": "현재 백분위"},
                height=480,
                color_discrete_map={
                    "1영역": "#E53935", "2영역": "#FB8C00",
                    "3영역": "#43A047", "4영역": "#1E88E5",
                },
            )
            fig_priority.add_vline(x=50, line_dash="dash", line_color="gray")
            fig_priority.add_hline(y=50, line_dash="dash", line_color="gray")
            fig_priority.update_traces(textposition="top center", textfont_size=9)
            st.plotly_chart(fig_priority, use_container_width=True)
            st.caption(
                "버블 크기 = 평가 영역 가중치 | "
                "오른쪽 하단(높은 긴급도 + 낮은 현재 백분위) = 최우선 개선 필요"
            )

    with sub5:
        st.subheader("📋 비교 원본 데이터")
        if not rank_df.empty:
            display_cols = [
                "domain", "criterion", "indicator_name",
                "my_value", "unit", "peer_mean", "peer_median",
                "peer_min", "peer_max", "pct_rank", "rank", "total",
            ]
            col_labels = {
                "domain": "영역", "criterion": "준거",
                "indicator_name": "지표명",
                "my_value": "우리 값", "unit": "단위",
                "peer_mean": "동종 평균", "peer_median": "동종 중앙",
                "peer_min": "최저", "peer_max": "최고",
                "pct_rank": "백분위", "rank": "순위", "total": "전체",
            }
            export_df = rank_df[display_cols].rename(columns=col_labels)

            st.dataframe(export_df, use_container_width=True, hide_index=True)

            # Excel 다운로드
            import io
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine="openpyxl") as writer:
                export_df.to_excel(writer, sheet_name="비교분석", index=False)
                # 원본 피어 데이터 시트
                peer_export = peer_df.copy()
                peer_export.to_excel(writer, sheet_name="동종대학원본", index=False)

            st.download_button(
                label="📥 Excel 다운로드",
                data=buf.getvalue(),
                file_name=f"비교분석_{year}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="comp_download",
            )

            if peer_df["is_sample"].any():
                st.caption(
                    "⚠️ 현재 샘플 데이터로 표시 중입니다. "
                    "API 키 설정 후 실제 대학알리미 데이터로 갱신하세요."
                )
        else:
            st.info("데이터 없음")
