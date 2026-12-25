import uuid
from datetime import datetime, timezone
from slugify import slugify
from app.extensions import db
from app.models.revision import ArticleRevision

class Article(db.Model):
    __tablename__ = 'articles'
    
    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), unique=True, default=lambda: str(uuid.uuid4()))
    
    # Content
    title = db.Column(db.String(500), nullable=False)
    slug = db.Column(db.String(500), unique=True, nullable=False, index=True)
    subtitle = db.Column(db.String(500))
    
    # Content type: 'news', 'article', 'feature', 'opinion'
    content_type = db.Column(db.String(20), nullable=False, default='article')

    # Publication language: 'en' (English) | 'yo' (Yorùbá — Èdè Yorùbá)
    language = db.Column(db.String(10), nullable=False, default='en', index=True)
    
    # Content blocks: list of {type, content/url/caption/text/items/etc}
    content_blocks = db.Column(db.JSON, nullable=False, default=list)
    
    # For full-text search
    searchable_text = db.Column(db.Text)
    
    # Media
    featured_image = db.Column(db.String(500))
    featured_image_alt = db.Column(db.String(500))
    featured_image_caption = db.Column(db.Text)
    featured_image_credit = db.Column(db.String(255))
    
    # Status
    status = db.Column(
        db.String(20),
        nullable=False,
        default='draft',
        index=True
    )
    # Statuses: draft, review, ready, published, archived
    
    # Scheduling
    publish_at = db.Column(db.DateTime(timezone=True))
    published_at = db.Column(db.DateTime(timezone=True))
    
    # Breaking news
    is_breaking = db.Column(db.Boolean, default=False)
    breaking_until = db.Column(db.DateTime(timezone=True))
    
    # Featured
    is_featured = db.Column(db.Boolean, default=False)
    is_editors_pick = db.Column(db.Boolean, default=False)
    
    # Editorial
    locked_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    locked_at = db.Column(db.DateTime(timezone=True))
    
    # AI-generated
    ai_summary = db.Column(db.Text)
    ai_bullets = db.Column(db.JSON)
    ai_tags = db.Column(db.JSON)
    
    # Timestamps
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), onupdate=lambda: datetime.now(timezone.utc))
    
    # Foreign keys
    author_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('categories.id'))
    
    # Relationships
    revisions = db.relationship(
        'ArticleRevision',
        backref='article',
        lazy='dynamic',
        cascade='all, delete-orphan',
        order_by='ArticleRevision.revision_number.desc()'
    )
    locked_by = db.relationship('User', foreign_keys=[locked_by_id], backref='locked_articles')
    
    # Indexes
    __table_args__ = (
        db.Index('ix_articles_status_published', 'status', 'published_at'),
        db.Index('ix_articles_featured', 'is_featured', 'published_at'),
        db.Index('ix_articles_breaking', 'is_breaking', 'breaking_until'),
        db.Index('ix_articles_content_type', 'content_type', 'published_at'),
    )
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.title and not self.slug:
            self.slug = self._generate_unique_slug(self.title)
    
    def _generate_unique_slug(self, title):
        """Generate a unique slug, appending number if needed."""
        from slugify import slugify as _slugify
        base_slug = _slugify(title, max_length=200)
        slug = base_slug
        # Check including current article (for edits)
        counter = 1
        query = Article.query.filter_by(slug=slug)
        if self.id:
            query = query.filter(Article.id != self.id)
        while query.first():
            slug = f'{base_slug}-{counter}'
            counter += 1
            query = Article.query.filter_by(slug=slug)
            if self.id:
                query = query.filter(Article.id != self.id)
        return slug
    
    @property
    def editor_blocks(self):
        from app.utils.story_quality import clean_editor_block
        return [clean_editor_block(block) for block in self.content_blocks or [] if isinstance(block, dict)]

    @property
    def public_content_blocks(self):
        from app.utils.story_quality import public_story_blocks

        return list(public_story_blocks(self.content_blocks))

    @property
    def display_title(self) -> str:
        from app.utils.story_quality import strip_wire_headline_prefix

        return strip_wire_headline_prefix(self.title)

    @property
    def display_subtitle(self) -> str:
        from app.utils.story_quality import scrub_editorial_paragraph

        return scrub_editorial_paragraph(self.subtitle or '')

    @property
    def public_tags(self) -> list[str]:
        from app.utils.story_quality import sanitize_article_tags

        cat_name = self.category.name if getattr(self, 'category', None) else ''
        return sanitize_article_tags(self.ai_tags, category_name=cat_name, title=self.title or '', max_tags=5)

    @property
    def has_video(self) -> bool:
        hint = getattr(self, '_has_video_hint', None)
        if hint is not None:
            return bool(hint)
        from sqlalchemy import inspect as _sa_inspect
        try:
            if 'content_blocks' in _sa_inspect(self).unloaded:
                cat = getattr(self, 'category', None)
                return self.content_type == 'video' or bool(cat and getattr(cat, 'slug', '') == 'videos')
        except Exception:
            pass
        for b in (self.content_blocks or ()):
            if isinstance(b, dict) and b.get('type') == 'video' and str(b.get('url') or '').strip():
                return True
        return False

    @property
    def is_active_breaking(self) -> bool:
        if not self.is_breaking or not self.published_at:
            return False
        now = datetime.now(timezone.utc)
        pub = self.published_at
        if pub.tzinfo is None:
            pub = pub.replace(tzinfo=timezone.utc)
        if (now - pub).total_seconds() > 18 * 3600:
            return False
        if self.breaking_until:
            bu = self.breaking_until
            if bu.tzinfo is None:
                bu = bu.replace(tzinfo=timezone.utc)
            if bu <= now:
                return False
        return True

    @property
    def clean_at_a_glance(self) -> dict:
        from app.utils.story_quality import build_clean_at_a_glance

        return build_clean_at_a_glance(
            headline=self.title,
            subtitle=self.subtitle,
            raw_summary=self.ai_summary,
            raw_bullets=self.ai_bullets,
            blocks=self.public_content_blocks,
        )

    def update_searchable_text(self):
        """Extract all text from content_blocks for full-text search."""
        text_parts = [self.title or '', self.subtitle or '']
        
        if self.content_blocks:
            for block in self.public_content_blocks:
                block_type = block.get('type', '')
                if block_type in ('paragraph', 'heading', 'pullquote'):
                    text_parts.append(block.get('content', ''))
                elif block_type == 'list':
                    items = block.get('items', [])
                    if isinstance(items, list):
                        for item in items:
                            if isinstance(item, str):
                                text_parts.append(item)
                elif block_type == 'quote':
                    text_parts.append(block.get('text', ''))
                    text_parts.append(block.get('attribution', ''))
                elif block_type == 'video':
                    text_parts.append(block.get('caption', ''))
                    text_parts.append(block.get('title', ''))
        
        self.searchable_text = ' '.join(text_parts)
    def get_like_count(self):
        """Get number of likes."""
        from app.models.like import ArticleLike
        return ArticleLike.query.filter_by(article_id=self.id).count()
    def is_liked_by(self, user):
        """Check if article is liked by user."""
        if not user or not user.is_authenticated:
            return False
        from app.models.like import ArticleLike
        return ArticleLike.query.filter_by(user_id=user.id, article_id=self.id).first() is not None
    def is_bookmarked_by(self, user):
        """Check if article is bookmarked by user."""
        if not user or not user.is_authenticated:
            return False
        from app.models.bookmark import Bookmark
        return Bookmark.query.filter_by(user_id=user.id, article_id=self.id).first() is not None
    def get_comments(self, limit=50):
        """Get approved comments for this article."""
        from app.models.comment import Comment
        return (
            Comment.query
            .filter_by(article_id=self.id, is_approved=True)
            .order_by(Comment.created_at.desc())
            .limit(limit)
            .all()
            )
    def get_related_stories(self, limit=8):
        """Get related + featured + editor's picks for 'More to Read' without loading body blobs."""
        from sqlalchemy.orm import defer, joinedload
        from app.models.article import Article

        story_ids = set()
        if self.category_id:
            for (aid,) in (
                Article.query
                .with_entities(Article.id)
                .filter(Article.status == 'published', Article.id != self.id, Article.category_id == self.category_id)
                .order_by(Article.published_at.desc())
                .limit(4)
                .all()
            ):
                story_ids.add(aid)
        for (aid,) in (
            Article.query
            .with_entities(Article.id)
            .filter(Article.status == 'published', Article.id != self.id, Article.is_editors_pick == True)
            .order_by(Article.published_at.desc())
            .limit(4)
            .all()
        ):
            story_ids.add(aid)
        for (aid,) in (
            Article.query
            .with_entities(Article.id)
            .filter(Article.status == 'published', Article.id != self.id, Article.is_featured == True)
            .order_by(Article.published_at.desc())
            .limit(4)
            .all()
        ):
            story_ids.add(aid)
        if not story_ids:
            return []
        return (
            Article.query
            .options(
                joinedload(Article.category),
                defer(Article.searchable_text),
                defer(Article.content_blocks),
                defer(Article.ai_bullets),
            )
            .filter(Article.id.in_(story_ids))
            .order_by(Article.published_at.desc())
            .limit(limit)
            .all()
        )
    def create_revision(self, user_id, change_summary=''):
        """Save current state as a revision."""
        revision_number = self.revisions.count() + 1
        
        revision = ArticleRevision(
            article_id=self.id,
            title=self.title,
            subtitle=self.subtitle,
            content_blocks=self.content_blocks,
            change_summary=change_summary,
            revision_number=revision_number,
            created_by_id=user_id
        )
        return revision
    
    def get_excerpt(self, length=160):
        """Get plain text excerpt from ai_summary or content blocks, stripped of HTML and boilerplate."""
        from app.utils.story_quality import scrub_editorial_paragraph

        def shorten(value):
            value = value.strip()
            if len(value) <= length:
                return value
            # Keep complete words, including Yoruba combining marks.
            cut = value[:max(0, length - 1)].rsplit(' ', 1)[0].rstrip('.,;:')
            return cut + '…'

        if self.ai_summary:
            clean_sum = scrub_editorial_paragraph(self.ai_summary)
            if clean_sum:
                return shorten(clean_sum)
        from sqlalchemy import inspect as _sa_inspect
        blocks_unloaded = False
        try:
            blocks_unloaded = 'content_blocks' in _sa_inspect(self).unloaded
        except Exception:
            pass
        text = ''
        if not blocks_unloaded and self.content_blocks:
            for block in self.public_content_blocks:
                if block.get('type') in ('paragraph', 'text'):
                    text += block.get('content', '') + ' '
                if len(text) >= length:
                    break
        # Strip HTML tags
        if text:
            from bleach import clean
            text = clean(text, tags=[], strip=True)
        
        return shorten(text.strip() or self.display_subtitle or '')
    
    def get_word_count(self):
        """Return total editorial word count across title, subtitle, and public content blocks."""
        word_count = len((self.title or '').split()) + len((self.subtitle or '').split())
        if self.content_blocks:
            for block in self.public_content_blocks:
                btype = block.get('type', '')
                if btype in ('paragraph', 'text', 'heading', 'pullquote'):
                    word_count += len((block.get('content') or '').split())
                elif btype == 'quote':
                    word_count += len((block.get('text') or '').split())
                elif btype == 'list':
                    items = block.get('items', [])
                    if isinstance(items, list):
                        for item in items:
                            if isinstance(item, str):
                                word_count += len(item.split())
        return word_count

    @property
    def primary_video_url(self):
        """Return the first valid embedded video URL in content_blocks, if any."""
        for block in self.public_content_blocks:
            if block.get('type') == 'video' and block.get('url'):
                return str(block.get('url')).strip()
        return ''

    def get_reading_time(self):
        """Calculate reading time without triggering N+1 loads when content_blocks is deferred."""
        from sqlalchemy import inspect as _sa_inspect
        try:
            if 'content_blocks' in _sa_inspect(self).unloaded:
                summary_words = len((self.ai_summary or self.subtitle or '').split())
                minutes = 4 if summary_words >= 35 else 3
                return f'{minutes} min read'
        except Exception:
            pass
        word_count = self.get_word_count()
        minutes = max(1, (word_count + 100) // 200)
        return f'{minutes} min read'
    
    @property
    def is_published(self):
        return self.status == 'published' and self.published_at is not None
    
    @property
    def is_news(self):
        return self.content_type == 'news'

    @property
    def is_yoruba(self) -> bool:
        if (self.language or '').strip().lower() == 'yo':
            return True
        cat = getattr(self, 'category', None)
        return bool(cat and (getattr(cat, 'slug', '') or '').strip().lower() == 'yoruba')
    
    def __repr__(self):
        return f'<Article {self.title[:50]}>'