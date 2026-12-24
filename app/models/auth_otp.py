import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from app.extensions import db


def _hash_otp(email: str, code: str) -> str:
    """Hash a 6-digit OTP bound to the normalized email address."""
    raw = f"{email.strip().lower()}::{code.strip()}::psg-otp-v1"
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


class EmailOTP(db.Model):
    """Short-lived passwordless 6-digit email verification codes."""
    __tablename__ = 'email_otps'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), nullable=False, index=True)
    code_hash = db.Column(db.String(128), nullable=False)
    purpose = db.Column(db.String(30), nullable=False, default='login')  # login | register
    first_name = db.Column(db.String(120))
    subscribe_opt_in = db.Column(db.Boolean, default=False)
    attempts = db.Column(db.Integer, default=0)
    is_used = db.Column(db.Boolean, default=False)
    ip_address = db.Column(db.String(64))
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    @classmethod
    def issue_code(
        cls,
        email: str,
        purpose: str = 'login',
        first_name: str = '',
        subscribe_opt_in: bool = False,
        ip_address: str = '',
        ttl_minutes: int = 10,
    ) -> tuple['EmailOTP', str]:
        """Generate a cryptographically secure 6-digit code and persist its hash."""
        norm_email = email.strip().lower()
        now = datetime.now(timezone.utc)

        # Invalidate any earlier unused codes for this email so only the newest works
        cls.query.filter_by(email=norm_email, is_used=False).update({'is_used': True})

        code = f"{secrets.randbelow(1000000):06d}"
        otp = cls(
            email=norm_email,
            code_hash=_hash_otp(norm_email, code),
            purpose=purpose,
            first_name=(first_name or '').strip()[:120] or None,
            subscribe_opt_in=bool(subscribe_opt_in),
            attempts=0,
            is_used=False,
            ip_address=(ip_address or '')[:64],
            expires_at=now + timedelta(minutes=ttl_minutes),
            created_at=now,
        )
        db.session.add(otp)
        db.session.commit()
        return otp, code

    @classmethod
    def check_rate_limit(cls, email: str) -> tuple[bool, str]:
        """Prevent OTP spam: 40s cooldown between sends, max 6 per 15 minutes."""
        norm_email = email.strip().lower()
        now = datetime.now(timezone.utc)

        latest = (
            cls.query.filter_by(email=norm_email)
            .order_by(cls.created_at.desc())
            .first()
        )
        if latest and latest.created_at:
            created = latest.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            delta = (now - created).total_seconds()
            if delta < 35:
                wait = max(1, int(35 - delta))
                return False, f"Please wait {wait} seconds before requesting another code."

        window_start = now - timedelta(minutes=15)
        recent_count = cls.query.filter(
            cls.email == norm_email,
            cls.created_at >= window_start,
        ).count()
        if recent_count >= 6:
            return False, "Too many verification codes requested. Please try again in 15 minutes."

        return True, ""

    @classmethod
    def verify_code(cls, email: str, code: str) -> tuple[bool, str, 'EmailOTP | None']:
        """Verify a 6-digit code with attempt limiting and expiry check."""
        norm_email = (email or '').strip().lower()
        clean_code = ''.join(ch for ch in (code or '') if ch.isdigit())
        if len(clean_code) != 6:
            return False, "Please enter the full 6-digit verification code.", None

        now = datetime.now(timezone.utc)
        otp = (
            cls.query.filter_by(email=norm_email, is_used=False)
            .order_by(cls.created_at.desc())
            .first()
        )
        if not otp:
            return False, "No active code found for this email. Please request a new code.", None

        exp = otp.expires_at
        if exp and exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp and now > exp:
            otp.is_used = True
            db.session.commit()
            return False, "This verification code has expired. Please request a new code.", None

        if (otp.attempts or 0) >= 5:
            otp.is_used = True
            db.session.commit()
            return False, "Too many incorrect attempts. Please request a new code.", None

        expected_hash = _hash_otp(norm_email, clean_code)
        if not secrets.compare_digest(otp.code_hash, expected_hash):
            otp.attempts = (otp.attempts or 0) + 1
            remaining = max(0, 5 - otp.attempts)
            if remaining == 0:
                otp.is_used = True
            db.session.commit()
            return False, f"Incorrect verification code. {remaining} attempt(s) remaining.", None

        claimed = cls.query.filter(
            cls.id == otp.id, cls.is_used.is_(False), cls.expires_at > now, cls.attempts < 5,
        ).update({cls.is_used: True}, synchronize_session=False)
        if claimed != 1:
            db.session.rollback()
            return False, "This code is no longer active. Request another code.", None
        db.session.commit()
        return True, "Verified", otp


