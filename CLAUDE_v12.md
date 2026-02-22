# CLAUDE.md — 대학 IR 대시보드 프로젝트 컨텍스트

> 이 파일은 새 채팅에서 작업을 이어가기 위한 프로젝트 컨텍스트 문서입니다.
> 새 채팅 시작 시 이 파일을 첨부하거나 내용을 붙여넣으세요.
> **최종 업데이트**: 2026-02-21 (v12)

---

## 1. 프로젝트 개요

**목표**: 대학기관평가인증(4주기) 준비를 위한 IR 대시보드 구축
- 외부 공공데이터(대학알리미 API 등)와 내부 대학 데이터를 통합
- 평가 준비 상황을 실시간 모니터링하고 취약 지표를 사전 진단

**담당자 배경**: 서울 소재 4년제 사립대학교 기획행정 담당자
- 주요 업무: 대학기관평가인증, 대학정보공시, 교편제 조사, 교원양성기관 역량진단, 학과 편제·정원관리, 성과분석, IR시스템 구축

---

## 2. 데이터 아키텍처 확정 사항

*(v11과 동일 — 변경 없음)*

---

## 3. 대시보드 메뉴 구조 (확정 완료)

| 탭 | 내용 | 우선순위 | 상태 |
|----|------|---------|------|
| 📊 준거별 현황 | 4개 영역 × 24개 준거 모니터링 | ⭐ 1순위 | ✅ |
| 📈 지표 상세 | 게이지·추이·복수 지표 비교 | 1순위 | ✅ |
| 📁 데이터 업로드 | T1~T5 내부 파일 업로드 | 2순위 | ✅ |
| 📅 평가 일정 | D-day, Gantt 타임라인 | 3순위 | ✅ |
| 🔧 API 설정·검증 | 대학알리미 API 키 설정 | 2순위 | ✅ |
| ℹ️ 시스템 정보 | 버전 이력, DB 상태, Gap 안내 | — | ✅ |
| 🏫 대학 비교분석 | 동종 대학 벤치마킹 (P13) | 4순위 | ✅ |

---

## 4. 4주기 대학기관평가인증 개요

*(v11과 동일)*

---

## 5. 평가영역·준거 × 데이터소스 매핑 (완료)

*(v11과 동일)*

---

## 6. 대학알리미 API 현황

*(v11과 동일)*

---

## 7. 생성 파일 목록 (v12 기준 — 전체 완성)

| 파일명 | 내용 | 상태 | 버전 |
|--------|------|------|------|
| `academyinfo_client.py` | 대학알리미 OpenAPI Python 클라이언트 | ✅ 완료 | v2 |
| `app.py` | Streamlit IR 대시보드 (7탭 완성) | ✅ **완료** | **v3** |
| `schema.sql` | 데이터 웨어하우스 DDL (SQLite, 13테이블+1뷰) | ✅ **완료** | v1 |
| `init_db.py` | DB 초기화·검증·시드 삽입 스크립트 | ✅ **완료** | v1 |
| `db_connector.py` | DB 조회 모듈 (v_core_indicators 뷰 연동) | ✅ **완료** | v1 |
| `requirements.txt` | Python 패키지 의존성 | ✅ 완료 | v3 |
| `.streamlit/secrets.toml` | API 키 설정 템플릿 | ✅ 완료 | — |
| `tab_comparison.py` | P13 동종 대학 비교분석 탭 모듈 | ✅ 완료 | v1 |
| `scheduler.py` | P12 대학알리미 API 자동 수집 스케줄러 | ✅ 완료 | v1 |
| `app_integration_patch.py` | P13 탭 통합 패치 유틸 (P14 실행 완료) | ✅ **실행됨** | v1 |
| `CLAUDE_v12.md` | 이 파일 | ✅ 완료 | v12 |

> **v11 대비 신규 생성 파일** (v12에서 추가):
> `app.py` (재구축), `schema.sql`, `init_db.py`, `db_connector.py`, `academyinfo_client.py`

---

## 8. DB 스키마 개요 (v12 확정)

