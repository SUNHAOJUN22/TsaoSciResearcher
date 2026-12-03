"""Archive integrity fixtures; no engine execution or scientific acceptance."""

from __future__ import annotations

import hashlib
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tsao_researcher.capsule import export_capsule, verify_capsule
from tsao_researcher.errors import IntegrityError
from tsao_researcher.handoff import create_handoff
from tsao_researcher.io import canonical_json
from tsao_researcher.receipts import record_receipt
from tsao_researcher.state import initialize, transition


def _reseal(
    original: Path,
    destination: Path,
    mutate: Callable[[dict[str, Any], dict[str, bytes]], None],
) -> Path:
    """Preserve a valid public checksum envelope while changing one assertion."""
    with zipfile.ZipFile(original) as archive:
        contents = {info.filename: archive.read(info.filename) for info in archive.infolist()}
    manifest = json.loads(contents.pop("capsule/manifest.json"))
    mutate(manifest, contents)
    for record in manifest["files"]:
        payload = contents["capsule/project/" + record["path"]]
        record.update(size_bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest())
    manifest["file_count"] = len(manifest["files"])
    manifest["total_bytes"] = sum(record["size_bytes"] for record in manifest["files"])
    tree = hashlib.sha256()
    for record in manifest["files"]:
        tree.update(record["path"].encode("utf-8") + b"\0" + record["sha256"].encode("ascii") + b"\n")
    manifest["tree_sha256"] = tree.hexdigest()
    manifest.pop("capsule_id")
    manifest["capsule_id"] = "CAP-" + hashlib.sha256(canonical_json(manifest).encode()).hexdigest()[:24]
    with zipfile.ZipFile(destination, "w") as archive:
        archive.writestr("capsule/manifest.json", canonical_json(manifest).encode())
        for name, payload in contents.items():
            archive.writestr(name, payload)
    return destination


@pytest.mark.parametrize("mode", ["metadata", "full"])
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("project_id", "TSR-unrelated-project"),
        ("project_status", "accepted"),
        ("project_created_at", "2000-01-01T00:00:00Z"),
        ("project_updated_at", "2000-01-01T00:00:00Z"),
        ("state_verification.events", 999),
        ("state_verification.head", "0" * 64),
        ("state_verification.registries", 999),
        ("receipt_verification.verified_outputs", 999),
        ("receipt_verification.receipts", 999),
    ],
)
def test_manifest_claims_must_match_archived_project_records(
    tmp_path: Path, mode: str, field: str, value: Any
) -> None:
    root = initialize("binding control", "Does the archive bind its summaries?", tmp_path)
    original = tmp_path / "original.zip"
    export_capsule(root, original, mode=mode)
    assert verify_capsule(original)["valid"] is True

    def mutate(manifest: dict[str, Any], contents: dict[str, bytes]) -> None:
        if "." in field:
            parent, key = field.split(".")
            manifest[parent][key] = value
        else:
            manifest[field] = value
        if field == "project_status":
            manifest["state_verification"]["status"] = value
        if field == "receipt_verification.receipts":
            manifest["receipt_verification"]["successful"] = value
            manifest["state_verification"]["execution_receipts"] = value

    rewritten = _reseal(original, tmp_path / "inconsistent.zip", mutate)
    before = rewritten.read_bytes()
    with pytest.raises(IntegrityError, match="archived"):
        verify_capsule(rewritten)
    assert rewritten.read_bytes() == before


@pytest.mark.parametrize(
    "relative", ["project.yaml", "state/events.jsonl", "approvals.jsonl", "execution-receipts.jsonl"]
)
def test_provenance_records_cannot_be_removed_from_a_resealed_inventory(
    tmp_path: Path, relative: str
) -> None:
    root = initialize("binding control", "Are the recorded state sources present?", tmp_path)
    original = tmp_path / "original.zip"
    export_capsule(root, original)

    def mutate(manifest: dict[str, Any], contents: dict[str, bytes]) -> None:
        manifest["files"] = [record for record in manifest["files"] if record["path"] != relative]
        contents.pop("capsule/project/" + relative)

    rewritten = _reseal(original, tmp_path / "missing.zip", mutate)
    with pytest.raises(IntegrityError, match="archived"):
        verify_capsule(rewritten)


