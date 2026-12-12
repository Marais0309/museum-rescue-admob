#!/usr/bin/env python3
"""AdMob daily earnings report (stdlib only).

Reads three secrets from environment variables:
  ADMOB_CLIENT_ID, ADMOB_CLIENT_SECRET, ADMOB_REFRESH_TOKEN
Optional:
  ADMOB_PUBLISHER_ID  (pub-XXXXXXXXXXXXXXXX; found automatically if unset)
  ADMOB_APP_FILTER    (only apps whose name contains this text, e.g. "Museum")
  ADMOB_REPORT_DATE   (YYYY-MM-DD; default = yesterday in the account's reporting time zone)

Prints a short Korean markdown report and, with --out DIR, writes DIR/YYYY-MM-DD.md and DIR/latest.md.
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://admob.googleapis.com/v1"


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
        raise SystemExit(f"API 오류 {e.code} ({url.split('?')[0]}): {detail}")


def access_token():
    missing = [k for k in ("ADMOB_CLIENT_ID", "ADMOB_CLIENT_SECRET", "ADMOB_REFRESH_TOKEN") if not os.environ.get(k)]
    if missing:
        raise SystemExit("환경 변수 없음: " + ", ".join(missing))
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
        raise SystemExit("이 구글 계정에서 애드몹 계정을 찾지 못했어요.")
    return accounts[0]


def ymd(d):
    return {"year": d.year, "month": d.month, "day": d.day}


def network_report(token, account, start, end):
    spec = {
        "reportSpec": {
            "dateRange": {"startDate": ymd(start), "endDate": ymd(end)},
            "dimensions": ["DATE", "APP"],
            "metrics": ["ESTIMATED_EARNINGS", "IMPRESSIONS", "IMPRESSION_RPM", "CLICKS"],
        }
    }
    return http("POST", f"{API}/{account['name']}/networkReport:generate", token, body=spec)


def parse_rows(messages):
    """Return {date_str: {app_label: {earnings, impressions, clicks}}} and currency."""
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
        rec = out.setdefault(date, {}).setdefault(label, {"earnings": 0.0, "impressions": 0, "clicks": 0})
        rec["earnings"] += int(mets.get("ESTIMATED_EARNINGS", {}).get("microsValue", 0)) / 1_000_000
        rec["impressions"] += int(mets.get("IMPRESSIONS", {}).get("integerValue", 0))
        rec["clicks"] += int(mets.get("CLICKS", {}).get("integerValue", 0))
    return out, currency


def money(v, cur):
    if cur in ("KRW", "JPY"):
        return f"{v:,.0f} {cur}"
    return f"{v:,.2f} {cur}"


def ecpm(e, i):
    return e / i * 1000 if i else 0.0


def totals(apps):
    e = sum(a["earnings"] for a in apps.values())
    i = sum(a["impressions"] for a in apps.values())
    c = sum(a["clicks"] for a in apps.values())
    return e, i, c


def build_report(data, currency, day, prev, tz, app_filter):
    key, pkey = day.strftime("%Y%m%d"), prev.strftime("%Y%m%d")
    today_apps = data.get(key, {})
    prev_apps = data.get(pkey, {})
    if app_filter:
        f = app_filter.lower()
        today_apps = {k: v for k, v in today_apps.items() if f in k.lower()}
        prev_apps = {k: v for k, v in prev_apps.items() if f in k.lower()}
    e, i, c = totals(today_apps)
    pe, pi, _ = totals(prev_apps)
    lines = [f"# 애드몹 수익 {day.isoformat()} ({tz} 기준)", ""]
    if not today_apps:
        lines.append("이날 데이터가 아직 없어요(0건). 애드몹 집계가 늦을 수 있어요.")
    else:
        diff = ""
        if pe:
            pct = (e - pe) / pe * 100
            diff = f" (전날 {money(pe, currency)}, {pct:+.0f}%)"
        lines += [
            f"- 수익: {money(e, currency)}{diff}",
            f"- 노출: {i:,}회" + (f" (전날 {pi:,}회)" if pi else ""),
            f"- eCPM: {money(ecpm(e, i), currency)}",
            f"- 클릭: {c:,}회",
        ]
        if len(today_apps) > 1:
            lines += ["", "앱별:"]
            for name, a in sorted(today_apps.items(), key=lambda kv: -kv[1]["earnings"]):
                lines.append(f"- {name}: {money(a['earnings'], currency)}, 노출 {a['impressions']:,}회, eCPM {money(ecpm(a['earnings'], a['impressions']), currency)}")
    lines += ["", "애드몹 추정 수익이라 확정 금액과 다를 수 있어요."]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", help="리포트를 저장할 폴더")
    ap.add_argument("--from-json", help="(테스트용) API 응답 JSON 파일로 리포트만 만들기")
    args = ap.parse_args()

    if args.from_json:
        with open(args.from_json, encoding="utf-8") as f:
            fixture = json.load(f)
        account = fixture["account"]
        messages = fixture["report"]
        token = None
    else:
        token = access_token()
        account = get_account(token)

    tz = account.get("reportingTimeZone") or "Asia/Seoul"
    if os.environ.get("ADMOB_REPORT_DATE"):
        day = dt.date.fromisoformat(os.environ["ADMOB_REPORT_DATE"])
    else:
        day = dt.datetime.now(ZoneInfo(tz)).date() - dt.timedelta(days=1)
    prev = day - dt.timedelta(days=1)

    if token:
        messages = network_report(token, account, prev, day)
    data, currency = parse_rows(messages)
    currency = currency or account.get("currencyCode") or ""
    text = build_report(data, currency, day, prev, tz, os.environ.get("ADMOB_APP_FILTER", "").strip())
    print(text)
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"report_date={day.isoformat()}\n")
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        for name in (f"{day.isoformat()}.md", "latest.md"):
            with open(os.path.join(args.out, name), "w", encoding="utf-8") as f:
                f.write(text)


if __name__ == "__main__":
    main()
