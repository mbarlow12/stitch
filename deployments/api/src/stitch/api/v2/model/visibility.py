from __future__ import annotations
from deployments.api.src.stitch.api.db.model.types import PORTABLE_BIGINT
from typing import ClassVar
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, declared_attr

from .base import Base


class VisibilityORM(Base):
    __resource_name__: ClassVar[str] = "oil_gas_field"

    @declared_attr.directive
    @classmethod
    def __tablename__(cls) -> str:
        return f"stitch_{cls.__resource_name__}_resources"

    id: Mapped[int] = mapped_column(
        PORTABLE_BIGINT, primary_key=True, autoincrement=True
    )
    visibility: Mapped[str] = mapped_column(String(128), nullable=False)
