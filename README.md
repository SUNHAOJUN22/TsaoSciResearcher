<div align="center">
  <img src="assets/logo.svg" alt="TsaoSciResearcher" width="86" />
  <h1>TsaoSciResearcher</h1>
  <p><strong>Check what your evidence supports before you plan the next experiment.</strong></p>

[简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Research workflow](#research-workflow) · [Verification](#verification) · [CLI](docs/CLI.md)

[![CI](https://github.com/SUNHAOJUN22/TsaoSciResearcher/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SUNHAOJUN22/TsaoSciResearcher/actions/workflows/ci.yml)
</div>

> **Release 0.7.4 · acceptance-hardened main** · Python 3.10–3.13 · Linux / Windows · [Apache-2.0](LICENSE)

**Can a measurement of polypropylene at 30 °C justify a conductivity prediction at 70 °C?** Give the local CLI your question, the quantity of interest, the target conditions and a description of the evidence. It returns a JSON report with reasons to pause, assumptions to review and suggestions for what to measure next.

The example uses hypothetical data. It needs no model API key, instrument or solver. The rules inspect what you declare. They cannot read an instrument, establish that an experiment happened or approve a scientific conclusion.

## Quick start

Clone the repository and stay in its root for all examples. To reproduce a published result, check out the exact commit cited with it.

```bash
git clone https://github.com/SUNHAOJUN22/TsaoSciResearcher.git
cd TsaoSciResearcher
```

**Linux** · Create and activate a virtual environment.

```bash
python3 -m venv ../tsr-env
. ../tsr-env/bin/activate
```

**Windows PowerShell** · Use an installed Python version in the supported range.

```powershell
py -3.12 -m venv ..\tsr-env
..\tsr-env\Scripts\Activate.ps1
```

**On either platform**, install the package and run the transfer check.

```bash
python -m pip install .
python -m tsao_researcher strategy "Can we extrapolate the DC conductivity of polypropylene from 30 C to 70 C?" --observable "DC conductivity" --condition "70 C" --condition "20 kV/mm" --evidence "measurement at 30 C"
```

Find these fields in the output. A successful exit means that the CLI generated a report. An automated workflow must also inspect `decision_readiness`.

| JSON field | Expected value | Interpretation |
| --- | --- | --- |
| `status` | `advisory-only` | The report gives guidance. |
| `decision_readiness.status` | `blocked` | The evidence does not justify the proposed transfer. |
| `decision_readiness.blocking_codes` | `["EXTRAPOLATION_UNVALIDATED"]` | No independent validation of the extrapolation was declared. |
| `decision_readiness.automatic_approval` | `false` | A qualified reviewer owns the decision. |

**Next experiment.** Set an error tolerance in advance. Hold out a batch for a measurement at 70 °C and 20 kV/mm, document sample preparation and uncertainty, then compare the prediction with that independent result. Keep disagreeing observations. The rule responds to wording about transfer and validation. It cannot calculate a temperature law from a single point.

## Research workflow

### 1. Save a reproducible question

Use a fresh project path. Save the same report under the managed project directory and check its structure.

```bash
python -m tsao_researcher init --name pp-transfer --question "Can we extrapolate the DC conductivity of polypropylene from 30 C to 70 C?" --output ../tsr-pp
python -m tsao_researcher strategy "Can we extrapolate the DC conductivity of polypropylene from 30 C to 70 C?" --observable "DC conductivity" --condition "70 C" --condition "20 kV/mm" --evidence "measurement at 30 C" --output ../tsr-pp/.tsao-research/reports/strategy.json
python scripts/validate_computation_strategy.py ../tsr-pp/.tsao-research/reports/strategy.json
```

Expect `computation strategy PASS` even though the decision remains `blocked`. Here `PASS` checks the JSON structure and the declaration that no solver ran. To interpret the recommendations, see the [strategy guide](docs/FIRST_PRINCIPLES_STRATEGY.md).

### 2. Review claims against evidence

Try the [example request](examples/scientific-quality-check.json) for a separate causal claim.

```bash
python -m tsao_researcher quality examples/scientific-quality-check.json
```

The example declares a controlled experiment, so the guard returns `PASS` and `details.verdict` is `causal-supported`. For a negative control, copy the JSON, change `spec.temporal_order` to `false` and run `quality` on the copy. Expect `BLOCK` and exit code 2. These checks compare wording with the stated design.

For a real study, use the [quality checks](docs/SCIENTIFIC_QUALITY.md) with your own records.

- **Measurement.** Record the unit, conditions, calibration, replicates, uncertainty and scope. Keep supporting, challenging and unresolved evidence separate.
- **Traceability.** Set `kind` to `evidence-traceability` and supply `spec.project_root`. Cross-link claim and evidence IDs in `claims.jsonl` and `evidence.jsonl`. Preserve the source location and SHA-256 digest for local files. Without a project, the check can only inspect declarations.
- **External calculations.** Resolve blockers and obtain human review before handing work to [TsaoSciComputation](https://github.com/SUNHAOJUN22/TsaoSciComputation). For a completed calculation, declare `execution_claim: true` and link a successful [execution receipt](docs/EXECUTION_RECEIPTS.md) to the handoff and verified outputs. A plan or a prepared input file cannot establish completion.

### 3. Verify and share the project

Check the project state, then export a ZIP outside `.tsao-research/`. Use a new archive name to keep earlier snapshots.

```bash
python -m tsao_researcher verify ../tsr-pp
python -m tsao_researcher capsule export ../tsr-pp --mode full --output ../tsr-pp.zip
python -m tsao_researcher capsule verify ../tsr-pp.zip
```

The [capsule verifier](docs/REPRODUCIBILITY_CAPSULE.md) checks retained files, hashes, events and receipt consistency. It cannot authenticate the author or rerun the experiment. Review files for sensitive content before sharing. `--mode metadata` excludes `data/`, `figures/` and `artifacts/`. Omitted bytes cannot be verified by the recipient.

![From research question to a verifiable archive](docs/assets/atlas-v2/architecture-en.svg)

## Mathematical contracts

The eight [contracts](docs/MATHEMATICAL_CONTRACTS.md) explain the checks and their assumptions. Use the [JSON Schema](schemas/v2/mathematical-contract-registry.schema.json) when integrating the CLI.

```bash
python -m tsao_researcher math --contract evidence-conflict --language both
python -m tsao_researcher math --schema
```

The first command returns bilingual definitions and the following fixed fields (excerpt).

```json
{
  "schema_version": "1.0",
  "schema_id": "https://sunhaojun22.github.io/TsaoSciResearcher/schemas/v2/mathematical-contract-registry.schema.json",
  "advisory_only": true,
  "solver_executed": false,
  "automatic_approval": false
}
```

<details>
<summary>Read the eight equations and their limits</summary>

**Capability ranking.** Relevance to the question, observable and evidence competes with exclusion penalties. The weights illustrate routing logic and have no fitted probabilistic meaning.

$$
S(c\mid q,o,e)=w_qR(q,c)+w_oR(o,c)+w_eM(e,c)-w_xC(c)
$$

**Quantities.** Supply a value, unit and dimension. Convert compatible units before comparing values. A dimension mismatch blocks comparison.

$$
x=(v,u,d),\qquad d_{\mathrm{left}}=d_{\mathrm{right}}
$$

**Extrapolation.** Distance from the applicability domain needs a meaningful scale. The CLI flags textual cues and does not estimate this distance from prose.

$$
r_{\mathrm{extra}}=
\frac{d(x,\mathcal A)}{\max(s_{\mathcal A},\varepsilon)}
$$

**Conflicts.** Keep supporting, challenging and unresolved evidence in separate sets. If both support and challenge exist, investigate the conflict before pooling results.

$$
E=(E_+,E_-,E_0),\qquad
\kappa=\mathbf 1[E_+\neq\varnothing\land E_-\neq\varnothing]
$$

**Identifiability.** Select observations that distinguish mechanisms. A full-rank sensitivity matrix can support local parameter identification under regularity assumptions. It cannot establish global uniqueness.

$$
D_{ij}(O,C)>\tau
\qquad\text{or}\qquad
\operatorname{rank}(J_\theta)=p
$$

**Uncertainty.** Propagate parameter uncertainty to the observable and include numerical, sampling, model and transfer contributions. This is a local linear approximation. Add cross-covariance terms for correlated sources.

$$
\Sigma_y\approx
J\Sigma_\theta J^{\mathsf T}
+\Sigma_{\mathrm{num}}
+\Sigma_{\mathrm{sample}}
+\Sigma_{\mathrm{model}}
+\Sigma_{\mathrm{transfer}}
$$

**Scale transfer.** Combine uncorrelated standard uncertainties in the same output units in quadrature. Check the mapping and closure assumptions independently at the target scale.

$$
U_{\mathrm{bridge}}^2=
U_{\mathrm{source}}^2+
U_{\mathrm{mapping}}^2+
U_{\mathrm{closure}}^2+
U_{\mathrm{target}}^2
$$

**Readiness.** The weakest mandatory check controls the decision under `BLOCK < REVIEW < PASS`. Software checks cannot grant scientific approval.

$$
G=\min\left(
 g_{\mathrm{quantity}},
 g_{\mathrm{applicability}},
 g_{\mathrm{evidence}},
 g_{\mathrm{identifiability}},
 g_{\mathrm{bridge}}
\right)
$$

</details>

## Find a method or workflow

`search` looks in the bundled capability catalog. For a quick overview use `browse`, and for an integrity check use `catalog verify`. These commands do not search the literature.

```bash
python -m tsao_researcher search "polymer molecular dynamics" --limit 3
python -m tsao_researcher catalog verify
```

The [catalog inventory](docs/README_FACTS.json) counts **341 capability contracts**. The 322 named entries comprise 158 legacy and 164 domain entries, with 0 generic domain placeholders. Another 19 cover the runtime. By implementation, 148 are native research capabilities, 170 delegate computation and 23 require human review.

| Task | Where to start |
| --- | --- |
| Choose a procedure | [15 workflows](workflows/) · [7 domain packs](domain-packs/) · [Agent instructions](SKILL.md) |
| Prepare structured records | [Templates](templates/) · [20 JSON Schemas](schemas/) · [Examples](examples/) |
| Check implementation scope | [Architecture](docs/ARCHITECTURE.md) · [Capability coverage](docs/CAPABILITY_COVERAGE_MATRIX.md) |
| Trace earlier design decisions | [Design and tests](docs/README_ARCHITECTURE_MAPPING.md) · [Historical README audit](docs/README_AUDIT_REPORT.md) |
| Explore the figures | [Visual atlas](docs/VISUAL_ATLAS.md) · [Documentation index](docs/index.md) |

## Verification

The repository’s [preflight record](docs/VALIDATION_EVIDENCE.json) is **PARTIAL**. It distinguishes historical compatibility results from checks on this source tree. For a release decision, match the exact commit to its [CI results](https://github.com/SUNHAOJUN22/TsaoSciResearcher/actions/workflows/ci.yml) and publication attestation. The [seven-repository acceptance run](.github/workflows/six-repository-acceptance.yml) separately checks a [pinned set of revisions](.github/acceptance/repositories.json).

From a clean checkout in a fresh virtual environment, install the test dependencies and run the checks below.

```bash
python -m pip install -r requirements-ci.lock
python -m pip install -e . --no-deps
python -m pip check
python -m pytest
python scripts/build_readme_facts.py --check
python scripts/build_validation_evidence.py --check
python scripts/generate_checksums.py --check
```

The [quality baseline](docs/QUALITY_BASELINE.json) requires at least 95% line coverage, 90% branch coverage and 95% combined coverage. At least 24 critical mutations must be tested with zero survivors. See [CI](.github/workflows/ci.yml) for the additional coverage, mutation, performance and packaging jobs. These thresholds measure software quality.

[Validation procedure](docs/VALIDATION.md) · [Test dashboard (SVG)](docs/test-dashboard.svg) · [Offline HTML](docs/test-dashboard.html) · [Engineering report (PDF)](docs/engineering-audit-report.pdf) · [Supply chain](docs/SUPPLY_CHAIN.md)

## Visual reference

![Conceptual illustration of a research question and its supporting evidence](docs/assets/vision-en.png)

*AI-generated conceptual illustration. The diagrams explain workflows and carry no experimental or simulation results.*

<details>
<summary>Browse 38 archived diagrams by topic</summary>

**Project lifecycle**

[Research OS](docs/assets/ai/research_os_architecture.svg) · [Multi-agent orchestration](docs/assets/ai/multi_agent_orchestration.svg) · [Evidence claim graph](docs/assets/ai/evidence_claim_graph.svg) · [Multiscale science pipeline](docs/assets/ai/multiscale_science_pipeline.svg) · [Reproducibility quality gates](docs/assets/ai/reproducibility_quality_gates.svg) · [Computation handoff](docs/assets/ai/computation_handoff_boundary.svg) · [Project state machine](docs/assets/ai/project_state_machine.svg)

**Capabilities and delivery**

[Capability landscape](docs/assets/ai/capability_landscape.svg) · [Requirements coverage](docs/assets/ai/original_requirements_coverage.svg) · [Capability implementation levels](docs/assets/ai/capability_implementation_levels.svg) · [Progressive routing](docs/assets/ai/progressive_routing_loading.svg) · [Project ledgers](docs/assets/ai/project_ledgers_provenance.svg) · [Evidence citation loop](docs/assets/ai/evidence_citation_integrity_loop.svg) · [Research production pipeline](docs/assets/ai/research_production_pipeline.svg) · [Installation compatibility](docs/assets/ai/installation_compatibility_matrix.svg) · [Supply-chain attestation](docs/assets/ai/supply_chain_release_attestation.svg)

**Study design and reporting**

[First-principles strategy](docs/assets/ai/first_principles_strategy_ladder.svg) · [Method decision tree](docs/assets/ai/scientific_problem_method_decision_tree.svg) · [Uncertainty validation](docs/assets/ai/uncertainty_quantification_validation.svg) · [Causality guard](docs/assets/ai/scientific_integrity_causality_guard.svg) · [Laboratory data quality](docs/assets/ai/laboratory_data_quality.svg) · [Writing evidence chain](docs/assets/ai/scientific_writing_evidence_chain.svg) · [Scientific figure edit guard](docs/assets/ai/scientific_figure_edit_guard.svg) · [Human approval boundary](docs/assets/ai/human_approval_acceptance_boundary.svg)

**Evidence and decision making**

[Multiscale case study](docs/assets/ai/polymer_multiscale_case_study.svg) · [Scientific Passport matrix](docs/assets/ai/scientific_passport_matrix.svg) · [Evidence maturity ladder](docs/assets/ai/evidence_maturity_ladder.svg) · [Decision readiness gate](docs/assets/ai/decision_readiness_gate.svg) · [Active evidence loop](docs/assets/ai/active_evidence_learning_loop.svg) · [Quantity dimension contract](docs/assets/ai/quantity_dimension_contract.svg) · [Applicability guard](docs/assets/ai/applicability_extrapolation_guard.svg) · [Evidence conflict](docs/assets/ai/evidence_conflict_resolution.svg) · [Mechanism identifiability](docs/assets/ai/mechanism_identifiability_gate.svg)

**Mathematical contracts**

[Mathematical contract registry](docs/assets/ai/mathematical_contract_registry.svg) · [Decision readiness lattice](docs/assets/ai/decision_readiness_lattice.svg) · [Uncertainty propagation budget](docs/assets/ai/uncertainty_propagation_budget.svg) · [Multiscale bridge error budget](docs/assets/ai/multiscale_bridge_error_budget.svg) · [Mathematical contract schema pipeline](docs/assets/ai/mathematical_contract_schema_pipeline.svg)

</details>

[How to cite](CITATION.cff) · [Changes](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [License](LICENSE)
