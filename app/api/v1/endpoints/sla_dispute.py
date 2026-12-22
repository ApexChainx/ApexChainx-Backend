import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.coded_errors import CodedHTTPException
from app.api.v1.endpoints.pagination import pagination_metadata
from app.core.security import require_admin, require_engineer, require_engineer_or_admin
from app.db.session import get_db
from app.models.orm.sla import SLAResultORM
from app.models.sla_dispute import DisputeAuditLog, DisputeStatus, SLADispute
from app.schemas.audit_list_params import MAX_PAGE_SIZE
from app.schemas.sla_dispute import (
    CreateProposedSLARequest,
    DisputeAuditLogResponse,
    DisputeFlagRequest,
    DisputeResolveRequest,
    DisputeResponse,
    PaginatedDisputeList,
)
from app.services.metrics import (
    SLADISPUTE_NOTIFICATION_ATTEMPT_TOTAL,
    increment_counter,
)
from app.services.sla.sla_calculator import SLACalculator

router = APIRouter()


@router.get(
    "/disputes",
    response_model=PaginatedDisputeList,
    summary="List SLA disputes",
)
def list_disputes(
    status_filter: DisputeStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(
        default=20,
        ge=1,
        le=MAX_PAGE_SIZE,
        description=f"Items per page (shared list cap: {MAX_PAGE_SIZE}). Values above it are rejected with 422.",
    ),
    current_user=Depends(require_engineer),
    db: Session = Depends(get_db),
):
    """List SLA disputes, paginated (#580).

    The endpoint used to return ``query.all()`` — every dispute serialized into
    one unbounded response, so a large disputes table turned the list call into
    a full-table dump. Pages are now capped by the shared MAX_PAGE_SIZE (200,
    same constant the audit list enforces) and answer with the standard
    envelope (items/total/page/page_size/returned/has_more).
    """
    query = db.query(SLADispute)
    if status_filter is not None:
        query = query.filter(SLADispute.status == status_filter)

    offset = (page - 1) * page_size

    # Single statement for total + page (the #296 pattern used by the webhook
    # list) with an explicit, deterministic ORDER BY: `flagged_at` was already
    # the sort key, but without a tiebreaker rows sharing a timestamp could
    # repeat or vanish between pages, which would make has_more lie.
    paged = (
        query.add_columns(func.count().over().label("total_count"))
        .order_by(SLADispute.flagged_at.desc(), SLADispute.id)
        .offset(offset)
        .limit(page_size)
        .all()
    )
    total = paged[0][1] if paged else query.order_by(None).count()
    items = [row[0] for row in paged]
    metadata = pagination_metadata(total, page_size, offset, len(items))

    return PaginatedDisputeList(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        returned=len(items),
        has_more=metadata["has_more"],
        limit=metadata["limit"],
        offset=metadata["offset"],
        next=metadata["next"],
    )


@router.post(
    "/{sla_result_id}/dispute",
    response_model=DisputeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Flag an SLA result for dispute",
)
def flag_dispute(
    sla_result_id: int,
    payload: DisputeFlagRequest,
    current_user=Depends(require_engineer),
    db: Session = Depends(get_db),
):
    # Check if SLA result exists
    sla_result = db.query(SLAResultORM).filter(SLAResultORM.id == sla_result_id).first()
    if not sla_result:
        raise CodedHTTPException(status_code=404, detail="SLA result not found")

    existing = (
        db.query(SLADispute)
        .filter(
            SLADispute.sla_result_id == sla_result_id,
            SLADispute.status == DisputeStatus.PENDING,
        )
        .first()
    )
    if existing:
        raise CodedHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active dispute already exists for this SLA result.",
        )

    dispute = SLADispute(
        sla_result_id=sla_result_id,
        baseline_sla_result_id=sla_result_id,
        flagged_by=current_user.email,
        dispute_reason=payload.dispute_reason,
    )
    db.add(dispute)
    db.flush()

    db.add(
        DisputeAuditLog(
            dispute_id=dispute.id,
            action="flagged",
            actor=current_user.email,
            notes=payload.dispute_reason,
        )
    )
    db.commit()
    db.refresh(dispute)
    return dispute