class NewsletterSubscriber(db.Model):
    """Email newsletter subscribers with topic preferences & 1-click unsubscribe tokens."""
    __tablename__ = 'newsletter_subscribers'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    first_name = db.Column(db.String(120))
    topics = db.Column(db.String(300), default='breaking,nigeria,business')
    source = db.Column(db.String(40), default='popup')  # popup | page | footer | register | google
    is_active = db.Column(db.Boolean, default=True, index=True)
    unsubscribe_token = db.Column(
        db.String(64),
        unique=True,
        nullable=False,
        default=lambda: secrets.token_urlsafe(32),
    )
    subscribed_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    unsubscribed_at = db.Column(db.DateTime(timezone=True))
    last_emailed_at = db.Column(db.DateTime(timezone=True))

    def topics_list(self) -> list[str]:
        return [t.strip() for t in (self.topics or '').split(',') if t.strip()]

    @classmethod
    def upsert_subscriber(
        cls,
        email: str,
        first_name: str = '',
        topics: list[str] | str | None = None,
        source: str = 'popup',
    ) -> tuple['NewsletterSubscriber', bool]:
        """Subscribe or reactivate an email address. Returns (subscriber, is_newly_subscribed)."""
        norm_email = email.strip().lower()
        clean_name = (first_name or '').strip()[:120]
        if isinstance(topics, list):
            clean_topics = ','.join(t.strip().lower() for t in topics if t and t.strip()) or 'breaking,nigeria,business'
        elif isinstance(topics, str) and topics.strip():
            clean_topics = topics.strip().lower()
        else:
            clean_topics = 'breaking,nigeria,business'

        existing = cls.query.filter_by(email=norm_email).first()
        if existing:
            was_inactive = not existing.is_active
            existing.is_active = True
            existing.unsubscribed_at = None
            if clean_name:
                existing.first_name = clean_name
            if topics is not None:
                existing.topics = clean_topics
            if not existing.unsubscribe_token:
                existing.unsubscribe_token = secrets.token_urlsafe(32)
            db.session.commit()
            return existing, was_inactive

        sub = cls(
            email=norm_email,
            first_name=clean_name or None,
            topics=clean_topics,
            source=(source or 'popup')[:40],
            is_active=True,
            unsubscribe_token=secrets.token_urlsafe(32),
            subscribed_at=datetime.now(timezone.utc),
        )
        db.session.add(sub)
        db.session.commit()
        return sub, True


def _hash_invite_token(raw_token: str) -> str:
    return hashlib.sha256(f"{(raw_token or '').strip()}::psg-invite-v1".encode('utf-8')).hexdigest()


