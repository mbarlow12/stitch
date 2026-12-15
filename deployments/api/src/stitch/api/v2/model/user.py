from __future__ import annotations
from sqlalchemy import (
    String,
    UniqueConstraint,
    Table,
    Column,
    ForeignKey,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base
from .source import V2Source
from .visibility import VisibilityORM

_user_visibilities = Table(
    "user_visibilities",
    Base.metadata,
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Column("visibility_id", ForeignKey(VisibilityORM.id), primary_key=True),
)


class V2User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("sub", name="uq_users_sub"),)

    user_id: Mapped[int] = mapped_column(name="id", primary_key=True)
    sub: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)

    visibilities: Mapped[list[VisibilityORM]] = relationship(
        VisibilityORM, secondary=_user_visibilities, lazy="selectin"
    )

    visible_sources: Mapped[list[V2Source]] = relationship(
        secondary=_user_visibilities,
        primaryjoin=user_id == _user_visibilities.c.id,
        viewonly=True,
        lazy="selectin",
    )
