"""Bethlehem City News botu.

  python bot.py preview   Haberleri topla, gorselleri preview/ klasorune yaz. Durum degismez, yayin yok.
  python bot.py prepare   Sirayi guncelle, sirada ne varsa posts/ altina hazirla.
  python bot.py publish   Hazir gonderiyi Instagram'da yayinla (IG_ACCESS_TOKEN ve MEDIA_BASE_URL gerekir).
  python bot.py check     Instagram baglantisini sina, yayin yapma.
"""
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import design
import instagram
import photos
import sources
import writer

ROOT = Path(__file__).parent
STATE = ROOT / "state.json"
CFG = json.loads((ROOT / "config.json").read_text("utf-8"))


def load_env():
    if (ROOT / ".env").exists():
        for line in (ROOT / ".env").read_text("utf-8-sig").splitlines():
            k, eq, v = line.partition("=")
            if eq and v.strip() and not line.startswith("#"):
                os.environ.setdefault(k.strip(), v.strip())


def load():
    return json.loads(STATE.read_text("utf-8")) if STATE.exists() else {"seen": {}, "queue": [], "posts": []}


def save(state):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1, ensure_ascii=False), "utf-8")
    tmp.replace(STATE)


def when(s):
    return datetime.fromisoformat(s)


def caption(p):
    tags = " ".join(CFG["hashtags"])
    note = "\nConditions can change. Check weather.gov for the latest." if p["category"] == "Weather" else ""
    return (f"{p['headline']}\n\n{p['caption']}{note}\n\nSource: {p['source']}\n"
            + (f"{p['photo']['credit']}\n" if p.get("photo") else "")
            + f"Independent page, not affiliated with the City of Bethlehem.\n\n{tags}")[:2200]


def expiry(item, stale_after):
    """Kaynagin suresi ile Claude'un belirttigi andan erken olani."""
    end = when(item["expires"])
    try:
        stale = when(stale_after)
    except (TypeError, ValueError):
        return end
    return min(end, stale if stale.tzinfo else stale.replace(tzinfo=sources.TZ))


def draft_posts(items, now, earlier=()):
    """Yeni haberleri Claude'a yazdirir ve dogrulatir; yalnizca gecenleri dondurur."""
    good = []
    for it, d in writer.write(items, now, CFG["model"], earlier):
        why = None
        if not d.publish:
            why = d.reason
        elif it["kind"] not in ("alert", "forecast") and expiry(it, d.stale_after) <= now:
            why = "suresi gecmis"
        elif d.sensitive and CFG["skip_sensitive"]:
            why = f"hassas konu: {d.reason}"
        else:
            c = writer.verify(it, d, CFG["model"])
            if not c.accurate:
                why = "dogrulama: " + "; ".join(c.problems)
        print(f"  {'ELENDI' if why else 'UYGUN '} {it['title'][:70]}" + (f" ({why})" if why else ""))
        if not why:
            good.append({**d.model_dump(include={"category", "headline", "points", "caption", "photo_ids"}),
                         "priority": 100 if it["kind"] == "alert" else 50 if it["kind"] == "forecast" else d.priority,
                         "source": it["source"], "url": it["url"],
                         "expires": it["expires"] if it["kind"] in ("alert", "forecast") else expiry(it, d.stale_after).isoformat()})
    return good


def fresh(state, now):
    items = [i for i in sources.collect(now, CFG) if i["key"] not in state["seen"]]
    items.sort(key=lambda i: (i["kind"] not in ("alert", "forecast"), i["expires"]))
    return items[:CFG["max_new_items_per_run"]]


def headlines(state):
    return [p["headline"] for p in state["queue"] + state["posts"][-60:]]


def preview(now):
    out = ROOT / "preview"
    out.mkdir(exist_ok=True)
    used = []
    state = load()
    for n, p in enumerate(draft_posts(fresh(state, now), now, headlines(state)), 1):
        p["photo"] = photos.choose(p, used, CFG["photo_permission_sources"], out)
        used.append((p["photo"] or {}).get("id"))
        design.render(p, out / f"{n}.jpg")
        if p["photo"] and n <= CFG["reels_per_day"]:
            design.render_video(p, out / f"{n}.mp4")
        (out / f"{n}.txt").write_text(caption(p) + f"\n\n[{p['url']}]", "utf-8")
    print("Onizlemeler:", out)


