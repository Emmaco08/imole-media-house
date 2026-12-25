from datetime import datetime, timezone
from app.extensions import db


class ArticleTranslation(db.Model):
    """Persistent cached translation for an Article (e.g. 'yo' Yorùbá version of an English story).

    Keeps the original English `articles` row 100% untouched so Admin can switch seamlessly
    between Normal (Bilingual), All English, and All Yorùbá with zero data loss and zero repeat LLM calls.
    """
    __tablename__ = 'article_translations'
    __table_args__ = (
        db.UniqueConstraint('article_id', 'language', name='uq_article_translation_lang'),
    )

    id = db.Column(db.Integer, primary_key=True)
    article_id = db.Column(
        db.Integer,
        db.ForeignKey('articles.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    language = db.Column(db.String(10), nullable=False, default='yo', index=True)
    title = db.Column(db.String(350), nullable=False)
    subtitle = db.Column(db.String(500))
    ai_summary = db.Column(db.Text)
    ai_bullets = db.Column(db.JSON, default=list)
    content_blocks = db.Column(db.JSON, default=list)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    article = db.relationship(
        'Article',
        backref=db.backref('translations', lazy='dynamic', cascade='all, delete-orphan'),
    )

    def __repr__(self):
        return f'<ArticleTranslation article_id={self.article_id} lang={self.language}>'
