"""Retained receipt/payload consistency; these fixtures execute no scientific engine."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.test_capsule_summary_binding import _reseal
from tsao_researcher.capsule import export_capsule, verify_capsule
from tsao_researcher.errors import IntegrityError
from tsao_researcher.handoff import create_handoff
from tsao_researcher.io import canonical_json
from tsao_researcher.receipts import record_receipt
from tsao_researcher.state import initialize


def _receipt_capsule(tmp_path: Path, mode: str) -> tuple[Path, dict[str, str]]:
    root = initialize("receipt control", "Do retained bytes match the recorded receipt?", tmp_path)
    (root / "data/input.dat").write_bytes(b"synthetic input\n")
    (root / "data/output.dat").write_bytes(b"synthetic raw output; no engine executed\n")
    (root / "reports/output.dat").write_bytes(b"synthetic report output; no engine executed\n")
    create_handoff(
        root, "computation/job.json", "fixture question", "energy", "quantum", ["DFT"], ["data/input.dat"]
    )
    receipt = record_receipt(
        root,
        "computation/job.json",
        "synthetic-fixture",
        ["not-executed"],
        0,
        ["data/output.dat", "reports/output.dat"],
        "2026-12-03T00:00:00Z",
        "2026-12-03T00:00:01Z",
    )
    original = tmp_path / "original.zip"
    export_capsule(root, original, mode=mode)
    assert verify_capsule(original)["valid"] is True
    return original, {
        "handoff": "computation/job.json",
        "retained_output": "reports/output.dat",
        "raw_output": "data/output.dat",
        "snapshot": receipt["input_snapshots"][0]["snapshot_path"],
    }


@pytest.mark.parametrize(
    ("mode", "role"),
    [
        ("full", "handoff"),
        ("full", "retained_output"),
        ("full", "raw_output"),
        ("full", "snapshot"),
        ("metadata", "handoff"),
        ("metadata", "retained_output"),
    ],
)
def test_resealed_payload_bytes_must_match_the_retained_receipt(tmp_path: Path, mode: str, role: str) -> None:
    original, paths = _receipt_capsule(tmp_path, mode)

    def mutate(manifest: dict[str, Any], contents: dict[str, bytes]) -> None:
        name = "capsule/project/" + paths[role]
        contents[name] += b"\n"

    rewritten = _reseal(original, tmp_path / "changed-payload.zip", mutate)
    before = rewritten.read_bytes()
    with pytest.raises(IntegrityError, match="archived receipt payload checksum mismatch"):
        verify_capsule(rewritten)
    assert rewritten.read_bytes() == before


@pytest.mark.parametrize("mode", ["metadata", "full"])
def test_same_size_output_replacement_is_not_hidden_by_inventory_resealing(tmp_path: Path, mode: str) -> None:
    original, paths = _receipt_capsule(tmp_path, mode)

    def mutate(manifest: dict[str, Any], contents: dict[str, bytes]) -> None:
        name = "capsule/project/" + paths["retained_output"]
        contents[name] = b"X" + contents[name][1:]

    rewritten = _reseal(original, tmp_path / "same-size.zip", mutate)
    with pytest.raises(IntegrityError, match="archived receipt payload checksum mismatch"):
        verify_capsule(rewritten)


@pytest.mark.parametrize(
    ("mode", "role"),
    [
        ("full", "handoff"),
        ("full", "raw_output"),
        ("full", "snapshot"),
        ("metadata", "handoff"),
        ("metadata", "retained_output"),
    ],
)
def test_mode_cannot_hide_missing_payloads_outside_its_declared_exclusions(
    tmp_path: Path, mode: str, role: str
) -> None:
    original, paths = _receipt_capsule(tmp_path, mode)

    def mutate(manifest: dict[str, Any], contents: dict[str, bytes]) -> None:
        relative = paths[role]
        contents.pop("capsule/project/" + relative)
        manifest["files"] = [record for record in manifest["files"] if record["path"] != relative]

    rewritten = _reseal(original, tmp_path / "missing-payload.zip", mutate)
    with pytest.raises(IntegrityError, match="archived receipt payload is missing"):
        verify_capsule(rewritten)


@pytest.mark.parametrize(
    "change",
    [
        "unregistered-handoff",
        "invalid-handoff-registry",
        "duplicate-output",
        "snapshot-identity",
        "handoff-id",
        "handoff-boundary",
        "handoff-input",
        "handoff-json",
    ],
)
def test_resealed_declarations_preserve_internal_receipt_bindings(tmp_path: Path, change: str) -> None:
    original, paths = _receipt_capsule(tmp_path, "metadata")

    def mutate(manifest: dict[str, Any], contents: dict[str, bytes]) -> None:
        project_name = "capsule/project/project.yaml"
        ledger_name = "capsule/project/execution-receipts.jsonl"
        handoff_name = "capsule/project/" + paths["handoff"]
        project = yaml.safe_load(contents[project_name])
        receipt = json.loads(contents[ledger_name])
        if change == "unregistered-handoff":
            project["computation_handoffs"] = []
        elif change == "invalid-handoff-registry":
            project["computation_handoffs"] = {}
        elif change == "duplicate-output":
            receipt["outputs"].append(dict(receipt["outputs"][0]))
            manifest["receipt_verification"]["verified_outputs"] += 1
        elif change == "snapshot-identity":
            receipt["input_snapshots"][0]["snapshot_path"] = "artifacts/input-snapshots/" + "f" * 64
        else:
            handoff = json.loads(contents[handoff_name])
            if change == "handoff-id":
                handoff["handoff_id"] = "COMP-unrelated"
            elif change == "handoff-boundary":
                handoff["execution_boundary"]["solver_executed"] = True
            elif change == "handoff-input":
                handoff["inputs"][0]["sha256"] = "e" * 64
            contents[handoff_name] = (
                b"{invalid}" if change == "handoff-json" else canonical_json(handoff).encode()
            )
            receipt["handoff_sha256"] = hashlib.sha256(contents[handoff_name]).hexdigest()
        contents[project_name] = yaml.safe_dump(project, sort_keys=False, allow_unicode=True).encode()
        contents[ledger_name] = (canonical_json(receipt) + "\n").encode()

    rewritten = _reseal(original, tmp_path / "unbound-declaration.zip", mutate)
    with pytest.raises(IntegrityError, match="archived"):
        verify_capsule(rewritten)


@pytest.mark.parametrize("mode", ["metadata", "full"])
@pytest.mark.parametrize(
    "change",
    [
        "duration",
        "negative-duration",
        "blank-engine",
        "blank-version",
        "blank-environment-key",
        "float-output-size",
        "truth-boundary",
    ],
)
def test_archive_receipt_metadata_uses_the_live_receipt_semantics(
    tmp_path: Path, mode: str, change: str
) -> None:
    original, _ = _receipt_capsule(tmp_path, mode)

    def mutate(manifest: dict[str, Any], contents: dict[str, bytes]) -> None:
        name = "capsule/project/execution-receipts.jsonl"
        receipt = json.loads(contents[name])
        if change == "duration":
            receipt["duration_seconds"] = 2.0
        elif change == "negative-duration":
            receipt["finished_at"] = "2026-12-02T23:59:59Z"
        elif change == "blank-engine":
            receipt["engine"]["name"] = " "
        elif change == "blank-version":
            receipt["engine"]["version"] = "\t"
        elif change == "blank-environment-key":
            receipt["environment"] = {" ": "retained value"}
        elif change == "float-output-size":
            receipt["outputs"][0]["size_bytes"] = float(receipt["outputs"][0]["size_bytes"])
        elif change == "truth-boundary":
            receipt["truth_boundary"] = "An execution declaration grants scientific acceptance."
        contents[name] = (canonical_json(receipt) + "\n").encode()

    rewritten = _reseal(original, tmp_path / "invalid-metadata.zip", mutate)
    with pytest.raises(IntegrityError, match="invalid archived receipt metadata"):
        verify_capsule(rewritten)


def test_metadata_omits_raw_data_but_checks_every_payload_it_retains(tmp_path: Path) -> None:
    original, paths = _receipt_capsule(tmp_path, "metadata")
    with zipfile.ZipFile(original) as archive:
        assert "capsule/project/" + paths["raw_output"] not in archive.namelist()
        assert "capsule/project/" + paths["snapshot"] not in archive.namelist()
        assert "capsule/project/" + paths["retained_output"] in archive.namelist()
    assert verify_capsule(original)["valid"] is True


def _pending_handoff_capsule(tmp_path: Path, mode: str, handoff_path: str) -> Path:
    root = initialize("pending control", "Is the registered handoff retained?", tmp_path)
    (root / "data/input.dat").write_bytes(b"synthetic input; no execution\n")
    create_handoff(root, handoff_path, "fixture question", "energy", "quantum", ["DFT"], ["data/input.dat"])
    original = tmp_path / "pending.zip"
    export_capsule(root, original, mode=mode)
    assert verify_capsule(original)["valid"] is True
    return original


@pytest.mark.parametrize("mode", ["metadata", "full"])
@pytest.mark.parametrize("change", ["missing", "other-project", "invalid-json"])
def test_registered_handoff_binding_applies_before_any_execution_receipt(
    tmp_path: Path, mode: str, change: str
) -> None:
    relative = "computation/pending.json"
    original = _pending_handoff_capsule(tmp_path, mode, relative)

    def mutate(manifest: dict[str, Any], contents: dict[str, bytes]) -> None:
        name = "capsule/project/" + relative
        if change == "missing":
            contents.pop(name)
            manifest["files"] = [record for record in manifest["files"] if record["path"] != relative]
        elif change == "other-project":
            handoff = json.loads(contents[name])
            handoff["project_id"] = "unrelated-project"
            contents[name] = canonical_json(handoff).encode()
        else:
            contents[name] = b"{invalid}"

    rewritten = _reseal(original, tmp_path / "invalid-pending.zip", mutate)
    with pytest.raises(IntegrityError, match="archived"):
        verify_capsule(rewritten)


@pytest.mark.parametrize("mode", ["metadata", "full"])
@pytest.mark.parametrize("handoff_path", ["computation/pending.json", "data/pending.json"])
def test_pending_handoffs_need_no_receipts_and_respect_metadata_omissions(
    tmp_path: Path, mode: str, handoff_path: str
) -> None:
    original = _pending_handoff_capsule(tmp_path, mode, handoff_path)
    with zipfile.ZipFile(original) as archive:
        retained = "capsule/project/" + handoff_path in archive.namelist()
        assert retained == (mode == "full" or handoff_path.startswith("computation/"))
        manifest = json.loads(archive.read("capsule/manifest.json"))
        assert manifest["receipt_verification"]["receipts"] == 0
    assert verify_capsule(original)["valid"] is True
