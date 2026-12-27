"""The approval page and the keys for AI apps. All under /api, and only for a normal login (never an agent token)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, StrictBool
from sqlalchemy.orm import Session

from app import approvals
from app.auth import current_user
from app.db import get_session
from app.models import User

router = APIRouter(prefix="/api")


class ApproveBody(BaseModel):
    budget_confirmed: StrictBool = False
    high_value_confirmed: StrictBool = False


@router.post("/agent-tokens", status_code=201)
def create_agent_token(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return approvals.create_agent_token(session, user)


@router.get("/agent-tokens")
def list_agent_tokens(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return {"tokens": approvals.list_agent_tokens(session, user)}


@router.delete("/agent-tokens/{token_id}")
def revoke_agent_token(token_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    approvals.revoke_agent_token(session, user, token_id)
    return {"revoked": True}


@router.get("/approvals/{approval_id}")
def get_approval(approval_id: str, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return approvals.get_approval(session, user, approval_id)


@router.post("/approvals/{approval_id}/approve")
def approve(approval_id: str, body: ApproveBody, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return approvals.approve(session, user, approval_id, body.budget_confirmed, body.high_value_confirmed)
