"""Fotograf secimi. Yalnizca photos/photos.json icindeki lisansli kareler ya da
config.json > photo_permission_sources icindeki (yazili izin alinmis) kaynaklarin haber fotograflari."""
import json
from io import BytesIO
from pathlib import Path

from bs4 import BeautifulSoup
from PIL import Image

import sources

DIR = Path(__file__).with_name("photos")
LIBRARY = {p["id"]: p for p in json.loads((DIR / "photos.json").read_text("utf-8"))}


def listing():
    return "\n".join(f"- {k}: {p['description']}" for k, p in LIBRARY.items())


def from_archive(ids, recent):
    """Uygun kareler arasindan en uzun suredir kullanilmayani secer; son iki gonderidekini tekrarlamaz."""
    ids = [i for i in ids if i in LIBRARY and i not in recent[-2:]]
    if not ids:
        return None
    pick = min(ids, key=lambda i: (max((n for n, r in enumerate(recent) if r == i), default=-1), ids.index(i)))
    p = LIBRARY[pick]
    return {"id": pick, "file": str(DIR / f"{pick}.jpg"), "line": f"File photo: {p['credit']}, {p['license']}, cropped",
            "credit": f"File photo: {p['credit']}, {p['license']}, cropped, text added. {p['source']}"
                      + (" This graphic is shared under the same license." if "SA" in p["license"] else "")}


def from_source(post, folder):
    """Haberin kendi fotografi: yalnizca izin listesindeki kaynaklar icin cagrilir."""
    tag = BeautifulSoup(sources.get(post["url"]).content, "html.parser").select_one('meta[property="og:image"]')
    if not tag:
        return None
    img = Image.open(BytesIO(sources.get(tag["content"]).content)).convert("RGB")
    if img.width < 900 or img.height < 500:
        return None
    path = Path(folder) / "source-photo.jpg"
    img.save(path, quality=92)
    return {"id": None, "file": str(path), "line": f"Photo: {post['source']}, used with permission",
            "credit": f"Photo: {post['source']}, used with permission."}


def choose(post, recent, allowed, folder):
    if post["source"] in allowed:
        try:
            found = from_source(post, folder)
            if found:
                return found
        except Exception as e:  # fotograf alinamazsa arsive donulur
            print(f"  haber fotografi alinamadi: {type(e).__name__}: {e}")
    return from_archive(post.get("photo_ids", []), recent)
