"""Post today's USD/LYD rates from rates.json to the Facebook Page.

Env:
  FB_PAGE_ID     the Page id
  FB_PAGE_TOKEN  a Page access token with pages_manage_posts (GitHub secret)
  DRY_RUN        "1" prints the post instead of publishing it
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIBYA = timezone(timedelta(hours=2))
SITE = "https://jojo8921-stack.github.io/libya-dollar/"
GRAPH = "https://graph.facebook.com/v27.0"
DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو",
          "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]


def parse(ts):
    try:
        return datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None


def fmt(v, digits=2):
    return f"{v:.{digits}f}"


def arrow(now, before):
    if before is None or now is None:
        return ""
    d = now - before
    if abs(d) < 0.005:
        return "  ⏸ بدون تغيير"
    return f"  {'🔺' if d > 0 else '🔻'} {fmt(abs(d))}"


def value_day_ago(history, key, now):
    """The reading closest to 24h before now, if one is between 12h and 36h old."""
    best = None
    for p in history:
        t = parse(p.get("t"))
        if not t or key not in p:
            continue
        age = (now - t).total_seconds() / 3600
        if 12 <= age <= 36 and (best is None or abs(age - 24) < best[0]):
            best = (abs(age - 24), p[key])
    return best[1] if best else None


def build_message(data, now):
    hist = data.get("history") or []
    lines = [
        f"💵 سعر الدولار في ليبيا اليوم",
        f"📅 {DAYS[now.weekday()]} {now.day} {MONTHS[now.month - 1]} · الساعة {now:%H:%M}",
        "",
        f"💸 الموازي (نقدي): {fmt(data['cash'])} د.ل{arrow(data['cash'], value_day_ago(hist, 'cash', now))}",
    ]
    cheque_at = parse(data.get("chequeAt")) or parse(data.get("updatedAt"))
    if data.get("cheque") and cheque_at and (now - cheque_at) <= timedelta(hours=12):
        lines.append(f"🧾 الصكوك: {fmt(data['cheque'])} د.ل{arrow(data['cheque'], value_day_ago(hist, 'cheque', now))}")
    lines += [
        f"🏦 الرسمي (المصرف المركزي): {fmt(data['official'], 3)} د.ل",
        "",
        "🔢 احسب أي مبلغ من الدولار للدينار وبالعكس:",
        f"👈 {SITE}",
        "",
        "⚠️ الأسعار للاسترشاد فقط، وقد تختلف من مكان لمكان.",
        "#سعر_الدولار #ليبيا #الدينار_الليبي",
    ]
    return "\n".join(lines)


def main():
    data = json.loads((ROOT / "rates.json").read_text(encoding="utf-8"))
    now = datetime.now(LIBYA)
    checked = parse(data.get("checkedAt")) or parse(data.get("updatedAt"))
    if not checked or now - checked > timedelta(hours=6):
        print(f"rates.json is stale (last check {data.get('checkedAt')}); not posting.")
        sys.exit(1)

    message = build_message(data, now)
    print(message)

    page_id = os.environ.get("FB_PAGE_ID")
    token = os.environ.get("FB_PAGE_TOKEN")
    if os.environ.get("DRY_RUN") == "1":
        print("\n[dry run: not published]")
        if page_id and token:
            q = urllib.parse.urlencode({"fields": "name", "access_token": token})
            try:
                with urllib.request.urlopen(f"{GRAPH}/{page_id}?{q}", timeout=30) as r:
                    print("token check: OK, page =", json.loads(r.read()).get("name"))
                dq = urllib.parse.urlencode({"input_token": token, "access_token": token})
                with urllib.request.urlopen(f"{GRAPH}/debug_token?{dq}", timeout=30) as r:
                    info = json.loads(r.read()).get("data", {})
                exp = info.get("expires_at")
                kind = info.get("type")
                if not exp:
                    print(f"token expiry: never ({kind})")
                else:
                    when = datetime.fromtimestamp(exp, LIBYA)
                    print(f"token expiry: {when:%Y-%m-%d %H:%M} ({kind})")
                    if when - datetime.now(LIBYA) < timedelta(days=30):
                        print("token check: FAILED: this key expires soon; make a never-expiring Page key")
                        sys.exit(1)
            except urllib.error.HTTPError as e:
                err = json.loads(e.read() or b"{}").get("error", {})
                print(f"token check: FAILED: {err.get('message', e)} (code {err.get('code')})")
                sys.exit(1)
        return
    if not page_id or not token:
        print("\nFB_PAGE_TOKEN is not set yet; skipping publish.")
        return

    body = urllib.parse.urlencode({"message": message, "link": SITE, "access_token": token}).encode()
    req = urllib.request.Request(f"{GRAPH}/{page_id}/feed", data=body, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print("\nposted:", json.loads(r.read()).get("id"))
    except urllib.error.HTTPError as e:
        err = json.loads(e.read() or b"{}").get("error", {})
        print(f"\nFacebook refused the post: {err.get('message', e)} (code {err.get('code')})")
        sys.exit(1)


if __name__ == "__main__":
    main()
