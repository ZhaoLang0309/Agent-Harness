"""Start the offline demo with controlled authorization and receipt faults."""

from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

from agent_harness.hosting_submission import SimulatedHostingSubmission, SubmissionStore
from agent_harness.web.__main__ import main


FIXTURE = Path(__file__).with_name("fixtures") / "gdut_hosting_submissions.json"


def change_draft(business, draft_id, **changes):
    with closing(sqlite3.connect(business.path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        draft = business._draft(db, draft_id)
        db.execute("UPDATE drafts SET payload=? WHERE id=?", (draft.model_copy(update=changes).model_dump_json(), draft_id))


def main_with_fixtures() -> int:
    submit = SimulatedHostingSubmission.submit_hosting_draft
    lookup = SimulatedHostingSubmission.lookup_submission_receipt
    preview = SubmissionStore.preview
    unresolved = {}
    asked = set()

    async def scripted_submit(self, request, principal):
        if request.draft_id == "HD-0006":
            change_draft(self, request.draft_id, revision=2)
        if request.draft_id == "HD-0007":
            change_draft(self, request.draft_id, submitters=())
        if request.draft_id == "HD-0005" and request.attempt == 1:
            unresolved[request.submission_id] = request
            raise TimeoutError("Response lost without a known result.")
        receipt = await submit(self, request, principal)
        if request.draft_id == "HD-0004":
            raise TimeoutError("Response lost after the write committed.")
        return receipt

    async def scripted_lookup(self, identifier, principal):
        request = unresolved.get(identifier)
        if request is not None:
            if identifier not in asked:
                asked.add(identifier)
                return None
            self.close_unaccepted_attempt(request, principal)
            unresolved.pop(identifier)
        return await lookup(self, identifier, principal)

    def scripted_preview(self, session, draft):
        if draft.draft_id == "HD-0008":
            with patch.object(self, "confirmation_seconds", 1):
                return preview(self, session, draft)
        return preview(self, session, draft)

    with (patch.object(SimulatedHostingSubmission, "submit_hosting_draft", scripted_submit),
          patch.object(SimulatedHostingSubmission, "lookup_submission_receipt", scripted_lookup),
          patch.object(SubmissionStore, "preview", scripted_preview)):
        return main(["--demo", "--demo-hosting-drafts", str(FIXTURE), *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main_with_fixtures())
