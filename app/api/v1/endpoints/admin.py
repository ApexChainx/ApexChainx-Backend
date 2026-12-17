"""Admin endpoints for contract governance operations.

Provides REST API for two-step admin and operator transfers on the
Soroban SLA calculator contract.  All endpoints require admin role.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from app.api.coded_errors import CodedHTTPException
from app.core.security import require_admin
from app.services.audit_log import audit_log
from app.services.contracts.governance_client import (
    GovernanceError,
    GovernanceNotImplementedError,
    accept_admin,
    accept_operator,
    cancel_admin_proposal,
    propose_admin,
    propose_operator,
    renounce_admin,
)

router = APIRouter()

Reason = Annotated[str | None, Query(max_length=500, description="Why the action is being taken")]


def _governance_http_error(exc: GovernanceError) -> CodedHTTPException:
    if isinstance(exc, GovernanceNotImplementedError):
        return CodedHTTPException(status_code=501, detail="governance operations are disabled")
    return CodedHTTPException(status_code=400, detail=str(exc))


class ProposeAdminRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"new_admin_address": "G" + "A" * 55}})

    new_admin_address: str


class ProposeOperatorRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"new_operator_address": "G" + "A" * 55}})

    new_operator_address: str


@router.post("/propose-admin")
def api_propose_admin(
    payload: ProposeAdminRequest,
    current_user=Depends(require_admin),
    reason: Reason = None,
):
    """Initiate a two-step admin transfer on the SLA contract."""
    try:
        result = propose_admin(payload.new_admin_address)
    except GovernanceError as exc:
        raise _governance_http_error(exc) from exc

    audit_log.log(
        event_type="governance_propose_admin",
        details={
            "actor": current_user.email,
            "actor_id": current_user.id,
            "reason": reason,
            "new_admin": payload.new_admin_address,
            "tx_hash": result["tx_hash"],
        },
    )
    return result


@router.post("/accept-admin")
def api_accept_admin(
    current_user=Depends(require_admin),
    reason: Reason = None,
):
    """Complete an admin transfer (called by the proposed new admin)."""
    try:
        result = accept_admin()
    except GovernanceError as exc:
        raise _governance_http_error(exc) from exc

    audit_log.log(
        event_type="governance_accept_admin",
        details={
            "actor": current_user.email,
            "actor_id": current_user.id,
            "reason": reason,
            "tx_hash": result["tx_hash"],
        },
    )
    return result


@router.post("/cancel-admin-proposal")
def api_cancel_admin_proposal(
    current_user=Depends(require_admin),
    reason: Reason = None,
):
    """Cancel a pending admin proposal."""
    try:
        result = cancel_admin_proposal()
    except GovernanceError as exc:
        raise _governance_http_error(exc) from exc

    audit_log.log(
        event_type="governance_cancel_admin_proposal",
        details={
            "actor": current_user.email,
            "actor_id": current_user.id,
            "reason": reason,
            "tx_hash": result["tx_hash"],
        },
    )
    return result


@router.post("/renounce-admin")
def api_renounce_admin(
    current_user=Depends(require_admin),
    reason: Reason = None,
):
    """Renounce admin role permanently."""
    try:
        result = renounce_admin()
    except GovernanceError as exc:
        raise _governance_http_error(exc) from exc

    audit_log.log(
        event_type="governance_renounce_admin",
        details={
            "actor": current_user.email,
            "actor_id": current_user.id,
            "reason": reason,
            "tx_hash": result["tx_hash"],
        },
    )
    return result


@router.post("/propose-operator")
def api_propose_operator(
    payload: ProposeOperatorRequest,
    current_user=Depends(require_admin),
    reason: Reason = None,
):
    """Initiate a two-step operator transfer on the SLA contract."""
    try:
        result = propose_operator(payload.new_operator_address)
    except GovernanceError as exc:
        raise _governance_http_error(exc) from exc

    audit_log.log(
        event_type="governance_propose_operator",
        details={
            "actor": current_user.email,
            "actor_id": current_user.id,
            "reason": reason,
            "new_operator": payload.new_operator_address,
            "tx_hash": result["tx_hash"],
        },
    )
    return result


@router.post("/accept-operator")
def api_accept_operator(
    current_user=Depends(require_admin),
    reason: Reason = None,
):
    """Complete an operator transfer (called by the proposed new operator)."""
    try:
        result = accept_operator()
    except GovernanceError as exc:
        raise _governance_http_error(exc) from exc

    audit_log.log(
        event_type="governance_accept_operator",
        details={
            "actor": current_user.email,
            "actor_id": current_user.id,
            "reason": reason,
            "tx_hash": result["tx_hash"],
        },
    )
    return result
