"""Add controlled stock write-off workflow and movement source."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039_stock_writeoffs"
down_revision: str | None = "0038_inventory_valuation_snapshots"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "stock_writeoffs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "branch_id",
            sa.String(36),
            sa.ForeignKey("branches.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("reference", sa.String(80), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column(
            "requested_by_user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "approved_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT")
        ),
        sa.Column(
            "posted_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT")
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("posted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status IN ('draft', 'submitted', 'approved', 'rejected', 'posted', 'cancelled')",
            name="ck_stock_writeoffs_status",
        ),
        sa.UniqueConstraint("organization_id", "reference", name="uq_stock_writeoffs_reference"),
        sa.UniqueConstraint(
            "organization_id", "idempotency_key", name="uq_stock_writeoffs_idempotency"
        ),
    )
    op.create_index(
        "ix_stock_writeoffs_org_status", "stock_writeoffs", ["organization_id", "status"]
    )
    op.create_table(
        "stock_writeoff_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "writeoff_id",
            sa.String(36),
            sa.ForeignKey("stock_writeoffs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "item_id",
            sa.String(36),
            sa.ForeignKey("inventory_items.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "batch_id", sa.String(36), sa.ForeignKey("inventory_batches.id", ondelete="RESTRICT")
        ),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit_code", sa.String(24), nullable=False),
        sa.Column("reason_code", sa.String(16), nullable=False),
        sa.Column("evidence_reference", sa.String(500)),
        sa.CheckConstraint("quantity > 0", name="ck_stock_writeoff_lines_positive_quantity"),
        sa.CheckConstraint(
            "reason_code IN ('damaged', 'expired', 'recalled', 'other')",
            name="ck_stock_writeoff_lines_reason_code",
        ),
        sa.UniqueConstraint(
            "writeoff_id", "item_id", "batch_id", name="uq_stock_writeoff_line_scope"
        ),
    )
    op.create_table(
        "stock_writeoff_decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "writeoff_id",
            sa.String(36),
            sa.ForeignKey("stock_writeoffs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column(
            "actor_user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "decision IN ('approved', 'rejected')", name="ck_stock_writeoff_decisions_type"
        ),
        sa.UniqueConstraint(
            "writeoff_id", "actor_user_id", name="uq_stock_writeoff_decision_actor"
        ),
    )
    with op.batch_alter_table("stock_movements") as batch:
        batch.drop_constraint("ck_stock_movements_source_type", type_="check")
        batch.create_check_constraint(
            "ck_stock_movements_source_type",
            "source_type IN ('opening_balance', 'sale', 'stocktake_adjustment', 'reversal', "
            "'manual_adjustment', 'batch_receipt', 'batch_issue', 'stock_transfer', "
            "'purchase_receipt', 'supplier_return', 'stock_writeoff')",
        )


def downgrade() -> None:
    with op.batch_alter_table("stock_movements") as batch:
        batch.drop_constraint("ck_stock_movements_source_type", type_="check")
        batch.create_check_constraint(
            "ck_stock_movements_source_type",
            "source_type IN ('opening_balance', 'sale', 'stocktake_adjustment', 'reversal', "
            "'manual_adjustment', 'batch_receipt', 'batch_issue', 'stock_transfer', "
            "'purchase_receipt', 'supplier_return')",
        )
    op.drop_table("stock_writeoff_decisions")
    op.drop_table("stock_writeoff_lines")
    op.drop_index("ix_stock_writeoffs_org_status", table_name="stock_writeoffs")
    op.drop_table("stock_writeoffs")
