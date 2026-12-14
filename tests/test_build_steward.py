from __future__ import annotations

import importlib.util
import io
import json
import os
import stat
import tempfile
import time
import contextlib
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "plugins/build-steward/skills/build-space/scripts/build_steward.py"
SPEC = importlib.util.spec_from_file_location("build_steward", ENGINE_PATH)
assert SPEC and SPEC.loader
build_steward = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_steward)
# Fixtures can back-date mtime but not ctime, so the apply-time age floor is tested on its own below.
REAL_AGE_FLOOR_HOURS = build_steward.MIN_AGE_FLOOR_HOURS
build_steward.MIN_AGE_FLOOR_HOURS = 0.0


def audit_args(*, root: Path | None = None, rebuildable: Path | None = None) -> SimpleNamespace:
    anchor = root or rebuildable or Path(tempfile.gettempdir())
    return SimpleNamespace(
        root=[str(root)] if root else [],
        rebuildable=[str(rebuildable)] if rebuildable else [],
        profile="none",
        min_age_hours=1.0,
        ttl_minutes=30,
        max_candidates=50,
        max_entries=10_000,
        scan_seconds=5.0,
        total_entries=50_000,
        total_scan_seconds=10.0,
        min_size_mib=0,
        state_dir=str(anchor.parent / ".build-steward-test-state-absent"),
    )


def reserve_args(workspace: Path, state_dir: Path, *, peak: float, floor: float) -> SimpleNamespace:
    return SimpleNamespace(
        workspace=str(workspace),
        client="codex",
        expected_peak_gib=peak,
        hard_floor_gib=floor,
        cache_root=[],
        work_root=[],
        state_dir=str(state_dir),
    )


def make_old_tree(parent: Path, name: str = "cache") -> Path:
    candidate = parent / name
    candidate.mkdir()
    payload = candidate / "artifact.bin"
    payload.write_bytes(b"synthetic-build-output\n")
    old = time.time() - 7200
    os.utime(payload, (old, old))
    os.utime(candidate, (old, old))
    return candidate


AVAILABLE = {"status": "available", "known_producers_running": []}


def temporary_directory():
    parent = "/private/tmp" if Path("/private/tmp").is_dir() else None
    return tempfile.TemporaryDirectory(dir=parent)


def make_eligible_plan(candidate: Path) -> dict:
    with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE):
        plan = build_steward.build_plan(audit_args(rebuildable=candidate))
    item = plan["candidates"][0]
    item["kind"] = "xcode-derived-data"
    item["source"] = "macos-power-user"
    item["classification"] = "eligible"
    item["reason_codes"] = ["inactive-rebuildable-candidate"]
    plan.pop("plan_digest", None)
    plan["plan_digest"] = build_steward.digest_value(plan)
    return plan


