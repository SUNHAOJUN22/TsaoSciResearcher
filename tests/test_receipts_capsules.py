from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from tsao_researcher.capsule import export_capsule, verify_capsule
from tsao_researcher.errors import IntegrityError, ValidationError
from tsao_researcher.handoff import create_handoff
from tsao_researcher.io import canonical_json, sha256_file
from tsao_researcher.receipts import record_receipt, verify_receipts
from tsao_researcher.state import initialize, verify

ROOT = Path(__file__).resolve().parents[1]


def _project(tmp_path: Path) -> Path:
    project = initialize("capsule", "what execution evidence was produced?", tmp_path)
    source = project / "data/input.dat"
    source.write_bytes(b"input")
    create_handoff(
        project,
        "computation/job.json",
        "what execution evidence was produced?",
        "energy",
        "quantum",
        ["DFT"],
        ["data/input.dat"],
    )
    output = project / "computation/result.out"
    output.write_text("converged\n", encoding="utf-8")
    record_receipt(
        project,
        "computation/job.json",
        "Gaussian",
        ["g16", "job.com"],
        0,
        ["computation/result.out"],
        "2026-07-24T00:00:00Z",
        "2026-07-24T00:10:00Z",
        engine_version="16",
        environment=["OMP_NUM_THREADS=8", "QUEUE=cpu"],
    )
    return project


