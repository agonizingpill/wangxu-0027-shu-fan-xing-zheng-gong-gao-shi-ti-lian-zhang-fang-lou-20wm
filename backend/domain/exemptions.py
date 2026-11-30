"""Waive collection of a single-exemplar chapter via a real receipt or sign-off.

An exemption is always bound to the exact plan whose leave-one-out analysis
marks the chapter as flipped.  The slip is submitted together with that plan's
fresh suggestion: once a newer suggestion replaces the basis, the slip is
returned instead of accepted.  Re-submitting an identical slip is idempotent
and returns the recorded row rather than registering it twice.  A sign-off
basis must be attested by the reviewer; a receipt basis records the physical
receipt reference.
"""
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field

from core.errors import DomainError
from domain.chapter_plans import flip_digests, plan
from domain.editions import exact_edition
from domain.terms import HARD_CHAPTERS, Chapter


class ExemptionInput(BaseModel):
    plan_id: int = Field(gt=0)
    chapter: Chapter
    basis: str = Field(pattern=r"^(receipt|signoff)$")
    slip_ref: str | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=280)


def active(conn, code, edition):
    return conn.execute(
        "SELECT * FROM chapter_exemptions "
        "WHERE notice_code=%s AND edition=%s AND revoked_at IS NULL ORDER BY chapter",
        (code, edition),
    ).fetchall()


def stored(conn, code, edition):
    """Every waiver ever signed for this edition, active or revoked."""
    return conn.execute(
        "SELECT * FROM chapter_exemptions WHERE notice_code=%s AND edition=%s ORDER BY chapter, id",
        (code, edition),
    ).fetchall()


def _by_chapter(conn, code, edition, chapter):
    return conn.execute(
        "SELECT * FROM chapter_exemptions "
        "WHERE notice_code=%s AND edition=%s AND chapter=%s AND revoked_at IS NULL",
        (code, edition, chapter),
    ).fetchone()


def _flip(selected, chapter):
    for flip in selected["sensitivity"].get("flips", []):
        if flip["chapter"] == chapter:
            return flip
    return None


def _latest(conn, code, edition):
    return conn.execute(
        "SELECT * FROM chapter_plans WHERE notice_code=%s AND edition=%s ORDER BY id DESC LIMIT 1",
        (code, edition),
    ).fetchone()


def grant(conn, code, edition, body, actor):
    edition_row = exact_edition(conn, code, edition)
    selected = plan(conn, code, edition, body.plan_id)
    if body.chapter.value in (HARD_CHAPTERS | set(edition_row["mandatory_chapters"])):
        raise DomainError(409, "A registered or explicitly named chapter is always collected")
    if body.basis == "receipt" and not (body.slip_ref and body.slip_ref.strip()):
        raise DomainError(422, "A recorded impression slip reference is required for a receipt basis")
    if body.basis == "signoff" and body.slip_ref:
        raise DomainError(422, "A sign-off basis does not carry an impression slip reference")
    if body.basis == "signoff" and actor["role"] != "admin":
        raise DomainError(403, "Only the reviewer may sign off a single-exemplar waiver")
    digest = flip_digests(selected["sensitivity"]).get(body.chapter.value)

    existing = _by_chapter(conn, code, edition, body.chapter.value)
    if existing is not None:
        # Retrying the original slip against an unchanged basis is a no-op.
        if (
            existing["basis"] == body.basis
            and existing["basis_digest"] == digest
            and (existing["slip_ref"] or None) == (body.slip_ref or None)
            and (existing["note"] or None) == (body.note or None)
        ):
            return existing
        raise DomainError(409, "A different active exemption already exists for this chapter")

    latest = _latest(conn, code, edition)
    if latest is None or latest["id"] != selected["id"]:
        # The basis was replaced before this slip arrived.
        raise DomainError(409, "The suggested chain was replaced; resubmit the slip against the current suggestion")
    if digest is None:
        raise DomainError(409, "Only a chapter flipped by a single precedent may be exempted")
    if not _flip(selected, body.chapter.value)["baseline_required"]:
        raise DomainError(409, "Only a chapter the current suggestion would collect may be exempted")

    try:
        return conn.execute(
            "INSERT INTO chapter_exemptions "
            "(notice_code,edition,plan_id,chapter,basis,basis_digest,slip_ref,note,signed_by) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
            (code, edition, selected["id"], body.chapter.value, body.basis,
             digest, body.slip_ref, body.note, actor["username"]),
        ).fetchone()
    except UniqueViolation:
        # A concurrent retry won the race; report the recorded waiver, not a duplicate.
        winner = _by_chapter(conn, code, edition, body.chapter.value)
        if winner is not None:
            return winner
        raise DomainError(409, "An active exemption already exists for this chapter") from None


def readback(conn, code, edition):
    rows = conn.execute(
        "SELECT * FROM chapter_exemptions WHERE notice_code=%s AND edition=%s ORDER BY id",
        (code, edition),
    ).fetchall()
    return {"exemptions": rows}
