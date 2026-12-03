"""Hash-linked project state with bounded, locked mutations."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from .contracts import RESEARCH_TYPES
from .errors import IntegrityError, StateTransitionError, ValidationError
from .io import (
    _reject_symlink_components,
    append_jsonl,
    atomic_write_text,
    canonical_json,
    exclusive_lock,
    file_transaction,
    load_json,
    new_id,
    project_regular_file,
    read_jsonl,
    utc_now,
)
from .yaml_io import load_yaml

STATE_DIR = ".tsao-research"
MANAGED_MARKER = "This directory is managed by TsaoSciResearcher."
COMPATIBILITY_JSON = {
    "questions.json": "questions",
    "hypotheses.json": "hypotheses",
    "risks.json": "risks",
}
COMPATIBILITY_JSONL = (
    "evidence.jsonl",
    "claims.jsonl",
    "decisions.jsonl",
    "artifacts.jsonl",
    "approvals.jsonl",
    "execution-receipts.jsonl",
)
TRANSITIONS: dict[str, frozenset[str]] = {
    "proposed": frozenset({"planned", "rejected", "superseded"}),
    "planned": frozenset({"running", "rejected", "superseded"}),
    "running": frozenset({"completed", "rejected", "superseded"}),
    "completed": frozenset({"checked", "rejected", "superseded"}),
    "checked": frozenset({"validated", "rejected", "superseded"}),
    "validated": frozenset({"accepted", "rejected", "superseded"}),
    "accepted": frozenset({"superseded"}),
    "rejected": frozenset({"superseded"}),
    "superseded": frozenset(),
}


def project_root(path: str | Path) -> Path:
    requested = Path(path).expanduser()
    requested_root = requested if requested.name == STATE_DIR else requested / STATE_DIR
    _reject_symlink_components(requested_root)
    return requested_root.resolve(strict=False)


def _project_path(root: str | Path) -> Path:
    return project_root(root) / "project.yaml"


def load_project(root: str | Path) -> dict[str, Any]:
    path = _project_path(root)
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError(path)
    value = load_yaml(path)
    if not isinstance(value, dict):
        raise ValidationError("project.yaml must contain a mapping")
    return value


def _event_payload(
    project_id: str,
    action: str,
    previous_state: str | None,
    next_state: str,
    reason: str,
    related_ids: list[str],
    previous_hash: str | None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "event_id": new_id("EVT"),
        "project_id": project_id,
        "action": action,
        "timestamp": utc_now(),
        "previous_state": previous_state,
        "next_state": next_state,
        "reason": reason.strip(),
        "related_ids": related_ids,
        "previous_event_hash": previous_hash,
    }
    payload["event_hash"] = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    return payload


def _write_project(path: Path, project: dict[str, Any]) -> None:
    atomic_write_text(path, yaml.safe_dump(project, sort_keys=False, allow_unicode=True))


def _write_json(path: Path, value: dict[str, Any]) -> None:
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def initialize(
    name: str,
    question: str,
    output: str | Path = ".",
    *,
    research_type: str = "mixed",
    force: bool = False,
) -> Path:
    clean_name = name.strip()
    clean_question = question.strip()
    clean_type = research_type.strip().casefold()
    if not clean_name or len(clean_question) < 3:
        raise ValidationError("project name and a substantive scientific question are required")
    if clean_type not in RESEARCH_TYPES:
        raise ValidationError(f"unsupported research type: {research_type}")
    requested = Path(output).expanduser()
    requested_root = requested if requested.name == STATE_DIR else requested / STATE_DIR
    _reject_symlink_components(requested_root)
    root = project_root(output)
    if root.exists() and any(root.iterdir()) and not force:
        raise FileExistsError(f"{root} exists; pass force=True to replace a managed state directory")
    if root.exists() and any(root.iterdir()):
        marker = root / "README.md"
        if not marker.is_file() or MANAGED_MARKER not in marker.read_text(encoding="utf-8"):
            raise ValidationError(f"refusing to replace unmanaged directory: {root}")

    root.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{root.name}.stage-", dir=root.parent))
    instant = utc_now()
    project_id = new_id("TSR")
    project: dict[str, Any] = {
        "schema_version": "2.0",
        "project_id": project_id,
        "name": clean_name,
        "created_at": instant,
        "updated_at": instant,
        "status": "proposed",
        "scientific_question": clean_question,
        "research_type": clean_type,
        "scope": {"included": [], "excluded": []},
        "rationale": "Initial project definition; hypotheses and evidence remain to be registered.",
        "evidence_policy": {
            "material_claims_require_evidence": True,
            "inferences_require_assumptions": True,
        },
        "approvals": [],
        "computation_handoffs": [],
        "execution_receipts": [],
        "latest_event_hash": None,
    }
    committed = False
    try:
        for directory in (
            "state",
            "registry",
            "literature",
            "data",
            "computation",
            "artifacts",
            "figures",
            "reports",
            "protocols",
        ):
            (stage / directory).mkdir()
        _write_project(stage / "project.yaml", project)
        _write_json(
            stage / "questions.json",
            {
                "questions": [
                    {
                        "question_id": "Q-001",
                        "text": clean_question,
                        "status": "active",
                        "created_at": instant,
                    }
                ]
            },
        )
        _write_json(stage / "hypotheses.json", {"hypotheses": []})
        _write_json(stage / "risks.json", {"risks": []})
        for filename in COMPATIBILITY_JSONL:
            atomic_write_text(stage / filename, "")
        atomic_write_text(stage / "state" / "events.jsonl", "")
        atomic_write_text(
            stage / "README.md",
            f"# Research state\n\n{MANAGED_MARKER}\n",
        )
        event = _event_payload(
            project_id,
            "project.initialized",
            None,
            "proposed",
            "project initialized",
            [project_id, "Q-001"],
            None,
        )
        append_jsonl(stage / "state" / "events.jsonl", event)
        project["latest_event_hash"] = event["event_hash"]
        _write_project(stage / "project.yaml", project)
        if root.exists():
            shutil.rmtree(root)
        stage.replace(root)
        committed = True
    finally:
        if not committed:
            shutil.rmtree(stage, ignore_errors=True)
    return root


def transition(
    root: str | Path,
    next_state: str,
    reason: str,
    approvals: list[str] | None = None,
) -> dict[str, Any]:
    state_root = project_root(root)
    clean_reason = reason.strip()
    if not clean_reason:
        raise ValidationError("transition reason must not be blank")
    if approvals is not None and (
        not isinstance(approvals, list)
        or any(not isinstance(value, str) or not value.strip() for value in approvals)
    ):
        raise ValidationError("approvals must be nonblank reference strings")
    with exclusive_lock(state_root / "state" / ".mutation.lock"):
        verify(state_root)
        project = load_project(state_root)
        current = project.get("status")
        if not isinstance(current, str) or next_state not in TRANSITIONS.get(current, frozenset()):
            raise StateTransitionError(f"illegal transition {current!r}->{next_state!r}")
        existing_approvals = project["approvals"]
        requested = sorted({value.strip() for value in approvals or []})
        new_approvals = [value for value in requested if value not in existing_approvals]
        if next_state == "accepted" and (not requested or new_approvals != requested):
            raise StateTransitionError("accepted state requires fresh recorded approval references")
        project_id = str(project.get("project_id", ""))
        previous_hash = project.get("latest_event_hash")
        event = _event_payload(
            project_id,
            "project.transition",
            current,
            next_state,
            clean_reason,
            requested,
            previous_hash if isinstance(previous_hash, str) else None,
        )
        timestamp = event["timestamp"]
        approvals_path = state_root / "approvals.jsonl"
        decisions_path = state_root / "decisions.jsonl"
        events_path = state_root / "state" / "events.jsonl"
        project_path = state_root / "project.yaml"
        with file_transaction((approvals_path, decisions_path, events_path, project_path)):
            for reference in new_approvals:
                append_jsonl(
                    approvals_path,
                    {
                        "approval_id": new_id("APR"),
                        "project_id": project_id,
                        "timestamp": timestamp,
                        "reference": reference,
                        "transition": next_state,
                        "scope": "project.transition",
                        "event_hash": event["event_hash"],
                        "identity_verification": "DECLARED_NOT_IDENTITY_VERIFIED",
                    },
                )
            append_jsonl(
                decisions_path,
                {
                    "decision_id": new_id("DEC"),
                    "project_id": project_id,
                    "timestamp": timestamp,
                    "previous_state": current,
                    "next_state": next_state,
                    "reason": clean_reason,
                    "approvals": requested,
                },
            )
            append_jsonl(events_path, event)
            project["status"] = next_state
            project["updated_at"] = timestamp
            project["latest_event_hash"] = event["event_hash"]
            project["approvals"] = sorted(set(existing_approvals) | set(requested))
            _write_project(project_path, project)
        return project


def _timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise IntegrityError("event/approval timestamp must be timezone-aware ISO-8601")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise IntegrityError("invalid event/approval timestamp") from exc
    if parsed.utcoffset() is None:
        raise IntegrityError("event/approval timestamp must include a timezone")
    return parsed


def _verify_approvals(
    project: dict[str, Any], events: list[dict[str, Any]], approvals: list[dict[str, Any]]
) -> None:
    registered = project.get("approvals")
    if (
        not isinstance(registered, list)
        or any(not isinstance(value, str) or not value.strip() for value in registered)
        or len(registered) != len(set(registered))
    ):
        raise IntegrityError("project approvals must be unique nonblank reference strings")
    by_hash = {event["event_hash"]: event for event in events}
    references: dict[str, dict[str, Any]] = {}
    ids: set[str] = set()
    for approval in approvals:
        identifier, reference = approval.get("approval_id"), approval.get("reference")
        if (
            not isinstance(identifier, str)
            or not identifier.startswith("APR-")
            or identifier in ids
            or not isinstance(reference, str)
            or not reference.strip()
            or reference in references
        ):
            raise IntegrityError("duplicate or invalid approval ledger identity/reference")
        ids.add(identifier)
        references[reference] = approval
        if "revoked" in approval and (type(approval["revoked"]) is not bool or approval["revoked"]):
            raise IntegrityError("approval is revoked or has an invalid revocation flag")
        event = by_hash.get(approval.get("event_hash", ""))
        if (
            approval.get("project_id") != project.get("project_id")
            or approval.get("scope") != "project.transition"
            or approval.get("identity_verification") != "DECLARED_NOT_IDENTITY_VERIFIED"
            or event is None
            or event.get("action") != "project.transition"
            or approval.get("transition") != event.get("next_state")
            or reference not in event.get("related_ids", [])
            or _timestamp(approval.get("timestamp")) != _timestamp(event.get("timestamp"))
        ):
            raise IntegrityError("approval ledger scope/project/event/target/time binding mismatch")
    if set(references) != set(registered):
        raise IntegrityError("project approvals registry does not match approval ledger")
    for event in events:
        if event.get("next_state") == "accepted":
            related = event.get("related_ids")
            if (
                not isinstance(related, list)
                or not related
                or any(
                    not isinstance(reference, str)
                    or reference not in references
                    or references[reference].get("event_hash") != event["event_hash"]
                    for reference in related
                )
            ):
                raise IntegrityError("accepted event lacks its own bound approval declaration")


def verify(root: str | Path) -> dict[str, Any]:
    state_root = project_root(root)
    project = load_project(state_root)
    for filename, key in COMPATIBILITY_JSON.items():
        path = state_root / filename
        if path.is_symlink() or not path.is_file():
            raise IntegrityError(f"required project registry missing or unsafe: {filename}")
        try:
            value = load_json(path)
        except ValueError as exc:
            raise IntegrityError(f"invalid project registry JSON: {exc}") from exc
        if not isinstance(value, dict) or not isinstance(value.get(key), list):
            raise IntegrityError(f"invalid project registry: {filename}")
    for filename in COMPATIBILITY_JSONL:
        path = state_root / filename
        if path.is_symlink() or not path.is_file():
            raise IntegrityError(f"required project log missing or unsafe: {filename}")
        list(read_jsonl(path))

    handoffs = project.get("computation_handoffs")
    if not isinstance(handoffs, list) or any(not isinstance(value, str) for value in handoffs):
        raise IntegrityError("project computation_handoffs must be a list of paths")
    if len(handoffs) != len(set(handoffs)):
        raise IntegrityError("project computation_handoffs contains duplicate paths")
    for relative in handoffs:
        try:
            candidate = project_regular_file(state_root, relative, field="computation handoff")
        except ValidationError as exc:
            raise IntegrityError(str(exc)) from exc
        try:
            value = load_json(candidate)
        except ValueError as exc:
            raise IntegrityError(f"invalid registered computation handoff JSON: {exc}") from exc
        if not isinstance(value, dict) or value.get("project_id") != project.get("project_id"):
            raise IntegrityError(f"registered computation handoff is invalid: {relative}")

    receipt_ids = project.get("execution_receipts")
    if not isinstance(receipt_ids, list) or any(not isinstance(value, str) for value in receipt_ids):
        raise IntegrityError("project execution_receipts must be a list of receipt IDs")
    receipts = list(read_jsonl(state_root / "execution-receipts.jsonl"))
    actual_receipt_ids = [str(receipt.get("receipt_id", "")) for receipt in receipts]
    if actual_receipt_ids != receipt_ids:
        raise IntegrityError("project execution_receipts registry does not match receipt log")
    if any(receipt.get("project_id") != project.get("project_id") for receipt in receipts):
        raise IntegrityError("execution receipt project mismatch")
    # Delegate to the one real validator; registry identity alone cannot attest bytes.
    from .receipts import verify_receipts

    verify_receipts(state_root)

    event_result = verify_event_records(
        project,
        list(read_jsonl(state_root / "state" / "events.jsonl")),
        list(read_jsonl(state_root / "approvals.jsonl")),
    )
    return {
        **event_result,
        "registries": len(COMPATIBILITY_JSON) + len(COMPATIBILITY_JSONL),
        "execution_receipts": len(receipt_ids),
    }


def verify_event_records(
    project: dict[str, Any], events: list[dict[str, Any]], approvals: list[dict[str, Any]]
) -> dict[str, Any]:
    """Check identical event/approval semantics for a project or archived snapshot."""
    previous_hash: str | None = None
    count = 0
    last_state: str | None = None
    last_timestamp: datetime | None = None
    for count, event in enumerate(events, 1):
        event_hash = event.get("event_hash")
        body = dict(event)
        body.pop("event_hash", None)
        expected = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
        if event.get("previous_event_hash") != previous_hash or event_hash != expected:
            raise IntegrityError(f"event chain invalid at record {count}")
        if event.get("project_id") != project.get("project_id"):
            raise IntegrityError(f"event project mismatch at record {count}")
        timestamp = _timestamp(event.get("timestamp"))
        if last_timestamp is not None and timestamp < last_timestamp:
            raise IntegrityError(f"event timestamp is not chronological at record {count}")
        next_state = event.get("next_state")
        if count == 1:
            legal = (
                event.get("action") == "project.initialized"
                and event.get("previous_state") is None
                and next_state == "proposed"
            )
        else:
            legal = (
                event.get("action") == "project.transition"
                and event.get("previous_state") == last_state
                and isinstance(next_state, str)
                and next_state in TRANSITIONS.get(str(last_state), frozenset())
            )
        if not legal:
            raise IntegrityError(f"illegal or discontinuous event transition at record {count}")
        previous_hash = str(event_hash)
        last_state = str(next_state)
        last_timestamp = timestamp
    if count == 0:
        raise IntegrityError("project event chain is empty")
    if previous_hash != project.get("latest_event_hash"):
        raise IntegrityError("project latest_event_hash does not match event-chain head")
    if last_state != project.get("status"):
        raise IntegrityError("project status does not match the final event")
    _verify_approvals(project, events, approvals)
    return {
        "valid": True,
        "events": count,
        "head": previous_hash,
        "status": last_state,
    }
