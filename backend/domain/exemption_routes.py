"""Expose single-exemplar exemption waivers and their read-back."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.editions import exact_edition
from domain.exemptions import ExemptionInput, grant, readback

router = APIRouter(tags=["Chapter exemptions"])


@router.post("/notices/{code}/editions/{edition}/exemptions", status_code=201)
def create(code: str, edition: int, body: ExemptionInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return grant(conn, code, edition, body, actor)


@router.get("/notices/{code}/editions/{edition}/exemptions")
def list_exemptions(code: str, edition: int, _actor=Depends(allow())):
    with transaction() as conn:
        exact_edition(conn, code, edition)
        return readback(conn, code, edition)