class BuildStewardTests(unittest.TestCase):
    def test_shared_reservations_cannot_overcommit_headroom(self) -> None:
        with temporary_directory() as directory:
            workspace = Path(directory)
            state = workspace / "state"
            gib = 1024**3
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE), mock.patch.object(
                build_steward, "free_bytes_for", return_value=100 * gib
            ):
                first = build_steward.lease_start(reserve_args(workspace, state, peak=60, floor=20))
                second = build_steward.lease_start(reserve_args(workspace, state, peak=30, floor=20))
            self.assertEqual(first["status"], "active")
            self.assertEqual(second["status"], "blocked")
            self.assertEqual(second["reason"], "headroom-floor-not-met")

    def test_active_reservation_keeps_attributed_root_active(self) -> None:
        with temporary_directory() as directory:
            workspace = Path(directory)
            candidate = make_old_tree(workspace)
            state = workspace / "state"
            args = reserve_args(workspace, state, peak=1, floor=0)
            args.cache_root = [str(candidate)]
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE), mock.patch.object(
                build_steward, "free_bytes_for", return_value=100 * 1024**3
            ):
                build_steward.lease_start(args)
                audit = audit_args(rebuildable=candidate)
                audit.state_dir = str(state)
                plan = build_steward.build_plan(audit)
            self.assertEqual(plan["candidates"][0]["classification"], "active")
            self.assertIn("active-session-reservation", plan["candidates"][0]["reason_codes"])

    def test_failed_reservation_keeps_attributed_root_protected(self) -> None:
        with temporary_directory() as directory:
            workspace = Path(directory)
            candidate = make_old_tree(workspace)
            state = workspace / "state"
            args = reserve_args(workspace, state, peak=1, floor=0)
            args.work_root = [str(candidate)]
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE), mock.patch.object(
                build_steward, "free_bytes_for", return_value=100 * 1024**3
            ):
                started = build_steward.lease_start(args)
                closed = SimpleNamespace(
                    state_dir=str(state), lease=started["lease_id"], outcome="failed"
                )
                build_steward.lease_transition(closed, "closed")
                audit = audit_args(rebuildable=candidate)
                audit.state_dir = str(state)
                plan = build_steward.build_plan(audit)
            self.assertEqual(plan["candidates"][0]["classification"], "protected")
            self.assertIn("incomplete-session-reservation", plan["candidates"][0]["reason_codes"])

    def test_explicit_rebuildable_assertion_stays_review_only(self) -> None:
        with temporary_directory() as directory:
            candidate = make_old_tree(Path(directory))
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE):
                plan = build_steward.build_plan(audit_args(rebuildable=candidate))
            self.assertEqual(plan["candidates"][0]["classification"], "review")

    def test_repository_root_is_protected(self) -> None:
        with temporary_directory() as directory:
            candidate = make_old_tree(Path(directory), "worktree")
            (candidate / ".git").mkdir()
            old = time.time() - 7200
            os.utime(candidate / ".git", (old, old))
            os.utime(candidate, (old, old))
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE):
                plan = build_steward.build_plan(audit_args(rebuildable=candidate))
            item = plan["candidates"][0]
            self.assertEqual(item["classification"], "protected")
            self.assertIn("version-control-state-present", item["reason_codes"])

    def test_symlink_candidate_is_never_eligible(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            target = make_old_tree(parent, "outside")
            link = parent / "cache-link"
            link.symlink_to(target, target_is_directory=True)
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE):
                plan = build_steward.build_plan(audit_args(rebuildable=link))
            self.assertEqual(plan["candidates"][0]["classification"], "protected")
            self.assertTrue(target.exists())

    def test_unavailable_process_visibility_blocks_eligibility(self) -> None:
        with temporary_directory() as directory:
            candidate = make_old_tree(Path(directory))
            unavailable = {"status": "unavailable", "known_producers_running": []}
            with mock.patch.object(build_steward, "process_state", return_value=unavailable):
                plan = build_steward.build_plan(audit_args(rebuildable=candidate))
            self.assertEqual(plan["candidates"][0]["classification"], "review")

    def test_recent_explicit_path_remains_review_only(self) -> None:
        with temporary_directory() as directory:
            candidate = Path(directory) / "cache"
            candidate.mkdir()
            (candidate / "artifact.bin").write_bytes(b"fresh")
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE):
                plan = build_steward.build_plan(audit_args(rebuildable=candidate))
            self.assertEqual(plan["candidates"][0]["classification"], "review")

    def test_tampered_plan_digest_is_rejected(self) -> None:
        with temporary_directory() as directory:
            candidate = make_old_tree(Path(directory))
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE):
                plan = build_steward.build_plan(audit_args(rebuildable=candidate))
            plan["policy"]["minimum_age_seconds"] = 0
            with self.assertRaises(build_steward.StewardError):
                build_steward.verify_plan(plan)

    def test_summary_redacts_exact_paths_and_lists_ids(self) -> None:
        with temporary_directory() as directory:
            candidate = make_old_tree(Path(directory))
            plan = make_eligible_plan(candidate)
            summary = build_steward.summarize_plan(plan)
            self.assertNotIn(str(candidate), summary)
            self.assertIn(plan["candidates"][0]["id"], summary)

    def test_plan_file_is_private(self) -> None:
        with temporary_directory() as directory:
            destination = Path(directory) / "plan.json"
            build_steward.atomic_create_json(destination, {"synthetic": True})
            self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o600)

    def test_apply_reclaims_only_approved_item_and_writes_receipt(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            candidate = make_old_tree(parent)
            untouched = make_old_tree(parent, "unapproved-cache")
            plan = make_eligible_plan(candidate)
            plan_path = parent / "plan.json"
            receipt_path = parent / "receipt.json"
            build_steward.atomic_create_json(plan_path, plan)
            selected = [plan["candidates"][0]]
            args = SimpleNamespace(
                plan=str(plan_path),
                approve=build_steward.approval_digest(plan["plan_digest"], selected),
                item=[plan["candidates"][0]["id"]],
                receipt=str(receipt_path),
                state_dir=str(parent / "state"),
                receipt_reserve_mib=0,
            )
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE), mock.patch.object(
                build_steward, "check_open_handles", return_value="clear"
            ), mock.patch.object(build_steward, "trusted_automatic_candidate", return_value=True):
                receipt = build_steward.apply_plan(args)
            self.assertFalse(candidate.exists())
            self.assertTrue(untouched.exists())
            self.assertEqual(receipt["effects"][0]["status"], "reclaimed")
            self.assertTrue(receipt_path.exists())

    def test_apply_refuses_recently_touched_item_even_with_valid_approval(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            candidate = make_old_tree(parent)
            plan = make_eligible_plan(candidate)
            plan_path = parent / "plan.json"
            build_steward.atomic_create_json(plan_path, plan)
            selected = [plan["candidates"][0]]
            args = SimpleNamespace(
                plan=str(plan_path),
                approve=build_steward.approval_digest(plan["plan_digest"], selected),
                item=[plan["candidates"][0]["id"]],
                receipt=str(parent / "receipt.json"),
                state_dir=str(parent / "state"),
                receipt_reserve_mib=0,
            )
            with mock.patch.object(build_steward, "MIN_AGE_FLOOR_HOURS", REAL_AGE_FLOOR_HOURS), mock.patch.object(
                build_steward, "process_state", return_value=AVAILABLE
            ), mock.patch.object(build_steward, "check_open_handles", return_value="clear"), mock.patch.object(
                build_steward, "trusted_automatic_candidate", return_value=True
            ):
                with self.assertRaises(build_steward.StewardError):
                    build_steward.apply_plan(args)
            self.assertTrue(candidate.exists())

    def test_cli_refuses_min_age_below_floor(self) -> None:
        with mock.patch.object(build_steward, "MIN_AGE_FLOOR_HOURS", REAL_AGE_FLOOR_HOURS):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                build_steward.build_parser().parse_args(["audit", "--read-only", "--min-age-hours", "0"])
            parsed = build_steward.build_parser().parse_args(["audit", "--read-only", "--min-age-hours", "6"])
            self.assertEqual(parsed.min_age_hours, 6.0)

    def test_changed_candidate_is_skipped(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            candidate = make_old_tree(parent)
            plan = make_eligible_plan(candidate)
            (candidate / "late-output.bin").write_bytes(b"changed-after-plan")
            plan_path = parent / "plan.json"
            receipt_path = parent / "receipt.json"
            build_steward.atomic_create_json(plan_path, plan)
            selected = [plan["candidates"][0]]
            args = SimpleNamespace(
                plan=str(plan_path),
                approve=build_steward.approval_digest(plan["plan_digest"], selected),
                item=[plan["candidates"][0]["id"]],
                receipt=str(receipt_path),
                state_dir=str(parent / "state"),
                receipt_reserve_mib=0,
            )
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE), mock.patch.object(
                build_steward, "check_open_handles", return_value="clear"
            ), mock.patch.object(build_steward, "trusted_automatic_candidate", return_value=True):
                with self.assertRaises(build_steward.StewardError):
                    build_steward.apply_plan(args)
            self.assertTrue(candidate.exists())
            self.assertFalse(receipt_path.exists())

    def test_unknown_item_id_stops_before_mutation(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            candidate = make_old_tree(parent)
            plan = make_eligible_plan(candidate)
            plan_path = parent / "plan.json"
            build_steward.atomic_create_json(plan_path, plan)
            args = SimpleNamespace(
                plan=str(plan_path),
                approve=plan["plan_digest"],
                item=["not-in-the-plan"],
                receipt=str(parent / "receipt.json"),
                state_dir=str(parent / "state"),
                receipt_reserve_mib=0,
            )
            with self.assertRaises(build_steward.StewardError):
                build_steward.apply_plan(args)
            self.assertTrue(candidate.exists())

    def test_executor_lock_prevents_second_executor(self) -> None:
        with temporary_directory() as directory:
            state = Path(directory) / "state"
            with build_steward.executor_lock(state):
                with self.assertRaises(build_steward.StewardError):
                    with build_steward.executor_lock(state):
                        self.fail("second executor acquired the lock")

    def test_app_and_simulator_classes_are_not_eligible(self) -> None:
        clean_snapshot = {
            "crossed_mount": False,
            "foreign_owner": False,
            "truncated": False,
            "error_count": 0,
            "contains_vcs": False,
        }
        for kind in ("app-bundle", "simulator-state"):
            classification, _ = build_steward.classification_for(
                kind,
                clean_snapshot,
                age_seconds=100_000,
                minimum_age_seconds=1,
                processes=AVAILABLE,
                root_is_symlink=False,
            )
            self.assertEqual(classification, "review")

    def test_metadata_snapshot_does_not_require_file_read_access(self) -> None:
        with temporary_directory() as directory:
            candidate = make_old_tree(Path(directory))
            payload = candidate / "artifact.bin"
            payload.chmod(0)
            try:
                snapshot = build_steward.snapshot_path(str(candidate), max_entries=100, max_seconds=2)
            finally:
                payload.chmod(0o600)
            self.assertEqual(snapshot["error_count"], 0)
            self.assertGreater(snapshot["entry_count"], 1)

    def test_audit_never_clobbers_existing_output(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            candidate = make_old_tree(parent)
            output = parent / "existing.json"
            output.write_bytes(b"irreplaceable-sentinel")
            args = audit_args(rebuildable=candidate)
            args.output = str(output)
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE):
                with self.assertRaises(build_steward.StewardError):
                    build_steward.command_audit(args)
            self.assertEqual(output.read_bytes(), b"irreplaceable-sentinel")

    def test_read_only_audit_creates_no_candidate_output_or_state_files(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            candidate = make_old_tree(parent)
            payload = candidate / "artifact.bin"
            original_payload = payload.read_bytes()
            original_entries = sorted(path.relative_to(candidate) for path in candidate.rglob("*"))
            output = parent / "must-not-exist.json"
            state = parent / "must-not-exist-state"
            args = audit_args(rebuildable=candidate)
            args.output = None
            args.read_only = True
            args.state_dir = str(state)
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE), mock.patch.object(
                build_steward, "atomic_create_json", side_effect=AssertionError("read-only audit wrote a file")
            ):
                self.assertEqual(build_steward.command_audit(args), 0)
            self.assertEqual(payload.read_bytes(), original_payload)
            self.assertEqual(sorted(path.relative_to(candidate) for path in candidate.rglob("*")), original_entries)
            self.assertFalse(output.exists())
            self.assertFalse(state.exists())

    def test_build_plan_reads_missing_lease_state_without_creating_it(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            candidate = make_old_tree(parent)
            state = parent / "absent-state"
            args = audit_args(rebuildable=candidate)
            args.state_dir = str(state)
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE):
                build_steward.build_plan(args)
            self.assertFalse(state.exists())

    def test_audit_requires_exactly_one_result_mode(self) -> None:
        parser = build_steward.build_parser()
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                parser.parse_args(["audit", "--rebuildable", "/private/tmp/candidate"])
            with self.assertRaises(SystemExit):
                parser.parse_args(
                    [
                        "audit",
                        "--rebuildable",
                        "/private/tmp/candidate",
                        "--read-only",
                        "--output",
                        "/private/tmp/plan.json",
                    ]
                )
        self.assertTrue(
            parser.parse_args(["audit", "--rebuildable", "/private/tmp/candidate", "--read-only"]).read_only
        )
        self.assertEqual(
            parser.parse_args(
                ["audit", "--rebuildable", "/private/tmp/candidate", "--output", "/private/tmp/plan.json"]
            ).output,
            "/private/tmp/plan.json",
        )

    def test_receipt_inside_candidate_is_rejected_without_clobbering(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            candidate = make_old_tree(parent)
            victim = candidate / "artifact.bin"
            original = victim.read_bytes()
            plan = make_eligible_plan(candidate)
            plan_path = parent / "plan.json"
            build_steward.atomic_create_json(plan_path, plan)
            selected = [plan["candidates"][0]]
            args = SimpleNamespace(
                plan=str(plan_path),
                approve=build_steward.approval_digest(plan["plan_digest"], selected),
                item=[selected[0]["id"]],
                receipt=str(victim),
                state_dir=str(parent / "state"),
                receipt_reserve_mib=0,
            )
            with mock.patch.object(build_steward, "trusted_automatic_candidate", return_value=True):
                with self.assertRaises(build_steward.StewardError):
                    build_steward.apply_plan(args)
            self.assertEqual(victim.read_bytes(), original)
            self.assertTrue(candidate.exists())

    def test_executor_lock_rejects_symlink_without_touching_target(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            state = parent / "state"
            state.mkdir(mode=0o700)
            victim = parent / "victim.txt"
            victim.write_bytes(b"keep-me")
            (state / "executor.lock").symlink_to(victim)
            with self.assertRaises(build_steward.StewardError):
                with build_steward.executor_lock(state):
                    self.fail("symlink lock was accepted")
            self.assertEqual(victim.read_bytes(), b"keep-me")

    def test_regular_file_lsof_warning_is_unavailable(self) -> None:
        with temporary_directory() as directory:
            candidate = Path(directory) / "artifact.bin"
            candidate.write_bytes(b"synthetic")
            result = SimpleNamespace(returncode=1, stdout="", stderr="lsof: WARNING: not a directory")
            with mock.patch.object(build_steward.subprocess, "run", return_value=result) as run:
                self.assertEqual(build_steward.check_open_handles(str(candidate)), "unavailable")
            command = run.call_args.args[0]
            self.assertNotIn("+D", command)
            self.assertIn("--", command)

    def test_replaced_root_symlink_is_rejected(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            root = parent / "approved"
            root.mkdir()
            candidate = make_old_tree(root)
            plan = make_eligible_plan(candidate)
            moved = parent / "moved"
            root.rename(moved)
            root.symlink_to(moved, target_is_directory=True)
            plan_path = parent / "plan.json"
            receipt_path = parent / "receipt.json"
            build_steward.atomic_create_json(plan_path, plan)
            selected = [plan["candidates"][0]]
            args = SimpleNamespace(
                plan=str(plan_path),
                approve=build_steward.approval_digest(plan["plan_digest"], selected),
                item=[selected[0]["id"]],
                receipt=str(receipt_path),
                state_dir=str(parent / "state"),
                receipt_reserve_mib=0,
            )
            with mock.patch.object(build_steward, "trusted_automatic_candidate", return_value=True):
                with self.assertRaises(build_steward.StewardError):
                    build_steward.apply_plan(args)
            self.assertTrue((moved / candidate.name).exists())

    def test_approval_digest_binds_exact_selection(self) -> None:
        base = {
            "snapshot": {"allocated_bytes": 10},
            "id": "first",
        }
        other = {
            "snapshot": {"allocated_bytes": 10},
            "id": "second",
        }
        one = build_steward.approval_digest("sha256:plan", [base])
        two = build_steward.approval_digest("sha256:plan", [base, other])
        self.assertNotEqual(one, two)

    def test_existing_quarantine_is_not_overwritten(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            candidate = make_old_tree(parent)
            plan = make_eligible_plan(candidate)
            item = plan["candidates"][0]
            tombstone = parent / f".build-steward-reclaim-{item['id']}"
            tombstone.mkdir()
            marker = tombstone / "marker"
            marker.write_bytes(b"keep")
            plan_path = parent / "plan.json"
            receipt_path = parent / "receipt.json"
            build_steward.atomic_create_json(plan_path, plan)
            args = SimpleNamespace(
                plan=str(plan_path),
                approve=build_steward.approval_digest(plan["plan_digest"], [item]),
                item=[item["id"]],
                receipt=str(receipt_path),
                state_dir=str(parent / "state"),
                receipt_reserve_mib=0,
            )
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE), mock.patch.object(
                build_steward, "check_open_handles", return_value="clear"
            ), mock.patch.object(build_steward, "trusted_automatic_candidate", return_value=True):
                receipt = build_steward.apply_plan(args)
            self.assertTrue(candidate.exists())
            self.assertEqual(marker.read_bytes(), b"keep")
            self.assertEqual(receipt["status"], "partial")

    def test_symlink_inside_candidate_never_deletes_external_target(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            external = parent / "external.txt"
            external.write_bytes(b"keep-external")
            candidate = make_old_tree(parent)
            (candidate / "outside-link").symlink_to(external)
            old = time.time() - 7200
            os.utime(candidate, (old, old))
            plan = make_eligible_plan(candidate)
            item = plan["candidates"][0]
            plan_path = parent / "plan.json"
            receipt_path = parent / "receipt.json"
            build_steward.atomic_create_json(plan_path, plan)
            args = SimpleNamespace(
                plan=str(plan_path),
                approve=build_steward.approval_digest(plan["plan_digest"], [item]),
                item=[item["id"]],
                receipt=str(receipt_path),
                state_dir=str(parent / "state"),
                receipt_reserve_mib=0,
            )
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE), mock.patch.object(
                build_steward, "check_open_handles", return_value="clear"
            ), mock.patch.object(build_steward, "trusted_automatic_candidate", return_value=True):
                receipt = build_steward.apply_plan(args)
            self.assertFalse(candidate.exists())
            self.assertEqual(external.read_bytes(), b"keep-external")
            self.assertEqual(receipt["status"], "complete")

    def test_pending_action_blocks_retry_without_mutation(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            candidate = make_old_tree(parent)
            plan = make_eligible_plan(candidate)
            item = plan["candidates"][0]
            plan_path = parent / "plan.json"
            build_steward.atomic_create_json(plan_path, plan)
            state = parent / "state"
            state.mkdir(mode=0o700)
            receipts = state / "receipts"
            receipts.mkdir(mode=0o700)
            key = build_steward.action_key(plan["plan_digest"], [item["id"]])
            build_steward.atomic_create_json(receipts / f"{key}.pending.json", {"synthetic": True})
            args = SimpleNamespace(
                plan=str(plan_path),
                approve=build_steward.approval_digest(plan["plan_digest"], [item]),
                item=[item["id"]],
                receipt=str(parent / "receipt.json"),
                state_dir=str(state),
                receipt_reserve_mib=0,
            )
            with mock.patch.object(build_steward, "trusted_automatic_candidate", return_value=True):
                with self.assertRaises(build_steward.StewardError):
                    build_steward.apply_plan(args)
            self.assertTrue(candidate.exists())

    def test_partial_apply_exit_is_nonzero(self) -> None:
        receipt = {
            "status": "partial",
            "effects": [{"status": "skipped"}],
            "actual_free_delta_bytes": {},
            "requested_receipt_copy": "written",
        }
        with mock.patch.object(build_steward, "apply_plan", return_value=receipt):
            self.assertEqual(build_steward.command_apply(SimpleNamespace()), 2)

    def test_global_entry_budget_marks_audit_partial(self) -> None:
        with temporary_directory() as directory:
            parent = Path(directory)
            make_old_tree(parent, "one")
            make_old_tree(parent, "two")
            args = audit_args(root=parent)
            args.total_entries = 1
            with mock.patch.object(build_steward, "process_state", return_value=AVAILABLE):
                plan = build_steward.build_plan(args)
            self.assertEqual(plan["audit"]["status"], "partial")


if __name__ == "__main__":
    unittest.main()