def allowed_by_now(hour):
    """Gunluk siniri yayin saatlerine yayar: bu saate kadar en fazla kac gonderi cikmis olabilir."""
    start, end = CFG["posting_hours"]
    return (hour - start) * CFG["max_posts_per_day"] // (end - start) + 1 if start <= hour < end else 0


def prepare(now):
    state = load()
    items = fresh(state, now)
    if items:
        state["queue"] += draft_posts(items, now, headlines(state))
        state["seen"].update({i["key"]: now.isoformat() for i in items})
    # 120 gunden eski kayitlar gerekmez: haber yasi ve etkinlik penceresi daha kisa.
    state["seen"] = {k: v for k, v in state["seen"].items() if now - when(v) < timedelta(days=120)}
    state["queue"] = [q for q in state["queue"] if when(q["expires"]) > now]
    state["queue"].sort(key=lambda q: (-q["priority"], q["expires"]))
    # Yarim kalan bir kosu cift paylasim yapmasin.
    for p in state["posts"]:
        if p["status"] == "ready":
            p["status"] = "abandoned"
    today = [p for p in state["posts"] if when(p["time"]).date() == now.date() and p["status"] == "published"]
    waited = not today or now - max(when(p["time"]) for p in today) >= timedelta(minutes=CFG["min_minutes_between_posts"])
    top = state["queue"][0] if state["queue"] else None
    urgent = top and top["priority"] == 100
    if top and (urgent or waited and len(today) < allowed_by_now(now.hour)):
        slug = re.sub(r"[^a-z0-9]+", "-", design.plain(top["headline"]).lower()).strip("-")[:50]
        name = f"posts/{now:%Y%m%d-%H%M}-{slug}"
        (ROOT / "posts").mkdir(exist_ok=True)
        # Eski dosyalar silinir: jsDelivr 50 MB'tan buyuk depoyu sunmaz, Instagram kendi kopyasini tutar.
        for old in (ROOT / "posts").glob("*.*"):
            old.unlink()
        recent = [p.get("photo_id") for p in state["posts"]]
        with tempfile.TemporaryDirectory() as tmp:
            top["photo"] = photos.choose(top, recent, CFG["photo_permission_sources"], tmp)
            # Fotografli gonderiler sirayla Reels ve gorsel olur; acil uyari hep gorseldir.
            reels = sum(p.get("media", "").endswith(".mp4") for p in today)
            last = state["posts"][-1].get("media", "") if state["posts"] else ""
            if top["photo"] and not urgent and reels < CFG["reels_per_day"] and not last.endswith(".mp4"):
                media = name + ".mp4"
                design.render_video(top, ROOT / media)
            else:
                media = name + ".jpg"
                design.render(top, ROOT / media)
        post = state["queue"].pop(0)
        photo = post.pop("photo")
        post.update(media=media, photo_id=photo and photo["id"], photo=photo and {"credit": photo["credit"]},
                    time=now.isoformat(), status="ready")
        state["posts"].append(post)
        print("Hazir:", top["headline"])
    else:
        print("Bu turda paylasilacak gonderi yok.")
    save(state)


def publish():
    state = load()
    post = next((p for p in state["posts"] if p["status"] == "ready"), None)
    if not post:
        print("Yayinlanacak gonderi yok.")
        return
    try:
        user, post["ig_id"] = instagram.publish(f"{os.environ['MEDIA_BASE_URL'].rstrip('/')}/{post['media']}",
                                                caption(post), os.environ["IG_ACCESS_TOKEN"], CFG["label_as_ai_generated"],
                                                CFG["instagram_username"])
        post["status"] = "published"
        print(f"YAYINLANDI @{user}: {post['headline']}")
    except Exception:
        post["status"] = "failed"
        raise
    finally:
        save(state)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    load_env()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "preview"
    clock = datetime.now(sources.TZ)
    if cmd == "preview":
        preview(clock)
    elif cmd == "prepare":
        prepare(clock)
    elif cmd == "publish":
        publish()
    elif cmd == "check":
        print("Baglanti tamam: @" + instagram.account(os.environ["IG_ACCESS_TOKEN"], CFG["instagram_username"])["username"])
    else:
        sys.exit(__doc__)
