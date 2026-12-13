# museum-rescue-admob

Museum Rescue! - Idle Tycoon AdMob 수익을 매일 아침 기록합니다.

- `.github/workflows/admob-report.yml`: 매일 04:17, 06:07, 07:41, 08:19 KST에 실행(예약 실행이 빠질 때를 대비), 수동 실행(workflow_dispatch)도 가능
- `admob/admob_report.py`: AdMob API로 어제 수익·노출·eCPM·클릭과 전날 대비를 읽어 `admob/reports/YYYY-MM-DD.md`, `admob/reports/latest.md`에 저장 (파이썬 표준 라이브러리만 사용)
- 조회에 실패한 날은 Actions 실행이 실패로 표시되고 `latest.md`의 날짜가 바뀌지 않습니다.

## 필요한 Actions 시크릿
- `ADMOB_CLIENT_ID`, `ADMOB_CLIENT_SECRET`, `ADMOB_REFRESH_TOKEN` (범위 `https://www.googleapis.com/auth/admob.readonly`)

## 선택 설정 (Actions 변수)
- `ADMOB_APP_FILTER`: 앱 이름에 이 글자가 들어간 앱만 집계 (예: `Museum`)
