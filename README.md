# museum-rescue-admob

Museum Rescue! - Idle Tycoon AdMob 수익을 매일 아침 기록합니다.

- `.github/workflows/admob-report.yml`: 매시간 실행(깃허브 예약 실행이 몇 시간씩 늦거나 빠지는 일이 잦아서), 수동 실행(workflow_dispatch)도 가능. 내용이 바뀐 날만 커밋
- `admob/admob_report.py`: AdMob API로 최근 3일(어제 포함)의 수익·노출·eCPM·클릭·광고 요청·채워진 요청을 매번 다시 읽어 `admob/reports/YYYY-MM-DD.md`를 고치고, 어제 것을 `admob/reports/latest.md`에 저장 (파이썬 표준 라이브러리만 사용)
- 보고 맨 위 `상태:` 줄: `정상` / `수익 없음`(광고 요청이 없었거나, 요청은 있었지만 보여 준 광고가 없음) / `집계 전`(아직 애드몹에 데이터가 없음, 다음 실행에서 채움) / `가져오기 실패`(이유와 마지막 보고를 함께 적고 Actions 실행은 실패로 표시)
- `작성:` 줄은 내용이 마지막으로 바뀐 시각

## 필요한 Actions 시크릿
- `ADMOB_CLIENT_ID`, `ADMOB_CLIENT_SECRET`, `ADMOB_REFRESH_TOKEN` (범위 `https://www.googleapis.com/auth/admob.readonly`)

## 선택 설정 (Actions 변수)
- `ADMOB_APP_FILTER`: 앱 이름에 이 글자가 들어간 앱만 집계 (예: `Museum`)