def test_receipt_record_and_verify(tmp_path: Path) -> None:
    project = _project(tmp_path)
    result = verify_receipts(project)
    assert result == {
        "valid": True,
        "receipts": 1,
        "verified_outputs": 1,
        "successful": 1,
        "failed": 0,
    }
    assert verify(project)["execution_receipts"] == 1
    receipt = json.loads((project / "execution-receipts.jsonl").read_text(encoding="utf-8").strip())
    schema = json.loads((ROOT / "schemas/v2/execution-receipt.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).validate(receipt)


@pytest.mark.parametrize("consumer", ["receipt", "project", "capsule-export"])
@pytest.mark.parametrize(
    "value",
    [
        "MISSING",
        None,
        False,
        {},
        "not-a-timestamp",
        "2026-11-01T00:00:00",
        "2026-02-30T00:00:00Z",
        "2026-11-01T00:00:00+05:90",
    ],
)
def test_recorded_at_is_required_valid_provenance(tmp_path: Path, consumer: str, value: object) -> None:
    project = _project(tmp_path)
    ledger = project / "execution-receipts.jsonl"
    receipt = json.loads(ledger.read_text(encoding="utf-8"))
    if value == "MISSING":
        receipt.pop("recorded_at")
    else:
        receipt["recorded_at"] = value
    ledger.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    before = ledger.read_bytes()
    destination = tmp_path / "invalid-receipt.zip"
    with pytest.raises(IntegrityError, match="recorded_at"):
        if consumer == "receipt":
            verify_receipts(project)
        elif consumer == "project":
            verify(project)
        else:
            export_capsule(project, destination, mode="full")
    assert ledger.read_bytes() == before
    assert not destination.exists()


@pytest.mark.parametrize("mode", ["metadata", "full"])
@pytest.mark.parametrize(
    "recorded_at",
    ["2000-01-01T00:00:00Z", "2099-12-31T23:59:59.123456+05:30", "2026-07-24t00:15:00z"],
)
def test_generated_provenance_preserves_declared_times_and_historical_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, recorded_at: str
) -> None:
    from tsao_researcher import receipts as receipt_module

    monkeypatch.setattr(receipt_module, "utc_now", lambda: recorded_at)
    project = _project(tmp_path)
    ledger = project / "execution-receipts.jsonl"
    before = ledger.read_bytes()
    receipt = json.loads(before)
    assert receipt["recorded_at"] == recorded_at
    (project / "data/input.dat").write_bytes(b"later working input")
    assert verify_receipts(project)["valid"] is True
    assert verify(project)["valid"] is True
    archive = tmp_path / f"valid-{mode}.zip"
    export_capsule(project, archive, mode=mode)
    assert verify_capsule(archive)["valid"] is True
    assert ledger.read_bytes() == before
    with zipfile.ZipFile(archive) as handle:
        assert handle.read("capsule/project/execution-receipts.jsonl") == before
        if mode == "full":
            retained = receipt["input_snapshots"][0]["snapshot_path"]
            assert handle.read(f"capsule/project/{retained}") == b"input"


def test_receipt_producer_rejects_non_schema_time_without_rewriting_ledgers(tmp_path: Path) -> None:
    project = _project(tmp_path)
    paths = [project / name for name in ("execution-receipts.jsonl", "project.yaml", "artifacts.jsonl")]
    before = [path.read_bytes() for path in paths]
    with pytest.raises(ValidationError, match="started_at"):
        record_receipt(
            project,
            "computation/job.json",
            "synthetic-test-engine",
            ["not-executed"],
            0,
            ["computation/result.out"],
            "2026-07-24 00:00:00Z",
            "2026-07-24T00:10:00Z",
        )
    assert [path.read_bytes() for path in paths] == before


def _rewrite_capsule_manifest(original: Path, target: Path, change: str) -> None:
    with zipfile.ZipFile(original) as source:
        manifest: dict[str, Any] = json.loads(source.read("capsule/manifest.json"))
        if change == "missing-software":
            manifest.pop("software")
        elif change == "unknown-mode":
            manifest["mode"] = "invented-mode"
        elif change == "wrong-total":
            manifest["total_bytes"] = 1
        elif change == "empty-inventory":
            manifest.update(
                files=[], file_count=0, total_bytes=0, tree_sha256=hashlib.sha256(b"").hexdigest()
            )
        elif change == "invalid-verification":
            manifest["state_verification"]["valid"] = False
        elif change == "invalid-project-time":
            manifest["project_created_at"] = "not-a-timestamp"
        elif change == "unknown-property":
            manifest["unrecognized"] = "not part of the declared format"
        elif change == "contradictory-project-status":
            manifest["project_status"] = "accepted"
        elif change == "inconsistent-receipt-total":
            manifest["receipt_verification"]["successful"] = 2
        elif change == "conflicting-receipt-counts":
            manifest["state_verification"]["execution_receipts"] = 2
        else:
            raise AssertionError(change)
        identity = dict(manifest)
        identity.pop("capsule_id")
        manifest["capsule_id"] = "CAP-" + hashlib.sha256(canonical_json(identity).encode()).hexdigest()[:24]
        with zipfile.ZipFile(target, "w") as archive:
            for info in source.infolist():
                if change == "empty-inventory" and info.filename != "capsule/manifest.json":
                    continue
                payload = (
                    canonical_json(manifest).encode()
                    if info.filename == "capsule/manifest.json"
                    else source.read(info.filename)
                )
                archive.writestr(info, payload)


@pytest.mark.parametrize(
    "change",
    [
        "missing-software",
        "unknown-mode",
        "wrong-total",
        "empty-inventory",
        "invalid-verification",
        "invalid-project-time",
        "unknown-property",
        "contradictory-project-status",
        "inconsistent-receipt-total",
        "conflicting-receipt-counts",
    ],
)
def test_self_consistent_capsule_id_does_not_validate_malformed_metadata(tmp_path: Path, change: str) -> None:
    project = _project(tmp_path)
    original, malformed = tmp_path / "original.zip", tmp_path / "malformed.zip"
    export_capsule(project, original, mode="full")
    before = original.read_bytes()
    _rewrite_capsule_manifest(original, malformed, change)
    with pytest.raises(IntegrityError):
        verify_capsule(malformed)
    assert original.read_bytes() == before


def test_invalid_project_metadata_cannot_replace_published_capsule(tmp_path: Path) -> None:
    import yaml

    project = _project(tmp_path)
    archive = tmp_path / "published.zip"
    result = export_capsule(project, archive, mode="full")
    sidecar = Path(result["sidecar"])
    before = archive.read_bytes(), sidecar.read_bytes()
    project_path = project / "project.yaml"
    metadata = yaml.safe_load(project_path.read_text(encoding="utf-8"))
    metadata["created_at"] = "not-a-timestamp"
    project_path.write_text(yaml.safe_dump(metadata), encoding="utf-8")
    with pytest.raises(IntegrityError, match="project_created_at"):
        export_capsule(project, archive, mode="full")
    assert (archive.read_bytes(), sidecar.read_bytes()) == before


@pytest.mark.parametrize("mode", ["metadata", "full"])
def test_capsule_preserves_mixed_successful_and_failed_receipts(tmp_path: Path, mode: str) -> None:
    project = _project(tmp_path)
    record_receipt(
        project,
        "computation/job.json",
        "synthetic-test-engine",
        ["not-executed"],
        17,
        [],
        "2026-07-24T01:00:00Z",
        "2026-07-24T01:00:02Z",
    )
    ledger = project / "execution-receipts.jsonl"
    before = ledger.read_bytes()
    archive = tmp_path / f"mixed-{mode}.zip"
    export_capsule(project, archive, mode=mode)
    assert verify_capsule(archive)["valid"] is True
    with zipfile.ZipFile(archive) as handle:
        manifest = json.loads(handle.read("capsule/manifest.json"))
        assert manifest["state_verification"]["execution_receipts"] == 2
        assert manifest["receipt_verification"] == {
            "valid": True,
            "receipts": 2,
            "verified_outputs": 1,
            "successful": 1,
            "failed": 1,
        }
        assert handle.read("capsule/project/execution-receipts.jsonl") == before
    assert ledger.read_bytes() == before


def test_receipt_detects_output_tampering(tmp_path: Path) -> None:
    project = _project(tmp_path)
    (project / "computation/result.out").write_text("tampered\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="checksum mismatch"):
        verify_receipts(project)


def test_capsule_is_deterministic_and_schema_valid(tmp_path: Path) -> None:
    project = _project(tmp_path)
    first = tmp_path / "first.zip"
    second = tmp_path / "second.zip"
    result = export_capsule(project, first, mode="full")
    export_capsule(project, second, mode="full")
    assert first.read_bytes() == second.read_bytes()
    assert result["files"] > 5
    verified = verify_capsule(first)
    assert verified["valid"] is True
    with zipfile.ZipFile(first) as handle:
        manifest = json.loads(handle.read("capsule/manifest.json"))
    schema = json.loads((ROOT / "schemas/v2/reproducibility-capsule.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).validate(manifest)


def test_capsule_excludes_persistent_lock_recovery_guard(tmp_path: Path) -> None:
    project = _project(tmp_path)
    guard = project / "state" / ".tsao-researcher-lock-recovery.guard"
    guard.write_bytes(b"\0")
    archive = tmp_path / "capsule-with-lock-guard.zip"

    export_capsule(project, archive, mode="full")

    with zipfile.ZipFile(archive) as handle:
        names = set(handle.namelist())
    assert "capsule/project/state/.tsao-researcher-lock-recovery.guard" not in names


def test_capsule_detects_manifest_preserving_tamper(tmp_path: Path) -> None:
    project = _project(tmp_path)
    original = tmp_path / "original.zip"
    tampered = tmp_path / "tampered.zip"
    export_capsule(project, original, mode="full")
    with zipfile.ZipFile(original) as source, zipfile.ZipFile(tampered, "w") as target:
        for info in source.infolist():
            payload = source.read(info.filename)
            if info.filename.endswith("computation/result.out"):
                payload = b"tampered\n"
            target.writestr(info, payload)
    with pytest.raises(IntegrityError, match="checksum mismatch"):
        verify_capsule(tampered)


def test_metadata_capsule_excludes_raw_data(tmp_path: Path) -> None:
    project = _project(tmp_path)
    capsule = tmp_path / "metadata.zip"
    export_capsule(project, capsule, mode="metadata")
    with zipfile.ZipFile(capsule) as handle:
        names = set(handle.namelist())
    assert "capsule/project/data/input.dat" not in names
    assert "capsule/project/project.yaml" in names


def test_capsule_rejects_a_symlinked_project_root(tmp_path: Path) -> None:
    outside = initialize("outside", "does the capsule stay within its requested root?", tmp_path / "outside")
    (outside / "data" / "outside-only.txt").write_text("outside sentinel\n", encoding="utf-8")
    linked = tmp_path / "linked"
    linked.mkdir()
    try:
        (linked / ".tsao-research").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links unavailable")

    destination = tmp_path / "must-not-be-created.zip"
    with pytest.raises(ValidationError, match="symbolic-link path component"):
        export_capsule(linked, destination, mode="full")

    assert not destination.exists()


def test_success_receipt_requires_output(tmp_path: Path) -> None:
    project = initialize("receipt", "what output was produced?", tmp_path)
    source = project / "data/input.dat"
    source.write_bytes(b"input")
    create_handoff(
        project,
        "computation/job.json",
        "what output was produced?",
        "energy",
        "q",
        ["DFT"],
        ["data/input.dat"],
    )
    from tsao_researcher.errors import ValidationError

    with pytest.raises(ValidationError, match="requires at least one"):
        record_receipt(
            project,
            "computation/job.json",
            "engine",
            ["run"],
            0,
            [],
            "2026-07-24T00:00:00Z",
            "2026-07-24T00:00:01Z",
        )


def test_failed_receipt_is_explicit_and_may_have_no_output(tmp_path: Path) -> None:
    project = initialize("receipt", "why did execution fail?", tmp_path)
    source = project / "data/input.dat"
    source.write_bytes(b"input")
    create_handoff(
        project, "computation/job.json", "why did execution fail?", "energy", "q", ["DFT"], ["data/input.dat"]
    )
    receipt = record_receipt(
        project,
        "computation/job.json",
        "engine",
        ["run"],
        2,
        [],
        "2026-07-24T00:00:00Z",
        "2026-07-24T00:00:01Z",
    )
    assert receipt["status"] == "failed" and receipt["evidence_level"] == "failed"
    assert verify_receipts(project)["failed"] == 1


def test_receipt_detects_handoff_and_duration_tampering(tmp_path: Path) -> None:
    project = _project(tmp_path)
    log = project / "execution-receipts.jsonl"
    receipt = json.loads(log.read_text(encoding="utf-8"))
    receipt["duration_seconds"] = 1
    log.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="duration mismatch"):
        verify_receipts(project)
    receipt["duration_seconds"] = 600
    receipt["handoff_id"] = "COMP-tampered"
    log.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="handoff mismatch"):
        verify_receipts(project)


def test_capsule_rejects_unsafe_or_incomplete_archives(tmp_path: Path) -> None:
    unsafe = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(unsafe, "w") as handle:
        handle.writestr("../escape", b"x")
    with pytest.raises(IntegrityError, match="unsafe capsule member"):
        verify_capsule(unsafe)
    missing = tmp_path / "missing.zip"
    with zipfile.ZipFile(missing, "w") as handle:
        handle.writestr("capsule/readme.txt", b"x")
    with pytest.raises(IntegrityError, match="manifest is missing"):
        verify_capsule(missing)


def test_receipt_input_boundaries(tmp_path: Path) -> None:
    from tsao_researcher import receipts as receipt_module
    from tsao_researcher.errors import ValidationError

    project = initialize("receipt", "what boundaries are enforced?", tmp_path)
    source = project / "data/input.dat"
    source.write_bytes(b"input")
    create_handoff(
        project,
        "computation/job.json",
        "what boundaries are enforced?",
        "energy",
        "q",
        ["DFT"],
        ["data/input.dat"],
    )
    output = project / "computation/result.out"
    output.write_bytes(b"result")
    base = {
        "root": project,
        "handoff_path": "computation/job.json",
        "engine": "engine",
        "command": ["run"],
        "exit_code": 0,
        "outputs": ["computation/result.out"],
        "started_at": "2026-07-24T00:00:00Z",
        "finished_at": "2026-07-24T00:00:01Z",
    }
    for field, value, message in [
        ("started_at", "", "required"),
        ("started_at", "not-a-time", "ISO-8601"),
        ("started_at", "2026-07-24T00:00:00", "timezone"),
        ("finished_at", "2026-07-23T23:59:59Z", "must not precede"),
        ("engine", " ", "engine"),
        ("command", [""], "command vector"),
        ("handoff_path", "../outside.json", "escapes"),
        ("handoff_path", "missing.json", "not a regular"),
    ]:
        args = dict(base)
        args[field] = value
        with pytest.raises(ValidationError, match=message):
            record_receipt(**args)
    with pytest.raises(ValidationError, match="KEY=VALUE"):
        record_receipt(**base, environment=["BAD"])
    with pytest.raises(ValidationError, match="KEY=VALUE"):
        record_receipt(**base, environment=["A=1", "A=2"])
    with pytest.raises(ValidationError, match="more than"):
        receipt_module._output_records(project, ["x"] * (receipt_module.MAX_OUTPUT_FILES + 1))


def test_receipt_registry_and_semantic_tamper_boundaries(tmp_path: Path) -> None:
    import yaml

    project = _project(tmp_path)
    project_path = project / "project.yaml"
    record = yaml.safe_load(project_path.read_text(encoding="utf-8"))
    record["execution_receipts"].append(record["execution_receipts"][0])
    project_path.write_text(yaml.safe_dump(record, sort_keys=False), encoding="utf-8")
    with pytest.raises(IntegrityError, match="duplicate IDs"):
        verify_receipts(project)

    project = _project(tmp_path / "second")
    log = project / "execution-receipts.jsonl"
    receipt = json.loads(log.read_text(encoding="utf-8"))
    receipt["status"] = "unknown"
    log.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="status invalid"):
        verify_receipts(project)


def test_capsule_manifest_identity_and_member_boundaries(tmp_path: Path) -> None:
    project = _project(tmp_path)
    original = tmp_path / "original-boundaries.zip"
    export_capsule(project, original, mode="full")
    invalid_id = tmp_path / "invalid-id.zip"
    with zipfile.ZipFile(original) as source, zipfile.ZipFile(invalid_id, "w") as target:
        for info in source.infolist():
            payload = source.read(info.filename)
            if info.filename == "capsule/manifest.json":
                manifest = json.loads(payload)
                manifest["capsule_id"] = "CAP-" + "0" * 24
                payload = (json.dumps(manifest, sort_keys=True) + "\n").encode()
            target.writestr(info, payload)
    with pytest.raises(IntegrityError, match="identifier"):
        verify_capsule(invalid_id)

    duplicate = tmp_path / "duplicate.zip"
    with pytest.warns(UserWarning, match="Duplicate name"), zipfile.ZipFile(duplicate, "w") as target:
        target.writestr("capsule/manifest.json", b"{}")
        target.writestr("capsule/manifest.json", b"{}")
    with pytest.raises(IntegrityError, match="duplicate capsule member"):
        verify_capsule(duplicate)

    with pytest.raises(FileNotFoundError):
        verify_capsule(tmp_path / "does-not-exist.zip")


def test_capsule_detects_tree_digest_tampering_with_consistent_identifier(
    tmp_path: Path,
) -> None:
    import hashlib

    from tsao_researcher.io import canonical_json

    project = _project(tmp_path)
    original = tmp_path / "tree-original.zip"
    tampered = tmp_path / "tree-tampered.zip"
    export_capsule(project, original, mode="full")
    with zipfile.ZipFile(original) as source, zipfile.ZipFile(tampered, "w") as target:
        for info in source.infolist():
            payload = source.read(info.filename)
            if info.filename == "capsule/manifest.json":
                manifest = json.loads(payload)
                manifest["tree_sha256"] = "0" * 64
                identity = dict(manifest)
                identity.pop("capsule_id", None)
                manifest["capsule_id"] = (
                    "CAP-" + hashlib.sha256(canonical_json(identity).encode("utf-8")).hexdigest()[:24]
                )
                payload = (canonical_json(manifest) + "\n").encode("utf-8")
            target.writestr(info, payload)
    with pytest.raises(IntegrityError, match="tree digest mismatch"):
        verify_capsule(tampered)


@pytest.mark.parametrize("value", ["NaN", "1", True, None, [], {}, 10**400])
def test_receipt_rejects_non_numeric_or_nonfinite_duration(tmp_path: Path, value: object) -> None:
    project = _project(tmp_path)
    path = project / "execution-receipts.jsonl"
    receipt = json.loads(path.read_text(encoding="utf-8"))
    receipt["finished_at"] = "2026-07-24T00:00:01Z"
    receipt["duration_seconds"] = value
    path.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="duration"):
        verify_receipts(project)


