import os
import json
import queue
import threading
from datetime import datetime, timezone
from collections import deque

from flask import (
    Flask, render_template, request, jsonify, redirect, url_for,
    flash, session, g, send_from_directory, abort, Response, stream_with_context
)
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.utils import secure_filename

from config import Config
from models import db, Admin, Product, Setting, ContactMessage, Page
from translations import t
from utils import (
    save_product_image,
    send_telegram_message,
    build_product_notification,
    send_onesignal_notification,
    cairo_now_str,
)

app = Flask(__name__)
app.config.from_object(Config)

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
os.makedirs(os.path.join(app.root_path, "instance"), exist_ok=True)
os.makedirs(os.path.join(app.root_path, "static", "uploads", "logos"), exist_ok=True)

db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "admin_login"
login_manager.login_message_category = "warning"

# ---- Real-time SSE clients ----
_sse_clients = []
_sse_lock = threading.Lock()
_latest_product_id = 0


def broadcast_product(product_dict):
    """Push new/updated product to all SSE listeners."""
    global _latest_product_id
    _latest_product_id = product_dict.get("id", _latest_product_id)
    payload = json.dumps({"type": "product", "product": product_dict}, ensure_ascii=False)
    with _sse_lock:
        dead = []
        for q in _sse_clients:
            try:
                q.put_nowait(payload)
            except Exception:
                dead.append(q)
        for q in dead:
            if q in _sse_clients:
                _sse_clients.remove(q)


@login_manager.user_loader
def load_user(user_id):
    return Admin.query.get(int(user_id))


# --------------- Language ---------------
@app.before_request
def set_language():
    lang = request.args.get("lang") or session.get("lang") or app.config.get("DEFAULT_LANG", "ar")
    if lang not in ("ar", "en"):
        lang = "ar"
    session["lang"] = lang
    g.lang = lang
    g.dir = "rtl" if lang == "ar" else "ltr"
    g.t = lambda key: t(key, lang)


def _logo_url():
    try:
        logo_type = Setting.get("logo_type") or "preset"
        if logo_type == "upload":
            path = Setting.get("logo_path")
            if path:
                return f"/static/{path}"
        if logo_type == "emoji":
            return None
        preset = Setting.get("logo_preset") or "tag"
        return f"/static/img/logos/{preset}.svg"
    except Exception:
        return "/static/img/logos/tag.svg"


@app.context_processor
def inject_globals():
    def _s(key, default=None):
        try:
            return Setting.get(key, default)
        except Exception:
            return default

    site_url = _s("site_url") or app.config.get("SITE_URL")
    try:
        per_page = int(_s("products_per_page") or 24)
    except (TypeError, ValueError):
        per_page = 24
    try:
        logo = _logo_url()
    except Exception:
        logo = "/static/img/logos/tag.svg"
    return {
        "t": g.get("t", lambda k: k),
        "lang": g.get("lang", "ar"),
        "dir": g.get("dir", "rtl"),
        "site_name": _s("site_name") or app.config.get("SITE_NAME") or "Moju Deals",
        "site_url": site_url,
        "onesignal_app_id": _s("onesignal_app_id") or app.config.get("ONESIGNAL_APP_ID") or "",
        "developer_name": _s("developer_name") or "",
        "developer_url": _s("developer_url") or "#",
        "footer_text": _s("footer_text") or "",
        "cairo_now": cairo_now_str(),
        "logo_type": _s("logo_type") or "preset",
        "logo_emoji": _s("logo_emoji") or "🏷️",
        "logo_url": logo,
        "logo_preset": _s("logo_preset") or "tag",
        "products_per_page": per_page,
    }


