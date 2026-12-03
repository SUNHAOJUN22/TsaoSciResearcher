"""Deterministic, verifiable reproducibility capsules for project state."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import platform
import shutil
import stat
import tempfile
import zipfile
from dataclasses import dataclass
from io import StringIO
from pathlib import Path, PurePosixPath
from typing import Any

from ._provenance_schema import validate_provenance
from .errors import IntegrityError, ValidationError
from .input_snapshots import input_manifest
from .io import (
    MAX_JSONL_RECORD_BYTES,
    MAX_JSONL_RECORDS,
    MAX_TEXT_BYTES,
    _decode_json,
    _reject_symlink_components,
    atomic_write_text,
    canonical_json,
    exclusive_lock,
    sha256_file,
)
from .receipts import _verify_receipt_metadata, verify_receipts
from .state import (
    COMPATIBILITY_JSON,
    COMPATIBILITY_JSONL,
    load_project,
    project_root,
    verify,
    verify_event_records,
)
from .version import __version__
from .yaml_io import decode_yaml

CAPSULE_SCHEMA_VERSION = "1.0"
FIXED_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
MAX_FILES = 20_000
MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024 * 1024
METADATA_EXCLUDED_TOP_LEVEL = {"data", "figures", "artifacts"}
IGNORED_NAMES = {".mutation.lock", ".tsao-researcher-lock-recovery.guard", ".DS_Store"}
IGNORED_DIRECTORIES = {".git", ".pytest_cache", "__pycache__"}


@dataclass(frozen=True, slots=True)
class _ProjectFile:
    path: Path
    relative: Path
    size: int


def _safe_member(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if (
        not name
        or "\\" in name
        or path.as_posix() != name
        or path.is_absolute()
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise IntegrityError(f"unsafe capsule member: {name}")
    if path.parts[0] != "capsule":
        raise IntegrityError(f"capsule member must use capsule/ prefix: {name}")
    return path


def _role(relative: Path) -> str:
    top = relative.parts[0] if relative.parts else "root"
    return {
        "state": "event-chain",
        "data": "research-data",
        "computation": "computation",
        "protocols": "protocol",
        "reports": "report",
        "figures": "figure",
        "artifacts": "artifact",
        "literature": "literature",
        "registry": "registry",
    }.get(top, "project-metadata")


def _project_files(root: Path, output: Path, mode: str) -> tuple[list[_ProjectFile], int]:
    rows: list[_ProjectFile] = []
    total = 0
    resolved_root = root.resolve()
    resolved_output = output.resolve(strict=False)
    for directory, dirnames, filenames in os.walk(resolved_root, topdown=True, followlinks=False):
        current = Path(directory)
        relative_directory = current.relative_to(resolved_root)
        kept_directories: list[str] = []
        for name in dirnames:
            child = current / name
            relative = child.relative_to(resolved_root)
            if child.is_symlink():
                raise ValidationError(f"symbolic links are forbidden in capsules: {relative.as_posix()}")
            if name in IGNORED_DIRECTORIES:
                continue
            if mode == "metadata" and not relative_directory.parts and name in METADATA_EXCLUDED_TOP_LEVEL:
                continue
            kept_directories.append(name)
        dirnames[:] = kept_directories
        for name in filenames:
            path = current / name
            relative = path.relative_to(resolved_root)
            if path.resolve(strict=False) == resolved_output or name in IGNORED_NAMES:
                continue
            if path.is_symlink():
                raise ValidationError(f"symbolic links are forbidden in capsules: {relative.as_posix()}")
            info = path.stat(follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode):
                continue
            if info.st_size > MAX_FILE_BYTES:
                raise ValidationError(f"capsule file exceeds {MAX_FILE_BYTES} bytes: {relative.as_posix()}")
            if len(rows) >= MAX_FILES:
                raise ValidationError(f"capsule has more than {MAX_FILES} files")
            total += info.st_size
            if total > MAX_TOTAL_BYTES:
                raise ValidationError("capsule exceeds total expanded-size limit")
            rows.append(_ProjectFile(path, relative, info.st_size))
    rows.sort(key=lambda item: item.relative.as_posix())
    return rows, total


def _tree_digest(records: list[dict[str, Any]]) -> str:
    digest = hashlib.sha256()
    for record in records:
        digest.update(str(record["path"]).encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(record["sha256"]).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _zip_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, FIXED_TIMESTAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o644 << 16
    info.flag_bits |= 0x800
    return info


def _archived_text(handle: zipfile.ZipFile, relative: str) -> str:
    name = f"capsule/project/{relative}"
    try:
        if handle.getinfo(name).file_size > MAX_TEXT_BYTES:
            raise IntegrityError(f"archived metadata exceeds the text-size limit: {relative}")
        return handle.read(name).decode("utf-8", errors="strict")
    except (KeyError, UnicodeError) as exc:
        raise IntegrityError(f"archived metadata is missing or not UTF-8: {relative}") from exc


def _archived_jsonl(handle: zipfile.ZipFile, relative: str) -> list[dict[str, Any]]:
    records = []
    # Match iter_jsonl's universal newline handling; Unicode separators inside
    # a JSON string are ordinary payload characters, not record delimiters.
    for line_number, line in enumerate(StringIO(_archived_text(handle, relative), newline=None), 1):
        if line_number > MAX_JSONL_RECORDS or len(line.encode("utf-8")) > MAX_JSONL_RECORD_BYTES:
            raise IntegrityError(f"archived JSONL exceeds the record budget: {relative}")
        if not line.strip():
            continue
        try:
            record = _decode_json(line)
        except ValueError as exc:
            raise IntegrityError(f"invalid archived JSONL: {relative}") from exc
        if not isinstance(record, dict):
            raise IntegrityError(f"archived JSONL record must be an object: {relative}")
        records.append(record)
    return records


def _verify_archived_summary(handle: zipfile.ZipFile, manifest: dict[str, Any]) -> None:
    """Bind self-described summaries to retained records, without authenticating their author."""
    try:
        project = decode_yaml(_archived_text(handle, "project.yaml"))
    except (ValueError, RecursionError) as exc:
        raise IntegrityError("invalid archived project.yaml") from exc
    if not isinstance(project, dict):
        raise IntegrityError("archived project.yaml must contain a mapping")
    for field, key in (
        ("project_id", "project_id"),
        ("project_status", "status"),
        ("project_created_at", "created_at"),
        ("project_updated_at", "updated_at"),
    ):
        if manifest[field] != project.get(key):
            raise IntegrityError(f"capsule {field} does not match archived project.yaml")

    for relative, key in COMPATIBILITY_JSON.items():
        try:
            value = _decode_json(_archived_text(handle, relative))
        except ValueError as exc:
            raise IntegrityError(f"invalid archived project registry: {relative}") from exc
        if not isinstance(value, dict) or not isinstance(value.get(key), list):
            raise IntegrityError(f"invalid archived project registry: {relative}")
    ledgers = {relative: _archived_jsonl(handle, relative) for relative in COMPATIBILITY_JSONL}
    event_result = verify_event_records(
        project, _archived_jsonl(handle, "state/events.jsonl"), ledgers["approvals.jsonl"]
    )
    state_summary = manifest["state_verification"]
    if any(state_summary[field] != value for field, value in event_result.items()):
        raise IntegrityError("capsule state verification does not match archived events")
    if state_summary["registries"] != len(COMPATIBILITY_JSON) + len(COMPATIBILITY_JSONL):
        raise IntegrityError("capsule registry count does not match archived project registries")

    receipts = ledgers["execution-receipts.jsonl"]
    for receipt in receipts:
        try:
            validate_provenance(receipt, "execution-receipt.schema.json", "archived execution receipt")
        except ValidationError as exc:
            raise IntegrityError(str(exc)) from exc
        if receipt["project_id"] != project["project_id"]:
            raise IntegrityError("archived execution receipt project mismatch")
        try:
            _verify_receipt_metadata(receipt)
        except IntegrityError as exc:
            raise IntegrityError(f"invalid archived receipt metadata: {exc}") from exc
    receipt_ids = [receipt["receipt_id"] for receipt in receipts]
    if len(receipt_ids) != len(set(receipt_ids)) or receipt_ids != project.get("execution_receipts"):
        raise IntegrityError("archived receipt registry does not match its ledger")
    expected_receipts = {
        "valid": True,
        "receipts": len(receipts),
        "verified_outputs": sum(len(receipt["outputs"]) for receipt in receipts),
        "successful": sum(receipt["status"] == "succeeded" for receipt in receipts),
        "failed": sum(receipt["status"] == "failed" for receipt in receipts),
    }
    if manifest["receipt_verification"] != expected_receipts:
        raise IntegrityError("capsule receipt verification does not match archived receipts")
    if state_summary["execution_receipts"] != len(receipts):
        raise IntegrityError("capsule state receipt count does not match archived receipts")
    _verify_archived_receipt_bindings(handle, manifest, project, receipts)


def _verify_archived_receipt_bindings(
    handle: zipfile.ZipFile,
    manifest: dict[str, Any],
    project: dict[str, Any],
    receipts: list[dict[str, Any]],
) -> None:
    """Compare retained payload identities with receipt declarations, after ZIP hashes pass."""
    inventory = {record["path"]: record for record in manifest["files"]}

    def bound_file(relative: str, digest: str | None = None, size: int | None = None) -> bool:
        path = _safe_member(f"capsule/project/{relative}")
        if not relative.strip():
            raise IntegrityError("archived receipt file path must be nonblank")
        record = inventory.get(relative)
        if record is None:
            # Metadata exports deliberately omit these three directory trees.
            # Absence is not evidence that their bytes were verified again.
            if (
                manifest["mode"] == "metadata"
                and len(path.parts) > 3
                and path.parts[2] in METADATA_EXCLUDED_TOP_LEVEL
            ):
                return False
            raise IntegrityError(f"archived receipt payload is missing: {relative}")
        if (digest is not None and record["sha256"] != digest) or (
            size is not None and record["size_bytes"] != size
        ):
            raise IntegrityError(f"archived receipt payload checksum mismatch: {relative}")
        return True

    registered_handoffs = project.get("computation_handoffs")
    if (
        not isinstance(registered_handoffs, list)
        or any(not isinstance(value, str) for value in registered_handoffs)
        or len(registered_handoffs) != len(set(registered_handoffs))
    ):
        raise IntegrityError("archived computation handoff registry is invalid")
    handoffs: dict[str, dict[str, Any]] = {}
    for relative in registered_handoffs:
        if not bound_file(relative):
            continue
        try:
            handoff = _decode_json(_archived_text(handle, relative))
        except ValueError as exc:
            raise IntegrityError(f"invalid archived computation handoff JSON: {relative}") from exc
        if not isinstance(handoff, dict) or handoff.get("project_id") != project["project_id"]:
            raise IntegrityError(f"archived computation handoff project mismatch: {relative}")
        handoffs[relative] = handoff
    for receipt in receipts:
        handoff_path = receipt["handoff_path"]
        if handoff_path not in registered_handoffs:
            raise IntegrityError("archived receipt handoff is not registered")
        retained_handoff = bound_file(handoff_path, receipt["handoff_sha256"])
        snapshots = receipt["input_snapshots"]
        try:
            inputs = input_manifest(
                [{key: snapshot[key] for key in ("path", "size_bytes", "sha256")} for snapshot in snapshots]
            )
            if retained_handoff:
                handoff = handoffs[handoff_path]
                if (
                    handoff.get("handoff_id") != receipt["handoff_id"]
                    or handoff.get("status") != "ready"
                    or handoff.get("evidence_level") != "prepared"
                    or not isinstance(handoff.get("execution_boundary"), dict)
                    or handoff["execution_boundary"].get("solver_executed") is not False
                ):
                    raise IntegrityError(
                        "archived receipt handoff identity or preparation boundary is invalid"
                    )
                inputs = input_manifest(handoff.get("inputs"))
        except ValueError as exc:
            raise IntegrityError(f"invalid archived receipt input binding: {exc}") from exc
        expected_snapshots = [
            {
                "path": item["path"],
                "size_bytes": item["size_bytes"],
                "sha256": item["sha256"],
                "snapshot_path": f"artifacts/input-snapshots/{item['sha256']}",
            }
            for item in inputs
        ]
        if snapshots != expected_snapshots:
            raise IntegrityError("archived receipt input snapshots do not match their handoff")
        for snapshot in snapshots:
            bound_file(snapshot["snapshot_path"], snapshot["sha256"], snapshot["size_bytes"])
        outputs = receipt["outputs"]
        if len({output["path"] for output in outputs}) != len(outputs):
            raise IntegrityError("archived receipt output paths must be unique")
        for output in outputs:
            bound_file(output["path"], output["sha256"], output["size_bytes"])


def export_capsule(
    root: str | Path,
    output: str | Path,
    *,
    mode: str = "metadata",
) -> dict[str, Any]:
    """Export a locked project snapshot outside its managed state directory."""

    if mode not in {"metadata", "full"}:
        raise ValidationError("capsule mode must be metadata or full")
    state_root = project_root(root)
    # Validate existence before the lock helper can create a missing state directory.
    load_project(state_root)
    with exclusive_lock(state_root / "state" / ".mutation.lock"):
        return _export_locked(state_root, Path(output).expanduser(), mode)


def _export_locked(state_root: Path, requested_destination: Path, mode: str) -> dict[str, Any]:
    project = load_project(state_root)
    state_result = verify(state_root)
    receipt_result = verify_receipts(state_root)
    if requested_destination.is_symlink():
        raise ValidationError("capsule output cannot be a symbolic link")
    _reject_symlink_components(requested_destination)
    destination = requested_destination.resolve(strict=False)
    sidecar = destination.with_name(destination.name + ".sha256")
    for output_path in (destination, sidecar):
        _reject_symlink_components(output_path)
        if output_path.is_relative_to(state_root):
            raise ValidationError("capsule output and sidecar must be outside managed project state")
        if output_path.exists() and not output_path.is_file():
            raise ValidationError(f"capsule output must be a regular file: {output_path}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    files, total_bytes = _project_files(state_root, destination, mode)
    records = [
        {
            "path": item.relative.as_posix(),
            "role": _role(item.relative),
            "size_bytes": item.size,
            "sha256": sha256_file(item.path),
        }
        for item in files
    ]
    base_manifest: dict[str, Any] = {
        "schema_version": CAPSULE_SCHEMA_VERSION,
        "project_id": project.get("project_id"),
        "project_status": project.get("status"),
        "mode": mode,
        "project_created_at": project.get("created_at"),
        "project_updated_at": project.get("updated_at"),
        "software": {
            "name": "TsaoSciResearcher",
            "version": __version__,
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
        "state_verification": state_result,
        "receipt_verification": receipt_result,
        "file_count": len(records),
        "total_bytes": total_bytes,
        "tree_sha256": _tree_digest(records),
        "files": records,
        "truth_boundary": "A verified capsule proves internal integrity and provenance, not scientific acceptance.",
    }
    capsule_id = "CAP-" + hashlib.sha256(canonical_json(base_manifest).encode("utf-8")).hexdigest()[:24]
    manifest = {"capsule_id": capsule_id, **base_manifest}
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    fd, temporary_name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as handle:
            handle.writestr(_zip_info("capsule/manifest.json"), manifest_bytes)
            for item in files:
                info = _zip_info(f"capsule/project/{item.relative.as_posix()}")
                with item.path.open("rb") as source, handle.open(info, "w", force_zip64=True) as target:
                    shutil.copyfileobj(source, target, length=1024 * 1024)
        archive_sha256 = verify_capsule(temporary)["archive_sha256"]
        # Prepare both outputs before replacing either. The project lock protects
        # cooperating writers; two path replacements are not crash-atomic.
        staging = Path(tempfile.mkdtemp(prefix=f".{destination.name}.publish.", dir=destination.parent))
        retain_backup = False
        published = False
        backup = staging / "previous.zip"
        try:
            staged_sidecar = staging / "sidecar"
            atomic_write_text(staged_sidecar, f"{archive_sha256}  {destination.name}\n")
            if destination.exists():
                os.link(destination, backup)
            os.replace(temporary, destination)
            published = True
            os.replace(staged_sidecar, sidecar)
        except BaseException:
            if published:
                try:
                    if backup.exists():
                        os.replace(backup, destination)
                    else:
                        destination.unlink()
                except OSError as rollback_error:
                    retain_backup = True
                    raise IntegrityError(
                        f"capsule rollback failed; recovery files retained at {staging}"
                    ) from rollback_error
            raise
        finally:
            if not retain_backup:
                try:
                    shutil.rmtree(staging)
                except OSError:
                    logging.getLogger(__name__).warning(
                        "capsule cleanup failed; retained %s", staging, exc_info=True
                    )
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).warning(
                "capsule cleanup failed; retained %s", temporary, exc_info=True
            )
    return {
        "valid": True,
        "capsule": str(destination),
        "sidecar": str(sidecar),
        "capsule_id": capsule_id,
        "mode": mode,
        "files": len(records),
        "tree_sha256": manifest["tree_sha256"],
        "archive_sha256": archive_sha256,
    }


def verify_capsule(path: str | Path) -> dict[str, Any]:
    """Verify archive safety, manifest integrity and every project-file checksum."""

    capsule = Path(path).expanduser().resolve(strict=False)
    if capsule.is_symlink() or not capsule.is_file():
        raise FileNotFoundError(capsule)
    total = 0
    names: set[str] = set()
    with zipfile.ZipFile(capsule) as handle:
        infos = handle.infolist()
        if len(infos) > MAX_FILES + 1:
            raise IntegrityError(f"capsule has more than {MAX_FILES} project files")
        for info in infos:
            if info.is_dir():
                raise IntegrityError(f"directory capsule member forbidden: {info.filename}")
            _safe_member(info.filename)
            if info.filename in names:
                raise IntegrityError(f"duplicate capsule member: {info.filename}")
            names.add(info.filename)
            if info.flag_bits & 0x1:
                raise IntegrityError(f"encrypted capsule member forbidden: {info.filename}")
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise IntegrityError(f"symbolic link member forbidden: {info.filename}")
            if mode not in {0, 0o100000}:
                raise IntegrityError(f"non-regular capsule member forbidden: {info.filename}")
            if info.file_size > MAX_FILE_BYTES:
                raise IntegrityError(f"capsule member exceeds size limit: {info.filename}")
            total += info.file_size
            if total > MAX_TOTAL_BYTES:
                raise IntegrityError("capsule exceeds expanded-size limit")
        if "capsule/manifest.json" not in names:
            raise IntegrityError("capsule manifest is missing")
        try:
            manifest = _decode_json(handle.read("capsule/manifest.json").decode("utf-8", errors="strict"))
        except ValueError as exc:
            raise IntegrityError(f"invalid capsule manifest JSON: {exc}") from exc
        if not isinstance(manifest, dict) or manifest.get("schema_version") != CAPSULE_SCHEMA_VERSION:
            raise IntegrityError("capsule manifest schema is invalid")
        records = manifest.get("files")
        if (
            not isinstance(records, list)
            or len(records) != manifest.get("file_count")
            or len(records) > MAX_FILES
        ):
            raise IntegrityError("capsule file inventory is invalid")
        normalized: list[dict[str, Any]] = []
        project_bytes = 0
        record_paths: set[str] = set()
        expected_names = {"capsule/manifest.json"}
        for record in records:
            if not isinstance(record, dict):
                raise IntegrityError("capsule file record is invalid")
            relative = str(record.get("path", ""))
            if not relative or relative in record_paths:
                raise IntegrityError(f"duplicate or blank capsule inventory path: {relative}")
            record_paths.add(relative)
            member = f"capsule/project/{relative}"
            _safe_member(member)
            expected_names.add(member)
            if member not in names:
                raise IntegrityError(f"capsule project member missing: {relative}")
            payload = handle.read(member)
            digest = hashlib.sha256(payload).hexdigest()
            if record.get("size_bytes") != len(payload) or record.get("sha256") != digest:
                raise IntegrityError(f"capsule checksum mismatch: {relative}")
            project_bytes += len(payload)
            normalized.append(record)
        if names != expected_names:
            extras = sorted(names - expected_names)
            missing = sorted(expected_names - names)
            raise IntegrityError(f"capsule inventory is not exact: extra={extras}, missing={missing}")
        if manifest.get("tree_sha256") != _tree_digest(normalized):
            raise IntegrityError("capsule tree digest mismatch")
        base = dict(manifest)
        capsule_id = str(base.pop("capsule_id", ""))
        expected_id = "CAP-" + hashlib.sha256(canonical_json(base).encode("utf-8")).hexdigest()[:24]
        if capsule_id != expected_id:
            raise IntegrityError("capsule identifier does not match manifest")
        # Keep bounded inventory and payload checks ahead of full metadata
        # validation, including their existing specific integrity diagnostics.
        try:
            validate_provenance(manifest, "reproducibility-capsule.schema.json", "capsule manifest")
        except ValidationError as exc:
            raise IntegrityError(str(exc)) from exc
        if manifest["total_bytes"] != project_bytes:
            raise IntegrityError("capsule total_bytes does not match project payloads")
        state_summary = manifest["state_verification"]
        receipt_summary = manifest["receipt_verification"]
        if manifest["project_status"] != state_summary["status"]:
            raise IntegrityError("capsule project_status does not match state verification")
        if receipt_summary["receipts"] != receipt_summary["successful"] + receipt_summary["failed"]:
            raise IntegrityError("capsule receipt total does not match successful and failed counts")
        if state_summary["execution_receipts"] != receipt_summary["receipts"]:
            raise IntegrityError("capsule state and receipt verification counts do not match")
        _verify_archived_summary(handle, manifest)
    return {
        "valid": True,
        "capsule_id": manifest["capsule_id"],
        "project_id": manifest.get("project_id"),
        "mode": manifest.get("mode"),
        "files": manifest.get("file_count"),
        "tree_sha256": manifest.get("tree_sha256"),
        "archive_sha256": sha256_file(capsule),
    }


__all__ = ["CAPSULE_SCHEMA_VERSION", "export_capsule", "verify_capsule"]
