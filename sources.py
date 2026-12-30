"""Haber kaynaklari. Yalnizca resmi / otomatik erisime acik kaynaklar kullanilir.

WFMZ, LehighValleyNews ve lehighvalleylive robots.txt ile yapay zeka botlarini
engelledigi icin bilerek eklenmedi; yazili izin alinirsa buraya eklenebilir.
"""
import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

TZ = ZoneInfo("America/New_York")
UA = {"User-Agent": "BethlehemNewsReader/1.0"}
LAT_LON = "40.6259,-75.3705"
FEEDS = [
    ("ArtsQuest", "https://www.artsquest.org/feed/"),
    ("Lehigh University", "https://news.lehigh.edu/rss.xml"),
    ("Bethlehem Area Public Library", "https://www.bapl.org/feed/"),
]
MAX_TEXT = 8000


def get(url, **params):
    r = requests.get(url, headers=UA, timeout=30, params=params or None)
    r.raise_for_status()
    return r


def clean(markup):
    text = BeautifulSoup(markup or "", "html.parser").get_text(" ")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def page_text(url):
    """Haber sayfasinin ana metni; alinamazsa bos doner, ozetle devam edilir."""
    try:
        soup = BeautifulSoup(get(url).content, "html.parser")
    except requests.RequestException:
        return ""
    for tag in soup(["script", "style", "nav", "footer", "form", "aside"]):
        tag.decompose()
    return clean(str(soup.select_one("article") or soup.select_one("main") or ""))


def item(key, source, title, text, url, expires, kind="news"):
    return {"key": key, "source": source, "title": title, "text": text[:MAX_TEXT],
            "url": url, "expires": expires.isoformat(), "kind": kind}


def city_news(now, cfg):
    page = BeautifulSoup(get("https://www.bethlehem-pa.gov/news/").content, "html.parser")
    out = []
    for a in page.select("a.sub-story-link"):
        title, date = a.select_one(".sub-story-title"), a.select_one(".sub-story-date")
        if not title or not date:
            continue
        # Sayfa yili yazmiyor: gelecekte kalan tarih gecen yila aittir.
        day = datetime.strptime(f"{date.text.strip()} {now.year}", "%B %d %Y").replace(tzinfo=TZ)
        if day > now:
            day = day.replace(year=now.year - 1)
        if now - day > timedelta(days=cfg["news_max_age_days"]):
            continue
        out.append(item(a["href"], "City of Bethlehem", clean(str(title)),
                        f"Published {day:%B %d, %Y}. " + page_text(a["href"]), a["href"],
                        now + timedelta(days=cfg["queue_max_days"])))
    return out


def feed_news(name, url, now, cfg):
    out = []
    for i in ET.fromstring(get(url).content).iter("item"):
        day = parsedate_to_datetime(i.findtext("pubDate")).astimezone(TZ)
        if now - day > timedelta(days=cfg["news_max_age_days"]):
            continue
        body = i.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or i.findtext("description")
        link = i.findtext("link").strip()
        text = clean(body)
        if len(text) < 600:
            text = f"{text} {page_text(link)}"
        out.append(item(link, name, clean(i.findtext("title")), f"Published {day:%B %d, %Y}. {text}", link,
                        now + timedelta(days=cfg["queue_max_days"])))
    return out


def events(now, cfg):
    data = get("https://www.artsquest.org/wp-json/tribe/events/v1/events", per_page=50,
               start_date=now.strftime("%Y-%m-%d %H:%M:%S"),
               end_date=(now + timedelta(days=cfg["events_days_ahead"])).strftime("%Y-%m-%d 23:59:59")).json()
    out, titles = [], set()
    for e in data["events"]:
        venue = e["venue"].get("venue", "") if isinstance(e["venue"], dict) else ""
        title = clean(e["title"])
        start = datetime.fromisoformat(e["start_date"]).replace(tzinfo=TZ)
        # Sinema seanslari ve her gun tekrar eden sergiler akisi doldurmasin.
        if "Cinema" in venue or e["all_day"] or start <= now or title in titles:
            continue
        titles.add(title)
        text = (f"Event: {title}. Starts {start:%A, %B %d, %Y at %I:%M %p}. Venue: {venue or 'not stated'}. "
                f"Price: {html.unescape(e['cost'] or 'not stated')}. {clean(e['description'])} {page_text(e['url'])}")
        # Anahtar baslik + ay: haftalik tekrarlar ayda bir kez paylasilir.
        out.append(item(f"event:{title}:{start:%Y-%m}", "ArtsQuest / SteelStacks", title, text, e["url"], start, "event"))
    return out


def weather(now, cfg):
    out = []
    for f in get("https://api.weather.gov/alerts/active", point=LAT_LON).json()["features"]:
        p = f["properties"]
        if p["status"] != "Actual" or p["messageType"] == "Cancel":
            continue
        ends = datetime.fromisoformat(p["ends"] or p["expires"]).astimezone(TZ)
        text = f"{p['headline']}. Ends {ends:%A, %B %d at %I:%M %p}. Areas: {p['areaDesc']}. {p['description']} {p['instruction'] or ''}"
        out.append(item(f"alert:{p['event']}:{ends:%Y-%m-%d}", "National Weather Service", p["event"],
                        clean(text), "https://www.weather.gov/phi/", ends, "alert"))
    if now.hour < 11:
        point = get(f"https://api.weather.gov/points/{LAT_LON}").json()
        periods = get(point["properties"]["forecast"]).json()["properties"]["periods"][:3]
        text = " ".join(f"{p['name']}: {p['detailedForecast']}" for p in periods)
        out.append(item(f"forecast:{now:%Y-%m-%d}", "National Weather Service",
                        f"Bethlehem forecast for {now:%A, %B %d}", text, "https://www.weather.gov/phi/",
                        now.replace(hour=13, minute=0), "forecast"))
    return out


def collect(now, cfg):
    """Tum kaynaklari toplar; bir kaynagin bozulmasi digerlerini durdurmaz."""
    jobs = [("weather", lambda: weather(now, cfg)), ("city", lambda: city_news(now, cfg)),
            ("events", lambda: events(now, cfg))]
    jobs += [(n, lambda n=n, u=u: feed_news(n, u, now, cfg)) for n, u in FEEDS]
    items, failed = [], []
    for name, job in jobs:
        try:
            found = job()
            print(f"  {name}: {len(found)}")
            items += found
        except Exception as e:  # her kaynak bagimsiz
            failed.append(name)
            print(f"  {name}: HATA {type(e).__name__}: {e}")
    if len(failed) == len(jobs):
        raise RuntimeError("Hicbir kaynaga ulasilamadi")
    return items
