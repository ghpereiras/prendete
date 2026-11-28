import hashlib
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.config import settings
from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    first_name: Mapped[str] = mapped_column(String(255), nullable=False)
    last_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Null for accounts created through Google sign-in that never set a password.
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    language: Mapped[str] = mapped_column(String(5), nullable=False, server_default="es", default="es")
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    avatar: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # Demo accounts (see app/guests.py): the visitor's own guest account and the made-up friends created with it.
    # Nothing they own is real, and none of it is reachable by regular users (and vice versa).
    is_guest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # Set only on the made-up friends: the guest they were created for. Deleting that guest deletes them too.
    guest_of_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    events: Mapped[list["Event"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    attendances: Mapped[list["Attendee"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    push_subscriptions: Mapped[list["PushSubscription"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    @property
    def avatar_url(self) -> str | None:
        if self.avatar is None:
            return None
        # The endpoint is cached 24h (see get_user_avatar) — a content hash in
        # the query string busts that cache automatically whenever the image
        # actually changes, instead of every viewer being stuck with whatever
        # was cached under the same bare /users/{id}/avatar URL.
        version = hashlib.md5(self.avatar).hexdigest()[:8]
        return f"/users/{self.id}/avatar?v={version}"

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def is_admin(self) -> bool:
        return self.email_verified_at is not None and self.email.lower() in settings.admin_email_list

    @property
    def has_password(self) -> bool:
        return self.hashed_password is not None
