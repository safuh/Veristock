from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from veristock.app import create_app
from veristock.core.config import Environment, Settings
from veristock.core.database import Base
from veristock.identity.authorization import Permission, Role, RolePermission


@pytest.mark.asyncio
async def test_self_service_organization_and_join_request_flow(tmp_path: Path) -> None:
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'self-service.db'}"
    engine = create_async_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with sessions() as session:
            admin_role = Role(
                id="role-admin", code="client_admin", name="Client Administrator", scope="client"
            )
            counter_role = Role(
                id="role-counter", code="field_counter", name="Field Counter", scope="client"
            )
            readonly_role = Role(
                id="role-readonly", code="client_readonly", name="Read Only", scope="client"
            )
            invite_permission = Permission(
                id="permission-invite",
                code="employee.invite",
                description="Invite organization members",
            )
            session.add_all([admin_role, counter_role, readonly_role, invite_permission])
            session.add(
                RolePermission(
                    id="grant-invite", role_id=admin_role.id, permission_id=invite_permission.id
                )
            )
            await session.commit()

        settings = Settings(
            environment=Environment.TEST,
            database_url=database_url,
            jwt_secret_key="self-service-test-secret-key-which-is-long-enough",
            allow_self_registration=True,
        )
        with TestClient(create_app(settings)) as client:
            owner_signup = client.post(
                "/api/auth/register",
                json={"identifier": "owner@example.com", "password": "owner-password-123"},
            )
            assert owner_signup.status_code == 201
            owner_login = client.post(
                "/api/auth/login",
                json={"identifier": "owner@example.com", "password": "owner-password-123"},
            )
            assert owner_login.status_code == 200
            owner_token = owner_login.json()["access_token"]
            owner_headers = {"Authorization": f"Bearer {owner_token}"}

            created = client.post(
                "/api/organizations/self-service",
                headers=owner_headers,
                json={
                    "legal_name": "Acme Distribution Limited",
                    "trading_name": "Acme Distribution",
                    "contact_name": "Acme Owner",
                    "branch_name": "Kilifi Main",
                    "branch_code": "KLF-01",
                    "town": "Kilifi",
                    "county": "Kilifi",
                },
            )
            assert created.status_code == 201, created.text
            organization_id = created.json()["id"]

            owner_identity = client.get("/api/identity/me", headers=owner_headers)
            assert any(
                org["id"] == organization_id for org in owner_identity.json()["organizations"]
            )

            member_signup = client.post(
                "/api/auth/register",
                json={"identifier": "counter@example.com", "password": "counter-password-123"},
            )
            assert member_signup.status_code == 201
            member_login = client.post(
                "/api/auth/login",
                json={"identifier": "counter@example.com", "password": "counter-password-123"},
            )
            member_token = member_login.json()["access_token"]
            member_headers = {"Authorization": f"Bearer {member_token}"}

            discovered = client.get(
                "/api/organizations/discover?q=Acme",
                headers=member_headers,
            )
            assert discovered.status_code == 200
            assert discovered.json()[0]["id"] == organization_id

            requested = client.post(
                f"/api/organizations/{organization_id}/join-requests",
                headers=member_headers,
                json={"requested_role_code": "field_counter"},
            )
            assert requested.status_code == 201, requested.text

            admin_context = {**owner_headers, "X-Organization-ID": organization_id}
            inbox = client.get("/api/organizations/join-requests", headers=admin_context)
            assert inbox.status_code == 200
            assert inbox.json()[0]["requester_identifier"] == "counter@example.com"

            decision = client.post(
                f"/api/organizations/join-requests/{requested.json()['id']}/decision",
                headers=admin_context,
                json={"action": "approve"},
            )
            assert decision.status_code == 200, decision.text
            member_identity = client.get("/api/identity/me", headers=member_headers)
            assert any(
                org["id"] == organization_id for org in member_identity.json()["organizations"]
            )
    finally:
        await engine.dispose()