def test_receipt_rejects_negative_duration_within_tolerance(tmp_path: Path) -> None:
    project = _project(tmp_path)
    path = project / "execution-receipts.jsonl"
    receipt = json.loads(path.read_text(encoding="utf-8"))
    receipt["finished_at"] = receipt["started_at"]
    receipt["duration_seconds"] = -1e-7
    path.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="duration"):
        verify_receipts(project)


@pytest.mark.parametrize("value", [False, 0.0, True, None, "1", 1.5])
def test_receipt_rejects_non_integer_exit_code(tmp_path: Path, value: object) -> None:
    project = _project(tmp_path)
    path = project / "execution-receipts.jsonl"
    receipt = json.loads(path.read_text(encoding="utf-8"))
    receipt["exit_code"] = value
    if value != 0:
        receipt["status"] = "failed"
        receipt["evidence_level"] = "failed"
    path.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match=r"exit.code"):
        verify_receipts(project)


@pytest.mark.parametrize("value", [True, 1.0])
def test_receipt_rejects_non_integer_output_size(tmp_path: Path, value: object) -> None:
    project = _project(tmp_path)
    path = project / "execution-receipts.jsonl"
    receipt = json.loads(path.read_text(encoding="utf-8"))
    output = project / "computation/result.out"
    output.write_bytes(b"x")
    receipt["outputs"][0]["sha256"] = sha256_file(output)
    receipt["outputs"][0]["size_bytes"] = value
    path.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="size"):
        verify_receipts(project)


