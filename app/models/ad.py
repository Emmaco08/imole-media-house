from datetime import datetime, timezone
from app.extensions import db


class Advertisement(db.Model):
    __tablename__ = 'advertisements'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    ad_type = db.Column(db.String(20), nullable=False, default='image')  # image | html
    image_url = db.Column(db.String(500), nullable=False, default='')
    mobile_image_url = db.Column(db.String(500), nullable=True)
    html_code = db.Column(db.Text, nullable=True)
    link_url = db.Column(db.String(500), nullable=False, default='')
    position = db.Column(db.String(50), nullable=False, default='header')
    # Positions: header, sidebar, between_sections, article_bottom, article_inline
    is_active = db.Column(db.Boolean, default=True)
    priority = db.Column(db.Integer, default=0)
    views = db.Column(db.Integer, default=0)
    clicks = db.Column(db.Integer, default=0)
    starts_at = db.Column(db.DateTime(timezone=True), nullable=True)
    ends_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), onupdate=lambda: datetime.now(timezone.utc))

    category_id = db.Column(db.Integer, db.ForeignKey('categories.id'), nullable=True)

    @staticmethod
    def enabled():
        # The master switch must be shared across serverless instances.
        from app.models.setting import SiteSetting
        switch = db.session.get(SiteSetting, 'ads_enabled')
        return switch is None or switch.value == '1'

    @classmethod
    def live_by_position(cls, positions=None):
        if not cls.enabled():
            return {}
        now = datetime.now(timezone.utc)
        rows = cls.query.filter(
            cls.is_active.is_(True),
            db.or_(cls.starts_at.is_(None), cls.starts_at <= now),
            db.or_(cls.ends_at.is_(None), cls.ends_at > now),
        )
        if positions is not None:
            rows = rows.filter(cls.position.in_(positions))
        grouped = {}
        for ad in rows.order_by(cls.priority.desc(), cls.id.desc()):
            grouped.setdefault(ad.position, []).append(ad)
        return grouped

    @property
    def ctr(self):
        v = self.views or 0
        c = self.clicks or 0
        return round((c / v) * 100, 2) if v > 0 else 0.0

    def is_live_now(self, now=None):
        if not self.is_active:
            return False
        now = now or datetime.now(timezone.utc)
        if self.starts_at:
            s = self.starts_at if self.starts_at.tzinfo else self.starts_at.replace(tzinfo=timezone.utc)
            if now < s:
                return False
        if self.ends_at:
            e = self.ends_at if self.ends_at.tzinfo else self.ends_at.replace(tzinfo=timezone.utc)
            if now >= e:
                return False
        return True

    @property
    def delivery_state(self):
        if not self.is_active:
            return 'Paused'
        if self.is_live_now():
            return 'Live'
        if self.ends_at and self.ends_at.replace(tzinfo=timezone.utc) <= datetime.now(timezone.utc):
            return 'Ended'
        return 'Scheduled'

    def increment_views(self):
        self.views = (self.views or 0) + 1

    def increment_clicks(self):
        self.clicks = (self.clicks or 0) + 1

    def __repr__(self):
        return f'<Ad {self.title}>'
