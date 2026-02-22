"""
app_integration_patch.py
────────────────────────
app.py v3에 P13(비교분석 탭) 통합 패치 적용 방법 안내 및 자동 패치 유틸.

실행:
    python app_integration_patch.py            # app.py 자동 탐색·패치
    python app_integration_patch.py my_app.py  # 직접 지정
"""

import sys
import re
import shutil
from datetime import datetime
from pathlib import Path

# ── 삽입할 import ─────────────────────────────────────────────────
TAB_COMPARISON_IMPORT = '''
# ── P13 비교분석 탭 ───────────────────────────────────────
from tab_comparison import render_comparison_tab
# ─────────────────────────────────────────────────────────
'''

# ── 탭 정의 블록에 "비교분석" 탭 추가 ────────────────────────────
# 기존 패턴: tab1, tab2, tab3, tab4, tab5 = st.tabs([...])
TAB_PATTERN = re.compile(
    r'(tab\w+\s*(?:,\s*tab\w+)*\s*=\s*st\.tabs\(\s*\[)(.*?)(\]\s*\))',
    re.DOTALL,
)

NEW_TAB_ENTRY = '"🏫 대학 비교분석"'

# ── 탭 렌더링 블록 마지막에 추가할 코드 ───────────────────────────
TAB_RENDER_BLOCK = '''
    # ── P13 비교분석 탭 ──────────────────────────────────
    with tab_comparison:
        render_comparison_tab(
            client=st.session_state.get("api_client"),
            db_path=DB_PATH,
        )
'''


def _add_comparison_tab_to_tabs(match: re.Match) -> str:
    """st.tabs() 호출에 비교분석 탭 추가."""
    prefix, content, suffix = match.group(1), match.group(2), match.group(3)
    # 이미 추가된 경우 스킵
    if "비교분석" in content:
        return match.group(0)
    # 마지막 탭 항목 뒤에 추가
    new_content = content.rstrip().rstrip(",") + f",\n        {NEW_TAB_ENTRY}\n    "
    # 변수 목록에도 tab_comparison 추가
    return match.group(0)  # 실제 치환은 수동으로 하도록 안내만


def patch_file(app_path: Path) -> None:
    src = app_path.read_text(encoding="utf-8")
    backup = app_path.with_suffix(
        f".py.bak_p13_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    )
    shutil.copy2(app_path, backup)
    print(f"  ✅ 백업 생성: {backup.name}")

    patched = src

    # 1. import 삽입
    if "from tab_comparison import" not in patched:
        patched = re.sub(
            r'(from db_connector import.*?\n)',
            r'\1' + TAB_COMPARISON_IMPORT,
            patched, count=1, flags=re.DOTALL,
        )
        # db_connector import 없으면 streamlit import 다음에
        if "from tab_comparison import" not in patched:
            patched = re.sub(
                r'(import streamlit as st\s*\n)',
                r'\1' + TAB_COMPARISON_IMPORT,
                patched, count=1,
            )
        print("  ✅ tab_comparison import 삽입")
    else:
        print("  ⏭  import 이미 존재")

    # 2. 탭 정의 및 렌더링 블록은 수동 안내
    if "tab_comparison" not in patched:
        print("\n  ⚠️  탭 정의 자동 패치 실패 → 수동 적용이 필요합니다.")
        _print_manual_guide()

    app_path.write_text(patched, encoding="utf-8")
    print(f"  ✅ 패치 완료: {app_path.name}")


def _print_manual_guide():
    print("""
  ── 수동 패치 안내 ────────────────────────────────────────────────

  [1] st.tabs() 탭 목록에 비교분석 탭 추가:
      변경 전:
          tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
              "📊 준거별 현황", "📈 지표 상세", "📁 데이터 업로드",
              "📅 평가 일정", "🔧 API 설정·검증", "ℹ️ 시스템 정보"
          ])
      변경 후:
          tab1, tab2, tab3, tab4, tab5, tab6, tab_comparison = st.tabs([
              "📊 준거별 현황", "📈 지표 상세", "📁 데이터 업로드",
              "📅 평가 일정", "🔧 API 설정·검증", "ℹ️ 시스템 정보",
              "🏫 대학 비교분석"
          ])

  [2] 탭 렌더링 블록 마지막에 추가:
      with tab_comparison:
          render_comparison_tab(
              client=st.session_state.get("api_client"),
              db_path=DB_PATH,
          )

  [3] api_client 세션 상태 등록 (🔧 API 설정 탭 연결 검증 성공 시):
      st.session_state["api_client"] = AcademyInfoClient(api_key=api_key)

  ─────────────────────────────────────────────────────────────────
""")


def main():
    if len(sys.argv) > 1:
        target = Path(sys.argv[1])
    else:
        candidates = list(Path(".").glob("app*.py"))
        if not candidates:
            print("❌ app.py를 찾을 수 없습니다. 경로를 직접 지정하세요.")
            sys.exit(1)
        target = candidates[0]
        print(f"🔍 탐색된 파일: {target}")

    if not target.exists():
        print(f"❌ 파일 없음: {target}")
        sys.exit(1)

    print(f"\n📝 P13 비교분석 탭 패치 시작: {target}")
    patch_file(target)
    print("\n✅ 완료! 이후 할 일:")
    print("   1. streamlit run app.py  (실행 확인)")
    print("   2. '🏫 대학 비교분석' 탭 표시 여부 확인")
    print("   3. API 키 설정 탭에서 클라이언트 연결 확인")


if __name__ == "__main__":
    main()