class AdminInviteToken(db.Model):
    """Cryptographic one-time-use invite links to grant Superadmin, Admin, Editor, Author, or Reporter roles."""
    __tablename__ = 'admin_invite_tokens'

    VALID_ROLES = ('superadmin', 'admin', 'editor', 'author', 'reporter')

    id = db.Column(db.Integer, primary_key=True)
    token_hash = db.Column(db.String(128), unique=True, nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False, default='superadmin')
    label = db.Column(db.String(160))
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    used_by_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    is_used = db.Column(db.Boolean, default=False, nullable=False, index=True)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    used_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    created_by = db.relationship('User', foreign_keys=[created_by_id])
    used_by = db.relationship('User', foreign_keys=[used_by_id])

    @property
    def is_expired(self) -> bool:
        if not self.expires_at:
            return False
        exp = self.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) > exp

    @property
    def is_valid(self) -> bool:
        return (not self.is_used) and (not self.is_expired)

    @property
    def role_display(self) -> str:
        return {
            'superadmin': 'Super Administrator',
            'admin': 'Administrator',
            'editor': 'Editor',
            'author': 'Author',
            'reporter': 'Reporter',
        }.get(self.role, self.role.title())

    @classmethod
    def create_invite(
        cls,
        role: str = 'superadmin',
        label: str = '',
        created_by_id: int | None = None,
        expires_hours: int = 168,
    ) -> tuple['AdminInviteToken', str]:
        """Generate a cryptographic one-time invite token and store only its SHA-256 hash."""
        clean_role = (role or 'superadmin').strip().lower()
        if clean_role not in cls.VALID_ROLES:
            raise ValueError('Unknown invitation role')
        raw_token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        invite = cls(
            token_hash=_hash_invite_token(raw_token),
            role=clean_role,
            label=(label or f'One-time {clean_role} invite').strip()[:160],
            created_by_id=created_by_id,
            is_used=False,
            expires_at=now + timedelta(hours=max(1, min(720, int(expires_hours or 168)))),
            created_at=now,
        )
        db.session.add(invite)
        db.session.commit()
        return invite, raw_token

    @classmethod
    def find_by_token(cls, raw_token: str) -> 'AdminInviteToken | None':
        if not raw_token or len(raw_token.strip()) < 16:
            return None
        return cls.query.filter_by(token_hash=_hash_invite_token(raw_token)).first()

    @property
    def recipient(self):
        # Reuse the existing label column so no live schema migration is needed.
        return self.label[5:] if self.label and self.label.startswith('mail:') else None

    @property
    def is_bootstrap(self) -> bool:
        return bool(
            self.created_by_id is None
            and self.role == 'superadmin'
            and self.label
            and self.label.startswith('bootstrap:')
        )

    @property
    def bootstrap_default_email(self) -> str:
        if not self.is_bootstrap:
            return ''
        return self.label[10:].strip().lower()

    def redeem_bootstrap(self, email: str, name: str = '') -> tuple[bool, str, object | None]:
        """Atomically consume a one-time CLI-issued founder bootstrap token and grant Superadmin."""
        from app.models.user import User

        now = datetime.now(timezone.utc)
        if not self.is_bootstrap:
            return False, 'This invitation requires standard sign-in.', None
        if self.is_expired:
            return False, 'This bootstrap link has expired.', None

        norm_email = (email or self.bootstrap_default_email or '').strip().lower()
        if not norm_email or '@' not in norm_email:
            return False, 'Enter a valid email address for the Super Administrator account.', None

        updated = (
            db.session.query(AdminInviteToken)
            .filter(
                AdminInviteToken.id == self.id,
                AdminInviteToken.is_used.is_(False),
                AdminInviteToken.expires_at > now,
            )
            .update(
                {
                    AdminInviteToken.is_used: True,
                    AdminInviteToken.used_at: now,
                },
                synchronize_session=False,
            )
        )
        if updated != 1:
            db.session.rollback()
            return False, 'This one-time link has already been used.', None

        user = User.query.filter_by(email=norm_email).first()
        if user:
            user.role = 'superadmin'
            user.is_active = True
            user.email_verified = True
            if name and not user.name:
                user.name = name[:120]
        else:
            display_name = (name or '').strip()[:120] or 'Imole Superadmin'
            user = User(
                email=norm_email,
                name=display_name,
                role='superadmin',
                is_active=True,
                email_verified=True,
            )
            user.set_password(secrets.token_urlsafe(32))
            db.session.add(user)
            db.session.flush()

        db.session.query(AdminInviteToken).filter_by(id=self.id).update(
            {AdminInviteToken.used_by_id: user.id}, synchronize_session=False
        )
        db.session.commit()
        return True, f'Welcome! {user.email} is now Super Administrator of Imole Media House.', user

    def redeem(self, user) -> tuple[bool, str]:
        """Atomically consume this one-time invite and promote `user`."""
        now = datetime.now(timezone.utc)
        if self.is_expired:
            return False, 'This invitation link has expired.'

        issuer = self.created_by
        if (not issuer or not issuer.is_active or not issuer.is_admin
                or self.role not in self.VALID_ROLES
                or (self.role == 'superadmin' and not issuer.is_superadmin)):
            return False, 'The sender no longer has permission to grant this role.'
        if (not user.is_active or not user.email_verified or user.is_staff
                or self.recipient != user.email.lower()):
            return False, 'Sign in with the verified reader account that received this invitation.'

        # Atomic conditional UPDATE prevents race-condition double redemption
        updated = (
            db.session.query(AdminInviteToken)
            .filter(AdminInviteToken.id == self.id, AdminInviteToken.is_used.is_(False),
                    AdminInviteToken.expires_at > now)
            .update({
                AdminInviteToken.is_used: True,
                AdminInviteToken.used_by_id: user.id,
                AdminInviteToken.used_at: now,
            }, synchronize_session=False)
        )
        if updated != 1:
            db.session.rollback()
            return False, 'This one-time invitation link has already been used.'

        user.role = self.role
        user.is_active = True
        db.session.commit()
        return True, f'Welcome! Your account has been upgraded to {self.role_display}.'