# --------------- Init DB ---------------
def init_db():
    with app.app_context():
        db.create_all()
        if not Admin.query.filter_by(username=app.config["ADMIN_USERNAME"]).first():
            admin = Admin(username=app.config["ADMIN_USERNAME"])
            admin.set_password(app.config["ADMIN_PASSWORD"])
            db.session.add(admin)
            db.session.commit()
            print(f"[INIT] Admin created: {app.config['ADMIN_USERNAME']}")

        defaults = {
            "site_name": app.config["SITE_NAME"],
            "site_description_ar": "The Best DeFacto Offers On Jumia Updated in Real Time",
            "site_description_en": "The Best DeFacto Offers On Jumia Updated in Real Time",
            "developer_name": "",
            "developer_url": "https://t.me/t11_99t",
            "footer_text": "",
            "contact_telegram": "@t11_99t",
            "products_per_page": "25",
            "enable_push": "1",
            "onesignal_app_id": app.config.get("ONESIGNAL_APP_ID") or "",
            "maintenance": "0",
            "logo_type": "preset",
            "logo_preset": "tag",
            "logo_emoji": "🏷️",
            "logo_path": "",
            "site_url": app.config.get("SITE_URL", "http://127.0.0.1:5000"),
            "public_domain": "",
            "server_ip": "",
            "force_https": "0",
            "onesignal_rest_api_key": "",  # prefer env; optional override in settings
        }
        for k, v in defaults.items():
            if Setting.get(k) is None:
                Setting.set(k, v)

        pages = [
            ("privacy", "سياسة الخصوصية", "Privacy Policy",
             "<p>نحن نحترم خصوصيتك. لا نجمع بيانات شخصية إلا ما تقدمه أنت عبر نموذج التواصل.</p>",
             "<p>We respect your privacy. We only collect data you provide via the contact form.</p>"),
            ("terms", "الشروط والأحكام", "Terms & Conditions",
             "<p>الموقع يعرض عروض منتجات من مصادر خارجية. الأسعار والعروض قابلة للتغيير.</p>",
             "<p>This site displays product deals from external sources. Prices and offers may change.</p>"),
            ("about", "من نحن", "About Us",
             "<p>موقع متخصص في عرض أفضل عروض جوميا ديفاكتو لحظة بلحظة.</p>",
             "<p>A site specialized in showing the best Jumia Defacto deals in real time.</p>"),
        ]
        for slug, ta, te, ca, ce in pages:
            if not Page.query.filter_by(slug=slug).first():
                db.session.add(Page(slug=slug, title_ar=ta, title_en=te, content_ar=ca, content_en=ce))
        db.session.commit()
        print("[INIT] Database ready")


