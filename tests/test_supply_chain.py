from __future__ import annotations

import json
from pathlib import Path

from scripts import build_readme_facts, build_sbom, build_validation_evidence, generate_checksums
from scripts.digest_utils import canonical_file_bytes, canonical_sha256

ROOT = Path(__file__).resolve().parents[1]


def test_sbom_is_deterministic_and_matches_lock() -> None:
    first = build_sbom.build()
    second = build_sbom.build()
    assert first == second
    assert not build_sbom.validate(first)
    locked = [
        line
        for line in (ROOT / "requirements-ci.lock").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    assert len(first["components"]) == len(locked)
    assert first["metadata"]["properties"][1]["value"] == canonical_sha256(ROOT / "requirements-ci.lock")


def test_validation_evidence_schema_16_and_lock_digest() -> None:
    value = build_validation_evidence.build(
        "1" * 40,
        "2" * 40,
        123,
        2,
        "2026-07-24",
        attested=True,
    )
    assert value["schema_version"] == "1.6"
    assert value["validation_scope"] == "current-tree"
    assert value["gates"][f"json_schemas_{value['verified_inventory']['schemas']}"] == "PASS"
    assert value["provenance"]["commit_resolution"] == "external-attestation"
    assert len(value["provenance"]["dependency_lock_sha256"]) == 64
    assert value["provenance"]["dependency_lock_sha256"] == canonical_sha256(ROOT / "requirements-ci.lock")
    assert build_validation_evidence.validate(value) == []
    schema = json.loads((ROOT / "schemas/v2/validation-evidence.schema.json").read_text(encoding="utf-8"))
    assert schema["properties"]["schema_version"]["const"] == "1.6"


def test_checked_in_evidence_can_be_truthful_preflight() -> None:
    value = build_validation_evidence.build(evidence_date="2026-07-24")
    assert value["validation_scope"] == "preflight"
    assert value["gates"][f"json_schemas_{value['verified_inventory']['schemas']}"] == "PASS"
    assert value["status"] == "PARTIAL"
    assert value["gates"]["critical_mutation_killed"] == "NOT_RUN"
    assert value["provenance"]["workflow_run_id"] is None
    assert build_validation_evidence.validate(value) == []
    facts = build_readme_facts.build_facts()
    diagram_count = facts["repository_assets"]["ai_diagrams"]
    assert diagram_count == len(build_readme_facts.VISUAL_ATLAS_ASSETS)
    assert diagram_count >= 29
    assert build_readme_facts._readme_errors(facts) == []


def test_repository_checksum_ignores_coverage_runtime_files(tmp_path: Path) -> None:
    (tmp_path / "source.py").write_text("value = 1\n", encoding="utf-8")
    baseline = generate_checksums.build(tmp_path)

    (tmp_path / ".coverage").write_text("runtime data", encoding="utf-8")
    (tmp_path / ".coverage.worker-1").write_text("parallel runtime data", encoding="utf-8")
    assert generate_checksums.build(tmp_path) == baseline

    (tmp_path / ".coveragerc").write_text("[run]\nbranch = true\n", encoding="utf-8")
    assert generate_checksums.build(tmp_path) != baseline


def test_repository_hashes_normalize_text_newlines_but_keep_binary_bytes(tmp_path: Path) -> None:
    lf = tmp_path / "source.py"
    crlf = tmp_path / "source-copy.py"
    lf.write_bytes(b"first line\nsecond line\n")
    crlf.write_bytes(b"first line\r\nsecond line\r\n")
    assert canonical_file_bytes(lf) == canonical_file_bytes(crlf)
    assert canonical_sha256(lf) == canonical_sha256(crlf)

    png = tmp_path / "image.png"
    png.write_bytes(b"binary\r\nbytes")
    assert canonical_file_bytes(png) == b"binary\r\nbytes"


def test_validation_tree_digest_ignores_coverage_runtime_files(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "source.py").write_text("value = 1\n", encoding="utf-8")
    monkeypatch.setattr(build_validation_evidence, "ROOT", tmp_path)
    baseline = build_validation_evidence.tree_digest()

    (tmp_path / ".coverage").write_text("runtime data", encoding="utf-8")
    (tmp_path / ".coverage.worker-1").write_text("parallel runtime data", encoding="utf-8")
    assert build_validation_evidence.tree_digest() == baseline

    (tmp_path / ".coveragerc").write_text("[run]\nbranch = true\n", encoding="utf-8")
    digest_with_config = build_validation_evidence.tree_digest()
    assert digest_with_config[1] == baseline[1] + 1
    assert digest_with_config[0] != baseline[0]
