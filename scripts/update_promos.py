#!/usr/bin/env python3
"""
Daily Readmoo promo & 99-NTD daily deal updater.
Fetches public promo aggregators and Readmoo official blog RSS (no aggressive scraping),
updates data/rules.json safely, and preserves previous values on any fetch error.
"""
import datetime
import email.utils
import gzip
import html
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

RULES_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "rules.json")
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
TAIPEI_TZ = datetime.timezone(datetime.timedelta(hours=8))

OFFICIAL_RSS_FEEDS = (
    "https://news.readmoo.com/feed/",
    "https://news.readmoo.com/tag/%E8%AE%80%E5%A2%A8/feed/",
    "https://news.readmoo.com/tag/%E5%84%AA%E6%83%A0/feed/",
    "https://news.readmoo.com/tag/%E6%9B%B8%E5%B1%95/feed/",
)

OFFICIAL_WP_API_URLS = (
    "https://news.readmoo.com/wp-json/wp/v2/posts?per_page=30&_fields=date,link,title",
    "https://news.readmoo.com/wp-json/wp/v2/posts?search=%E5%84%AA%E6%83%A0&per_page=10&_fields=date,link,title",
)

PROMO_KEYWORDS = (
    "3本75折",
    "三本75折",
    "3本78折",
    "三本78折",
    "5本7折",
    "五本7折",
    "年度閱讀挑戰",
    "閱讀馬拉松",
    "週年慶",
    "週年",
    "國際書展",
    "書展",
    "嗜讀999",
    "紅利點數",
    "百大",
    "犢享價",
    "優惠",
    "購書",
    "折扣",
    "預購",
    "早鳥",
)


def fetch_text(url: str, timeout: int = 15) -> str:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
        "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
    }
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        encoding = (resp.headers.get("Content-Encoding") or "").lower()
        if encoding == "gzip" or raw.startswith(b"\x1f\x8b"):
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", errors="ignore")


