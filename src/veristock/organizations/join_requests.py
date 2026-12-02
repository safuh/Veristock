"""Organization self-service membership requests."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from veristock.core.database import Base


class OrganizationJoinRequest(Base):
    """A user-requested membership awaiting a decision by that tenant's admins."""

    __tablename__ = "organization_join_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_org_join_requests_status",
        ),
        CheckConstraint(
            "requested_role_code IN ('field_counter', 'client_readonly')",
            name="ck_org_join_requests_role",
        ),
        Index("ix_org_join_requests_org_status", "organization_id", "status"),
        Index(
            "uq_org_join_request_pending",
            "organization_id",
            "requester_user_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    requester_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    requested_role_code: Mapped[str] = mapped_column(
        String(80), nullable=False, default="field_counter"
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
