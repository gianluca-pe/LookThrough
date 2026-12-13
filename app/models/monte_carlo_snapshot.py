"""Named historical runs. Only the title and notes are editable."""
from datetime import date, datetime
from secrets import token_hex

from sqlalchemy import CheckConstraint, UniqueConstraint, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.conventions import utc_now
from app.extensions import db
from app.models.types import UTCDateTime


class MonteCarloSnapshot(db.Model):
    __tablename__ = 'monte_carlo_snapshots'

    __table_args__ = (
        UniqueConstraint('portfolio_id', 'slot', name='uq_monte_carlo_slot'),
        CheckConstraint('slot BETWEEN 1 AND 10', name='slot_range'),
    )

    slot: Mapped[int]
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: token_hex(16))
    portfolio_id: Mapped[int] = mapped_column(ForeignKey('portfolios.id'), index=True)
    name: Mapped[str] = mapped_column(String(160))
    notes: Mapped[str] = mapped_column(Text)
    as_of_date: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    payload_json: Mapped[str] = mapped_column(Text)
    checksum: Mapped[str] = mapped_column(String(64))
    paths_text: Mapped[str] = mapped_column(Text, deferred=True)
