"""Persist route suggestions against the exact edition that was analyzed."""
from hashlib import sha256
import json

from psycopg.types.json import Jsonb

from core.errors import DomainError
from core.jobs import enqueue
from domain.chain_model import assess
from domain.editions import working_edition
from domain.precedents import snapshot


def request_plan(conn, code, edition):
    working_edition(conn, code, edition)
    return enqueue(conn, "infer_chapters", {"code": code, "edition": edition})


def plan(conn, code, edition, plan_id):
    row = conn.execute(
        "SELECT * FROM chapter_plans WHERE notice_code=%s AND edition=%s AND id=%s", (code, edition, plan_id),
    ).fetchone()
    if row is None:
        raise DomainError(404, "Chapter plan not found for this notice edition")
    return row


def latest_plan_id(conn, code, edition):
    row = conn.execute(
        "SELECT max(id) AS id FROM chapter_plans WHERE notice_code=%s AND edition=%s", (code, edition),
    ).fetchone()
    return row["id"] if row else None


def flip_digest(flip):
    """Digest exactly what one chapter's flip rests on: its triggers and direction."""
    basis = {
        "chapter": flip["chapter"],
        "baseline_required": flip["baseline_required"],
        "triggers": sorted((trigger["removed"], trigger["required"]) for trigger in flip["triggers"]),
    }
    return sha256(json.dumps(basis, sort_keys=True).encode()).hexdigest()


def flip_digests(sensitivity):
    return {flip["chapter"]: flip_digest(flip) for flip in sensitivity.get("flips", [])}


def _revoke_changed(conn, code, edition, digests):
    """Withdraw a waiver only when that same chapter's flip basis has changed."""
    active = conn.execute(
        "SELECT id, chapter, basis_digest FROM chapter_exemptions "
        "WHERE notice_code=%s AND edition=%s AND revoked_at IS NULL",
        (code, edition),
    ).fetchall()
    for row in active:
        if digests.get(row["chapter"]) != row["basis_digest"]:
            conn.execute(
                "UPDATE chapter_exemptions SET revoked_at=now() WHERE id=%s", (row["id"],),
            )


def estimate(conn, code, edition):
    current = working_edition(conn, code, edition)
    rows, digest = snapshot(conn)
    scores, evidence, required, sensitivity = assess(
        current["topics"], rows, current["mandatory_chapters"],
    )
    _revoke_changed(conn, code, edition, flip_digests(sensitivity))
    return conn.execute(
        "INSERT INTO chapter_plans (notice_code,edition,required,neighbors,training_digest,scores,sensitivity) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (code, edition, required, Jsonb(evidence), digest, Jsonb(scores), Jsonb(sensitivity)),
    ).fetchone()