def _strip_tags(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


def _parse_attr(attrs: str, name: str) -> str:
    m = re.search(rf'\b{re.escape(name)}=(?:"([^"]*)"|\'([^\']*)\')', attrs)
    if not m:
        return ""
    return html.unescape(m.group(1) if m.group(1) is not None else m.group(2)).strip()


def _build_deal(today_iso: str, today_md: str, title: str, price: int, url: str = "") -> dict:
    return {
        "isoDate": today_iso,
        "date": today_md,
        "title": title,
        "price": price,
        "text": f"{today_md} 一日優惠開箱!!《{title}》特價 {price} 元",
        "url": url or "https://readmoo.com/campaign/daily",
    }


def extract_daily_deal_from_evolvingvillage(page_html: str, today_iso: str, today_md: str):
    """Parse today's daily deal from evolvingvillage.com/readmoo-coupon/."""
    # 1. Primary: structured <a class="eC" ...>...</a> cards
    cards = []
    has_data_day = False
    for m in re.finditer(r'<a\b([^>]*\bclass="[^"]*\beC\b[^"]*"[^>]*)>(.*?)</a>', page_html, re.S):
        attrs, inner = m.group(1), m.group(2)
        data_day = _parse_attr(attrs, "data-day")
        if data_day:
            has_data_day = True

        title_m = re.search(r'<div\s+class="eT">(.*?)</div>', inner, re.S)
        title = _strip_tags(title_m.group(1)) if title_m else ""
        if not title:
            continue

        data_sp = _parse_attr(attrs, "data-sp")
        price = None
        if data_sp.isdigit():
            price = int(data_sp)
        else:
            price_m = re.search(r'<div\s+class="eP">.*?<b>(\d+)</b>\s*元', inner, re.S)
            if price_m:
                price = int(price_m.group(1))
        if price is None:
            continue

        badge_m = re.search(r'<span\s+class="eW[^"]*">(.*?)</span>', inner, re.S)
        badge = _strip_tags(badge_m.group(1)) if badge_m else ""
        href = _parse_attr(attrs, "href")

        cards.append({
            "data_day": data_day,
            "title": title,
            "price": price,
            "badge": badge,
            "href": href,
        })

    if cards:
        page_updated_today = f"更新於 {today_md}" in page_html
        md_badge_re = re.compile(rf"(?<!\d){re.escape(today_md)}\s*限定")
        # Priority 1: exact data-day match
        for c in cards:
            if c["data_day"] == today_iso:
                return _build_deal(today_iso, today_md, c["title"], c["price"], c["href"])
        # Priority 2: explicit M/D 限定 badge (reject cards whose data-day contradicts today_iso)
        for c in cards:
            if c["data_day"] and c["data_day"] != today_iso:
                continue
            if md_badge_re.search(c["badge"]):
                return _build_deal(today_iso, today_md, c["title"], c["price"], c["href"])
        # Priority 3: 今天限定 badge (only if no cards have data-day or page updated today)
        if not has_data_day or page_updated_today:
            for c in cards:
                if c["data_day"] and c["data_day"] != today_iso:
                    continue
                if "今天限定" in c["badge"]:
                    return _build_deal(today_iso, today_md, c["title"], c["price"], c["href"])

    # 2. Fallback: plain text line scan
    clean = re.sub(r"<script[^>]*>.*?</script>", "", page_html, flags=re.S | re.I)
    clean = re.sub(r"<style[^>]*>.*?</style>", "", clean, flags=re.S | re.I)
    clean = html.unescape(re.sub(r"<[^>]+>", "\n", clean))
    lines = [line.strip() for line in clean.splitlines() if line.strip()]
    updated_today = any(f"更新於 {today_md}" in line for line in lines)
    md_line_re = re.compile(rf"(?<!\d){re.escape(today_md)}\s*限定")

    for i, line in enumerate(lines):
        matched_marker = (
            bool(md_line_re.search(line))
            or (updated_today and "今天限定" in line)
        )
        if not matched_marker:
            continue

        window = lines[max(0, i - 8):i]
        price = None
        price_found = False
        title = ""
        j = len(window) - 1
        while j >= 0:
            w = window[j]
            if not price_found and re.match(r"^\d+\s*元$", w):
                price = int(re.sub(r"\D", "", w))
                price_found = True
            elif not price_found and w == "元" and j > 0 and window[j - 1].isdigit():
                price = int(window[j - 1])
                price_found = True
                j -= 1
            elif w in ("Readmoo", "電子書", "元", "折") or re.match(r"^\d+$", w):
                pass
            elif re.match(r"^\d+(\.\d+)?折$", w):
                pass
            elif len(w) >= 2:
                title = w
                break
            j -= 1

        if title and price_found and price is not None:
            return _build_deal(today_iso, today_md, title, price)

    return None


def _parse_pub_date(pub_date: str):
    if not pub_date:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(pub_date)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TAIPEI_TZ)
        return dt.astimezone(TAIPEI_TZ)
    except Exception:
        return None


def _title_matches_promo(title: str) -> bool:
    compact = re.sub(r"\s+", "", title)
    return any(k in compact for k in PROMO_KEYWORDS)


def extract_official_promos_from_rss(
    xml_text: str,
    now: datetime.datetime,
    max_age_days: int = 120,
):
    """Scan a Readmoo official news RSS feed for major sitewide promotions or rule changes."""
    found = []
    cutoff = now - datetime.timedelta(days=max_age_days)
    try:
        root = ET.fromstring(xml_text)
        for item in root.findall(".//item")[:20]:
            title = html.unescape((item.findtext("title") or "").strip())
            pub_date = (item.findtext("pubDate") or "").strip()
            link = (item.findtext("link") or "").strip()
            if not title or not _title_matches_promo(title):
                continue
            pub_dt = _parse_pub_date(pub_date)
            if pub_dt is not None and pub_dt < cutoff:
                continue
            found.append((
                pub_dt,
                {
                    "title": title,
                    "until": f"{pub_dt.strftime('%Y-%m-%d')} 公告" if pub_dt else "近期公告",
                    "note": "來源：Readmoo 閱讀最前線官方公告",
                    "url": link,
                },
            ))
    except Exception as e:
        print(f"[WARN] RSS parse error: {e}")
    return found


