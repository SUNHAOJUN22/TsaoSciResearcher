<div align="center">
  <img src="assets/logo.svg" alt="TsaoSciResearcher" width="86" />
  <h1>TsaoSciResearcher</h1>
  <p><strong>在安排下一次实验之前，先查清已有证据能支持什么结论。</strong></p>

[English](README.md) · [快速上手](#快速上手) · [科研项目实操](#科研项目实操) · [验证方法](#验证方法) · [命令参考](docs/CLI.md)

[![CI](https://github.com/SUNHAOJUN22/TsaoSciResearcher/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SUNHAOJUN22/TsaoSciResearcher/actions/workflows/ci.yml)
</div>

> **正式版本 0.7.4 · 验收加固 main** · Python 3.10–3.13 · Linux / Windows · [Apache-2.0](LICENSE)

**只在 30 °C 下测过聚丙烯的直流电导率，能据此预测 70 °C 下的值吗？** 把问题、观测量、目标条件和已有证据交给本地命令行工具。它会生成一份 JSON 报告，列出哪些条件还没满足、哪些假设需要复核，以及下一步可以补充什么证据。

下文使用假设场景，无需模型 API 密钥、仪器或求解器。程序按规则检查你提交的描述，无法从文字确认实验是否发生，也不会代替研究者批准结论。

## 快速上手

克隆仓库，后续命令都在仓库根目录运行。复现已发表成果时，请切换到成果注明的提交。

```bash
git clone https://github.com/SUNHAOJUN22/TsaoSciResearcher.git
cd TsaoSciResearcher
```

**Linux** 下创建并激活虚拟环境。

```bash
python3 -m venv ../tsr-env
. ../tsr-env/bin/activate
```

**Windows PowerShell** 下可选用已安装且在支持范围内的 Python 版本。

```powershell
py -3.12 -m venv ..\tsr-env
..\tsr-env\Scripts\Activate.ps1
```

**两个平台通用**。安装后直接检查这次温度外推。

```bash
python -m pip install .
python -m tsao_researcher strategy "聚丙烯的直流电导率能从 30 C 外推到 70 C 吗？" --observable "直流电导率" --condition "70 C" --condition "20 kV/mm" --evidence "仅有 30 C 下的测量"
```

检查输出中的以下字段。命令退出码为 0 表示报告已生成，自动化流程还要读取 `decision_readiness`。

| JSON 字段 | 预期值 | 如何解读 |
| --- | --- | --- |
| `status` | `advisory-only` | 报告只提供建议。 |
| `decision_readiness.status` | `blocked` | 现有证据不足以支持这次外推。 |
| `decision_readiness.blocking_codes` | `["EXTRAPOLATION_UNVALIDATED"]` | 尚未声明独立的外推验证。 |
| `decision_readiness.automatic_approval` | `false` | 结论需由有资质的人员复核。 |

**下一次实验怎么做？** 先定好可接受的预测误差。留出一个独立批次，在 70 °C、20 kV/mm 下测量，记录制样条件和不确定度，再把预测值与独立测量结果比较。保留与预测相反的结果。程序根据文字中的外推和验证线索提出警示，单点测量无法给出完整的温度依赖关系。

## 科研项目实操

### 1. 保存问题与策略

选用全新的项目目录。把刚才的报告存入项目并检查其结构。

```bash
python -m tsao_researcher init --name pp-transfer --question "聚丙烯的直流电导率能从 30 C 外推到 70 C 吗？" --output ../tsr-pp
python -m tsao_researcher strategy "聚丙烯的直流电导率能从 30 C 外推到 70 C 吗？" --observable "直流电导率" --condition "70 C" --condition "20 kV/mm" --evidence "仅有 30 C 下的测量" --output ../tsr-pp/.tsao-research/reports/strategy.json
python scripts/validate_computation_strategy.py ../tsr-pp/.tsao-research/reports/strategy.json
```

此时应看到 `computation strategy PASS`，而科研决策仍为 `blocked`。这里的 `PASS` 表示 JSON 结构合规，且报告声明没有执行求解器。各项建议的含义见[策略指南](docs/FIRST_PRINCIPLES_STRATEGY.zh-CN.md)。

### 2. 对照证据审查主张

用另一个[因果表述样例](examples/scientific-quality-check.json)测试质量检查。

```bash
python -m tsao_researcher quality examples/scientific-quality-check.json
```

样例声明做过受控实验，预期返回 `PASS`，且 `details.verdict` 为 `causal-supported`。要验证拦截是否生效，可复制这份 JSON，将 `spec.temporal_order` 改为 `false`，再对副本运行 `quality`。预期返回 `BLOCK`，退出码为 2。此检查只判断因果措辞是否符合所声明的研究设计。

实际研究应将自己的记录用于[科研质量检查](docs/SCIENTIFIC_QUALITY.md)。

- **测量边界。** 记录单位、条件、校准、重复测量、不确定度和适用范围。分别保存支持、反驳和未决证据。
- **证据追溯。** 将 `kind` 设为 `evidence-traceability`，填写 `spec.project_root`。在 `claims.jsonl` 和 `evidence.jsonl` 中让主张与证据的 ID 双向对应。保留本地来源文件的位置和 SHA-256 摘要。未提供项目路径时，程序只能检查声明。
- **外部计算。** 解决阻断项并经人工复核后，再将任务交给 [TsaoSciComputation](https://github.com/SUNHAOJUN22/TsaoSciComputation)。主张计算已完成时，须声明 `execution_claim: true`，通过成功的[执行回执](docs/EXECUTION_RECEIPTS.md)关联交接文件和已核验的输出。仅凭计划或准备好的输入无法证明计算已完成。

### 3. 核验并分享项目

先核验项目状态，再把 ZIP 导出到 `.tsao-research/` 之外。需要保留历史快照时，每次使用新文件名。

```bash
python -m tsao_researcher verify ../tsr-pp
python -m tsao_researcher capsule export ../tsr-pp --mode full --output ../tsr-pp.zip
python -m tsao_researcher capsule verify ../tsr-pp.zip
```

[归档核验器](docs/REPRODUCIBILITY_CAPSULE.md)检查保留文件、摘要、事件链和回执的一致性。它无法认证作者身份或重做实验。分享前先排查敏感内容。`--mode metadata` 会省略 `data/`、`figures/` 和 `artifacts/`，接收方无法核对这些已省略文件的内容。

![从科研问题到可核验归档](docs/assets/atlas-v2/architecture-zh.svg)

## 数理合同

八项[数理合同](docs/MATHEMATICAL_CONTRACTS.md)解释检查规则及其假设。接入命令行工具时可依据 [JSON Schema](schemas/v2/mathematical-contract-registry.schema.json) 校验返回结构。

```bash
python -m tsao_researcher math --contract evidence-conflict --language both
python -m tsao_researcher math --schema
```

第一条命令会返回双语定义。以下摘录显示固定的执行与审批边界。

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
<summary>展开查看八个公式及其适用条件</summary>

**能力排序。** 综合问题、观测量和证据的匹配程度，并扣除排除项的影响。权重用于解释路由逻辑，没有拟合概率的含义。

$$
S(c\mid q,o,e)=w_qR(q,c)+w_oR(o,c)+w_eM(e,c)-w_xC(c)
$$

**数量与量纲。** 为每个数值注明单位和量纲。比较前先统一相容单位，量纲不相容时停止比较。

$$
x=(v,u,d),\qquad d_{\mathrm{left}}=d_{\mathrm{right}}
$$

**外推。** 计算目标条件到适用域的距离需要合理的参照尺度。命令行工具检查文字线索，不会从描述中估算此距离。

$$
r_{\mathrm{extra}}=
\frac{d(x,\mathcal A)}{\max(s_{\mathcal A},\varepsilon)}
$$

**证据冲突。** 分开记录支持、反驳与未决证据。若支持和反驳同时存在，先查清冲突来源，再决定能否合并结果。

$$
E=(E_+,E_-,E_0),\qquad
\kappa=\mathbf 1[E_+\neq\varnothing\land E_-\neq\varnothing]
$$

**可辨识性。** 选取能区分候选机制的观测量。在满足正则条件时，灵敏度矩阵满秩可支持参数的局部辨识，无法证明全局唯一性。

$$
D_{ij}(O,C)>\tau
\qquad\text{或}\qquad
\operatorname{rank}(J_\theta)=p
$$

**不确定度。** 将参数不确定度传播到目标观测量，并计入数值、采样、模型形式和尺度迁移的影响。这是一阶局部线性近似，相关来源还需计入交叉协方差。

$$
\Sigma_y\approx
J\Sigma_\theta J^{\mathsf T}
+\Sigma_{\mathrm{num}}
+\Sigma_{\mathrm{sample}}
+\Sigma_{\mathrm{model}}
+\Sigma_{\mathrm{transfer}}
$$

**尺度传递。** 各项标准不确定度须采用相同输出单位且互不相关，才能按平方和合成。还应在目标尺度独立检验映射和闭合假设。

$$
U_{\mathrm{bridge}}^2=
U_{\mathrm{source}}^2+
U_{\mathrm{mapping}}^2+
U_{\mathrm{closure}}^2+
U_{\mathrm{target}}^2
$$

**决策就绪度。** 按 `BLOCK < REVIEW < PASS` 排序时，最弱的必检项决定整体状态。软件检查无法授予科研批准。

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

## 查找方法与工作流

`search` 检索软件自带的能力目录。要快速浏览摘要可用 `browse`，核验目录完整性可用 `catalog verify`。查找论文需另行检索文献数据库。

```bash
python -m tsao_researcher search "polymer molecular dynamics" --limit 3
python -m tsao_researcher catalog verify
```

[目录清单](docs/README_FACTS.json)共列出 **341 项能力合同**。其中 322 项有明确名称，含 158 项原有能力和 164 项领域能力，通用领域占位项为 0。另有 19 项运行时能力。按实现方式划分，148 项提供本地研究功能，170 项委托外部计算，23 项需要人工评审。

| 任务 | 查阅入口 |
| --- | --- |
| 选择研究步骤 | [15 条工作流](workflows/) · [7 个领域包](domain-packs/) · [智能体说明](SKILL.md) |
| 准备结构化记录 | [模板](templates/) · [20 项 JSON Schema](schemas/) · [样例](examples/) |
| 确认能力范围 | [架构](docs/ARCHITECTURE.md) · [能力覆盖矩阵](docs/CAPABILITY_COVERAGE_MATRIX.md) |
| 追溯早期设计 | [设计与测试映射](docs/README_ARCHITECTURE_MAPPING.md) · [历史首页审计](docs/README_AUDIT_REPORT.md) |
| 查看全部图示 | [可视化图谱](docs/VISUAL_ATLAS.zh-CN.md) · [文档索引](docs/index.md) |

## 验证方法

仓内[预检记录](docs/VALIDATION_EVIDENCE.json)当前为 **PARTIAL**，其中区分了历史兼容性记录与本次源码的检查结果。判断能否发布时，请核对待发布提交对应的 [CI 结果](https://github.com/SUNHAOJUN22/TsaoSciResearcher/actions/workflows/ci.yml)和发布证明。[七仓联合验收](.github/workflows/six-repository-acceptance.yml)还要单独核对[锁定的仓库版本](.github/acceptance/repositories.json)。

在干净的源码目录和新虚拟环境中安装测试依赖，再运行以下检查。

```bash
python -m pip install -r requirements-ci.lock
python -m pip install -e . --no-deps
python -m pip check
python -m pytest
python scripts/build_readme_facts.py --check
python scripts/build_validation_evidence.py --check
python scripts/generate_checksums.py --check
```

[质量基线](docs/QUALITY_BASELINE.json)要求行覆盖率至少为 95%，分支覆盖率至少为 90%，综合覆盖率至少为 95%。关键变异测试至少覆盖 24 个变异，且全部应被测试检出。覆盖率、变异、性能和打包等额外检查见 [CI 配置](.github/workflows/ci.yml)。这些指标衡量软件质量。

[验证流程](docs/VALIDATION.md) · [测试看板 SVG](docs/test-dashboard.svg) · [离线 HTML](docs/test-dashboard.html) · [工程报告 PDF](docs/engineering-audit-report.pdf) · [软件供应链](docs/SUPPLY_CHAIN.md)

## 图示索引

![科研问题和证据关系的概念示意图](docs/assets/vision-zh.png)

*AI 生成概念示意图。各图用于解释工作流程，不包含实验或模拟结果。*

<details>
<summary>按主题浏览 38 张英文归档图</summary>

**项目生命周期**

[科研 OS](docs/assets/ai/research_os_architecture.svg) · [多代理编排](docs/assets/ai/multi_agent_orchestration.svg) · [证据主张图](docs/assets/ai/evidence_claim_graph.svg) · [多尺度科研流水线](docs/assets/ai/multiscale_science_pipeline.svg) · [可复现质量门](docs/assets/ai/reproducibility_quality_gates.svg) · [计算交接](docs/assets/ai/computation_handoff_boundary.svg) · [项目状态机](docs/assets/ai/project_state_machine.svg)

**能力与交付**

[能力图谱](docs/assets/ai/capability_landscape.svg) · [需求覆盖](docs/assets/ai/original_requirements_coverage.svg) · [能力实现级别](docs/assets/ai/capability_implementation_levels.svg) · [渐进式路由](docs/assets/ai/progressive_routing_loading.svg) · [项目账本](docs/assets/ai/project_ledgers_provenance.svg) · [证据引文闭环](docs/assets/ai/evidence_citation_integrity_loop.svg) · [科研生产流水线](docs/assets/ai/research_production_pipeline.svg) · [安装兼容性](docs/assets/ai/installation_compatibility_matrix.svg) · [供应链证明](docs/assets/ai/supply_chain_release_attestation.svg)

**研究设计与报告**

[第一性原理策略](docs/assets/ai/first_principles_strategy_ladder.svg) · [方法决策树](docs/assets/ai/scientific_problem_method_decision_tree.svg) · [不确定性验证](docs/assets/ai/uncertainty_quantification_validation.svg) · [因果防线](docs/assets/ai/scientific_integrity_causality_guard.svg) · [实验室数据质量](docs/assets/ai/laboratory_data_quality.svg) · [写作证据链](docs/assets/ai/scientific_writing_evidence_chain.svg) · [科研图件编辑防线](docs/assets/ai/scientific_figure_edit_guard.svg) · [人工审批边界](docs/assets/ai/human_approval_acceptance_boundary.svg)

**证据与决策**

[多尺度案例](docs/assets/ai/polymer_multiscale_case_study.svg) · [Scientific Passport 矩阵](docs/assets/ai/scientific_passport_matrix.svg) · [证据成熟度阶梯](docs/assets/ai/evidence_maturity_ladder.svg) · [决策就绪度门](docs/assets/ai/decision_readiness_gate.svg) · [主动证据闭环](docs/assets/ai/active_evidence_learning_loop.svg) · [数量量纲合同](docs/assets/ai/quantity_dimension_contract.svg) · [适用域防线](docs/assets/ai/applicability_extrapolation_guard.svg) · [证据冲突](docs/assets/ai/evidence_conflict_resolution.svg) · [机制可辨识性](docs/assets/ai/mechanism_identifiability_gate.svg)

**数理合同**

[数理合同目录](docs/assets/ai/mathematical_contract_registry.svg) · [决策就绪度格](docs/assets/ai/decision_readiness_lattice.svg) · [不确定性传播预算](docs/assets/ai/uncertainty_propagation_budget.svg) · [多尺度桥误差预算](docs/assets/ai/multiscale_bridge_error_budget.svg) · [数理合同 Schema 流水线](docs/assets/ai/mathematical_contract_schema_pipeline.svg)

</details>

[引用方式](CITATION.cff) · [版本变更](CHANGELOG.md) · [参与贡献](CONTRIBUTING.md) · [安全问题](SECURITY.md) · [许可证](LICENSE)