def _parse_iso(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


# --------------- Internal API (Collector) ---------------
@app.route("/api/internal/product-event", methods=["POST"])
def internal_product_event():
    key = request.headers.get("X-Internal-Key", "")
    if not key or key != app.config["INTERNAL_API_KEY"]:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    url = (data.get("url") or "").strip()
    if not title or not url:
        return jsonify({"ok": False, "error": "Missing title or url"}), 400

    now = datetime.now(timezone.utc)
    published = _parse_iso(data.get("published_at")) or now
    received = _parse_iso(data.get("received_at")) or now

    # Same URL = update existing product and republish with new time
    existing = Product.query.filter_by(url=url).order_by(Product.id.desc()).first()
    is_update = False

    if existing:
        is_update = True
        product = existing
        product.title = title[:500]
        product.price = data.get("price")
        product.discount = data.get("discount")
        product.product_time = data.get("time")
        product.source = data.get("source") or product.source or "jumiadefacto_bot"
        product.received_at = received
        product.published_at = published
        product.is_active = True
        product.updated_at = now
    else:
        product = Product(
            source=data.get("source") or "jumiadefacto_bot",
            title=title[:500],
            price=data.get("price"),
            discount=data.get("discount"),
            product_time=data.get("time"),
            url=url[:1000],
            received_at=received,
            published_at=published,
        )
        db.session.add(product)
        db.session.flush()

    image_data = data.get("image")
    if image_data:
        path = save_product_image(image_data, product.id)
        if path:
            product.image_path = path
            product.image_data = None
        elif len(image_data) < 50000:
            product.image_data = image_data

    db.session.commit()

    product_dict = product.to_dict("ar")
    product_dict["is_update"] = is_update
    broadcast_product(product_dict)

    # OneSignal push in background so API response stays fast
    if Setting.get("enable_push", "1") == "1" and not is_update:
        title_push, body, push_url = build_product_notification(product, is_update)
        image = product.get_image_url()

        def _push(title_push=title_push, body=body, push_url=push_url, image=image):
            with app.app_context():
                try:
                    send_onesignal_notification(title_push, body, url=push_url, image=image)
                except Exception as e:
                    print(f"[ONESIGNAL BG ERROR] {e}")

        threading.Thread(target=_push, daemon=True).start()

    return jsonify({"ok": True, "id": product.id, "updated": is_update})


# --------------- Real-time SSE ---------------
@app.route("/api/stream")
def api_stream():
    client_q = queue.Queue(maxsize=50)
    with _sse_lock:
        _sse_clients.append(client_q)

    def event_stream():
        try:
            yield f"data: {json.dumps({'type': 'connected', 'latest_id': _latest_product_id})}\n\n"
            while True:
                try:
                    msg = client_q.get(timeout=25)
                    yield f"data: {msg}\n\n"
                except queue.Empty:
                    yield f": ping\n\n"
        except GeneratorExit:
            pass
        finally:
            with _sse_lock:
                if client_q in _sse_clients:
                    _sse_clients.remove(client_q)

    return Response(
        stream_with_context(event_stream()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.route("/api/products/latest")
def api_products_latest():
    """Fallback polling: return products newer than since_id."""
    since_id = request.args.get("since_id", 0, type=int)
    products = (
        Product.query.filter(Product.is_active == True, Product.id > since_id)
        .order_by(Product.published_at.desc())
        .limit(20)
        .all()
    )
    return jsonify({
        "products": [p.to_dict(g.lang) for p in products],
        "latest_id": products[0].id if products else since_id,
    })


# --------------- Public API ---------------
@app.route("/api/products")
def api_products():
    page = max(1, request.args.get("page", 1, type=int))
    try:
        default_pp = int(Setting.get("products_per_page") or 24)
    except (TypeError, ValueError):
        default_pp = 24
    per_page = request.args.get("per_page", default_pp, type=int)
    per_page = max(1, min(per_page or default_pp, 100))
    q = request.args.get("q", "").strip()
    sort = request.args.get("sort", "latest")
    min_discount = request.args.get("min_discount", type=int)

    query = Product.query.filter_by(is_active=True)
    if q:
        query = query.filter(Product.title.ilike(f"%{q}%"))
    if min_discount:
        query = query.filter(Product.discount >= min_discount)

    if sort == "discount":
        query = query.order_by(Product.discount.desc().nullslast(), Product.published_at.desc())
    elif sort == "price":
        query = query.order_by(Product.price.asc().nullslast())
    else:
        query = query.order_by(Product.published_at.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    return jsonify({
        "products": [p.to_dict(g.lang) for p in pagination.items],
        "page": pagination.page,
        "pages": pagination.pages or 1,
        "total": pagination.total,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
        "per_page": per_page,
    })


@app.route("/api/product/<int:pid>")
def api_product(pid):
    p = Product.query.get_or_404(pid)
    p.views = (p.views or 0) + 1
    db.session.commit()
    return jsonify(p.to_dict(g.lang))


@app.route("/api/push/welcome", methods=["POST"])
def api_push_welcome():
    """Send a one-time welcome push to this device (or All if no id)."""
    data = request.get_json(silent=True) or {}
    sub_id = (data.get("subscription_id") or "").strip() or None
    title = Setting.get("notif_title") or "تم تفعيل الإشعارات ✓"
    body = Setting.get("notif_body_extra") or "هتوصلك العروض الجديدة فور ظهورها"
    site = Setting.get("site_url") or app.config.get("SITE_URL") or "/"
    player_ids = [sub_id] if sub_id else None
    ok = send_onesignal_notification(title, body, url=site, player_ids=player_ids)
    return jsonify({"ok": bool(ok)})


@app.route("/api/contact", methods=["POST"])
def api_contact():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()[:120]
    email = (data.get("email") or "").strip()[:200]
    message = (data.get("message") or "").strip()[:2000]
    if not name or not email or not message:
        return jsonify({"ok": False, "error": "name, email and message required"}), 400
    if "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"ok": False, "error": "invalid email"}), 400

    msg = ContactMessage(name=name, email=email, message=message)
    db.session.add(msg)
    db.session.commit()

    text = f"<b>رسالة جديدة من الموقع</b>\n\n👤 {name}\n📧 {email}\n\n💬 {message}"
    send_telegram_message(text)

    return jsonify({"ok": True, "message": t("message_sent", g.lang)})


# --------------- Public Pages ---------------
@app.route("/")
def index():
    page = max(1, request.args.get("page", 1, type=int))
    try:
        per_page = int(Setting.get("products_per_page") or 24)
    except (TypeError, ValueError):
        per_page = 24
    per_page = max(1, min(per_page, 100))

    pagination = (
        Product.query.filter_by(is_active=True)
        .order_by(Product.is_featured.desc(), Product.published_at.desc())
        .paginate(page=page, per_page=per_page, error_out=False)
    )
    return render_template(
        "index.html",
        products=pagination.items,
        pagination=pagination,
        page=page,
        per_page=per_page,
    )


@app.route("/product/<int:pid>")
def product_detail(pid):
    p = Product.query.get_or_404(pid)
    if not p.is_active and not current_user.is_authenticated:
        abort(404)
    p.views = (p.views or 0) + 1
    db.session.commit()
    return render_template("product.html", product=p)


@app.route("/contact")
def contact_page():
    return render_template("contact.html")


@app.route("/page/<slug>")
def static_page(slug):
    page = Page.query.filter_by(slug=slug, is_published=True).first_or_404()
    return render_template("page.html", page=page)


@app.route("/set-lang/<lang>")
def set_lang(lang):
    if lang in ("ar", "en"):
        session["lang"] = lang
    return redirect(request.referrer or url_for("index"))


@app.route("/sw.js")
def service_worker():
    return send_from_directory("static/js", "sw.js", mimetype="application/javascript")


@app.route("/OneSignalSDKWorker.js")
def onesignal_worker():
    return send_from_directory("static", "OneSignalSDKWorker.js", mimetype="application/javascript")


@app.route("/OneSignalSDKUpdaterWorker.js")
def onesignal_updater_worker():
    return send_from_directory("static", "OneSignalSDKUpdaterWorker.js", mimetype="application/javascript")


@app.route("/manifest.json")
def manifest():
    return jsonify({
        "name": Setting.get("site_name") or "Moju Deals",
        "short_name": "Moju",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0f172a",
        "theme_color": "#f97316",
        "lang": g.lang,
        "dir": g.dir,
        "icons": [
            {"src": "/static/img/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/static/img/icon-512.png", "sizes": "512x512", "type": "image/png"},
        ],
    })


# =============== ADMIN ===============
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if current_user.is_authenticated:
        return redirect(url_for("admin_dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin = Admin.query.filter_by(username=username).first()
        if admin and admin.check_password(password):
            login_user(admin, remember=True)
            return redirect(url_for("admin_dashboard"))
        flash("Invalid credentials", "danger")
    return render_template("admin/login.html")


@app.route("/admin/logout")
@login_required
def admin_logout():
    logout_user()
    return redirect(url_for("admin_login"))


@app.route("/admin/")
@app.route("/admin/dashboard")
@login_required
def admin_dashboard():
    stats = {
        "products": Product.query.count(),
        "active_products": Product.query.filter_by(is_active=True).count(),
        "messages": ContactMessage.query.filter_by(is_read=False).count(),
    }
    recent = Product.query.order_by(Product.created_at.desc()).limit(10).all()
    return render_template("admin/dashboard.html", stats=stats, recent=recent)


@app.route("/admin/products")
@login_required
def admin_products():
    page = request.args.get("page", 1, type=int)
    q = request.args.get("q", "").strip()
    query = Product.query
    if q:
        query = query.filter(Product.title.ilike(f"%{q}%"))
    pagination = query.order_by(Product.published_at.desc()).paginate(page=page, per_page=30, error_out=False)
    return render_template("admin/products.html", pagination=pagination, q=q)


@app.route("/admin/products/<int:pid>/toggle", methods=["POST"])
@login_required
def admin_product_toggle(pid):
    p = Product.query.get_or_404(pid)
    p.is_active = not p.is_active
    db.session.commit()
    return jsonify({"ok": True, "is_active": p.is_active})


@app.route("/admin/products/<int:pid>/feature", methods=["POST"])
@login_required
def admin_product_feature(pid):
    p = Product.query.get_or_404(pid)
    p.is_featured = not p.is_featured
    db.session.commit()
    return jsonify({"ok": True, "is_featured": p.is_featured})


@app.route("/admin/products/<int:pid>/delete", methods=["POST"])
@login_required
def admin_product_delete(pid):
    p = Product.query.get_or_404(pid)
    if p.image_path:
        full = os.path.join(app.root_path, "static", p.image_path)
        if os.path.isfile(full):
            try:
                os.remove(full)
            except Exception:
                pass
    db.session.delete(p)
    db.session.commit()
    flash("Product deleted", "success")
    return redirect(url_for("admin_products"))


@app.route("/admin/products/<int:pid>/edit", methods=["GET", "POST"])
@login_required
def admin_product_edit(pid):
    p = Product.query.get_or_404(pid)
    if request.method == "POST":
        p.title = request.form.get("title", p.title)[:500]
        p.price = request.form.get("price", type=int) or p.price
        p.discount = request.form.get("discount", type=int) or p.discount
        p.url = request.form.get("url", p.url)[:1000]
        p.is_active = "is_active" in request.form
        p.is_featured = "is_featured" in request.form
        db.session.commit()
        flash("Saved", "success")
        return redirect(url_for("admin_products"))
    return render_template("admin/product_edit.html", product=p)


@app.route("/admin/messages")
@login_required
def admin_messages():
    msgs = ContactMessage.query.order_by(ContactMessage.created_at.desc()).limit(100).all()
    return render_template("admin/messages.html", messages=msgs)


@app.route("/admin/messages/<int:mid>/read", methods=["POST"])
@login_required
def admin_message_read(mid):
    m = ContactMessage.query.get_or_404(mid)
    m.is_read = True
    db.session.commit()
    return jsonify({"ok": True})


@app.route("/admin/messages/<int:mid>/delete", methods=["POST"])
@login_required
def admin_message_delete(mid):
    m = ContactMessage.query.get_or_404(mid)
    db.session.delete(m)
    db.session.commit()
    return redirect(url_for("admin_messages"))


ALLOWED_LOGO = {"png", "jpg", "jpeg", "webp", "svg", "gif"}


@app.route("/admin/settings", methods=["GET", "POST"])
@login_required
def admin_settings():
    if request.method == "POST":
        keys = [
            "site_name", "site_description_ar", "site_description_en",
            "developer_name", "developer_url", "footer_text",
            "contact_telegram", "products_per_page", "enable_push", "maintenance",
            "logo_type", "logo_preset", "logo_emoji",
            "public_domain", "server_ip", "force_https",
            "telegram_bot_token", "telegram_chat_id",
            "onesignal_app_id",
            "notif_title", "notif_include_title", "notif_include_price",
            "notif_include_discount", "notif_body_extra", "notif_sound",
        ]
        for k in keys:
            if k in request.form:
                Setting.set(k, request.form.get(k, "").strip())
        # checkboxes: absent means off
        for ck in ("notif_include_title", "notif_include_price", "notif_include_discount"):
            Setting.set(ck, "1" if request.form.get(ck) else "0")

        # Build site_url from domain settings
        domain = (Setting.get("public_domain") or "").strip().rstrip("/")
        force_https = Setting.get("force_https") == "1"
        if domain:
            domain = domain.replace("https://", "").replace("http://", "")
            scheme = "https" if force_https else "http"
            Setting.set("site_url", f"{scheme}://{domain}")
        elif request.form.get("site_url"):
            Setting.set("site_url", request.form.get("site_url", "").strip())

        # Logo upload
        if "logo_file" in request.files:
            f = request.files["logo_file"]
            if f and f.filename:
                ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
                if ext in ALLOWED_LOGO:
                    name = f"logo_{int(datetime.now().timestamp())}.{ext}"
                    rel = f"uploads/logos/{name}"
                    path = os.path.join(app.root_path, "static", rel)
                    f.save(path)
                    Setting.set("logo_path", rel)
                    Setting.set("logo_type", "upload")

        flash("Settings saved", "success")
        return redirect(url_for("admin_settings"))

    settings = {s.key: s.value for s in Setting.query.all()}
    nginx_snippet = _nginx_snippet(settings)
    return render_template("admin/settings.html", settings=settings, nginx_snippet=nginx_snippet)


def _nginx_snippet(settings):
    domain = (settings.get("public_domain") or "yourdomain.com").strip()
    domain = domain.replace("https://", "").replace("http://", "").split("/")[0] or "yourdomain.com"
    ip = (settings.get("server_ip") or "127.0.0.1").strip() or "127.0.0.1"
    return f"""# Nginx — ضع الملف في /etc/nginx/sites-available/{domain}
server {{
    listen 80;
    server_name {domain};
    return 301 https://$host$request_uri;
}}

server {{
    listen 443 ssl http2;
    server_name {domain};

    # بعد certbot أو ضع مسارات الشهادة يدوياً
    ssl_certificate     /etc/letsencrypt/live/{domain}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/{domain}/privkey.pem;

    location / {{
        proxy_pass http://{ip}:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;   # مهم لـ SSE اللحظي
    }}
}}

# أوامر بعد الحفظ:
# sudo ln -sf /etc/nginx/sites-available/{domain} /etc/nginx/sites-enabled/
# sudo certbot --nginx -d {domain}
# sudo nginx -t && sudo systemctl reload nginx
"""


@app.route("/admin/pages")
@login_required
def admin_pages():
    pages = Page.query.order_by(Page.slug).all()
    return render_template("admin/pages.html", pages=pages)


@app.route("/admin/pages/<int:pid>/edit", methods=["GET", "POST"])
@login_required
def admin_page_edit(pid):
    page = Page.query.get_or_404(pid)
    if request.method == "POST":
        page.title_ar = request.form.get("title_ar", page.title_ar)
        page.title_en = request.form.get("title_en", page.title_en)
        page.content_ar = request.form.get("content_ar", page.content_ar)
        page.content_en = request.form.get("content_en", page.content_en)
        page.is_published = "is_published" in request.form
        db.session.commit()
        flash("Page saved", "success")
        return redirect(url_for("admin_pages"))
    return render_template("admin/page_edit.html", page=page)



@app.route("/admin/products/delete-all", methods=["POST"])
@login_required
def admin_products_delete_all():
    confirm = (request.form.get("confirm") or "").strip()
    if confirm != "DELETE":
        flash("Type DELETE to confirm", "danger")
        return redirect(url_for("admin_products"))
    # remove image files
    for p in Product.query.all():
        if p.image_path:
            full = os.path.join(app.root_path, "static", p.image_path)
            if os.path.isfile(full):
                try:
                    os.remove(full)
                except Exception:
                    pass
    n = Product.query.delete()
    db.session.commit()
    flash(f"Deleted {n} products", "success")
    return redirect(url_for("admin_products"))


@app.route("/admin/change-password", methods=["GET", "POST"])
@login_required
def admin_change_password():
    if request.method == "POST":
        old = request.form.get("old_password", "")
        new = request.form.get("new_password", "")
        if not current_user.check_password(old):
            flash("Wrong current password", "danger")
        elif len(new) < 6:
            flash("Password too short", "danger")
        else:
            current_user.set_password(new)
            db.session.commit()
            flash("Password changed", "success")
            return redirect(url_for("admin_dashboard"))
    return render_template("admin/change_password.html")


@app.errorhandler(404)
def not_found(e):
    return render_template("404.html"), 404


@app.errorhandler(500)
def server_error(e):
    return render_template("500.html"), 500


# Initialize DB on import (works with gunicorn + python app.py)
with app.app_context():
    try:
        init_db()
    except Exception as e:
        print(f"[INIT ERROR] {e}")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True, threaded=True)
