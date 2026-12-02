"""Maker-checker stock disposal with batch and FIFO valuation integrity."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from veristock.api.branch_access import accessible_branch_ids, require_branch_assignment
from veristock.identity.authorization import Organization
from veristock.identity.authorization_dependencies import (
    get_current_user,
    get_db_session,
    require_permission,
)
from veristock.identity.models import User
from veristock.inventory.costing import allocate_fifo_cost
from veristock.inventory.models import (
    BatchStockBalance,
    InventoryBatch,
    InventoryItem,
    StockBalance,
    StockMovement,
)
from veristock.inventory.procurement import (
    StockWriteOff,
    StockWriteOffDecision,
    StockWriteOffLine,
)
from veristock.organizations.models import Branch

router = APIRouter(prefix="/inventory/writeoffs", tags=["inventory-writeoffs"])
Manager = Annotated[Organization, Depends(require_permission("inventory.manage"))]
Reader = Annotated[Organization, Depends(require_permission("inventory.read"))]


class WriteOffLineInput(BaseModel):
    item_id: str
    batch_id: str | None = None
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    reason_code: Literal["damaged", "expired", "recalled", "other"]
    evidence_reference: str | None = Field(default=None, max_length=500)


class WriteOffCreate(BaseModel):
    reference: str = Field(min_length=2, max_length=80)
    branch_id: str
    reason: str = Field(min_length=5, max_length=500)
    idempotency_key: str = Field(min_length=8, max_length=128)
    lines: list[WriteOffLineInput] = Field(min_length=1, max_length=200)


class DecisionInput(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 3:
            raise ValueError("Decision reason must contain at least 3 non-whitespace characters")
        return normalized


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _read(record: StockWriteOff) -> dict[str, object]:
    return {
        "id": record.id,
        "reference": record.reference,
        "branch_id": record.branch_id,
        "status": record.status,
        "reason": record.reason,
        "requested_by_user_id": record.requested_by_user_id,
        "approved_by_user_id": record.approved_by_user_id,
        "posted_by_user_id": record.posted_by_user_id,
        "created_at": _utc(record.created_at),
        "submitted_at": _utc(record.submitted_at),
        "approved_at": _utc(record.approved_at),
        "posted_at": _utc(record.posted_at),
        "lines": [
            {
                "id": line.id,
                "item_id": line.item_id,
                "batch_id": line.batch_id,
                "quantity": line.quantity,
                "unit_code": line.unit_code,
                "reason_code": line.reason_code,
                "evidence_reference": line.evidence_reference,
            }
            for line in record.lines
        ],
        "decisions": [
            {
                "id": decision.id,
                "decision": decision.decision,
                "actor_user_id": decision.actor_user_id,
                "reason": decision.reason,
                "created_at": _utc(decision.created_at),
            }
            for decision in record.decisions
        ],
    }


async def _load(
    session: AsyncSession, organization_id: str, writeoff_id: str, *, lock: bool = False
) -> StockWriteOff:
    query = (
        select(StockWriteOff)
        .where(
            StockWriteOff.id == writeoff_id,
            StockWriteOff.organization_id == organization_id,
        )
        .options(selectinload(StockWriteOff.lines), selectinload(StockWriteOff.decisions))
    )
    if lock:
        query = query.with_for_update()
    record = await session.scalar(query)
    if record is None:
        raise HTTPException(status_code=404, detail="Stock write-off not found")
    return record


async def _validate_line(
    session: AsyncSession,
    organization_id: str,
    branch_id: str,
    line: StockWriteOffLine,
    *,
    check_quantity: bool,
) -> tuple[StockBalance, BatchStockBalance | None]:
    item = await session.scalar(
        select(InventoryItem).where(
            InventoryItem.id == line.item_id,
            InventoryItem.organization_id == organization_id,
            InventoryItem.status == "active",
        )
    )
    if item is None or item.base_unit_code != line.unit_code:
        raise HTTPException(status_code=409, detail="Inventory item or unit is no longer valid")
    balance = await session.scalar(
        select(StockBalance)
        .where(
            StockBalance.organization_id == organization_id,
            StockBalance.branch_id == branch_id,
            StockBalance.item_id == line.item_id,
        )
        .with_for_update()
    )
    if balance is None:
        raise HTTPException(status_code=409, detail="Stock balance does not exist")
    tracked = await session.scalar(
        select(InventoryBatch.id)
        .where(
            InventoryBatch.organization_id == organization_id,
            InventoryBatch.branch_id == branch_id,
            InventoryBatch.item_id == line.item_id,
        )
        .limit(1)
    )
    batch_balance: BatchStockBalance | None = None
    if tracked and not line.batch_id:
        raise HTTPException(
            status_code=422, detail="Batch selection is required for batch-tracked items"
        )
    if line.batch_id:
        batch = await session.scalar(
            select(InventoryBatch)
            .where(
                InventoryBatch.id == line.batch_id,
                InventoryBatch.organization_id == organization_id,
                InventoryBatch.branch_id == branch_id,
                InventoryBatch.item_id == line.item_id,
            )
            .with_for_update()
        )
        if batch is None:
            raise HTTPException(status_code=404, detail="Batch not found at selected branch")
        expired = batch.expiry_date is not None and batch.expiry_date < date.today()
        eligible = (
            batch.status in {"quarantined", "recalled"}
            or expired
            or line.reason_code == "damaged"
            or (line.reason_code == "expired" and expired)
            or (line.reason_code == "recalled" and batch.status == "recalled")
        )
        if not eligible:
            raise HTTPException(
                status_code=409,
                detail="Only damaged, expired, recalled or quarantined batches can be written off",
            )
        batch_balance = await session.scalar(
            select(BatchStockBalance)
            .where(
                BatchStockBalance.organization_id == organization_id,
                BatchStockBalance.branch_id == branch_id,
                BatchStockBalance.item_id == line.item_id,
                BatchStockBalance.batch_id == line.batch_id,
            )
            .with_for_update()
        )
        if batch_balance is None:
            raise HTTPException(status_code=409, detail="Batch stock balance does not exist")
        if check_quantity and batch_balance.quantity_on_hand < line.quantity:
            raise HTTPException(status_code=409, detail="Insufficient batch quantity for write-off")
    elif line.reason_code not in {"damaged", "other"}:
        raise HTTPException(status_code=422, detail="Expiry and recall write-offs require a batch")
    if check_quantity and balance.quantity_on_hand < line.quantity:
        raise HTTPException(status_code=409, detail="Insufficient stock for write-off")
    return balance, batch_balance


@router.post("", status_code=201)
async def create_writeoff(
    payload: WriteOffCreate,
    organization: Manager,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    await require_branch_assignment(session, user, organization, payload.branch_id)
    prior = await session.scalar(
        select(StockWriteOff)
        .where(
            StockWriteOff.organization_id == organization.id,
            StockWriteOff.idempotency_key == payload.idempotency_key,
        )
        .options(selectinload(StockWriteOff.lines), selectinload(StockWriteOff.decisions))
    )
    normalized = sorted(
        (x.item_id, x.batch_id or "", x.quantity, x.reason_code, x.evidence_reference or "")
        for x in payload.lines
    )
    if prior:
        existing = sorted(
            (x.item_id, x.batch_id or "", x.quantity, x.reason_code, x.evidence_reference or "")
            for x in prior.lines
        )
        if (
            prior.reference != payload.reference.strip()
            or prior.branch_id != payload.branch_id
            or prior.reason != payload.reason.strip()
            or prior.requested_by_user_id != user.id
            or existing != normalized
        ):
            raise HTTPException(
                status_code=409, detail="Idempotency key belongs to another write-off"
            )
        return _read(prior)
    branch = await session.scalar(
        select(Branch).where(
            Branch.id == payload.branch_id,
            Branch.organization_id == organization.id,
            Branch.status == "active",
        )
    )
    if branch is None:
        raise HTTPException(status_code=404, detail="Active branch not found")
    record = StockWriteOff(
        id=str(uuid4()),
        organization_id=organization.id,
        branch_id=branch.id,
        reference=payload.reference.strip(),
        status="draft",
        reason=payload.reason.strip(),
        idempotency_key=payload.idempotency_key,
        requested_by_user_id=user.id,
    )
    seen: set[tuple[str, str | None]] = set()
    for entry in payload.lines:
        key = (entry.item_id, entry.batch_id)
        if key in seen:
            raise HTTPException(status_code=422, detail="Duplicate item/batch write-off line")
        seen.add(key)
        item = await session.scalar(
            select(InventoryItem).where(
                InventoryItem.id == entry.item_id,
                InventoryItem.organization_id == organization.id,
                InventoryItem.status == "active",
            )
        )
        if item is None:
            raise HTTPException(status_code=404, detail="Active inventory item not found")
        line = StockWriteOffLine(
            id=str(uuid4()),
            organization_id=organization.id,
            item_id=item.id,
            batch_id=entry.batch_id,
            quantity=entry.quantity,
            unit_code=item.base_unit_code,
            reason_code=entry.reason_code,
            evidence_reference=entry.evidence_reference,
        )
        await _validate_line(session, organization.id, branch.id, line, check_quantity=True)
        record.lines.append(line)
    session.add(record)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=409, detail="Write-off reference or idempotency key already exists"
        ) from exc
    return _read(await _load(session, organization.id, record.id))


@router.get("")
async def list_writeoffs(
    organization: Reader,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    status: str | None = None,
    branch_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, object]]:
    allowed = await accessible_branch_ids(session, user, organization)
    query = (
        select(StockWriteOff)
        .where(StockWriteOff.organization_id == organization.id)
        .options(selectinload(StockWriteOff.lines), selectinload(StockWriteOff.decisions))
        .order_by(StockWriteOff.created_at.desc())
        .limit(limit)
    )
    if status:
        if status not in {"draft", "submitted", "approved", "rejected", "posted", "cancelled"}:
            raise HTTPException(status_code=422, detail="Invalid write-off status")
        query = query.where(StockWriteOff.status == status)
    if branch_id:
        if allowed is not None and branch_id not in allowed:
            raise HTTPException(status_code=404, detail="Branch not found")
        query = query.where(StockWriteOff.branch_id == branch_id)
    elif allowed is not None:
        query = query.where(StockWriteOff.branch_id.in_(allowed))
    return [_read(x) for x in (await session.scalars(query)).all()]


@router.get("/{writeoff_id}")
async def get_writeoff(
    writeoff_id: str,
    organization: Reader,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    record = await _load(session, organization.id, writeoff_id)
    await require_branch_assignment(session, user, organization, record.branch_id)
    return _read(record)


@router.post("/{writeoff_id}/submit")
async def submit_writeoff(
    writeoff_id: str,
    organization: Manager,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    record = await _load(session, organization.id, writeoff_id, lock=True)
    await require_branch_assignment(session, user, organization, record.branch_id)
    if record.requested_by_user_id != user.id:
        raise HTTPException(status_code=403, detail="Only the requester can submit this write-off")
    if record.status == "submitted":
        return _read(record)
    if record.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft write-offs can be submitted")
    for line in record.lines:
        await _validate_line(session, organization.id, record.branch_id, line, check_quantity=True)
    record.status = "submitted"
    record.submitted_at = datetime.now(UTC)
    await session.commit()
    return _read(record)


async def _decide(
    writeoff_id: str,
    payload: DecisionInput,
    decision: Literal["approved", "rejected"],
    organization: Organization,
    user: User,
    session: AsyncSession,
) -> dict[str, object]:
    record = await _load(session, organization.id, writeoff_id, lock=True)
    await require_branch_assignment(session, user, organization, record.branch_id)
    if record.status != "submitted":
        raise HTTPException(status_code=409, detail="Only submitted write-offs can be decided")
    if record.requested_by_user_id == user.id:
        raise HTTPException(
            status_code=403, detail="Requester cannot approve or reject own write-off"
        )
    if any(x.actor_user_id == user.id for x in record.decisions):
        raise HTTPException(status_code=409, detail="User has already decided this write-off")
    if decision == "approved":
        for line in record.lines:
            await _validate_line(
                session, organization.id, record.branch_id, line, check_quantity=True
            )
        record.status = "approved"
        record.approved_by_user_id = user.id
        record.approved_at = datetime.now(UTC)
    else:
        record.status = "rejected"
    record.decisions.append(
        StockWriteOffDecision(
            id=str(uuid4()),
            organization_id=organization.id,
            decision=decision,
            actor_user_id=user.id,
            reason=payload.reason.strip(),
        )
    )
    await session.commit()
    return _read(record)


@router.post("/{writeoff_id}/approve")
async def approve_writeoff(
    writeoff_id: str,
    payload: DecisionInput,
    organization: Manager,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    return await _decide(writeoff_id, payload, "approved", organization, user, session)


@router.post("/{writeoff_id}/reject")
async def reject_writeoff(
    writeoff_id: str,
    payload: DecisionInput,
    organization: Manager,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    return await _decide(writeoff_id, payload, "rejected", organization, user, session)


@router.post("/{writeoff_id}/post")
async def post_writeoff(
    writeoff_id: str,
    organization: Manager,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    record = await _load(session, organization.id, writeoff_id, lock=True)
    await require_branch_assignment(session, user, organization, record.branch_id)
    if record.status == "posted":
        return _read(record)
    if record.status != "approved":
        raise HTTPException(status_code=409, detail="Only approved write-offs can be posted")
    if user.id == record.requested_by_user_id:
        raise HTTPException(status_code=403, detail="Requester cannot post own write-off")
    if user.id != record.approved_by_user_id:
        raise HTTPException(
            status_code=403, detail="Only the recorded approver can post this write-off"
        )
    for line in record.lines:
        balance, batch_balance = await _validate_line(
            session, organization.id, record.branch_id, line, check_quantity=True
        )
        balance.quantity_on_hand -= line.quantity
        balance.version += 1
        if batch_balance is not None:
            batch_balance.quantity_on_hand -= line.quantity
        movement = StockMovement(
            id=str(uuid4()),
            organization_id=organization.id,
            branch_id=record.branch_id,
            item_id=line.item_id,
            batch_id=line.batch_id,
            quantity_delta=-line.quantity,
            unit_code=line.unit_code,
            source_type="stock_writeoff",
            source_id=record.id,
            reason=f"{line.reason_code}: {record.reason}",
            idempotency_key=f"writeoff:{record.id}:{line.id}",
            actor_user_id=user.id,
        )
        session.add(movement)
        await allocate_fifo_cost(session, movement)
    record.status = "posted"
    record.posted_by_user_id = user.id
    record.posted_at = datetime.now(UTC)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=409, detail="Write-off posting conflicted with another transaction"
        ) from exc
    return _read(record)