```
팩트 테이블 (5종)
  fact_faculty              — 교원 현황 (확보율·1인당 학생수·강의비율·연구비)
  fact_finance              — 재정 현황 (교육비·환원율·장학금수혜율)
  fact_student              — 학생 현황 (충원율·취업률)
  fact_industry             — 산학협력 (기숙사·기술이전·특허)

내부 업로드 팩트 테이블 (5종)
  fact_internal_lecturer_fee    — T1 강사강의료
  fact_internal_staff           — T2 직원현황
  fact_internal_tech_transfer   — T3 기술이전수입계약
  fact_internal_patent          — T4 특허출원등록
  fact_internal_dormitory       — T5 기숙사수용현황

이력 테이블 (2종)
  collection_log            — API 수집 이력 (scheduler.py 연동)
  upload_log                — 파일 업로드 이력

참조 테이블 (2종)
  ref_criteria              — 4주기 24개 준거 기준 (시드 데이터 포함)
  ref_indicator_mapping     — 준거↔지표 매핑 (15개)

통합 뷰 (1개)
  v_core_indicators         — 핵심 지표 통합 조회 뷰
```

---

## 9. P14 실행 결과 (v12에서 완료)

```
$ python app_integration_patch.py app.py
  ✅ 백업 생성: app.py.bak_p13_20260221_102200
  ⏭  import 이미 존재 (app.py 생성 시 이미 통합됨)
  ✅ 패치 완료: app.py
```

**참고**: app.py v3 생성 시 P13 탭이 이미 완전 통합되어 있어
`app_integration_patch.py` 실행 결과 `import 이미 존재`로 정상 처리됨.

---

## 10. 전체 작업 계획

| 단계 | 작업 | 상태 |
|------|------|------|
| P1~P10 | 4주기 분석 → API 클라이언트 → UI → DB 연동 → 배포 가이드 | ✅ 완료 |
| P11 | `parse_core_indicators()` 실제 API 응답 필드명 업데이트 | ⬜ **API 키 필요** |
| P12 | API 수집 스케줄러 구현 (`scheduler.py`) | ✅ 완료 |
| P13 | 비교분석 탭 (`tab_comparison.py` + `app_integration_patch.py`) | ✅ 완료 |
| P14 | `app_integration_patch.py` 실행 → P13 탭 통합 | ✅ **완료** (v12) |
| P15 | 실데이터 E2E 테스트 | ⬜ **API 키 필요** |

---

## 11. 즉시 실행 가능한 명령

```bash
# 1. 의존성 설치
pip install -r requirements.txt

# 2. DB 초기화 (최초 1회)
python init_db.py --seed

# 3. 대시보드 실행
streamlit run app.py

# 4. 스케줄러 수집 이력 확인
python scheduler.py --status

# 5. 스케줄 확인
python scheduler.py --schedule
```

---

## 12. 다음 채팅 재개 지점

```
# 다음 채팅 시작 시 사용할 프롬프트
CLAUDE_v12.md를 첨부했어.
너가 판단했을 때 가장 효율적인 업무 프로세스대로 업무를 진행해줘.
```

### 다음 우선 작업

#### A. API 키 발급 후 즉시 진행 가능
1. **P11** API 필드명 업데이트: `academyinfo_client.py`의 각 `_parse_*()` 메서드에서 실제 응답 JSON 키로 교체
2. **P15** E2E 테스트: `python scheduler.py --now` → DB 저장 → 대시보드 실데이터 표시 확인

#### B. 지금 당장 진행 가능
3. **내부 파일 업로드 테스트**: `T1_강사강의료.xlsx` 등 샘플 데이터로 업로드 탭 동작 검증
4. **대시보드 실행 확인**: `streamlit run app.py` → 7개 탭 UI 확인
5. **비교분석 탭 샘플 모드 확인**: API 키 없이도 샘플 데이터로 레이더·백분위 차트 동작 확인

---

## 13. 오늘 완료한 작업 (v12 기준)

**아젠틱 재구축 세션 (2026-02-21)**

- **`schema.sql` v1**: 13개 테이블 + `v_core_indicators` 뷰 DDL 완성
- **`init_db.py` v1**: DB 초기화·검증·시드 삽입 (24준거, 15개 지표 매핑)
- **`academyinfo_client.py` v2**: 14개 API 엔드포인트 + rate-limit·재시도·응답 파서
- **`db_connector.py` v1**: 핵심 지표 조회·달성률 계산·추이 분석·업로드 저장
- **`app.py` v3**: 7탭 완성 (P13 비교분석 탭 포함, 784줄)
- **P14 실행**: `python app_integration_patch.py app.py` → 정상 완료
- **구문 검증**: 8개 Python 파일 AST 파싱 전수 통과
- **DB 검증**: `init_db.py --seed` 실행 → 24준거 + 15지표 매핑 정상 로드
