# Changelog

## Unreleased

- Bind reproducibility-capsule project identity, lifecycle state, timestamps, event-chain summary and receipt counts to the archived project records. Retained handoff, input-snapshot and output bytes must match their receipts even after the ZIP manifest is rebuilt; event and approval checks use the same rules as live project verification. Metadata exports retain their explicit raw-data omissions. These checks establish internal consistency, not author authentication or scientific acceptance.
- Enforce reciprocal claim/evidence links in both directions, including registered refutations omitted from a claim's evidence list. Local traceability verification now blocks these omissions instead of certifying a selected subset; complete conflicting graphs remain structurally valid without granting scientific acceptance.

## 0.7.4 - 2026-08-06

- Add a versioned bilingual `mathematical_contracts` runtime API and `math` CLI covering capability ranking, quantity/dimension consistency, applicability and extrapolation, evidence conflict, identifiability, uncertainty propagation, multiscale bridge error, and conservative decision readiness.
- Fix the scientific boundary in every mathematical-contract response with `advisory_only=true`, `solver_executed=false`, and `automatic_approval=false`.
- Rewrite the English and Chinese README files around acceptance scope, architecture, eight mathematical contracts, scientific-use strategy, real CLI/API examples, testing gates, performance limits, and the external-execution boundary.
- Expand the repository-local conceptual visual atlas from 33 to 37 accessible SVG diagrams, adding the mathematical contract registry, readiness lattice, uncertainty budget, and multiscale bridge error budget.
- Add regression tests, permanent four-platform CI coverage, MkDocs navigation, CLI documentation, README contract validation, and regenerated release evidence for the new interface.

## 0.7.3 - 2026-08-06

- Add machine-readable quantity, unit and dimension contracts with normalized physical dimensions, missing-unit review and same-label dimension-conflict blocking.
- Add applicability-domain and extrapolation guards that require independent transfer evidence before micro-to-device, process or industrial use.
- Preserve supporting, challenging, neutral and failed-replication evidence as separate identifiers and require review when evidence conflicts.
- Add mechanism and parameter identifiability gates for competing explanations, discriminating observables, equifinality and non-identifiable models.
- Upgrade computation-strategy Schema to 1.3 and Scientific Passport to 1.2 with deterministic decision-readiness codes and adversarial regression tests.
- Expand the bilingual visual atlas from 29 to 33 repository-local AI-generated conceptual SVG diagrams and document their non-evidentiary boundary.

## 0.7.2 - 2026-08-05

- Add item-level declared evidence inventory with stable identifiers, detected maturity, markers and explicit unverified status.
- Add descriptive, predictive, mechanistic and causal claim contracts with minimum evidence requirements and admissible-language boundaries.
- Add deterministic decision readiness, blocker/review codes and next-best-evidence actions; automatic approval remains structurally impossible.
- Expand the visual atlas from 25 to 29 repository-local AI-generated conceptual diagrams for Passport, evidence maturity, readiness and active validation.

- Add deterministic Scientific Passport output with model, bridge, evidence, and uncertainty contracts.
- Add evidence maturity E0-E4 plus causal-claim, scale-jump, and competing-mechanism integrity gates.
- Add schema, cross-platform regression, README, and validation documentation for the new contracts.

- Reduced deterministic routing overhead by avoiding regex evaluation when the normalized literal is absent and by reusing compiled default rules without repeated filesystem probes.
- Reduced first-principles strategy scoring overhead by reusing each compiled trigger across the combined question and observable text while preserving word-boundary semantics.
- Accelerated defensive capability-catalog cloning with bounded JSON-aware copies and strengthened nested contract validation for lineage, approval, and computation-handoff metadata.
- Expanded the performance gate to exercise 3,000 mixed scientific-strategy requests and 1,000 mixed capability searches rather than relying on a single repeated query.
- Added regression coverage for nested mutation isolation, malformed nested capability contracts, non-file extension catalogs, and optimized trigger-boundary behavior.

## 0.7.1 - 2026-08-01

- Bound lock release to the acquiring owner and made handled JSONL/multi-file mutation failures rollback-safe.
- Strengthened computation handoff and execution-receipt truth boundaries with registered-handoff checksum binding.
- Enforced exact reproducibility-capsule inventories and hardened installer/release path handling.
- Packaged synchronized routing/capability runtime data and exercised installed CLI routing/search during distribution acceptance.
- Added boundary and failure-path regression tests without weakening existing quality gates.

## 0.7.0 - 2026-07-29

- Added the first-principles computation and simulation strategy advisor for quantum, statistical-mechanical, mesoscopic, continuum, transport and process questions.
- Added a schema-validated method ladder with observables, degrees of freedom, governing physics, scale analysis, falsification, uncertainty and external-execution boundaries.
- Preserved the 340-record base catalog and added one independently loadable runtime extension for 341 total capability contracts.
- Added deterministic fallback property tests, lazy package exports, offline distribution validation, 262 passing tests, 95.406% line coverage, 91.458% branch coverage and 24/24 killed critical mutants.

## 0.6.0 - 2026-07-24

