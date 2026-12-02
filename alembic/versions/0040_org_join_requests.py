"""Create organization membership request workflow."""

import sqlalchemy as sa
from alembic import op

revision: str = "0040_org_join_requests"
down_revision: str | None = "0039_stock_writeoffs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organization_join_requests",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "requester_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "requested_role_code",
            sa.String(length=80),
            nullable=False,
            server_default="field_counter",
        ),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column(
            "reviewed_by_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_org_join_requests_status",
        ),
        sa.CheckConstraint(
            "requested_role_code IN ('field_counter', 'client_readonly')",
            name="ck_org_join_requests_role",
        ),
    )
    op.create_index(
        "ix_org_join_requests_org_status",
        "organization_join_requests",
        ["organization_id", "status"],
    )
    op.create_index(
        "uq_org_join_request_pending",
        "organization_join_requests",
        ["organization_id", "requester_user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
        sqlite_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index("uq_org_join_request_pending", table_name="organization_join_requests")
    op.drop_index("ix_org_join_requests_org_status", table_name="organization_join_requests")
    op.drop_table("organization_join_requests")
