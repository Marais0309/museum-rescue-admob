#!/usr/bin/env python3
"""AdMob daily earnings report (stdlib only).

Reads three secrets from environment variables:
  ADMOB_CLIENT_ID, ADMOB_CLIENT_SECRET, ADMOB_REFRESH_TOKEN
Optional:
  ADMOB_PUBLISHER_ID  (pub-XXXXXXXXXXXXXXXX; found automatically if unset)
  ADMOB_APP_FILTER    (only apps whose name contains this text, e.g. "Museum")
  ADMOB_REPORT_DATE   (YYYY-MM-DD; default = yesterday in the account's reporting time zone)
  ADMOB_LOOKBACK_DAYS (how many recent days to re-check and rewrite; default 3)

Every run re-reads the last few days, so a day first written before AdMob had its data
is filled in on a later run. With --out DIR it writes DIR/YYYY-MM-DD.md for each of
those days and DIR/latest.md (yesterday). A file is rewritten only when its content
(apart from the "작성:" line) changed, so hourly runs don't make empty commits.

Each report starts with a status line the morning briefing can read:
  상태: 정상            numbers are there
  상태: 수익 없음       a real zero: no ad requests that day, or requests but no ad shown
  상태: 집계 전         no data yet and it is still early; a later run fills it in
  상태: 가져오기 실패   the fetch failed; the reason follows, then the last good report
On failure the script exits 1 after writing latest.md, so the Actions run is marked failed.
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://admob.googleapis.com/v1"
READY_HOUR = 12  # after this hour (reporting tz) on the next day, "no rows" means a real zero
STAMP = "작성:"


class FetchError(Exception):
    """A failure with a short Korean explanation for the report."""


def http(method, url, token=None, body=None, form=None):
    headers = {}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        data = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        where = url.split("?")[0]
        if where == TOKEN_URL and "invalid_grant" in detail:
            raise FetchError(
                "애드몹 연결이 끊겼어요(리프레시 토큰 만료 또는 취소). "
                "토큰을 새로 발급해 ADMOB_REFRESH_TOKEN 시크릿을 바꿔야 해요. "
                "구글 클라우드 OAuth 동의 화면이 '테스트' 상태면 토큰이 7일 뒤 끊기니 '프로덕션'으로 바꿔 두세요."
            )
        if where == TOKEN_URL and "invalid_client" in detail:
            raise FetchError("ADMOB_CLIENT_ID 또는 ADMOB_CLIENT_SECRET 시크릿이 맞지 않아요.")
        if e.code in (401, 403):
            raise FetchError(f"애드몹 API 권한 오류({e.code})예요. 연결한 구글 계정의 애드몹 권한을 확인해야 해요. 응답: {detail[:200]}")
        if e.code == 429 or e.code >= 500:
            raise FetchError(f"애드몹 서버 일시 오류({e.code})예요. 다음 실행에서 다시 시도해요.")
        raise FetchError(f"애드몹 API 오류 {e.code} ({where}): {detail[:200]}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise FetchError(f"네트워크 오류로 애드몹에 연결하지 못했어요({e}). 다음 실행에서 다시 시도해요.")


def access_token():
    missing = [k for k in ("ADMOB_CLIENT_ID", "ADMOB_CLIENT_SECRET", "ADMOB_REFRESH_TOKEN") if not os.environ.get(k)]
    if missing:
        raise FetchError("깃허브 Actions 시크릿이 비어 있어요: " + ", ".join(missing))
    res = http("POST", TOKEN_URL, form={
        "client_id": os.environ["ADMOB_CLIENT_ID"],
        "client_secret": os.environ["ADMOB_CLIENT_SECRET"],
        "refresh_token": os.environ["ADMOB_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    })
    return res["access_token"]


def get_account(token):
    pub = os.environ.get("ADMOB_PUBLISHER_ID", "").strip()
    if pub:
        name = pub if pub.startswith("accounts/") else f"accounts/{pub}"
        return http("GET", f"{API}/{name}", token)
    accounts = http("GET", f"{API}/accounts", token).get("account", [])
    if not accounts:
        raise FetchError("이 구글 계정에서 애드몹 계정을 찾지 못했어요.")
    return accounts[0]


def ymd(d):
    return {"year": d.year, "month": d.month, "day": d.day}


def network_report(token, account, start, end):
    spec = {
        "reportSpec": {
            "dateRange": {"startDate": ymd(start), "endDate": ymd(end)},
            "dimensions": ["DATE", "APP"],
            "metrics": ["ESTIMATED_EARNINGS", "IMPRESSIONS", "CLICKS", "AD_REQUESTS", "MATCHED_REQUESTS"],
        }
    }
    return http("POST", f"{API}/{account['name']}/networkReport:generate", token, body=spec)


def parse_rows(messages):
    """Return {date_str: {app_label: {earnings, impressions, clicks, requests}}} and currency."""
    currency = None
    out = {}
    for m in messages:
        if "header" in m:
            currency = m["header"].get("localizationSettings", {}).get("currencyCode", currency)
        row = m.get("row")
        if not row:
            continue
        dims = row.get("dimensionValues", {})
        mets = row.get("metricValues", {})
        date = dims.get("DATE", {}).get("value", "")  # YYYYMMDD
        app = dims.get("APP", {})
        label = app.get("displayLabel") or app.get("value") or "(앱 이름 없음)"
        rec = out.setdefault(date, {}).setdefault(label, {"earnings": 0.0, "impressions": 0, "clicks": 0, "requests": 0, "matched": 0})
        rec["earnings"] += int(mets.get("ESTIMATED_EARNINGS", {}).get("microsValue", 0)) / 1_000_000
        rec["impressions"] += int(mets.get("IMPRESSIONS", {}).get("integerValue", 0))
        rec["clicks"] += int(mets.get("CLICKS", {}).get("integerValue", 0))
        rec["requests"] += int(mets.get("AD_REQUESTS", {}).get("integerValue", 0))
        rec["matched"] += int(mets.get("MATCHED_REQUESTS", {}).get("integerValue", 0))
    return out, currency


def money(v, cur):
    if cur in ("KRW", "JPY"):
        return f"{v:,.0f} {cur}"
    return f"{v:,.2f} {cur}"


def ecpm(e, i):
    return e / i * 1000 if i else 0.0


def totals(apps):
    return (sum(a["earnings"] for a in apps.values()),
            sum(a["impressions"] for a in apps.values()),
            sum(a["clicks"] for a in apps.values()),
            sum(a["requests"] for a in apps.values()),
            sum(a["matched"] for a in apps.values()))


def filtered(data, key, app_filter):
    apps = data.get(key, {})
    if app_filter:
        f = app_filter.lower()
        apps = {k: v for k, v in apps.items() if f in k.lower()}
    return apps


def day_status(data, day, now, app_filter):
    """'data', 'zero' (real zero) or 'pending' (AdMob may not have the day yet)."""
    if filtered(data, day.strftime("%Y%m%d"), app_filter):
        return "data"
    later_has_rows = any(k > day.strftime("%Y%m%d") and filtered(data, k, app_filter) for k in data)
    ready_at = dt.datetime.combine(day + dt.timedelta(days=1), dt.time(READY_HOUR), tzinfo=now.tzinfo)
    if later_has_rows or now >= ready_at:
        return "zero"
    return "pending"


def stamp(now):
    return f"{STAMP} {now.strftime('%Y-%m-%d %H:%M')} ({now.tzname()})"


def build_report(data, currency, day, now, tz, app_filter):
    status = day_status(data, day, now, app_filter)
    prev = day - dt.timedelta(days=1)
    apps = filtered(data, day.strftime("%Y%m%d"), app_filter)
    e, i, c, r, mr = totals(apps)
    pe, pi, _, _, _ = totals(filtered(data, prev.strftime("%Y%m%d"), app_filter))
    if status == "data" and not e and not i:
        status = "no_fill"  # the app asked for ads but none were shown
    head = {"data": "정상", "no_fill": "수익 없음", "zero": "수익 없음", "pending": "집계 전"}[status]
    lines = [f"# 애드몹 수익 {day.isoformat()} ({tz} 기준)", "", f"상태: {head}", stamp(now), ""]
    if status == "pending":
        lines.append("애드몹에 이날 데이터가 아직 없어요. 집계가 늦는 중일 수 있고, 다음 실행에서 다시 확인해 채워요.")
    elif status == "zero":
        lines.append(f"- 수익: {money(0, currency)} (이날 광고 요청·노출 기록이 없어요)")
        if pe:
            lines.append(f"- 전날: {money(pe, currency)}, 노출 {pi:,}회")
    elif status == "no_fill":
        lines.append(f"- 수익: {money(0, currency)} (광고 요청 {r:,}회, 채워진 요청 {mr:,}회, 노출 0회)")
        if pe:
            lines.append(f"- 전날: {money(pe, currency)}, 노출 {pi:,}회")
        lines.append("- 앱은 광고를 요청했지만 보여 준 광고가 없어요(광고 미게재).")
    else:
        diff = ""
        if pe:
            diff = f" (전날 {money(pe, currency)}, {(e - pe) / pe * 100:+.0f}%)"
        elif prev.strftime("%Y%m%d") in data or day_status(data, prev, now, app_filter) == "zero":
            diff = f" (전날 {money(0, currency)})"
        lines += [
            f"- 수익: {money(e, currency)}{diff}",
            f"- 노출: {i:,}회" + (f" (전날 {pi:,}회)" if pi else ""),
            f"- eCPM: {money(ecpm(e, i), currency)}",
            f"- 클릭: {c:,}회",
            f"- 광고 요청: {r:,}회 (채워진 요청 {mr:,}회)",
        ]
        if len(apps) > 1:
            lines += ["", "앱별:"]
            for name, a in sorted(apps.items(), key=lambda kv: -kv[1]["earnings"]):
                lines.append(f"- {name}: {money(a['earnings'], currency)}, 노출 {a['impressions']:,}회, eCPM {money(ecpm(a['earnings'], a['impressions']), currency)}")
    lines += ["", "애드몹 추정 수익이라 확정 금액과 다를 수 있어요."]
    return status, "\n".join(lines) + "\n"


def without_stamp(text):
    return "\n".join(l for l in text.splitlines() if not l.startswith(STAMP))


def write_if_changed(path, text):
    old = None
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = f.read()
    if old is not None and without_stamp(old) == without_stamp(text):
        return False
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def last_good_report(out_dir):
    files = sorted(p for p in glob.glob(os.path.join(out_dir, "*.md")) if re.search(r"\d{4}-\d{2}-\d{2}\.md$", p))
    if not files:
        return ""
    with open(files[-1], encoding="utf-8") as f:
        return f.read()


def failure_report(reason, now, out_dir):
    lines = ["# 애드몹 수익 보고: 가져오기 실패", "", "상태: 가져오기 실패", stamp(now), "", f"이유: {reason}", ""]
    prev = last_good_report(out_dir) if out_dir else ""
    if prev:
        lines += ["마지막으로 받은 보고:", "", prev.replace("# ", "## ", 1)]
    return "\n".join(lines).rstrip() + "\n"


def set_output(**kv):
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            for k, v in kv.items():
                f.write(f"{k}={v}\n")


def run(args):
    if args.from_json:
        with open(args.from_json, encoding="utf-8") as f:
            fixture = json.load(f)
        account, messages, token = fixture["account"], fixture["report"], None
    else:
        token = access_token()
        account = get_account(token)

    tz = account.get("reportingTimeZone") or "Asia/Seoul"
    now = dt.datetime.now(ZoneInfo(tz))
    if os.environ.get("ADMOB_NOW"):  # test hook
        now = dt.datetime.fromisoformat(os.environ["ADMOB_NOW"]).replace(tzinfo=ZoneInfo(tz))
    if os.environ.get("ADMOB_REPORT_DATE"):
        day = dt.date.fromisoformat(os.environ["ADMOB_REPORT_DATE"])
    else:
        day = now.date() - dt.timedelta(days=1)
    lookback = max(1, int(os.environ.get("ADMOB_LOOKBACK_DAYS", "3")))
    days = [day - dt.timedelta(days=n) for n in range(lookback)]

    if token:
        # through today, so today's partial rows show that earlier days are complete
        messages = network_report(token, account, days[-1] - dt.timedelta(days=1), now.date())
    data, currency = parse_rows(messages)
    currency = currency or account.get("currencyCode") or ""
    app_filter = os.environ.get("ADMOB_APP_FILTER", "").strip()

    changed = []
    latest_status, latest_text = None, None
    for d in days:
        status, text = build_report(data, currency, d, now, tz, app_filter)
        if d == day:
            latest_status, latest_text = status, text
        if args.out and write_if_changed(os.path.join(args.out, f"{d.isoformat()}.md"), text):
            changed.append(d.isoformat())
    print(latest_text)
    if args.out:
        write_if_changed(os.path.join(args.out, "latest.md"), latest_text)
    set_output(report_date=day.isoformat(), status=latest_status, changed=" ".join(changed) or "none")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", help="리포트를 저장할 폴더")
    ap.add_argument("--from-json", help="(테스트용) API 응답 JSON 파일로 리포트만 만들기")
    args = ap.parse_args()
    if args.out:
        os.makedirs(args.out, exist_ok=True)
    try:
        run(args)
    except (FetchError, KeyError, ValueError) as e:
        reason = str(e) if isinstance(e, FetchError) else f"예상 못한 응답 형식이에요({type(e).__name__}: {e})."
        now = dt.datetime.now(ZoneInfo("Asia/Seoul"))
        text = failure_report(reason, now, args.out)
        print(text, file=sys.stderr)
        if args.out:
            write_if_changed(os.path.join(args.out, "latest.md"), text)
        set_output(status="failed", report_date="failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
