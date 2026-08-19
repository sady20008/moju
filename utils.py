import os
import base64
import uuid
from datetime import datetime, timezone

import requests
from flask import current_app


def save_product_image(data_uri, product_id=None):
    """Save base64 data URI image to static/uploads and return relative path."""
    if not data_uri or not data_uri.startswith("data:"):
        return None

    try:
        header, encoded = data_uri.split(",", 1)
        mime = header.split(";")[0].split(":")[1] if ":" in header else "image/jpeg"
        ext = "jpg"
        if "png" in mime:
            ext = "png"
        elif "webp" in mime:
            ext = "webp"
        elif "gif" in mime:
            ext = "gif"

        image_bytes = base64.b64decode(encoded)
        if len(image_bytes) < 100:
            return None

        upload_dir = current_app.config.get("UPLOAD_FOLDER")
        os.makedirs(upload_dir, exist_ok=True)

        name = f"prod_{product_id or uuid.uuid4().hex[:12]}_{int(datetime.now().timestamp())}.{ext}"
        path = os.path.join(upload_dir, name)
        with open(path, "wb") as f:
            f.write(image_bytes)

        return f"uploads/{name}"
    except Exception as e:
        print(f"[IMAGE SAVE ERROR] {e}")
        return None


def send_telegram_message(text):
    """Send message to admin Telegram chat."""
    from models import Setting
    token = current_app.config.get("TELEGRAM_BOT_TOKEN") or Setting.get("telegram_bot_token") or ""
    chat_id = current_app.config.get("TELEGRAM_CHAT_ID") or Setting.get("telegram_chat_id") or ""
    if not token or not chat_id:
        print("[TELEGRAM] Bot token or chat_id missing")
        return False
    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        r = requests.post(url, json={
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
        }, timeout=10)
        return r.status_code == 200
    except Exception as e:
        print(f"[TELEGRAM ERROR] {e}")
        return False


def _site_base():
    from models import Setting
    base = (
        Setting.get("site_url")
        or current_app.config.get("SITE_URL")
        or ""
    ).rstrip("/")
    return base


def _abs_url(path_or_url):
    """Make absolute HTTPS URL (required for mobile push icons)."""
    if not path_or_url:
        return None
    if path_or_url.startswith("http://") or path_or_url.startswith("https://"):
        return path_or_url
    base = _site_base()
    if not base:
        return path_or_url
    if not path_or_url.startswith("/"):
        path_or_url = "/" + path_or_url
    return base + path_or_url


def build_product_notification(product, is_update=False):
    """Build title, body, and click URL for a product push notification."""
    from models import Setting

    default_title = Setting.get("notif_title") or ("منتج محدّث" if is_update else "منتج جديد!")
    include_title = Setting.get("notif_include_title", "1") == "1"
    include_price = Setting.get("notif_include_price", "1") == "1"
    include_discount = Setting.get("notif_include_discount", "1") == "1"
    extra = (Setting.get("notif_body_extra") or "").strip()

    parts = []
    if include_title and product.title:
        parts.append(product.title[:120])
    if include_price and product.price is not None:
        parts.append(f"{product.price} ج.م")
    if include_discount and product.discount:
        parts.append(f"خصم {product.discount}%")
    if extra:
        parts.append(extra)

    body = " · ".join(parts) if parts else (product.title or "عرض جديد")
    push_url = _abs_url(f"/?highlight={product.id}") or f"/?highlight={product.id}"
    return default_title, body, push_url


def _onesignal_credentials():
    from models import Setting
    app_id = (
        current_app.config.get("ONESIGNAL_APP_ID")
        or Setting.get("onesignal_app_id")
        or ""
    ).strip()
    rest_key = (
        current_app.config.get("ONESIGNAL_REST_API_KEY")
        or Setting.get("onesignal_rest_api_key")
        or ""
    ).strip()
    return app_id, rest_key


def send_onesignal_notification(title, body, url="/", image=None, player_ids=None):
    """Send push via OneSignal. If player_ids given, target those only; else All."""
    app_id, rest_key = _onesignal_credentials()
    if not app_id or not rest_key:
        print("[ONESIGNAL] App ID or REST API Key missing — skip")
        return False

    icon = _abs_url(image) or _abs_url("/static/img/icon-192.png")
    click_url = _abs_url(url) or url or _site_base() or "/"

    payload = {
        "app_id": app_id,
        "headings": {"en": title, "ar": title},
        "contents": {"en": body, "ar": body},
        "url": click_url,
        "chrome_web_icon": icon,
        "firefox_icon": icon,
        "chrome_web_badge": _abs_url("/static/img/icon-192.png"),
        # Help delivery on mobile web
        "priority": 10,
        "ttl": 86400,
    }

    if player_ids:
        # New User Model uses subscription ids; keep player_ids as fallback
        payload["include_subscription_ids"] = list(player_ids)
        payload["include_player_ids"] = list(player_ids)
    else:
        payload["included_segments"] = ["Subscribed Users"]

    try:
        r = requests.post(
            "https://api.onesignal.com/notifications",
            headers={
                "Authorization": f"Key {rest_key}",
                "Content-Type": "application/json; charset=utf-8",
            },
            json=payload,
            timeout=15,
        )
        if r.status_code in (200, 201):
            data = r.json()
            print(f"[ONESIGNAL] Sent id={data.get('id')} recipients={data.get('recipients')} errors={data.get('errors')}")
            # If Subscribed Users empty, retry with All
            if data.get("recipients") == 0 and not player_ids:
                payload["included_segments"] = ["All"]
                r2 = requests.post(
                    "https://api.onesignal.com/notifications",
                    headers={
                        "Authorization": f"Key {rest_key}",
                        "Content-Type": "application/json; charset=utf-8",
                    },
                    json=payload,
                    timeout=15,
                )
                print(f"[ONESIGNAL] Retry All status={r2.status_code} body={r2.text[:200]}")
                return r2.status_code in (200, 201)
            return True
        print(f"[ONESIGNAL] Failed {r.status_code}: {r.text[:400]}")
        # retry with All segment once
        if not player_ids and "Subscribed" in str(payload.get("included_segments")):
            payload["included_segments"] = ["All"]
            r2 = requests.post(
                "https://api.onesignal.com/notifications",
                headers={
                    "Authorization": f"Key {rest_key}",
                    "Content-Type": "application/json; charset=utf-8",
                },
                json=payload,
                timeout=15,
            )
            print(f"[ONESIGNAL] Retry All {r2.status_code}: {r2.text[:300]}")
            return r2.status_code in (200, 201)
        return False
    except Exception as e:
        print(f"[ONESIGNAL ERROR] {e}")
        return False


def cairo_now_str():
    import pytz
    cairo = pytz.timezone("Africa/Cairo")
    return datetime.now(cairo).strftime("%Y-%m-%d %H:%M:%S")