def extract_official_promos_from_wp_json(
    json_text: str,
    now: datetime.datetime,
    max_age_days: int = 120,
):
    """Fallback: scan Readmoo WordPress REST API posts for major promotions."""
    found = []
    cutoff = now - datetime.timedelta(days=max_age_days)
    try:
        posts = json.loads(json_text)
        if not isinstance(posts, list):
            return found
        for post in posts:
            if not isinstance(post, dict):
                continue
            rendered_title = ((post.get("title") or {}).get("rendered") or "")
            title = _strip_tags(rendered_title)
            link = (post.get("link") or "").strip()
            date_str = (post.get("date") or "")[:10]
            if not title or not _title_matches_promo(title):
                continue
            pub_dt = None
            if len(date_str) == 10:
                try:
                    pub_dt = datetime.datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=TAIPEI_TZ)
                except ValueError:
                    pub_dt = None
            if pub_dt is not None and pub_dt < cutoff:
                continue
            found.append((
                pub_dt,
                {
                    "title": title,
                    "until": f"{pub_dt.strftime('%Y-%m-%d')} 公告" if pub_dt else "近期公告",
                    "note": "來源：Readmoo 閱讀最前線官方公告",
                    "url": link,
                },
            ))
    except Exception as e:
        print(f"[WARN] WP JSON parse error: {e}")
    return found


def fetch_official_promos(now: datetime.datetime, max_age_days: int = 120):
    """Fetch, deduplicate, and sort recent official Readmoo promo announcements (RSS + WP API fallback)."""
    seen = set()
    collected = []
    rss_had_error = False
    for url in OFFICIAL_RSS_FEEDS:
        try:
            rss_xml = fetch_text(url)
            if not rss_xml.strip():
                print(f"[WARN] Empty RSS response body ({url})")
                rss_had_error = True
                continue
            for pub_dt, item in extract_official_promos_from_rss(
                rss_xml, now, max_age_days=max_age_days
            ):
                dedup_key = item["url"] or item["title"]
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)
                collected.append((pub_dt, item))
        except Exception as e:
            print(f"[WARN] Failed to fetch Readmoo RSS ({url}): {e}")
            rss_had_error = True

    if not collected or (rss_had_error and len(collected) < 2):
        print("[INFO] Trying Readmoo WordPress REST API fallback...")
        for url in OFFICIAL_WP_API_URLS:
            try:
                wp_json = fetch_text(url)
                if not wp_json.strip():
                    print(f"[WARN] Empty WP API response body ({url})")
                    continue
                for pub_dt, item in extract_official_promos_from_wp_json(
                    wp_json, now, max_age_days=max_age_days
                ):
                    dedup_key = item["url"] or item["title"]
                    if dedup_key in seen:
                        continue
                    seen.add(dedup_key)
                    collected.append((pub_dt, item))
            except Exception as e:
                print(f"[WARN] Failed to fetch Readmoo WP API ({url}): {e}")

    min_dt = datetime.datetime.min.replace(tzinfo=TAIPEI_TZ)
    collected.sort(key=lambda pair: pair[0] if pair[0] is not None else min_dt, reverse=True)
    return [item for _, item in collected[:5]]


def main():
    with open(RULES_PATH, "r", encoding="utf-8") as f:
        rules = json.load(f)

    now = datetime.datetime.now(TAIPEI_TZ)
    today_iso = now.strftime("%Y-%m-%d")
    today_md = f"{now.month}/{now.day}"
    updated = False

    # 1. Update Daily 99-NTD Deal
    try:
        ev_html = fetch_text("https://evolvingvillage.com/readmoo-coupon/")
        deal = extract_daily_deal_from_evolvingvillage(ev_html, today_iso, today_md)
        if deal:
            rules["dailyDeal"] = deal
            updated = True
            print(f"[OK] Updated daily deal: {deal['text']}")
        else:
            print(f"[INFO] No exact match for {today_md} daily deal; keeping previous.")
    except Exception as e:
        print(f"[WARN] Failed to fetch daily deal source: {e}")

    # 2. Scan Official Readmoo News RSS feeds for major sitewide promos
    rss_promos = fetch_official_promos(now)
    if rss_promos:
        rules["latestOfficialAnnouncements"] = rss_promos
        updated = True
        print(f"[OK] Found {len(rss_promos)} official promo announcements.")
    else:
        print("[INFO] No recent official promo announcements matched; keeping previous.")

    if updated:
        rules["lastUpdated"] = today_iso
        with open(RULES_PATH, "w", encoding="utf-8") as f:
            json.dump(rules, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"[DONE] Saved updated {RULES_PATH} ({today_iso})")
    else:
        print("[DONE] No changes written.")


if __name__ == "__main__":
    main()
