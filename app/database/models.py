"""SQLAlchemy 2.x ORM models for InfraWatch."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base


class ShortenedURL(Base):
    """Represents a shortened URL mapping and its click counter."""

    __tablename__ = "shortened_urls"
    __table_args__ = (
        Index("ix_shortened_urls_created_at", "created_at"),
        CheckConstraint("click_count >= 0", name="ck_shortened_urls_click_count_non_negative"),
        CheckConstraint("length(short_code) > 0", name="ck_shortened_urls_short_code_non_empty"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    original_url: Mapped[str] = mapped_column(Text, nullable=False)
    short_code: Mapped[str] = mapped_column(
        String(16),
        unique=True,
        index=True,
        nullable=False,
    )
    click_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
