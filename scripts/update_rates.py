"""Fetch current USD/LYD rates in Libya and update rates.json.

Sources:
  official -> Central Bank of Libya (cbl.gov.ly), daily average rate
  cash     -> eanlibya.com exchange-rate table (Tripoli parallel market)
  cheque   -> latest libyaakhbar.com parallel-market report (dollar via cheques)

A value that cannot be read, or looks wrong, keeps its previous value.
Runs on GitHub Actions with only the Python standard library.
"""
import html
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RATES = ROOT / "rates.json"
LIBYA = timezone(timedelta(hours=2))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
MAX_POINTS = 48
MAX_JUMP = 0.15  # reject a reading more than 15% away from the last one


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ar,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def text_of(page):
    page = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S | re.I)
    page = re.sub(r"<[^>]+>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(page)).replace("\xa0", " ")


def num(s):
    return float(s.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")))


def get_official():
    t = text_of(fetch("https://cbl.gov.ly/currency-exchange-rates/"))
    m = re.search(r"الدولار الأمريكي.{0,80}?المتوسط:\s*([\d.]+)", t)
    if m:
        return num(m.group(1))
    t = text_of(fetch("https://cbl.gov.ly/"))
    m = re.search(r"الدولار الأمريكي\s*شراء\s*([\d.]+).{0,20}?بيع\s*([\d.]+)", t)
    if m:
        return (num(m.group(1)) + num(m.group(2))) / 2
    return None


def get_cash():
    t = text_of(fetch("https://www.eanlibya.com/exchangerate/"))
    m = re.search(r"الدولار\s+([\d.]+)", t)
    return num(m.group(1)) if m else None


def get_cheque():
    index = fetch("https://www.libyaakhbar.com/latestnews/currency-prices")
    links = re.findall(
        r'href="(https://www\.libyaakhbar\.com/business-news/\d+\.html)"[^>]*>([^<]*(?:الصك|الموازي)[^<]*)<',
        index)
    seen = []
    for url, _title in links:
        if url in seen:
            continue
        seen.append(url)
        if len(seen) > 4:
            break
        t = text_of(fetch(url))
        # "... 11.30 ديناراً في التداول النقدي، مقابل 11.45 ديناراً عند التعامل بالصكوك"
        # "... 11.25 ديناراً نقداً و11.40 ديناراً بالصكوك"
        found = re.findall(r"([\d.]+)\s*دينار[اًا]*\s*(?:عند التعامل\s*)?بالصكوك", t)
        if found:
            return num(found[0])  # the lead paragraph carries the latest quote
        m = re.search(r"(?:الصكوك|الصك)[^.]{0,40}?([\d]{1,2}\.\d{1,3})\s*دينار", t)
        if m:
            return num(m.group(1))
    return None


def sane(new, old):
    if new is None or not (3 <= new <= 30):
        return False
    if old and abs(new - old) / old > MAX_JUMP:
        return False
    return True


def main():
    data = json.loads(RATES.read_text(encoding="utf-8"))
    old = {k: data.get(k) for k in ("official", "cash", "cheque")}
    now = datetime.now(LIBYA).replace(microsecond=0).isoformat()

    readers = {"official": get_official, "cash": get_cash, "cheque": get_cheque}
    new = dict(old)
    for key, reader in readers.items():
        try:
            v = reader()
        except Exception as e:  # network or layout change: keep the old value
            print(f"{key}: error {e}", file=sys.stderr)
            v = None
        if sane(v, old[key]):
            new[key] = round(v, 3 if key == "official" else 2)
            if key == "cheque":
                data["chequeAt"] = now
        print(f"{key}: read={v} stored={old[key]} -> {new[key]}")

    changed = any(abs((new[k] or 0) - (old[k] or 0)) >= 0.0005 for k in new)
    data["checkedAt"] = now
    if changed:
        data["prev"] = old
        data.update(new)
        data["updatedAt"] = now
        data["source"] = "مصرف ليبيا المركزي، عين ليبيا، أخبار ليبيا"
        hist = data.get("history") or []
        hist.append({"t": now, **new})
        data["history"] = hist[-MAX_POINTS:]

    RATES.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("changed" if changed else "unchanged")


if __name__ == "__main__":
    main()
