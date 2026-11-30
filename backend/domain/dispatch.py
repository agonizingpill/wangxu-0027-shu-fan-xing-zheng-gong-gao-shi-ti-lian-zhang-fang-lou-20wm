"""Seal a rehearsal envelope only after verifying every chapter, allowing waivers.

Chapters stay required unless a real impression or a signed single-exemplar
waiver accounts for them.  The register-of-record chapter and any chapter the
edition names explicitly are always collected, so the model can never waive
them.  A stale waiver (one whose plan is not the freshly-sealed plan, or whose
flip basis changed) is reported, never silently honoured.
"""
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.chapter_plans import flip_digests, latest_plan_id, plan
from domain.editions import working_edition
from domain.exemptions import stored
from domain.terms import HARD_CHAPTERS, Reference


class DispatchInput(BaseModel):
    edition: int = Field(gt=0)
    plan_id: int = Field(gt=0)
    envelope_ref: Reference


def read_dispatch(conn, code):
    row = conn.execute("SELECT * FROM rehearsal_dispatches WHERE notice_code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Rehearsal envelope has not been attested")
    return {**row, "simulation": True}


def _signoffs(conn, code, edition):
    return conn.execute(
        "SELECT chapter, basis, basis_digest, slip_ref, note, signed_by, signed_at, revoked_at, plan_id "
        "FROM chapter_exemptions WHERE notice_code=%s AND edition=%s ORDER BY chapter",
        (code, edition),
    ).fetchall()


def _waiver_state(row, digests):
    if row["revoked_at"] is not None:
        return "revoked"
    if digests.get(row["chapter"]) != row["basis_digest"]:
        return "superseded"
    return "active"


def seal(conn, code, body, actor):
    edition = working_edition(conn, code, body.edition)
    if edition["filed_by"] == actor:
        raise DomainError(409, "Edition drafter and dispatch attestor must be separate")
    selected = plan(conn, code, body.edition, body.plan_id)
    if latest_plan_id(conn, code, body.edition) != selected["id"]:
        raise DomainError(409, "A newer chapter plan exists for this edition")
    impressions = conn.execute(
        "SELECT chapter,serial,slip_ref,impressed_by FROM stamp_impressions WHERE notice_code=%s AND edition=%s ORDER BY chapter",
        (code, body.edition),
    ).fetchall()
    found = {item["chapter"] for item in impressions}
    hard = HARD_CHAPTERS | set(edition["mandatory_chapters"])
    # A waiver only counts when it matches this plan's current flip basis; a
    # recomputation that changed the basis already revoked it.
    digests = flip_digests(selected["sensitivity"])
    applicable = {
        row["chapter"]: row for row in stored(conn, code, body.edition)
        if row["chapter"] not in hard and _waiver_state(row, digests) == "active"
    }
    missing = sorted(set(selected["required"]) - found - set(applicable))
    if missing:
        raise DomainError(409, "Required chapter impressions missing: " + ", ".join(missing))
    required = set(selected["required"])
    applied = [
        {
            "chapter": row["chapter"],
            "basis": row["basis"],
            "slip_ref": row["slip_ref"],
            "note": row["note"],
            "signed_by": row["signed_by"],
            "signed_at": row["signed_at"].isoformat(),
            "plan_id": row["plan_id"],
            "fulfilled_by": "exemption",
        }
        for chapter, row in applicable.items() if chapter in required
    ]
    conn.execute(
        "INSERT INTO rehearsal_dispatches "
        "(notice_code,edition,plan_id,envelope_ref,stamp_manifest,exemptions,attested_by) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s)",
        (code, body.edition, body.plan_id, body.envelope_ref, Jsonb(impressions), Jsonb(applied), actor),
    )
    return read_dispatch(conn, code)


def readback(conn, code):
    """Sign-offs with their state, plus neighbor sets before/after each flip."""
    row = conn.execute("SELECT * FROM rehearsal_dispatches WHERE notice_code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Rehearsal envelope has not been attested")
    selected = plan(conn, code, row["edition"], row["plan_id"])
    digests = flip_digests(selected["sensitivity"])
    signoffs = [{**item, "state": _waiver_state(item, digests)} for item in _signoffs(conn, code, row["edition"])]
    return {
        **row,
        "simulation": True,
        "exemption_signoffs": signoffs,
        "sensitivity": selected["sensitivity"],
    }
