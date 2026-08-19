from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


class Admin(UserMixin, db.Model):
    __tablename__ = "admins"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    is_super = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Product(db.Model):
    __tablename__ = "products"
    id = db.Column(db.Integer, primary_key=True)
    source = db.Column(db.String(100), default="jumiadefacto_bot")
    title = db.Column(db.String(500), nullable=False)
    price = db.Column(db.Integer, nullable=True)
    discount = db.Column(db.Integer, nullable=True)
    product_time = db.Column(db.String(20), nullable=True)
    url = db.Column(db.String(1000), nullable=False)
    image_path = db.Column(db.String(500), nullable=True)
    image_data = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    is_featured = db.Column(db.Boolean, default=False)
    views = db.Column(db.Integer, default=0)
    received_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    published_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def to_dict(self, lang="ar"):
        return {
            "id": self.id,
            "title": self.title,
            "price": self.price,
            "discount": self.discount,
            "product_time": self.product_time,
            "url": self.url,
            "image": self.get_image_url(),
            "is_featured": self.is_featured,
            "views": self.views,
            "published_at": self.published_at.isoformat() if self.published_at else None,
            "published_cairo": self.format_cairo_time(),
        }

    def get_image_url(self):
        if self.image_path:
            return f"/static/{self.image_path}"
        if self.image_data:
            return self.image_data
        return "/static/img/placeholder.svg"

    def format_cairo_time(self):
        import pytz
        cairo = pytz.timezone("Africa/Cairo")
        dt = self.published_at
        if dt is None:
            return ""
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local = dt.astimezone(cairo)
        return local.strftime("%Y-%m-%d %H:%M:%S")


class Setting(db.Model):
    __tablename__ = "settings"
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.Text, nullable=True)

    @staticmethod
    def get(key, default=None):
        s = Setting.query.filter_by(key=key).first()
        return s.value if s else default

    @staticmethod
    def set(key, value):
        s = Setting.query.filter_by(key=key).first()
        if s:
            s.value = value
        else:
            s = Setting(key=key, value=value)
            db.session.add(s)
        db.session.commit()
        return s


class ContactMessage(db.Model):
    __tablename__ = "contact_messages"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(200), nullable=True)
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class Page(db.Model):
    """Static pages: privacy, terms, about"""
    __tablename__ = "pages"
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(50), unique=True, nullable=False)
    title_ar = db.Column(db.String(200), nullable=False)
    title_en = db.Column(db.String(200), nullable=False)
    content_ar = db.Column(db.Text, nullable=True)
    content_en = db.Column(db.Text, nullable=True)
    is_published = db.Column(db.Boolean, default=True)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
