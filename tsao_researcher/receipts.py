"""Explicit execution receipts for externally run scientific computations."""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from ._provenance_schema import validate_provenance
from .errors import IntegrityError, ValidationError
from .input_snapshots import snapshot_inputs, verify_input_snapshots
from .io import (
    append_jsonl,
    atomic_write_text,
    exclusive_lock,
    file_transaction,
    load_json,
    new_id,
    project_regular_file,
    read_jsonl,
    sha256_file,
    utc_now,
)
from .state import load_project, project_root

RECEIPT_LOG = "execution-receipts.jsonl"
MAX_OUTPUT_FILES = 10_000


def _parse_timestamp(value: str, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be an ISO-8601 string")
    text = value.strip()
    if not text:
        raise ValidationError(f"{field} is required")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError(f"{field} must be ISO-8601") from exc
    if parsed.tzinfo is None:
        raise ValidationError(f"{field} must include a timezone")
    return parsed


def _safe_project_file(state_root: Path, relative: str, *, field: str) -> Path:
    if not relative.strip():
        raise ValidationError(f"{field} path must not be blank")
    return project_regular_file(state_root, relative, field=field)


def _output_records(state_root: Path, outputs: list[str]) -> list[dict[str, Any]]:
    if not isinstance(outputs, list) or any(
        not isinstance(value, str) or not value.strip() for value in outputs
    ):
        raise ValidationError("receipt outputs must be a list of nonblank paths")
    if len(outputs) > MAX_OUTPUT_FILES:
        raise ValidationError(f"receipt has more than {MAX_OUTPUT_FILES} outputs")
    if len(set(outputs)) != len(outputs):
        raise ValidationError("receipt output paths must be unique")
    resolved_root = state_root.resolve()
    metadata_paths = [resolved_root / name for name in (RECEIPT_LOG, "project.yaml", "artifacts.jsonl")]
    records: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for relative in outputs:
        candidate = _safe_project_file(state_root, relative, field="output")
        if any(
            candidate == metadata or (metadata.exists() and candidate.samefile(metadata))
            for metadata in metadata_paths
        ):
            raise ValidationError("receipt outputs must not alias mutable receipt or project metadata")
        canonical_path = candidate.relative_to(resolved_root).as_posix()
        if canonical_path in seen_paths:
            raise ValidationError("receipt output paths must be unique after resolution")
        seen_paths.add(canonical_path)
        records.append(
            {
                "path": canonical_path,
                "size_bytes": candidate.stat().st_size,
                "sha256": sha256_file(candidate),
            }
        )
    return records


def _environment(values: list[str] | None) -> dict[str, str]:
    if values is not None and (
        not isinstance(values, list) or any(not isinstance(value, str) for value in values)
    ):
        raise ValidationError("environment must be a list of KEY=VALUE strings")
    result: dict[str, str] = {}
    for item in values or []:
        key, separator, value = item.partition("=")
        clean_key = key.strip()
        if not separator or not clean_key or clean_key in result:
            raise ValidationError("environment entries must be unique KEY=VALUE pairs")
        # Environment values are execution inputs; surrounding whitespace may
        # be significant to the engine and must survive provenance recording.
        result[clean_key] = value
    return dict(sorted(result.items()))


def record_receipt(
    root: str | Path,
    handoff_path: str,
    engine: str,
    command: list[str],
    exit_code: int,
    outputs: list[str],
    started_at: str,
    finished_at: str,
    *,
    engine_version: str = "",
    environment: list[str] | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Record user-supplied execution evidence without launching an external engine."""

    state_root = project_root(root)
    project = load_project(state_root)
    if not isinstance(handoff_path, str):
        raise TypeError("handoff_path must be a string")
    handoff_file = _safe_project_file(state_root, handoff_path, field="handoff")
    handoff = load_json(handoff_file)
    registered_handoffs = project.get("computation_handoffs", [])
    relative_handoff = handoff_file.relative_to(state_root.resolve()).as_posix()
    if not isinstance(registered_handoffs, list) or relative_handoff not in registered_handoffs:
        raise ValidationError("handoff is not registered in this project")
    if not isinstance(handoff, dict) or handoff.get("project_id") != project.get("project_id"):
        raise ValidationError("handoff does not belong to this project")
    if handoff.get("status") != "ready" or handoff.get("evidence_level") != "prepared":
        raise ValidationError("execution receipts require a ready, prepared handoff")
    boundary = handoff.get("execution_boundary")
    if not isinstance(boundary, dict) or boundary.get("solver_executed") is not False:
        raise ValidationError("handoff execution boundary is missing or invalid")
    if (
        not isinstance(engine, str)
        or not isinstance(command, list)
        or any(not isinstance(value, str) for value in command)
    ):
        raise TypeError("engine and command values must be strings")
    if isinstance(exit_code, bool) or not isinstance(exit_code, int):
        raise TypeError("exit_code must be an integer")
    if not engine.strip() or not command or not command[0].strip() or any("\0" in value for value in command):
        raise ValidationError("engine and a non-empty command vector are required")
    if not isinstance(engine_version, str) or not isinstance(notes, str):
        raise ValidationError("engine_version and notes must be strings")
    start = _parse_timestamp(started_at, "started_at")
    finish = _parse_timestamp(finished_at, "finished_at")
    if finish < start:
        raise ValidationError("finished_at must not precede started_at")
    output_records = _output_records(state_root, outputs)
    status = "succeeded" if exit_code == 0 else "failed"
    if status == "succeeded" and not output_records:
        raise ValidationError("a successful execution receipt requires at least one checksum-verified output")
    input_snapshots = snapshot_inputs(state_root, handoff.get("inputs"))
    receipt = {
        "schema_version": "2.0",
        "receipt_id": new_id("RUN"),
        "project_id": project["project_id"],
        "handoff_id": handoff.get("handoff_id"),
        "handoff_path": relative_handoff,
        "handoff_sha256": sha256_file(handoff_file),
        "engine": {"name": engine.strip(), "version": engine_version.strip() or None},
        # Keep argv bytes represented by each string, including significant
        # whitespace. Validation must not rewrite the recorded command.
        "command": list(command),
        "started_at": started_at.strip(),
        "finished_at": finished_at.strip(),
        "duration_seconds": round((finish - start).total_seconds(), 6),
        "exit_code": int(exit_code),
        "status": status,
        "evidence_level": "executed" if status == "succeeded" else "failed",
        "outputs": output_records,
        "input_snapshots": input_snapshots,
        "environment": _environment(environment),
        "notes": notes.strip(),
        "recorded_at": utc_now(),
        "truth_boundary": "This receipt records supplied execution evidence; it does not grant scientific acceptance.",
    }
    validate_provenance(receipt, "execution-receipt.schema.json", "execution receipt")
    relative_receipt = RECEIPT_LOG
    with exclusive_lock(state_root / "state" / ".mutation.lock"):
        project = load_project(state_root)
        registered = project.get("execution_receipts", [])
        if not isinstance(registered, list):
            raise ValidationError("project execution_receipts must be a list")
        receipt_path = state_root / relative_receipt
        project_path = state_root / "project.yaml"
        artifacts_path = state_root / "artifacts.jsonl"
        with file_transaction((receipt_path, project_path, artifacts_path)):
            append_jsonl(receipt_path, receipt)
            registered.append(receipt["receipt_id"])
            project["execution_receipts"] = registered
            project["updated_at"] = receipt["recorded_at"]
            atomic_write_text(
                project_path,
                yaml.safe_dump(project, sort_keys=False, allow_unicode=True),
            )
            append_jsonl(
                artifacts_path,
                {
                    "artifact_id": new_id("ART"),
                    "project_id": project["project_id"],
                    "artifact_type": "execution-receipt",
                    "path": relative_receipt,
                    "status": status,
                    "related_ids": [receipt["receipt_id"], str(receipt["handoff_id"])],
                    "created_at": receipt["recorded_at"],
                },
            )
    return receipt


def _verify_receipt_metadata(receipt: dict[str, Any]) -> str:
    """Check shared receipt declarations without claiming their payload bytes were verified."""
    receipt_id = str(receipt.get("receipt_id", ""))
    engine = receipt.get("engine")
    if (
        not isinstance(engine, dict)
        or set(engine) != {"name", "version"}
        or not isinstance(engine.get("name"), str)
        or not engine["name"].strip()
        or (
            engine["version"] is not None
            and (not isinstance(engine["version"], str) or not engine["version"].strip())
        )
    ):
        raise IntegrityError(f"execution receipt engine identity invalid: {receipt_id}")
    command = receipt.get("command")
    if (
        not isinstance(command, list)
        or not command
        or any(not isinstance(value, str) or "\0" in value for value in command)
        or not command[0].strip()
    ):
        raise IntegrityError(f"execution receipt command argv invalid: {receipt_id}")
    environment = receipt.get("environment")
    if not isinstance(environment, dict) or any(
        not isinstance(key, str) or not key.strip() or not isinstance(value, str)
        for key, value in environment.items()
    ):
        raise IntegrityError(f"execution receipt environment invalid: {receipt_id}")
    if not isinstance(receipt.get("notes"), str):
        raise IntegrityError(f"execution receipt notes invalid: {receipt_id}")
    if not str(receipt.get("truth_boundary", "")).endswith("does not grant scientific acceptance."):
        raise IntegrityError(f"execution receipt truth boundary invalid: {receipt_id}")
    try:
        started = _parse_timestamp(str(receipt.get("started_at", "")), "started_at")
        finished = _parse_timestamp(str(receipt.get("finished_at", "")), "finished_at")
    except ValidationError as exc:
        raise IntegrityError(f"execution receipt timestamp invalid: {receipt_id}") from exc
    if finished < started:
        raise IntegrityError(f"execution receipt has negative duration: {receipt_id}")
    expected_duration = (finished - started).total_seconds()
    duration = receipt.get("duration_seconds")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)):
        raise IntegrityError(f"execution receipt duration must be a finite number: {receipt_id}")
    try:
        duration_value = float(duration)
    except OverflowError as exc:
        raise IntegrityError(f"execution receipt duration exceeds the finite range: {receipt_id}") from exc
    if not math.isfinite(duration_value) or duration_value < 0:
        raise IntegrityError(f"execution receipt duration must be finite and non-negative: {receipt_id}")
    if abs(duration_value - expected_duration) > 1e-6:
        raise IntegrityError(f"execution receipt duration mismatch: {receipt_id}")
    status = receipt.get("status")
    exit_code = receipt.get("exit_code")
    if isinstance(exit_code, bool) or not isinstance(exit_code, int):
        raise IntegrityError(f"execution receipt exit_code must be an integer: {receipt_id}")
    if status == "succeeded":
        if exit_code != 0 or receipt.get("evidence_level") != "executed":
            raise IntegrityError(f"successful execution receipt semantics invalid: {receipt_id}")
    elif status == "failed":
        if exit_code == 0 or receipt.get("evidence_level") != "failed":
            raise IntegrityError(f"failed execution receipt semantics invalid: {receipt_id}")
    else:
        raise IntegrityError(f"execution receipt status invalid: {receipt_id}")
    outputs = receipt.get("outputs")
    if (
        not isinstance(outputs, list)
        or len(outputs) > MAX_OUTPUT_FILES
        or (status == "succeeded" and not outputs)
    ):
        raise IntegrityError(f"execution receipt outputs invalid: {receipt_id}")
    for output in outputs:
        if not isinstance(output, dict):
            raise IntegrityError(f"execution receipt output invalid: {receipt_id}")
        size_bytes = output.get("size_bytes")
        if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes < 0:
            raise IntegrityError(
                f"execution receipt output size must be a non-negative integer: {receipt_id}"
            )
        relative = output.get("path")
        if not isinstance(relative, str) or not relative.strip():
            raise IntegrityError(f"execution receipt output path invalid: {receipt_id}")
    return str(status)


def verify_receipts(root: str | Path) -> dict[str, Any]:
    """Verify receipt registry, handoff identity, timestamps and output hashes."""

    state_root = project_root(root)
    project = load_project(state_root)
    try:
        receipts = list(read_jsonl(state_root / RECEIPT_LOG))
    except ValidationError as exc:
        raise IntegrityError(f"execution receipt log is invalid: {exc}") from exc
    registered = project.get("execution_receipts", [])
    if not isinstance(registered, list) or any(not isinstance(value, str) for value in registered):
        raise IntegrityError("project execution_receipts must be a list of receipt IDs")
    if len(registered) != len(set(registered)):
        raise IntegrityError("project execution_receipts contains duplicate IDs")
    output_count = 0
    successful = 0
    failed = 0
    actual_ids: list[str] = []
    for index, receipt in enumerate(receipts, 1):
        if not isinstance(receipt, dict):
            raise IntegrityError(f"execution receipt {index} is not an object")
        receipt_id = str(receipt.get("receipt_id", ""))
        if not receipt_id.startswith("RUN-"):
            raise IntegrityError(f"execution receipt {index} has an invalid ID")
        actual_ids.append(receipt_id)
        if receipt.get("schema_version") != "2.0":
            raise IntegrityError(f"execution receipt schema invalid: {receipt_id}")
        if receipt.get("project_id") != project.get("project_id"):
            raise IntegrityError(f"execution receipt project mismatch: {receipt_id}")
        handoff_path = str(receipt.get("handoff_path", ""))
        try:
            handoff_file = _safe_project_file(state_root, handoff_path, field="handoff")
        except ValidationError as exc:
            raise IntegrityError(str(exc)) from exc
        registered_handoffs = project.get("computation_handoffs", [])
        if not isinstance(registered_handoffs, list) or handoff_path not in registered_handoffs:
            raise IntegrityError(f"execution receipt handoff is not registered: {receipt_id}")
        try:
            handoff = load_json(handoff_file)
        except ValueError as exc:
            raise IntegrityError(f"invalid execution receipt handoff JSON: {exc}") from exc
        if not isinstance(handoff, dict) or handoff.get("handoff_id") != receipt.get("handoff_id"):
            raise IntegrityError(f"execution receipt handoff mismatch: {receipt_id}")
        if handoff.get("project_id") != project.get("project_id"):
            raise IntegrityError(f"execution receipt handoff project mismatch: {receipt_id}")
        if handoff.get("status") != "ready" or handoff.get("evidence_level") != "prepared":
            raise IntegrityError(f"execution receipt handoff readiness invalid: {receipt_id}")
        boundary = handoff.get("execution_boundary")
        if not isinstance(boundary, dict) or boundary.get("solver_executed") is not False:
            raise IntegrityError(f"execution receipt handoff boundary invalid: {receipt_id}")
        if receipt.get("handoff_sha256") != sha256_file(handoff_file):
            raise IntegrityError(f"execution receipt handoff checksum mismatch: {receipt_id}")
        verify_input_snapshots(state_root, handoff.get("inputs"), receipt.get("input_snapshots"))
        status = _verify_receipt_metadata(receipt)
        successful += status == "succeeded"
        failed += status == "failed"
        seen_paths: set[str] = set()
        for output in receipt["outputs"]:
            relative = output["path"]
            try:
                candidate = _safe_project_file(state_root, relative, field="output")
            except ValidationError as exc:
                raise IntegrityError(str(exc)) from exc
            canonical_path = candidate.relative_to(state_root.resolve()).as_posix()
            if canonical_path in seen_paths:
                raise IntegrityError(f"duplicate execution output path: {relative}")
            seen_paths.add(canonical_path)
            if candidate.stat().st_size != output.get("size_bytes") or sha256_file(candidate) != output.get("sha256"):  # fmt: skip
                raise IntegrityError(f"execution output checksum mismatch: {relative}")
            output_count += 1
        try:
            validate_provenance(receipt, "execution-receipt.schema.json", "execution receipt")
        except ValidationError as exc:
            raise IntegrityError(str(exc)) from exc
    if actual_ids != registered:
        raise IntegrityError("project execution_receipts registry does not match receipt log order")
    return {
        "valid": True,
        "receipts": len(receipts),
        "verified_outputs": output_count,
        "successful": successful,
        "failed": failed,
    }


__all__ = ["RECEIPT_LOG", "record_receipt", "verify_receipts"]
