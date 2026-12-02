"""One-time bootstrap for the initial Veristock platform owner.

Run after applying Alembic migrations:
    BOOTSTRAP_ADMIN_EMAIL=... BOOTSTRAP_ADMIN_PASSWORD=... \\
        uv run python scripts/bootstrap_platform_admin.py

The password is read only from the environment; it is never accepted as a CLI
argument or printed. The operation is idempotent for the same account.
"""

import asyncio
import os
import sys
from decimal import Decimal

from sqlalchemy import select

from veristock.auth import PasswordHasher
from veristock.core.config import get_settings
from veristock.core.database import create_engine, create_session_factory
from veristock.identity import (
    MembershipRole,
    Organization,
    OrganizationMembership,
    Role,
    User,
)
from veristock.inventory.models import InventoryItem, StockBalance, StockMovement
from veristock.organizations.models import Branch, BranchMembership
from veristock.stocktaking.models import Stocktake, StocktakeRound, StocktakeScopeItem


async def bootstrap() -> None:
    """Create the platform owner and an idempotent field-app demo workspace."""
    identifier = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
    password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    if not identifier or not password:
        raise SystemExit(
            "Set BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD in the environment."
        )
    if len(password) < 12:
        raise SystemExit("BOOTSTRAP_ADMIN_PASSWORD must contain at least 12 characters.")

    settings = get_settings()
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            organizations = list(
                (
                    await session.scalars(
                        select(Organization).where(Organization.kind == "platform")
                    )
                ).all()
            )
            if len(organizations) > 1:
                raise SystemExit(
                    "More than one platform organization exists; resolve this manually."
                )
            if organizations:
                platform = organizations[0]
            else:
                platform = Organization(
                    kind="platform",
                    legal_name="Veristock",
                    trading_name="Veristock",
                    timezone="Africa/Nairobi",
                )
                session.add(platform)
                await session.flush()

            user = await session.scalar(select(User).where(User.identifier == identifier))
            if user is None:
                user = User(
                    identifier=identifier,
                    password_hash=PasswordHasher().hash(password),
                    status="active",
                )
                session.add(user)
                await session.flush()
            elif user.status != "active":
                raise SystemExit(
                    "The requested user exists but is not active; reactivate it explicitly."
                )

            membership = await session.scalar(
                select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == platform.id,
                    OrganizationMembership.user_id == user.id,
                )
            )
            if membership is None:
                membership = OrganizationMembership(
                    organization_id=platform.id,
                    user_id=user.id,
                    status="active",
                )
                session.add(membership)
                await session.flush()
            elif membership.status != "active":
                raise SystemExit(
                    "The platform membership exists but is not active; resolve it explicitly."
                )

            owner_role = await session.scalar(
                select(Role).where(Role.code == "platform_owner", Role.scope == "platform")
            )
            if owner_role is None:
                raise SystemExit(
                    "The platform_owner role is missing. Apply Alembic migrations first."
                )

            assignment = await session.scalar(
                select(MembershipRole).where(
                    MembershipRole.membership_id == membership.id,
                    MembershipRole.role_id == owner_role.id,
                )
            )
            if assignment is None:
                session.add(
                    MembershipRole(
                        membership_id=membership.id,
                        role_id=owner_role.id,
                    )
                )

            # Give the field app a real client tenant and a small, clearly
            # labelled acceptance dataset. This is safe to run repeatedly.
            demo_client = await session.scalar(
                select(Organization).where(
                    Organization.kind == "client",
                    Organization.legal_name == "Veristock Demo Client",
                )
            )
            if demo_client is None:
                demo_client = Organization(
                    kind="client",
                    legal_name="Veristock Demo Client",
                    trading_name="Veristock Demo Workspace",
                    timezone="Africa/Nairobi",
                )
                session.add(demo_client)
                await session.flush()

            client_membership = await session.scalar(
                select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == demo_client.id,
                    OrganizationMembership.user_id == user.id,
                )
            )
            if client_membership is None:
                client_membership = OrganizationMembership(
                    organization_id=demo_client.id,
                    user_id=user.id,
                    status="active",
                )
                session.add(client_membership)
                await session.flush()
            elif client_membership.status != "active":
                raise SystemExit(
                    "The demo client membership exists but is not active; resolve it explicitly."
                )

            for role_code in ("client_admin", "field_counter"):
                client_role = await session.scalar(
                    select(Role).where(Role.code == role_code, Role.scope == "client")
                )
                if client_role is None:
                    raise SystemExit(f"Required client role is missing: {role_code}")
                client_assignment = await session.scalar(
                    select(MembershipRole).where(
                        MembershipRole.membership_id == client_membership.id,
                        MembershipRole.role_id == client_role.id,
                    )
                )
                if client_assignment is None:
                    session.add(
                        MembershipRole(
                            membership_id=client_membership.id,
                            role_id=client_role.id,
                        )
                    )

            branch = await session.scalar(
                select(Branch).where(
                    Branch.organization_id == demo_client.id,
                    Branch.code == "DEMO-001",
                )
            )
            if branch is None:
                branch = Branch(
                    organization_id=demo_client.id,
                    code="DEMO-001",
                    name="Veristock Demo Branch",
                    town="Kilifi",
                    county="Kilifi",
                    status="active",
                )
                session.add(branch)
                await session.flush()

            branch_assignment = await session.scalar(
                select(BranchMembership).where(
                    BranchMembership.organization_id == demo_client.id,
                    BranchMembership.branch_id == branch.id,
                    BranchMembership.membership_id == client_membership.id,
                )
            )
            if branch_assignment is None:
                session.add(
                    BranchMembership(
                        organization_id=demo_client.id,
                        branch_id=branch.id,
                        membership_id=client_membership.id,
                        assigned_by_user_id=user.id,
                    )
                )

            item = await session.scalar(
                select(InventoryItem).where(
                    InventoryItem.organization_id == demo_client.id,
                    InventoryItem.sku == "DEMO-001",
                )
            )
            if item is None:
                item = InventoryItem(
                    organization_id=demo_client.id,
                    sku="DEMO-001",
                    barcode="290000000001",
                    name="Demo Stock Item",
                    description="Sample item for Veristock field-app acceptance testing",
                    base_unit_code="EA",
                    status="active",
                )
                session.add(item)
                await session.flush()

            balance = await session.scalar(
                select(StockBalance).where(
                    StockBalance.organization_id == demo_client.id,
                    StockBalance.branch_id == branch.id,
                    StockBalance.item_id == item.id,
                )
            )
            if balance is None:
                balance = StockBalance(
                    organization_id=demo_client.id,
                    branch_id=branch.id,
                    item_id=item.id,
                    quantity_on_hand=Decimal("25"),
                    version=1,
                )
                session.add(balance)
                movement = await session.scalar(
                    select(StockMovement).where(
                        StockMovement.organization_id == demo_client.id,
                        StockMovement.idempotency_key == "veristock-demo-opening-balance-001",
                    )
                )
                if movement is None:
                    session.add(
                        StockMovement(
                            organization_id=demo_client.id,
                            branch_id=branch.id,
                            item_id=item.id,
                            quantity_delta=Decimal("25"),
                            unit_code="EA",
                            source_type="opening_balance",
                            reason="Demo opening balance for APK acceptance testing",
                            idempotency_key="veristock-demo-opening-balance-001",
                            actor_user_id=user.id,
                        )
                    )

            stocktake = await session.scalar(
                select(Stocktake).where(
                    Stocktake.organization_id == demo_client.id,
                    Stocktake.reference == "DEMO-ST-001",
                )
            )
            if stocktake is None:
                stocktake = Stocktake(
                    organization_id=demo_client.id,
                    branch_id=branch.id,
                    reference="DEMO-ST-001",
                    blind_count=False,
                    status="open",
                    created_by_user_id=user.id,
                )
                session.add(stocktake)
                await session.flush()

            scope_item = await session.scalar(
                select(StocktakeScopeItem).where(
                    StocktakeScopeItem.stocktake_id == stocktake.id,
                    StocktakeScopeItem.item_id == item.id,
                )
            )
            if scope_item is None:
                session.add(
                    StocktakeScopeItem(
                        organization_id=demo_client.id,
                        stocktake_id=stocktake.id,
                        item_id=item.id,
                        expected_quantity=Decimal("25"),
                        expected_balance_version=balance.version,
                        unit_code="EA",
                    )
                )

            round_record = await session.scalar(
                select(StocktakeRound).where(
                    StocktakeRound.stocktake_id == stocktake.id,
                    StocktakeRound.round_number == 1,
                )
            )
            if round_record is None:
                session.add(
                    StocktakeRound(
                        organization_id=demo_client.id,
                        stocktake_id=stocktake.id,
                        round_number=1,
                        status="open",
                        opened_by_user_id=user.id,
                    )
                )

            await session.commit()
            print(f"Platform owner ready: {identifier} ({user.id})")
            print("Demo client ready: Veristock Demo Client / DEMO-001 / DEMO-ST-001 / 1 item")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(bootstrap())
    except SystemExit:
        raise
    except Exception as exc:
        print(f"Bootstrap failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