@pytest.mark.parametrize(
    ("relative", "payload"),
    [
        ("project.yaml", b"[]\n"),
        ("project.yaml", b"name: [unterminated\n"),
        ("questions.json", b"{invalid}\n"),
        ("hypotheses.json", b'{"hypotheses": {}}\n'),
        ("claims.jsonl", b"[]\n"),
        ("claims.jsonl", b'{"claim_id":"C-original","claim_id":"C-shadow"}\n'),
        ("evidence.jsonl", b"\xff\n"),
        ("execution-receipts.jsonl", b'{"receipt_id":"RUN-phantom"}\n'),
    ],
)
def test_resealed_container_cannot_certify_malformed_provenance_records(
    tmp_path: Path, relative: str, payload: bytes
) -> None:
    root = initialize("malformed record control", "Do checksums authenticate malformed metadata?", tmp_path)
    original = tmp_path / "original.zip"
    export_capsule(root, original)

    def mutate(manifest: dict[str, Any], contents: dict[str, bytes]) -> None:
        contents["capsule/project/" + relative] = payload

    rewritten = _reseal(original, tmp_path / "malformed.zip", mutate)
    with pytest.raises(IntegrityError, match="archived"):
        verify_capsule(rewritten)


def test_event_hashes_are_verified_even_when_archive_checksums_are_recomputed(tmp_path: Path) -> None:
    root = initialize("binding control", "Does the event-chain remain internally consistent?", tmp_path)
    original = tmp_path / "original.zip"
    export_capsule(root, original)

    def mutate(manifest: dict[str, Any], contents: dict[str, bytes]) -> None:
        name = "capsule/project/state/events.jsonl"
        event = json.loads(contents[name])
        event["reason"] = "This assertion was changed after the event was recorded."
        contents[name] = (canonical_json(event) + "\n").encode()

    rewritten = _reseal(original, tmp_path / "broken-event.zip", mutate)
    with pytest.raises(IntegrityError, match="event chain invalid"):
        verify_capsule(rewritten)


@pytest.mark.parametrize("separator", ["\u0085", "\u2028", "\u2029"])
def test_unicode_separators_in_json_strings_are_not_record_delimiters(tmp_path: Path, separator: str) -> None:
    root = initialize("Unicode positive control", "Can valid JSONL text still round-trip?", tmp_path)
    transition(root, "planned", "a retained" + separator + "reason")
    destination = tmp_path / "unicode.zip"
    export_capsule(root, destination)
    assert verify_capsule(destination)["valid"] is True


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_legacy_jsonl_line_endings_and_blank_records_remain_valid(tmp_path: Path, newline: str) -> None:
    root = initialize("newline positive control", "Can valid legacy JSONL records be verified?", tmp_path)
    original = tmp_path / "original.zip"
    export_capsule(root, original)

    def mutate(manifest: dict[str, Any], contents: dict[str, bytes]) -> None:
        name = "capsule/project/state/events.jsonl"
        contents[name] = (" " + newline + contents[name].decode().rstrip("\n") + newline + newline).encode()

    rewritten = _reseal(original, tmp_path / "legacy-newlines.zip", mutate)
    assert verify_capsule(rewritten)["valid"] is True


@pytest.mark.parametrize("mode", ["metadata", "full"])
def test_accepted_project_with_success_and_failure_receipts_remains_verifiable(
    tmp_path: Path, mode: str
) -> None:
    root = initialize("positive control", "Can valid recorded provenance still be exported?", tmp_path)
    (root / "data/input.dat").write_bytes(b"synthetic input fixture\n")
    (root / "data/output.dat").write_bytes(b"synthetic output fixture; no engine executed\n")
    create_handoff(
        root, "computation/job.json", "fixture question", "energy", "quantum", ["DFT"], ["data/input.dat"]
    )
    for exit_code, outputs in ((0, ["data/output.dat"]), (2, [])):
        record_receipt(
            root,
            "computation/job.json",
            "synthetic-fixture",
            ["not-executed"],
            exit_code,
            outputs,
            "2026-12-03T00:00:00Z",
            "2026-12-03T00:00:01Z",
        )
    for status in ("planned", "running", "completed", "checked", "validated", "accepted"):
        transition(
            root,
            status,
            "software fixture only",
            approvals=["declared-fixture-reviewer"] if status == "accepted" else None,
        )
    destination = tmp_path / "valid.zip"
    export_capsule(root, destination, mode=mode)
    result = verify_capsule(destination)
    assert result["valid"] is True
    with zipfile.ZipFile(destination) as archive:
        manifest = json.loads(archive.read("capsule/manifest.json"))
        assert manifest["project_status"] == "accepted"
        assert manifest["receipt_verification"]["receipts"] == 2
        assert manifest["receipt_verification"]["verified_outputs"] == 1
        assert ("capsule/project/data/output.dat" in archive.namelist()) is (mode == "full")
