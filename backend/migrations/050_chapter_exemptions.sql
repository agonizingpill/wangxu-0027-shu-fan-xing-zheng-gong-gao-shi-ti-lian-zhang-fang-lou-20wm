-- Record which chapters a single exemplar can swing, and allow a reviewer to
-- waive collection of a flipped chapter on the strength of a real receipt or an
-- explicit sign-off.  Exemptions carry the flip basis they were signed against
-- so a recomputation that changes that basis can revoke the waiver.
ALTER TABLE chapter_plans
    ADD COLUMN sensitivity jsonb NOT NULL DEFAULT '{}'::jsonb
    CHECK (jsonb_typeof(sensitivity) = 'object');

ALTER TABLE rehearsal_dispatches
    ADD COLUMN exemptions jsonb NOT NULL DEFAULT '[]'::jsonb
    CHECK (jsonb_typeof(exemptions) = 'array');

CREATE TABLE chapter_exemptions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    notice_code text NOT NULL,
    edition integer NOT NULL,
    plan_id bigint NOT NULL,
    chapter text NOT NULL,
    basis text NOT NULL CHECK (basis IN ('receipt', 'signoff')),
    basis_digest text NOT NULL CHECK (length(basis_digest) = 64),
    slip_ref text,
    note text,
    signed_by text NOT NULL REFERENCES users(username),
    signed_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz,
    revoked_by_plan bigint,
    FOREIGN KEY (notice_code, edition) REFERENCES notice_editions(notice_code, edition),
    FOREIGN KEY (notice_code, edition, plan_id) REFERENCES chapter_plans(notice_code, edition, id)
);

CREATE UNIQUE INDEX one_active_exemption
    ON chapter_exemptions(notice_code, edition, chapter) WHERE revoked_at IS NULL;
