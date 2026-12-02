"""Integration coverage for lot receipts, FEFO issues and batch controls."""

from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from veristock.app import create_app
from veristock.auth.tokens import TokenService
from veristock.core.config import Environment, Settings
from veristock.core.database import Base
from veristock.identity import (
    MembershipRole,
    Organization,
    OrganizationMembership,
    Permission,
    Role,
    RolePermission,
    User,
)
from veristock.inventory.models import InventoryItem
from veristock.organizations.models import Branch


def test_batch_receiving_fefo_issue_and_quarantine(tmp_path) -> None:
    import asyncio

    database_url = f"sqlite+aiosqlite:///{tmp_path / 'batches.db'}"
    engine = create_async_engine(database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    user_id, reviewer_id, org_id, branch_id, item_id = (str(uuid4()) for _ in range(5))
    membership_id, reviewer_membership_id, role_id = (str(uuid4()) for _ in range(3))
    permissions = {
        code: str(uuid4()) for code in ("inventory.manage", "inventory.read", "sales.record")
    }

    async def seed() -> None:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with factory() as session:
            session.add_all(
                [
                    User(id=user_id, identifier="batch@example.com", password_hash="x"),
                    User(id=reviewer_id, identifier="reviewer@example.com", password_hash="x"),
                    Organization(id=org_id, kind="client", legal_name="Batch Tenant"),
                    OrganizationMembership(
                        id=membership_id, organization_id=org_id, user_id=user_id, status="active"
                    ),
                    OrganizationMembership(
                        id=reviewer_membership_id,
                        organization_id=org_id,
                        user_id=reviewer_id,
                        status="active",
                    ),
                    Role(
                        id=role_id, code="client_operator", name="Client Operator", scope="client"
                    ),
                    MembershipRole(membership_id=membership_id, role_id=role_id),
                    MembershipRole(membership_id=reviewer_membership_id, role_id=role_id),
                    Branch(id=branch_id, organization_id=org_id, code="MAIN", name="Main"),
                    InventoryItem(
                        id=item_id,
                        organization_id=org_id,
                        sku="BATCH-1",
                        name="Milk",
                        base_unit_code="EA",
                        status="active",
                    ),
                ]
            )
            for code, permission_id in permissions.items():
                session.add(Permission(id=permission_id, code=code, description=code))
                session.add(RolePermission(role_id=role_id, permission_id=permission_id))
            await session.commit()

    asyncio.run(seed())
    settings = Settings(environment=Environment.TEST, database_url=database_url)
    tokens = TokenService("x" * 32)
    token = tokens.create(user_id, timedelta(minutes=10), token_type="access")
    headers = {"Authorization": f"Bearer {token}", "X-Organization-ID": org_id}
    reviewer_token = tokens.create(reviewer_id, timedelta(minutes=10), token_type="access")
    reviewer_headers = {"Authorization": f"Bearer {reviewer_token}", "X-Organization-ID": org_id}
    today = date.today()
    with TestClient(create_app(settings, access_token_service=tokens)) as client:
        later = client.post(
            "/api/inventory/batches/receive",
            headers=headers,
            json={
                "branch_id": branch_id,
                "item_id": item_id,
                "lot_code": "LOT-LATE",
                "quantity": "5",
                "expiry_date": (today + timedelta(days=30)).isoformat(),
                "idempotency_key": "batch-receive-late-01",
            },
        )
        earlier = client.post(
            "/api/inventory/batches/receive",
            headers=headers,
            json={
                "branch_id": branch_id,
                "item_id": item_id,
                "lot_code": "LOT-EARLY",
                "quantity": "3",
                "expiry_date": (today + timedelta(days=10)).isoformat(),
                "idempotency_key": "batch-receive-early-01",
            },
        )
        assert later.status_code == 201, later.text
        assert earlier.status_code == 201, earlier.text

        # Ordinary sales must also consume the same batch ledger using FEFO.
        sale = client.post(
            "/api/sales",
            headers=headers,
            json={
                "branch_id": branch_id,
                "idempotency_key": "batch-linked-sale-0001",
                "lines": [{"item_id": item_id, "quantity": "1", "unit_code": "EA"}],
            },
        )
        assert sale.status_code == 201, sale.text
        ledger = client.get("/api/inventory/movements", headers=headers)
        assert ledger.status_code == 200, ledger.text
        sale_movements = [row for row in ledger.json() if row["source_id"] == sale.json()["id"]]
        assert len(sale_movements) == 1
        assert sale_movements[0]["batch_id"] == earlier.json()["id"]
        listed = client.get("/api/inventory/batches", headers=headers, params={"item_id": item_id})
        assert listed.status_code == 200, listed.text
        early_balance = next(row for row in listed.json() if row["id"] == earlier.json()["id"])
        assert Decimal(early_balance["quantity_on_hand"]) == Decimal("2.0000")

        missing_batch = client.post(
            "/api/inventory/adjustments",
            headers=headers,
            json={
                "branch_id": branch_id,
                "item_id": item_id,
                "quantity_delta": "-1",
                "unit_code": "EA",
                "reason": "Correct a verified batch count discrepancy",
                "idempotency_key": "batch-adjustment-missing-01",
            },
        )
        assert missing_batch.status_code == 422
        batch_adjustment = client.post(
            "/api/inventory/adjustments",
            headers=headers,
            json={
                "branch_id": branch_id,
                "item_id": item_id,
                "batch_id": later.json()["id"],
                "quantity_delta": "-1",
                "unit_code": "EA",
                "reason": "Write off one damaged unit from this lot",
                "idempotency_key": "batch-adjustment-late-01",
            },
        )
        assert batch_adjustment.status_code == 201, batch_adjustment.text
        assert batch_adjustment.json()["batch_id"] == later.json()["id"]
        batch_reversal = client.post(
            f"/api/inventory/movements/{batch_adjustment.json()['movement_id']}/reversal",
            headers=headers,
            json={
                "reason": "Restore the unit after correcting the damage record",
                "idempotency_key": "batch-adjustment-reversal-01",
            },
        )
        assert batch_reversal.status_code == 201, batch_reversal.text
        assert batch_reversal.json()["batch_id"] == later.json()["id"]
        listed_after_reversal = client.get(
            "/api/inventory/batches", headers=headers, params={"item_id": item_id}
        )
        late_after_reversal = next(
            row for row in listed_after_reversal.json() if row["id"] == later.json()["id"]
        )
        assert Decimal(late_after_reversal["quantity_on_hand"]) == Decimal("5.0000")

        expired = client.post(
            "/api/inventory/batches/receive",
            headers=headers,
            json={
                "branch_id": branch_id,
                "item_id": item_id,
                "lot_code": "LOT-EXPIRED",
                "quantity": "2",
                "expiry_date": (today - timedelta(days=1)).isoformat(),
                "idempotency_key": "batch-receive-expired-01",
            },
        )
        assert expired.status_code == 201, expired.text
        expiry_report = client.get(
            "/api/inventory/batches/expiry-risk",
            headers=headers,
            params={"item_id": item_id, "as_of_date": today.isoformat()},
        )
        assert expiry_report.status_code == 200, expiry_report.text
        expiry_data = expiry_report.json()
        assert expiry_data["line_count"] == 3
        expired_line = next(
            row for row in expiry_data["lines"] if row["batch_id"] == expired.json()["id"]
        )
        assert expired_line["risk_bucket"] == "expired"
        assert Decimal(expired_line["uncosted_quantity"]) == Decimal("2.0000")
        assert expiry_data["valuation_policy"].startswith("remaining_fifo_cost_layers_only")

        # Write-offs require independent approval and post stock plus FIFO cost atomically.
        writeoff = client.post(
            "/api/inventory/writeoffs",
            headers=headers,
            json={
                "reference": "WO-EXPIRED-001",
                "branch_id": branch_id,
                "reason": "Dispose of expired product after inspection",
                "idempotency_key": "writeoff-expired-request-01",
                "lines": [
                    {
                        "item_id": item_id,
                        "batch_id": expired.json()["id"],
                        "quantity": "1",
                        "reason_code": "expired",
                        "evidence_reference": "inspection:EX-001",
                    }
                ],
            },
        )
        assert writeoff.status_code == 201, writeoff.text
        writeoff_id = writeoff.json()["id"]
        submitted = client.post(f"/api/inventory/writeoffs/{writeoff_id}/submit", headers=headers)
        assert submitted.status_code == 200, submitted.text
        self_approval = client.post(
            f"/api/inventory/writeoffs/{writeoff_id}/approve",
            headers=headers,
            json={"reason": "Cannot approve my own request"},
        )
        assert self_approval.status_code == 403
        approved = client.post(
            f"/api/inventory/writeoffs/{writeoff_id}/approve",
            headers=reviewer_headers,
            json={"reason": "Expiry verified against physical label"},
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "approved"
        posted = client.post(
            f"/api/inventory/writeoffs/{writeoff_id}/post", headers=reviewer_headers
        )
        assert posted.status_code == 200, posted.text
        assert posted.json()["status"] == "posted"
        posted_replay = client.post(
            f"/api/inventory/writeoffs/{writeoff_id}/post", headers=reviewer_headers
        )
        assert posted_replay.status_code == 200
        assert posted_replay.json()["posted_at"] == posted.json()["posted_at"]
        after_writeoff_batches = client.get(
            "/api/inventory/batches", headers=headers, params={"item_id": item_id}
        )
        expired_after = next(
            row for row in after_writeoff_batches.json() if row["id"] == expired.json()["id"]
        )
        assert Decimal(expired_after["quantity_on_hand"]) == Decimal("1.0000")
        movements = client.get("/api/inventory/movements", headers=headers)
        writeoff_movements = [
            row
            for row in movements.json()
            if row["source_type"] == "stock_writeoff" and row["source_id"] == writeoff_id
        ]
        assert len(writeoff_movements) == 1
        assert Decimal(writeoff_movements[0]["quantity_delta"]) == Decimal("-1.0000")

        issue_payload = {
            "branch_id": branch_id,
            "item_id": item_id,
            "quantity": "4",
            "idempotency_key": "batch-issue-fefo-01",
        }
        issued = client.post(
            "/api/inventory/batches/issue-fefo", headers=headers, json=issue_payload
        )
        assert issued.status_code == 201, issued.text
        assert issued.json()["allocations"] == [
            {"batch_id": earlier.json()["id"], "quantity": "2.0000"},
            {"batch_id": later.json()["id"], "quantity": "2.0000"},
        ]
        replay = client.post(
            "/api/inventory/batches/issue-fefo", headers=headers, json=issue_payload
        )
        assert replay.status_code == 201, replay.text
        assert replay.json()["movement_ids"] == issued.json()["movement_ids"]

        quarantined = client.patch(
            f"/api/inventory/batches/{later.json()['id']}/status",
            headers=headers,
            json={"status": "quarantined"},
        )
        assert quarantined.status_code == 200, quarantined.text
        blocked = client.post(
            "/api/inventory/batches/issue-fefo",
            headers=headers,
            json={
                "branch_id": branch_id,
                "item_id": item_id,
                "quantity": "1",
                "idempotency_key": "batch-issue-quarantine-01",
            },
        )
        assert blocked.status_code == 409

    asyncio.run(engine.dispose())
