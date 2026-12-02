"""Self-service organization creation, discovery and membership requests."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from veristock.identity.authorization import (
    MembershipRole,
    Organization,
    OrganizationMembership,
    Role,
)
from veristock.identity.authorization_dependencies import (
    get_current_user,
    get_db_session,
    require_permission,
)
from veristock.identity.models import User
from veristock.organizations.join_requests import OrganizationJoinRequest
from veristock.organizations.models import Branch, BranchMembership, OrganizationContact

router = APIRouter(prefix="/organizations", tags=["organization-self-service"])


class SelfServiceOrganizationCreate(BaseModel):
    legal_name: str = Field(min_length=2, max_length=240)
    trading_name: str | None = Field(default=None, max_length=240)
    timezone: str = Field(default="Africa/Nairobi", max_length=64)
    branch_name: str = Field(default="Main Branch", min_length=2, max_length=180)
    branch_code: str = Field(default="MAIN", min_length=1, max_length=40)
    town: str | None = Field(default=None, max_length=120)
    county: str | None = Field(default=None, max_length=120)
    contact_name: str = Field(min_length=2, max_length=180)
    contact_phone: str | None = Field(default=None, max_length=40)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Unknown IANA timezone") from exc
        return value

    @field_validator("branch_code")
    @classmethod
    def normalize_branch_code(cls, value: str) -> str:
        value = value.strip().upper()
        if not value:
            raise ValueError("Branch code cannot be blank")
        return value


class SelfServiceOrganizationRead(BaseModel):
    id: str
    kind: str
    legal_name: str
    trading_name: str | None
    timezone: str


class OrganizationDiscoveryItem(BaseModel):
    id: str
    legal_name: str
    trading_name: str | None
    timezone: str


class JoinRequestCreate(BaseModel):
    requested_role_code: str = Field(
        default="field_counter", pattern="^(field_counter|client_readonly)$"
    )


class JoinRequestRead(BaseModel):
    id: str
    organization_id: str
    requester_user_id: str
    requester_identifier: str
    requested_role_code: str
    status: str
    created_at: datetime


class JoinRequestDecision(BaseModel):
    action: str = Field(pattern="^(approve|reject)$")


ClientMemberManager = Annotated[Organization, Depends(require_permission("employee.invite"))]


@router.post("/self-service", response_model=SelfServiceOrganizationRead, status_code=201)
async def create_organization_self_service(
    payload: SelfServiceOrganizationCreate,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SelfServiceOrganizationRead:
    """Create a client tenant and grant its creator client_admin atomically."""
    client_admin = await session.scalar(
        select(Role).where(Role.code == "client_admin", Role.scope == "client")
    )
    if client_admin is None:
        raise HTTPException(
            status_code=503, detail="Organization administrator role is not configured"
        )

    organization = Organization(
        id=str(uuid4()),
        kind="client",
        legal_name=payload.legal_name.strip(),
        trading_name=payload.trading_name.strip() if payload.trading_name else None,
        timezone=payload.timezone,
        status="active",
    )
    membership = OrganizationMembership(
        id=str(uuid4()), organization_id=organization.id, user_id=user.id, status="active"
    )
    branch = Branch(
        id=str(uuid4()),
        organization_id=organization.id,
        code=payload.branch_code,
        name=payload.branch_name.strip(),
        town=payload.town,
        county=payload.county,
        status="active",
    )
    session.add_all(
        [
            organization,
            membership,
            branch,
            OrganizationContact(
                id=str(uuid4()),
                organization_id=organization.id,
                full_name=payload.contact_name.strip(),
                email=user.identifier,
                phone=payload.contact_phone,
                is_primary=True,
                status="active",
            ),
        ]
    )
    await session.flush()
    session.add_all(
        [
            MembershipRole(id=str(uuid4()), membership_id=membership.id, role_id=client_admin.id),
            BranchMembership(
                id=str(uuid4()),
                organization_id=organization.id,
                branch_id=branch.id,
                membership_id=membership.id,
                assigned_by_user_id=user.id,
            ),
        ]
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Could not create this organization; check the branch code and try again",
        ) from exc
    return SelfServiceOrganizationRead(
        id=organization.id,
        kind=organization.kind,
        legal_name=organization.legal_name,
        trading_name=organization.trading_name,
        timezone=organization.timezone,
    )


@router.get("/discover", response_model=list[OrganizationDiscoveryItem])
async def discover_organizations(
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    q: str = Query(min_length=2, max_length=120),
    limit: int = Query(default=20, ge=1, le=50),
) -> list[OrganizationDiscoveryItem]:
    """Find active client organizations by public business name."""
    needle = f"%{q.strip()}%"
    rows = await session.scalars(
        select(Organization)
        .where(
            Organization.kind == "client",
            Organization.status == "active",
            (Organization.legal_name.ilike(needle) | Organization.trading_name.ilike(needle)),
        )
        .order_by(Organization.legal_name)
        .limit(limit)
    )
    return [
        OrganizationDiscoveryItem(
            id=row.id,
            legal_name=row.legal_name,
            trading_name=row.trading_name,
            timezone=row.timezone,
        )
        for row in rows
    ]


@router.post("/{organization_id}/join-requests", response_model=JoinRequestRead, status_code=201)
async def request_organization_membership(
    organization_id: str,
    payload: JoinRequestCreate,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> JoinRequestRead:
    organization = await session.scalar(
        select(Organization)
        .where(
            Organization.id == organization_id,
            Organization.kind == "client",
            Organization.status == "active",
        )
        .with_for_update()
    )
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    membership = await session.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user.id,
        )
    )
    if membership is not None and membership.status == "active":
        raise HTTPException(status_code=409, detail="You are already a member of this organization")
    existing = await session.scalar(
        select(OrganizationJoinRequest).where(
            OrganizationJoinRequest.organization_id == organization_id,
            OrganizationJoinRequest.requester_user_id == user.id,
            OrganizationJoinRequest.status == "pending",
        )
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="Your membership request is already pending")
    request = OrganizationJoinRequest(
        id=str(uuid4()),
        organization_id=organization_id,
        requester_user_id=user.id,
        requested_role_code=payload.requested_role_code,
        status="pending",
    )
    session.add(request)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=409, detail="A pending membership request already exists"
        ) from exc
    await session.refresh(request)
    return JoinRequestRead(
        id=request.id,
        organization_id=request.organization_id,
        requester_user_id=user.id,
        requester_identifier=user.identifier,
        requested_role_code=request.requested_role_code,
        status=request.status,
        created_at=request.created_at,
    )


@router.get("/join-requests", response_model=list[JoinRequestRead])
async def list_organization_join_requests(
    organization: ClientMemberManager,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    status: str = Query(default="pending", pattern="^(pending|approved|rejected|all)$"),
) -> list[JoinRequestRead]:
    statement = (
        select(OrganizationJoinRequest, User.identifier)
        .join(User, User.id == OrganizationJoinRequest.requester_user_id)
        .where(OrganizationJoinRequest.organization_id == organization.id)
    )
    if status != "all":
        statement = statement.where(OrganizationJoinRequest.status == status)
    rows = (
        await session.execute(statement.order_by(OrganizationJoinRequest.created_at.desc()))
    ).all()
    return [
        JoinRequestRead(
            id=row.id,
            organization_id=row.organization_id,
            requester_user_id=row.requester_user_id,
            requester_identifier=identifier,
            requested_role_code=row.requested_role_code,
            status=row.status,
            created_at=row.created_at,
        )
        for row, identifier in rows
    ]


@router.post("/join-requests/{request_id}/decision", response_model=JoinRequestRead)
async def decide_organization_join_request(
    request_id: str,
    payload: JoinRequestDecision,
    organization: ClientMemberManager,
    actor: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> JoinRequestRead:
    request = await session.scalar(
        select(OrganizationJoinRequest)
        .where(
            OrganizationJoinRequest.id == request_id,
            OrganizationJoinRequest.organization_id == organization.id,
            OrganizationJoinRequest.status == "pending",
        )
        .with_for_update()
    )
    if request is None:
        raise HTTPException(status_code=404, detail="Pending membership request not found")
    requester = await session.get(User, request.requester_user_id)
    if requester is None or requester.status != "active":
        raise HTTPException(status_code=409, detail="Applicant account is unavailable")
    if payload.action == "approve":
        role = await session.scalar(
            select(Role).where(Role.code == request.requested_role_code, Role.scope == "client")
        )
        if role is None or role.code not in {"field_counter", "client_readonly"}:
            raise HTTPException(status_code=409, detail="Requested role is not available")
        membership = await session.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization.id,
                OrganizationMembership.user_id == requester.id,
            )
        )
        if membership is None:
            membership = OrganizationMembership(
                id=str(uuid4()),
                organization_id=organization.id,
                user_id=requester.id,
                status="active",
            )
            session.add(membership)
            await session.flush()
        elif membership.status == "suspended":
            raise HTTPException(status_code=403, detail="Membership is suspended")
        else:
            membership.status = "active"
        grant = await session.scalar(
            select(MembershipRole.id).where(
                MembershipRole.membership_id == membership.id, MembershipRole.role_id == role.id
            )
        )
        if grant is None:
            session.add(
                MembershipRole(id=str(uuid4()), membership_id=membership.id, role_id=role.id)
            )
    request.status = "approved" if payload.action == "approve" else "rejected"
    request.reviewed_by_user_id = actor.id
    request.reviewed_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(request)
    return JoinRequestRead(
        id=request.id,
        organization_id=request.organization_id,
        requester_user_id=request.requester_user_id,
        requester_identifier=requester.identifier,
        requested_role_code=request.requested_role_code,
        status=request.status,
        created_at=request.created_at,
    )
