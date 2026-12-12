# museum-rescue-admob

Museum Rescue! - Idle Tycoon AdMob 수익을 매일 아침 기록합니다.

- `.github/workflows/admob-report.yml`: 매일 08:30 KST(23:30 UTC)에 실행, 수동 실행(workflow_dispatch)도 가능
- `admob/admob_report.py`: AdMob API로 어제 수익·노출·eCPM·클릭과 전날 대비를 읽어 `admob/reports/YYYY-MM-DD.md`, `admob/reports/latest.md`에 저장 (파이썬 표준 라이브러리만 사용)
- 실행할 때마다 리포트를 이슈("AdMob 리포트 YYYY-MM-DD", 실패 시 "AdMob 리포트 실패 YYYY-MM-DD")로 올리고 소유자를 멘션해 알림 메일이 가게 함. 이전 리포트 이슈는 닫음

## 필요한 Actions 시크릿
- `ADMOB_CLIENT_ID`, `ADMOB_CLIENT_SECRET`, `ADMOB_REFRESH_TOKEN` (범위 `https://www.googleapis.com/auth/admob.readonly`)

## 선택 설정 (Actions 변수)
- `ADMOB_APP_FILTER`: 앱 이름에 이 글자가 들어간 앱만 집계 (예: `Museum`)
