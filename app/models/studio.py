"""Additive newsroom tables. Older Vercel databases skip the application-wide create_all."""
from datetime import datetime, timezone
import secrets

from flask import current_app
from sqlalchemy import inspect, text

from app.extensions import db


class Delivery(db.Model):
    __tablename__ = 'briefing_delivery'
    token = db.Column(db.String(64), primary_key=True, default=lambda: secrets.token_urlsafe(24))
    recipient = db.Column(db.String(255), index=True, nullable=False)
    edition = db.Column(db.String(80), nullable=False)
    # One claim per daily edition. Manual sends use NULL.
    day = db.Column(db.Date)
    status = db.Column(db.String(20), default='pending', nullable=False)
    created = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    opened = db.Column(db.DateTime(timezone=True))
    device = db.Column(db.String(24))
    __table_args__ = (db.UniqueConstraint('day', 'recipient'),)


class Audience(db.Model):
    __tablename__ = 'reader_devices'
    day = db.Column(db.Date, primary_key=True)
    device = db.Column(db.String(24), primary_key=True)
    section = db.Column(db.String(32), primary_key=True)
    visits = db.Column(db.Integer, nullable=False)


class TourVisit(db.Model):
    __tablename__ = 'studio_tours'
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    page = db.Column(db.String(64), primary_key=True)


def ensure_studio():
    """Check once per worker, including workers started before a schema rollout."""
    if current_app.extensions.get('studio_schema'):
        return
    tables = [model.__table__ for model in (Delivery, Audience, TourVisit)]
    if not {t.name for t in tables}.issubset(inspect(db.engine).get_table_names()):
        with db.engine.begin() as conn:
            if conn.dialect.name == 'postgresql':
                conn.execute(text("SELECT pg_advisory_xact_lock(724913806)"))
            db.metadata.create_all(bind=conn, tables=tables)
    current_app.extensions['studio_schema'] = True
