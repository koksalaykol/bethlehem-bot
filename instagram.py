"""Instagram API (Unified Login) ile yayin."""
import time

import requests

API = "https://graph.facebook.com/v27.0"


class InstagramError(RuntimeError):
    pass


def call(method, path, token, **params):
    # Token URL'ye degil basliga yazilir ki loglara dusmesin.
    r = requests.request(method, f"{API}/{path}", timeout=60, headers={"Authorization": f"Bearer {token}"},
                         **({"params": params} if method == "GET" else {"data": params}))
    body = r.json() if "json" in r.headers.get("content-type", "") else {}
    if not r.ok:
        e = body.get("error", {})
        raise InstagramError(f"HTTP {r.status_code} kod {e.get('code')}: {e.get('message', 'bilinmeyen hata')}")
    return body


def account(token, username=""):
    """Anahtarin eristigi Instagram hesabi. Birden fazlaysa yanlis hesaba yayin yapmamak icin ad istenir."""
    found = call("GET", "me/assigned_instagram_accounts", token, fields="id,username")["data"]
    if username:
        found = [a for a in found if a["username"].lower() == username.lower().lstrip("@")]
    if len(found) != 1:
        raise InstagramError(f"Tek bir hesap bulunmaliydi, {len(found)} bulundu. "
                             "config.json icindeki instagram_username degerini ve anahtarin hesabini kontrol edin.")
    return found[0]


def wait_public(url, tries=20):
    for _ in range(tries):
        r = requests.head(url, timeout=30, allow_redirects=True)
        if r.ok and r.headers.get("content-type", "").startswith(("image/jpeg", "video/mp4")):
            return
        time.sleep(6)
    raise InstagramError(f"Dosya herkese acik degil: {url} (depo public mi?)")


def publish(media_url, caption, token, ai_label, username=""):
    wait_public(media_url)
    me = account(token, username)
    if media_url.endswith(".mp4"):
        # Kapak: tum yazilarin gorundugu an.
        params = {"media_type": "REELS", "video_url": media_url, "share_to_feed": "true", "thumb_offset": "7000", "caption": caption}
    else:
        params = {"image_url": media_url, "caption": caption}
    if ai_label:
        params["is_ai_generated"] = "true"
    box = call("POST", f"{me['id']}/media", token, **params)["id"]
    for _ in range(30):
        status = call("GET", box, token, fields="status_code")["status_code"]
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise InstagramError(f"Dosya islenemedi: {status}")
        time.sleep(10)
    else:
        raise InstagramError("Dosya 5 dakikada hazir olmadi")
    # Tekrar denenmez: zaman asiminda gonderi yine de yayinlanmis olabilir.
    return me["username"], call("POST", f"{me['id']}/media_publish", token, creation_id=box)["id"]