@pytest.mark.parametrize("duration", [0, 1, 1.0])
@pytest.mark.parametrize("exit_code", [0, -9, 3])
def test_receipt_preserves_valid_numeric_metadata(
    tmp_path: Path, duration: int | float, exit_code: int
) -> None:
    project = _project(tmp_path)
    path = project / "execution-receipts.jsonl"
    receipt = json.loads(path.read_text(encoding="utf-8"))
    receipt["finished_at"] = f"2026-07-24T00:00:0{int(duration)}Z"
    receipt["duration_seconds"] = duration
    receipt["exit_code"] = exit_code
    receipt["status"] = "succeeded" if exit_code == 0 else "failed"
    receipt["evidence_level"] = "executed" if exit_code == 0 else "failed"
    path.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    assert verify_receipts(project)["valid"] is True


def test_receipt_rejects_json_numeric_overflow_as_integrity_error(tmp_path: Path) -> None:
    project = _project(tmp_path)
    path = project / "execution-receipts.jsonl"
    receipt = json.loads(path.read_text(encoding="utf-8"))
    receipt["duration_seconds"] = "OVERFLOW_PLACEHOLDER"
    text = json.dumps(receipt).replace('"OVERFLOW_PLACEHOLDER"', "1e999")
    path.write_text(text + "\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="duration"):
        verify_receipts(project)