@router.post(
    "/{sla_result_id}/dispute/proposed",
    response_model=DisputeResponse,
    summary="Create a proposed SLA result for a pending dispute",
)
def create_proposed_sla(
    sla_result_id: int,
    payload: CreateProposedSLARequest,
    current_user=Depends(require_engineer),
    db: Session = Depends(get_db),
):
    dispute = (
        db.query(SLADispute)
        .filter(
            SLADispute.sla_result_id == sla_result_id,
            SLADispute.status == DisputeStatus.PENDING,
        )
        .first()
    )
    if not dispute:
        raise CodedHTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No pending dispute found for this SLA result.",
        )

    # Get baseline SLA to get outage_id
    baseline_sla = db.query(SLAResultORM).filter(SLAResultORM.id == dispute.baseline_sla_result_id).first()
    if not baseline_sla:
        raise CodedHTTPException(status_code=404, detail="Baseline SLA not found")

    # Calculate new proposed SLA
    new_sla = SLACalculator.calculate(
        outage_id=baseline_sla.outage_id,
        severity=payload.severity,
        mttr_minutes=payload.mttr_minutes,
        policy_version=payload.policy_version,
        threshold_source=payload.threshold_source,
    )

    # Save proposed SLA (but don't mark as latest yet)
    proposed_sla_orm = SLAResultORM(
        outage_id=new_sla.outage_id,
        status=new_sla.status,
        mttr_minutes=new_sla.mttr_minutes,
        threshold_minutes=new_sla.threshold_minutes,
        amount=new_sla.amount,
        payment_type=new_sla.payment_type,
        rating=new_sla.rating,
        policy_version=new_sla.policy_version,
        threshold_source=new_sla.threshold_source,
        reason_code=new_sla.reason_code,
        decision_trace=new_sla.decision_trace,
        is_latest=False,  # Don't mark as latest yet
    )
    db.add(proposed_sla_orm)
    db.flush()

    # Update dispute with proposed SLA
    dispute.proposed_sla_result_id = proposed_sla_orm.id

    # Add audit log
    audit_notes = f"Proposed SLA created: {json.dumps(new_sla.model_dump())}"
    if payload.notes:
        audit_notes += f" | Notes: {payload.notes}"
    db.add(
        DisputeAuditLog(
            dispute_id=dispute.id,
            action="proposed_sla_created",
            actor=current_user.email,
            notes=audit_notes,
        )
    )
    db.commit()
    db.refresh(dispute)
    return dispute


@router.put(
    "/{sla_result_id}/dispute/resolve",
    response_model=DisputeResponse,
    summary="Resolve or reject an SLA dispute",
)
def resolve_dispute(
    sla_result_id: int,
    payload: DisputeResolveRequest,
    current_user=Depends(require_admin),
    db: Session = Depends(get_db),
):
    if payload.status not in (DisputeStatus.RESOLVED, DisputeStatus.REJECTED):
        raise CodedHTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Resolution status must be 'resolved' or 'rejected'.",
        )

    dispute = (
        db.query(SLADispute)
        .filter(
            SLADispute.sla_result_id == sla_result_id,
            SLADispute.status == DisputeStatus.PENDING,
        )
        .first()
    )
    if not dispute:
        raise CodedHTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No pending dispute found for this SLA result.",
        )

    dispute.status = payload.status
    dispute.resolved_by = current_user.email
    dispute.resolution_notes = payload.resolution_notes
    dispute.resolved_at = datetime.now(UTC)

    # If resolving and apply_proposed is true, mark the proposed SLA as latest
    if payload.status == DisputeStatus.RESOLVED and payload.apply_proposed:
        if not dispute.proposed_sla_result_id:
            raise CodedHTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No proposed SLA result to apply.",
            )
        proposed_sla = db.query(SLAResultORM).filter(SLAResultORM.id == dispute.proposed_sla_result_id).first()
        if not proposed_sla:
            raise CodedHTTPException(status_code=404, detail="Proposed SLA not found")

        # Demote existing latest
        existing_latest = (
            db.query(SLAResultORM)
            .filter(SLAResultORM.outage_id == proposed_sla.outage_id, SLAResultORM.is_latest.is_(True))
            .with_for_update()
            .first()
        )
        if existing_latest:
            existing_latest.is_latest = False

        # Mark proposed as latest
        proposed_sla.is_latest = True
        db.add(proposed_sla)

    db.add(
        DisputeAuditLog(
            dispute_id=dispute.id,
            action=payload.status.value,
            actor=current_user.email,
            notes=payload.resolution_notes,
        )
    )
    db.commit()
    db.refresh(dispute)

    increment_counter(SLADISPUTE_NOTIFICATION_ATTEMPT_TOTAL, tags={"status": payload.status.value})
    return dispute


@router.get(
    "/{sla_result_id}/dispute",
    response_model=DisputeResponse,
    summary="Get the dispute for an SLA result",
)
def get_dispute(
    sla_result_id: int,
    current_user=Depends(require_engineer_or_admin),
    db: Session = Depends(get_db),
):
    dispute = (
        db.query(SLADispute)
        .filter(SLADispute.sla_result_id == sla_result_id)
        .order_by(SLADispute.flagged_at.desc())
        .first()
    )
    if not dispute:
        raise CodedHTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No dispute found for this SLA result.",
        )
    return dispute


@router.get(
    "/{sla_result_id}/dispute/history",
    response_model=list[DisputeAuditLogResponse],
    summary="Get audit trail for a dispute",
)
def get_dispute_history(
    sla_result_id: int,
    current_user=Depends(require_engineer_or_admin),
    db: Session = Depends(get_db),
):
    dispute = (
        db.query(SLADispute)
        .filter(SLADispute.sla_result_id == sla_result_id)
        .order_by(SLADispute.flagged_at.desc())
        .first()
    )
    if not dispute:
        raise CodedHTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No dispute found for this SLA result.",
        )
    return dispute.audit_logs
