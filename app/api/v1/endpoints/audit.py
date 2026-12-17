from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.security import require_admin
from app.services.audit_log import audit_log

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
def get_audit_log(
    current_user=Depends(require_admin),
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Return audit log entries.

    Requires the admin role.
    """
    return audit_log.list(limit=limit, offset=offset)


@router.get("/verify")
def verify_audit_chain(current_user=Depends(require_admin)):
    """Verify the hash chain of the audit log.

    Requires the admin role.
    """
    return audit_log.verify_chain()