- Added deterministic metadata/full reproducibility capsules with archive-safety and tamper verification.
- Added external execution receipts bound to guarded handoffs, timestamps and output SHA-256 hashes.
- Upgraded validation evidence to schema 1.6 with source-tree digest, lock digest and external commit attestation.
- Added line/branch coverage baselines, 18 critical mutation checks and quality evidence artifacts.
- Added deterministic CycloneDX 1.6 SBOM, resolved-environment vulnerability audit and release checksums.
- Added source ZIP, wheel, sdist, typed-package and isolated-install validation.
- Added permanent idempotent CI, manual audit, weekly health and tag release workflows.
- Expanded security, contribution, architecture, CLI, supply-chain and release documentation.


## 0.5.2 - 2026-07-22

- Replace 164 generic domain-slot slugs with the exact named contracts from the 322-entry AI-for-Science catalog while preserving stable internal IDs and delegated-execution boundaries.
- Unify the CLI and compatibility project initializers on one v2 `.tsao-research/` layout with questions, hypotheses, evidence, claims, decisions, artifacts, risks, approvals and a hash-linked event chain.
- Add a deterministic all-schema validator and strengthen repository audit/tests for exact catalog coverage, project registries and documentation drift.
- Replace the legacy handoff CLI/template path with one canonical v2 contract covering scale, boundary/initial conditions, metrics, expected outputs and evidence level; register every handoff in project and artifact state.
- Add searchable design aliases for question trees, hypothesis matrices, UMAP/t-SNE, FEL, DCCM, molecular-weight distributions, image integrity, time series and publication-format workflows.
- Simplify the bilingual README around verified facts, quick start, boundaries and validation; move detailed comparison evidence to dedicated audit documents.
- Make reproducible-release CI derive archive names from `VERSION` instead of hard-coding a release number.

## 0.5.1 - 2026-07-21

- Consolidate the hardened v0.4 runtime and the broad vNext capability tree into one auditable source distribution.
- Add a cached bilingual v2 router with explicit positive/negative semantics, deterministic tie handling and bounded input.
- Add a 340-record v2 capability catalog with ranked search, workflow/domain filters and defensive cached reads while retaining the 158-record compatibility catalog.
- Add hash-linked project state, validated lifecycle transitions, atomic writes, bounded locks and required human approval before acceptance.
- Add guarded computation handoffs with path containment, regular-file checks, streaming SHA-256 inputs, convergence, uncertainty and physical-validation fields.
- Expand all 15 workflows with machine-readable contracts and blocking gates; add seven substantive computation and engineering domain packs.
- Add seven v2 Draft 2020-12 schemas and cross-contract repository auditing for 15 total schemas.
- Replace duplicate CI repetition with a layered cross-platform, regression, order-independence, static-quality, mutation, performance and reproducible-release pipeline.
- Rewrite the runtime package, CLI, README and architecture documentation; remove broken self-materializing payload/bootstrap paths.
- Enforce post-merge single-branch governance: close obsolete pull requests, delete every non-`main` branch and verify the remaining branch set.

## 0.4.0 - 2026-07-17

- Restore the verified source baseline from `main` and reject opaque bootstrap/self-modifying workflow candidates.
- Add bounded safe ZIP validation and extraction for traversal paths, links, duplicate paths and compression bombs.
- Make source packaging byte-deterministic and generate external per-asset SHA-256 sidecars.
- Replace destructive installer behavior with managed targets, staging, unique backups and rollback.
- Enforce finite standard JSON, atomic state writes, collision-resistant project IDs and state-machine invariants.
- Enforce bidirectional Claim–Evidence references and support/refute consistency.
- Harden Unicode routing, tie-breaking, duplicate-keyword handling and input bounds.
- Expand to eight closed Draft 2020-12 schemas, including the capability-record contract.
- Add adversarial, property, mutation, performance, cross-platform and deterministic-release gates.
- Pin GitHub Actions to immutable commit SHAs and keep workflow permissions read-only.
- Rewrite validation and README claims to distinguish local, PR, main and Release evidence.

## 0.3.0 - 2026-07-14

- Complete the public repository with 158 capability records, 15 workflows, 7 schemas, templates, validators and tests.
- Add repository audit, README/link validation, version consistency checks, capability CSV export and SHA-256 verification.
- Add design compliance and remediation reports.
- Remove generated bytecode and strengthen CI, installer and release verification.

## 0.2.0 - 2026-07-13

- Publish the initial router, README, visual assets and project governance foundation.
- Define the evidence-first lifecycle and TsaoSciComputation handoff boundary.

### Test and path-boundary hardening

- Reject symbolic-link components in project inputs, handoffs, execution outputs, and capsule destinations instead of checking only the resolved target.
- Add defensive regression coverage for corrupted state, malformed JSONL, receipt tampering, unsafe capsules, invalid routing/catalog configuration, and CLI encoding fallbacks.
- Raise the release floor from 85% line / 70% branch coverage to 95% line / 90% branch coverage after measured coverage reached 96.37% / 93.13%.
- Expand the critical mutation gate from 18 to 21 named mutants, adding three symlink-boundary mutations.
