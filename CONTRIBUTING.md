# Contributing

## Development setup

```bash
python -m pip install -r requirements-dev.txt
python -m pip install -e . --no-deps
python scripts/sync_version.py --check
python scripts/audit_repository.py
python -m pytest -q -p hypothesis.extra.pytestplugin
```

## Definition of done

A change is complete only when behavior, Schema, CLI, tests, documentation and generated evidence agree. New executable behavior requires positive, negative, boundary and tamper tests. Generated files must pass their `--check` mode and deterministic outputs must be byte-identical.

Tracked UTF-8 text uses LF line endings on every platform. The repository's
`.gitattributes` keeps fresh Windows checkouts consistent with the Unicode gate,
including when a contributor uses `core.autocrlf=true`; binary artifacts retain
their original bytes. The gate continues to reject CRLF and other encoding
defects instead of normalizing them during validation.

## Refreshing local evidence before a direct-main commit

Stage any newly tracked source files first. The digest includes the tracked
file list and reads the current working bytes. When the source or the pinned
repository list changes, regenerate the local preflight record, the reports
that consume it, and finally the aggregate checksum in this order.

```bash
python scripts/validate_unicode_integrity.py --write
python scripts/build_validation_evidence.py --write --preflight
python scripts/build_test_dashboard.py --write
python scripts/build_engineering_report.py --write
python scripts/generate_checksums.py --write
python scripts/build_validation_evidence.py --check
python scripts/build_test_dashboard.py --check
python scripts/build_engineering_report.py --check
python scripts/generate_checksums.py --check
```

Review and stage the generated differences together with the source. Any
subsequent source edit, including formatting, requires another refresh.
Only a completed CI run can produce an external attestation.

## Test evidence

The complete CI regression records raw JUnit and a matching event witness with
the existing `tsao_acceptance_pytest_events` plugin. After coverage, mutation and
performance artifacts are generated, consume both with
`python scripts/check_quality_baseline.py --junit-events artifacts/junit.xml.events.json`.
The plugin is loaded from `.github/acceptance` and requires an absolute
`--tsao-event-report` path that does not already exist.

Pytest may include passing subtests in the suite summary without adding separate
JUnit testcase elements. The quality record reports ordinary cases in `tests`,
with `subtests_passed`, `subtests_skipped` and `collection_skipped` separately.
Collector identity, lifecycle events, output paths and raw XML must agree.
Without event evidence, suite counts must agree with actual testcase elements;
subtest counts are never guessed. Actual failure or error nodes and malformed
mutation records cannot produce a passing quality record.

## Capability contracts

New capabilities require a unique slug, workflow, bounded inputs, explicit outputs, evidence policy, risk level, applicability boundary and completion gates. A named external engine is an integration target, not proof that it is installed or executed.

## Scientific claims

Do not fabricate citations, data, execution records or certainty. Distinguish observations, assumptions, model-dependent inference and causal claims. Material-specific trends require project evidence and uncertainty; they must not be encoded as universal rules.

## Compatibility and deprecation

Public CLI and schemas use semantic versioning. Additive compatible fields require tests and documentation. Breaking contract changes require a major release or a versioned parallel schema, migration guidance and an explicit deprecation period.

## Security and licensing

Never commit credentials, sensitive research material or copied code/prompts without compatible licensing and attribution. Keep actions pinned, dependencies bounded, archives safe and repository writes atomic. Follow `SECURITY.md` for private vulnerability reporting.

## Direct-main governance

This repository intentionally keeps only `main`. Do not create durable feature branches or pull requests for automated maintenance. A direct-main change must be narrowly scoped, tested before publication and followed by permanent CI. Never force-push.
