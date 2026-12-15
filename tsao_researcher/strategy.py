"""First-principles scientific reasoning for computation and simulation strategy advice.

This module selects and explains a *method hierarchy*.  It never runs a solver and
never treats an advisory plan as execution evidence.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from re import Pattern
from typing import Any

from .errors import ValidationError
from .io import canonical_json
from .semantic_scope import split_clauses, trigger_is_negated

MAX_QUESTION_CHARS = 20_000
MAX_ITEMS = 64
MAX_ITEM_CHARS = 2_000
_WORD_CHAR = r"[0-9a-z_]"
_NON_EQUILIBRIUM_MARKERS = (
    "non-equilibrium",
    "nonequilibrium",
    "transient",
    "driven",
    "flow",
    "transport",
    "kinetic",
    "非平衡",
    "瞬态",
    "驱动",
    "流动",
    "输运",
    "动力学",
)
_EQUILIBRIUM_MARKERS = ("equilibrium", "phase equilibrium", "平衡", "相平衡")


_EVIDENCE_LEVELS: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (
        1,
        "E1-theoretical",
        (
            "theory",
            "theoretical",
            "literature",
            "review",
            "reviews",
            "analytical",
            "equation",
            "equations",
            "理论",
            "文献",
            "综述",
            "解析",
            "方程",
        ),
    ),
    (
        2,
        "E2-computational",
        (
            "simulation",
            "simulations",
            "simulated",
            "calculation",
            "calculations",
            "computed",
            "dft",
            "molecular dynamics",
            " md ",
            "fem",
            "cfd",
            "monte carlo",
            "仿真",
            "模拟",
            "计算",
        ),
    ),
    (
        3,
        "E3-experimental",
        (
            "experiment",
            "experiments",
            "experimental",
            "measurement",
            "measurements",
            "measured",
            "observed",
            "spectroscopy",
            "xps",
            "tsdc",
            "pea",
            "weibull",
            "实验",
            "测量",
            "实测",
            "观测",
            "表征",
            "光谱",
        ),
    ),
    (
        4,
        "E4-industrial",
        (
            "industrial",
            "pilot plant",
            "plant validation",
            "field validation",
            "production validation",
            "manufacturing validation",
            "工业",
            "中试",
            "工厂验证",
            "现场验证",
            "生产验证",
            "制造验证",
        ),
    ),
)
_CAUSAL_MARKERS = (
    "cause",
    "causes",
    "caused by",
    "causal",
    "control",
    "controls",
    "controlled by",
    "determine",
    "determines",
    "drive",
    "drives",
    "lead to",
    "leads to",
    "mechanism",
    "because",
    "导致",
    "因果",
    "控制",
    "决定",
    "驱动",
    "机制",
    "由于",
)
_STRICT_CAUSAL_MARKERS = (
    "cause",
    "causes",
    "caused by",
    "causal",
    "control",
    "controls",
    "controlled by",
    "determine",
    "determines",
    "drive",
    "drives",
    "lead to",
    "leads to",
    "导致",
    "因果",
    "控制",
    "决定",
    "驱动",
)
_MECHANISTIC_MARKERS = (
    "mechanism",
    "mechanistic",
    "pathway",
    "mediates",
    "governs",
    "机理",
    "机制",
    "路径",
    "支配",
)
_PREDICTIVE_MARKERS = (
    "predict",
    "prediction",
    "forecast",
    "estimate",
    "classify",
    "screen",
    "预测",
    "预报",
    "估计",
    "分类",
    "筛选",
)
_SCALE_TARGET_MARKERS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        4,
        (
            "industrial",
            "plant",
            "production",
            "manufacturing",
            "product quality",
            "grade performance",
            "reactor",
            "digital twin",
            "工业",
            "工厂",
            "生产",
            "制造",
            "产品质量",
            "牌号性能",
            "反应器",
            "数字孪生",
        ),
    ),
    (
        3,
        (
            "device",
            "component",
            "continuum",
            "pressure drop",
            "temperature field",
            "stress field",
            "breakdown strength",
            "器件",
            "部件",
            "连续介质",
            "压降",
            "温度场",
            "应力场",
            "击穿强度",
        ),
    ),
    (
        2,
        (
            "morphology",
            "domain size",
            "lamella",
            "mesoscale",
            "microstructure",
            "形貌",
            "相区",
            "片晶",
            "介观",
            "微结构",
        ),
    ),
    (
        1,
        (
            "molecule",
            "chain conformation",
            "free energy",
            "reaction pathway",
            "分子",
            "链构象",
            "自由能",
            "反应路径",
        ),
    ),
)
_REGIME_SCALE_TIER = {
    "electronic-structure": 0,
    "reaction-kinetics": 1,
    "molecular-thermodynamics": 1,
    "soft-matter-polymer": 2,
    "charge-transport-dielectric": 2,
    "continuum-transport": 3,
    "solid-mechanics": 3,
    "process-kinetics-population": 4,
    "multiscale-general": 4,
}

_EXTRAPOLATION_MARKERS = (
    "extrapolat",
    "outside domain",
    "out-of-domain",
    "domain shift",
    "transfer to",
    "scale up",
    "外推",
    "域外",
    "跨域",
    "迁移到",
    "放大到",
)
_TRANSFER_VALIDATION_MARKERS = (
    "transfer validation",
    "transferability",
    "external validation",
    "prospective validation",
    "hold-out condition",
    "across samples",
    "across operators",
    "across operating conditions",
    "pilot validation",
    "field validation",
    "迁移验证",
    "外部验证",
    "前瞻验证",
    "跨样品",
    "跨操作者",
    "跨工况",
    "中试验证",
    "现场验证",
)
_SUPPORT_MARKERS = (
    "support",
    "supports",
    "supported",
    "supporting",
    "confirm",
    "confirms",
    "confirmed",
    "consistent with",
    "agreement with",
    "validate",
    "validated",
    "validates",
    "支持",
    "证实",
    "一致",
    "吻合",
    "验证通过",
)
_CHALLENGE_MARKERS = (
    "contradict",
    "contradicts",
    "contradicted",
    "contradiction",
    "contradictory",
    "inconsistent",
    "disagreement with",
    "opposite",
    "null result",
    "null results",
    "no effect",
    "no significant effect",
    "no significant difference",
    "failed to reproduce",
    "did not reproduce",
    "not reproduced",
    "negative result",
    "negative results",
    "矛盾",
    "不一致",
    "相反",
    "无显著",
    "未见显著",
    "未复现",
    "负结果",
)
# These phrases challenge a claim even though the affirmative verb appears
# inside them. Keep the patterns tied to that verb, not to the whole item.
_NEGATIVE_FINDING = re.compile(
    r"\b(?:not|never|(?:did|does|do|is|was|were|are)n['\u2019]t|failed\s+to)\s+"
    r"(?:(?:statistically|significantly|fully|independently|been|in)\s+){0,2}"
    r"(?:support(?:ed)?|confirm(?:ed)?|consistent\s+with|agreement\s+with|reproduce(?:d)?)\b"
    r"|(?:不|未|没有|无法|不能)(?:能|能够)?(?:支持|证实|吻合|复现)"
)
_FAILED_VALIDATION = re.compile(
    r"\b(?:failed|unsuccessful|did\s+not\s+pass)\s+(?:[a-z-]+\s+){0,3}validation\b"
    r"|\bvalidation\s+(?:(?:has|had|was|is)\s+)?(?:failed|unsuccessful|did\s+not\s+pass|not\s+passed)\b"
    r"|(?:未|不|没有|无法)(?:能)?通过(?:迁移|外部|前瞻|中试|现场)?验证"
    r"|验证(?:已|并)?(?:失败|未通过|未能通过|不通过|没有通过|未成功)"
)
_IDENTIFIABILITY_WARNING_MARKERS = (
    "non-identifiable",
    "not identifiable",
    "unidentifiable",
    "equifinal",
    "equifinality",
    "parameter confounding",
    "model equivalent",
    "collinear",
    "不可辨识",
    "无法辨识",
    "等效模型",
    "参数混淆",
    "共线",
)
_DISCRIMINATION_MARKERS = (
    "alternative mechanism",
    "competing mechanism",
    "discriminating observable",
    "identifiability",
    "sensitivity analysis",
    "ablation",
    "counterfactual",
    "hold-out",
    "替代机制",
    "竞争机制",
    "判别观测量",
    "可辨识性",
    "敏感性分析",
    "消融",
    "反事实",
)
_UNIT_TOKEN_RE = re.compile(
    r"(?<![0-9A-Za-z_])"
    r"(?P<value>[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
    r"\s*(?P<unit>kV/mm|V/mm|V/m|MV/m|C/m\^?3|A/m\^?2|S/m|W/(?:m[·*]?)?K|"
    r"kg/m\^?3|mol/L|mmol/L|GPa|MPa|kPa|Pa|bar|eV|meV|keV|K|°C|℃|C|"
    r"nm|[µμu]m|mm|cm|km|m|ns|[µμu]s|ms|min|h|s|GHz|MHz|kHz|Hz|rpm|%)"
    r"(?![0-9A-Za-z_])",
    re.IGNORECASE,
)
_NUMBER_RE = re.compile(r"(?<![0-9A-Za-z_])[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_UNIT_DIMENSIONS = {
    "k": ("K", "temperature"),
    "°c": ("degC", "temperature"),
    "℃": ("degC", "temperature"),
    "c": ("degC", "temperature"),
    "ev": ("eV", "energy"),
    "mev": ("meV", "energy"),
    "kev": ("keV", "energy"),
    "pa": ("Pa", "pressure"),
    "kpa": ("kPa", "pressure"),
    "mpa": ("MPa", "pressure"),
    "gpa": ("GPa", "pressure"),
    "bar": ("bar", "pressure"),
    "v/m": ("V/m", "electric-field"),
    "mv/m": ("MV/m", "electric-field"),
    "v/mm": ("V/mm", "electric-field"),
    "kv/mm": ("kV/mm", "electric-field"),
    "c/m3": ("C/m3", "charge-density"),
    "c/m^3": ("C/m3", "charge-density"),
    "a/m2": ("A/m2", "current-density"),
    "a/m^2": ("A/m2", "current-density"),
    "s/m": ("S/m", "conductivity"),
    "w/mk": ("W/mK", "thermal-conductivity"),
    "w/m·k": ("W/mK", "thermal-conductivity"),
    "w/m*k": ("W/mK", "thermal-conductivity"),
    "kg/m3": ("kg/m3", "mass-density"),
    "kg/m^3": ("kg/m3", "mass-density"),
    "mol/l": ("mol/L", "concentration"),
    "mmol/l": ("mmol/L", "concentration"),
    "%": ("%", "fraction"),
    "hz": ("Hz", "frequency"),
    "khz": ("kHz", "frequency"),
    "mhz": ("MHz", "frequency"),
    "ghz": ("GHz", "frequency"),
    "rpm": ("rpm", "rotation-rate"),
    "s": ("s", "time"),
    "ms": ("ms", "time"),
    "us": ("us", "time"),
    "µs": ("us", "time"),
    "μs": ("us", "time"),
    "ns": ("ns", "time"),
    "min": ("min", "time"),
    "h": ("h", "time"),
    "m": ("m", "length"),
    "km": ("km", "length"),
    "cm": ("cm", "length"),
    "mm": ("mm", "length"),
    "um": ("um", "length"),
    "µm": ("um", "length"),
    "μm": ("um", "length"),
    "nm": ("nm", "length"),
}


@dataclass(frozen=True, slots=True)
class MethodTemplate:
    family: str
    methods: tuple[str, ...]
    targets: tuple[str, ...]
    rationale: str
    assumptions: tuple[str, ...]
    required_inputs: tuple[str, ...]
    validation: tuple[str, ...]
    falsification: tuple[str, ...]
    uncertainty: tuple[str, ...]
    escalate_if: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Regime:
    slug: str
    name_zh: str
    name_en: str
    triggers: tuple[str, ...]
    degrees_of_freedom: tuple[str, ...]
    governing_principles: tuple[str, ...]
    conserved_quantities: tuple[str, ...]
    symmetries_and_constraints: tuple[str, ...]
    state_variables: tuple[str, ...]
    thermodynamic_potential: tuple[str, ...]
    ensemble: tuple[str, ...]
    equilibrium_status: str
    length_scales: tuple[str, ...]
    time_scales: tuple[str, ...]
    scale_tests: tuple[str, ...]
    reduction_assumptions: tuple[str, ...]
    methods: tuple[MethodTemplate, ...]


def _method(
    family: str,
    methods: tuple[str, ...],
    targets: tuple[str, ...],
    rationale: str,
    assumptions: tuple[str, ...],
    required_inputs: tuple[str, ...],
    validation: tuple[str, ...],
    falsification: tuple[str, ...],
    uncertainty: tuple[str, ...],
    escalate_if: tuple[str, ...],
) -> MethodTemplate:
    return MethodTemplate(
        family,
        methods,
        targets,
        rationale,
        assumptions,
        required_inputs,
        validation,
        falsification,
        uncertainty,
        escalate_if,
    )


REGIMES: tuple[Regime, ...] = (
    Regime(
        slug="electronic-structure",
        name_zh="电子结构、缺陷与界面量子态",
        name_en="Electronic structure, defects, and interfacial quantum states",
        triggers=(
            "band gap",
            "bandgap",
            "defect state",
            "trap depth",
            "orbital",
            "charge density",
            "work function",
            "fermi",
            "dos",
            "pdos",
            "能带",
            "缺陷态",
            "陷阱深度",
            "轨道",
            "电荷密度",
            "功函数",
            "费米能级",
            "电子结构",
            "excited state",
            "optical excitation",
            "absorption spectrum",
            "photophysics",
            "quasiparticle",
            "electron-hole",
            "激发态",
            "光激发",
            "吸收光谱",
            "光物理",
            "准粒子",
            "电子-空穴",
        ),
        degrees_of_freedom=("electronic density", "spin", "ionic coordinates", "defect occupancy"),
        governing_principles=(
            "Born-Oppenheimer separation where valid",
            "electronic variational principle",
            "Pauli exclusion and electrostatics",
            "crystal or molecular symmetry",
        ),
        conserved_quantities=("total charge", "electron number within the chosen charge state", "energy"),
        symmetries_and_constraints=(
            "space-group or molecular symmetry",
            "spin state",
            "charge neutrality or explicit charge compensation",
        ),
        state_variables=("electron density", "ionic geometry", "occupation", "electrostatic potential"),
        thermodynamic_potential=(
            "ground-state energy",
            "Helmholtz or Gibbs free energy when finite-temperature corrections matter",
        ),
        ensemble=(
            "fixed composition and charge state",
            "grand-canonical treatment only when exchange with reservoirs is explicit",
        ),
        equilibrium_status="equilibrium unless excited-state or transport observables are requested",
        length_scales=("ångström-scale local chemistry", "nanometre supercell for defects and interfaces"),
        time_scales=("electronic relaxation", "ionic relaxation; explicit dynamics only when required"),
        scale_tests=(
            "supercell-size convergence",
            "k-point and basis convergence",
            "localisation length versus cell dimensions",
        ),
        reduction_assumptions=(
            "adiabatic electronic response",
            "chosen exchange-correlation or wavefunction approximation is adequate",
        ),
        methods=(
            _method(
                "symmetry, charge-state, and thermodynamic bookkeeping",
                ("electron counting", "symmetry analysis", "defect formation-energy cycle"),
                ("allowed states", "charge compensation", "qualitative level ordering"),
                "Use exact constraints and thermodynamic cycles before selecting an electronic solver.",
                ("relevant chemical identities and charge states are known",),
                ("composition", "structure", "charge/spin hypotheses", "reference chemical potentials"),
                ("limiting cases", "charge neutrality", "known symmetry degeneracies"),
                ("predicted state violates charge, spin, or symmetry constraints",),
                ("reference-state choice", "chemical-potential range"),
                ("quantitative level positions, forces, or barriers are decision-critical",),
            ),
            _method(
                "ground-state electronic structure",
                (
                    "periodic or cluster DFT",
                    "hybrid-functional DFT when localisation or gap accuracy is critical",
                ),
                ("energies", "geometries", "charge density", "bands", "defect levels"),
                "Resolve electronic degrees of freedom when the observable depends on bonding, charge localisation, or quantum states.",
                (
                    "single-reference ground-state description is adequate",
                    "finite-size treatment is controlled",
                ),
                (
                    "atomic structure",
                    "composition",
                    "boundary model",
                    "charge/spin state",
                    "convergence plan",
                ),
                (
                    "basis and k-point convergence",
                    "supercell convergence",
                    "benchmark against known structures or spectroscopy",
                ),
                (
                    "state ordering changes under reasonable functional or cell choices",
                    "localisation is not stable",
                ),
                ("functional choice", "finite size", "vibrational and temperature corrections"),
                (
                    "strong correlation, excited states, nonadiabatic dynamics, or quasiparticle gaps dominate",
                ),
            ),
            _method(
                "beyond-standard electronic structure",
                (
                    "multireference wavefunction methods",
                    "TDDFT",
                    "GW/BSE",
                    "embedding",
                    "nonadiabatic or excited-state dynamics",
                ),
                (
                    "correlated states",
                    "quasiparticle gaps",
                    "optical excitations",
                    "charge-transfer dynamics",
                ),
                "Escalate only when standard ground-state approximations cannot represent the controlling quantum physics.",
                ("a tractable active space, embedding, or excited-state model can be justified",),
                ("reference states", "active space or screening model", "benchmark observables"),
                ("cross-method benchmark", "spectroscopic comparison", "state-character analysis"),
                ("qualitative conclusions depend on uncontrolled active-space or screening choices",),
                ("truncation", "screening", "state tracking"),
                ("the higher-level calculation remains non-identifiable or unaffordable for the decision",),
            ),
        ),
    ),
    Regime(
        slug="reaction-kinetics",
        name_zh="反应路径、催化机理与动力学",
        name_en="Reaction pathways, catalytic mechanisms, and kinetics",
        triggers=(
            "reaction pathway",
            "activation barrier",
            "transition state",
            "rate constant",
            "selectivity",
            "microkinetic",
            "catalytic mechanism",
            "反应路径",
            "活化能",
            "过渡态",
            "速率常数",
            "选择性",
            "微观动力学",
            "催化机理",
        ),
        degrees_of_freedom=(
            "electronic structure",
            "nuclear coordinates",
            "surface coverage",
            "reaction-network populations",
        ),
        governing_principles=(
            "energy conservation",
            "detailed balance",
            "transition-state theory limits",
            "mass-action kinetics",
        ),
        conserved_quantities=("elements", "charge", "site balance", "total probability"),
        symmetries_and_constraints=(
            "stoichiometry",
            "surface-site conservation",
            "spin and charge conservation where applicable",
        ),
        state_variables=(
            "species populations",
            "surface coverage",
            "temperature",
            "pressure or chemical potential",
        ),
        thermodynamic_potential=(
            "Gibbs free energy for open reactive systems",
            "Helmholtz free energy for fixed-volume models",
        ),
        ensemble=("canonical or grand-canonical depending on reservoirs and coverage",),
        equilibrium_status="non-equilibrium kinetics constrained by equilibrium thermodynamics",
        length_scales=(
            "reaction-coordinate scale",
            "active-site environment",
            "mesoscopic catalyst domain when transport couples",
        ),
        time_scales=("vibrational attempt time", "elementary-reaction time", "residence and transport times"),
        scale_tests=(
            "barrier uncertainty versus kBT",
            "Damköhler number",
            "transport time versus reaction time",
        ),
        reduction_assumptions=(
            "Markovian elementary steps",
            "separation of fast equilibration and rate-limiting processes",
        ),
        methods=(
            _method(
                "reaction-network and thermodynamic consistency",
                ("stoichiometric analysis", "thermodynamic cycle", "degree-of-rate-control screening"),
                ("feasible pathways", "rate-limiting hypotheses", "consistency constraints"),
                "Eliminate impossible mechanisms and identify decision-sensitive steps before expensive calculations.",
                ("candidate intermediates and products are enumerated",),
                ("stoichiometry", "operating conditions", "candidate network", "reference thermochemistry"),
                ("mass/site balance", "detailed-balance consistency", "limiting-rate checks"),
                ("network cannot reproduce observed orders or selectivity under any plausible parameters",),
                ("network completeness", "thermochemical references"),
                ("elementary-step energetics control the remaining uncertainty",),
            ),
            _method(
                "quantum reaction energetics",
                (
                    "DFT or wavefunction reaction-path search",
                    "NEB/string methods",
                    "transition-state optimisation",
                ),
                ("barriers", "reaction energies", "intermediate structures"),
                "Resolve bond-making and bond-breaking when elementary-step energetics determine the macroscopic outcome.",
                (
                    "chosen electronic method describes the relevant states",
                    "reaction coordinate is sufficiently sampled",
                ),
                ("reactant/product structures", "environment model", "charge/spin", "coverage assumptions"),
                ("transition-state connectivity", "method and cell convergence", "benchmark chemistry"),
                ("imaginary modes or path connectivity contradict the assigned elementary step",),
                ("electronic method", "entropy model", "environment and coverage"),
                ("collective solvent, surface, or rare-event effects dominate",),
            ),
            _method(
                "statistical kinetics and reactor-scale propagation",
                (
                    "transition-state theory",
                    "microkinetic modelling",
                    "kinetic Monte Carlo",
                    "reaction-transport coupling",
                ),
                ("rates", "coverage", "selectivity", "turnover", "apparent activation energy"),
                "Propagate elementary uncertainties to observable kinetics and expose which assumptions control the decision.",
                ("elementary steps form an adequate coarse-grained state model",),
                (
                    "free-energy barriers",
                    "prefactors",
                    "operating conditions",
                    "transport parameters if coupled",
                ),
                (
                    "reaction orders",
                    "isotope effects",
                    "temperature/pressure trends",
                    "independent kinetic data",
                ),
                ("no parameter region reproduces multiple independent observables",),
                ("barrier covariance", "prefactors", "network structure", "transport"),
                ("spatial correlations, restructuring, or non-Markovian effects control behaviour",),
            ),
        ),
    ),
    Regime(
        slug="molecular-thermodynamics",
        name_zh="分子热力学、构象与自由能",
        name_en="Molecular thermodynamics, conformations, and free energies",
        triggers=(
            "free energy",
            "solvation",
            "partition coefficient",
            "binding free energy",
            "conformation",
            "phase equilibrium",
            "chemical potential",
            "自由能",
            "溶剂化",
            "分配系数",
            "结合自由能",
            "构象",
            "相平衡",
            "化学势",
        ),
        degrees_of_freedom=("molecular coordinates", "momenta", "composition", "collective variables"),
        governing_principles=(
            "Boltzmann statistics",
            "ergodic sampling assumptions",
            "free-energy minimisation",
            "detailed balance",
        ),
        conserved_quantities=("mass", "charge", "energy in isolated dynamics", "probability"),
        symmetries_and_constraints=("molecular topology", "holonomic constraints", "periodicity where used"),
        state_variables=("temperature", "pressure or volume", "composition", "collective variables"),
        thermodynamic_potential=(
            "Helmholtz free energy",
            "Gibbs free energy",
            "grand potential for open composition",
        ),
        ensemble=("NVE/NVT/NPT", "grand-canonical or semi-grand ensemble when composition exchanges"),
        equilibrium_status="equilibrium unless driven transport or relaxation is the target",
        length_scales=("molecular interactions", "solvation shell", "simulation box and correlation length"),
        time_scales=("vibrations", "conformational relaxation", "diffusion and rare-event times"),
        scale_tests=(
            "correlation length versus box size",
            "integrated autocorrelation time",
            "barrier height versus kBT",
        ),
        reduction_assumptions=(
            "effective interaction model is transferable",
            "sampled collective variables resolve metastability",
        ),
        methods=(
            _method(
                "statistical-thermodynamic model selection",
                ("partition-function reasoning", "equation of state", "lattice or association model"),
                ("chemical potential", "phase tendency", "limiting behaviour"),
                "Use ensembles and thermodynamic identities to determine the minimum state description and required observables.",
                ("relevant species and phases are defined",),
                ("composition", "temperature", "pressure/volume", "interaction hypotheses"),
                ("known limits", "thermodynamic consistency", "phase-rule checks"),
                ("model violates convexity, stability, or limiting behaviour",),
                ("parameter identifiability", "model form"),
                ("molecular structure or fluctuations dominate the unresolved observable",),
            ),
            _method(
                "molecular sampling and free-energy estimation",
                (
                    "classical molecular dynamics",
                    "Monte Carlo",
                    "umbrella sampling",
                    "metadynamics",
                    "alchemical free energy",
                ),
                ("ensemble averages", "free-energy profiles", "diffusion", "structure", "solvation"),
                "Resolve molecular fluctuations when the target is an ensemble property rather than a single minimum-energy structure.",
                ("force field and sampling coordinates are adequate", "equilibration can be demonstrated"),
                ("molecular model", "thermodynamic state", "sampling plan", "collective variables"),
                (
                    "replica agreement",
                    "autocorrelation/effective sample size",
                    "cycle closure",
                    "experimental thermodynamics",
                ),
                ("free-energy estimates depend strongly on starting basin or path",),
                ("force field", "finite size", "sampling", "collective-variable choice"),
                ("bond rearrangement, polarisation, or electronic effects control the result",),
            ),
            _method(
                "quantum-informed or coarse-grained extension",
                (
                    "ab initio molecular dynamics",
                    "QM/MM",
                    "force-field reparameterisation",
                    "coarse-grained simulation",
                ),
                ("reactive solvation", "polarisation", "larger-scale thermodynamics and dynamics"),
                "Escalate upward for electronic rearrangement or downward in resolution for inaccessible length and time scales.",
                ("the bridge variables and calibration targets are explicit",),
                ("reference quantum/experimental data", "mapping", "validation observables"),
                (
                    "cross-resolution consistency",
                    "hold-out state points",
                    "structural and thermodynamic targets",
                ),
                ("coarse-graining or quantum corrections fail outside the calibration envelope",),
                ("mapping", "state dependence", "reference-data uncertainty"),
                ("no single resolution can answer all decision-critical observables",),
            ),
        ),
    ),
    Regime(
        slug="soft-matter-polymer",
        name_zh="软物质、高分子形貌与多尺度结构",
        name_en="Soft matter, polymer morphology, and multiscale structure",
        triggers=(
            "polymer morphology",
            "crystallization",
            "phase separation",
            "lamella",
            "entanglement",
            "coarse grain",
            "mesoscale",
            "高分子形貌",
            "结晶",
            "相分离",
            "片晶",
            "缠结",
            "粗粒化",
            "介观",
        ),
        degrees_of_freedom=(
            "chain conformation",
            "composition field",
            "crystallinity/order parameter",
            "interfaces and topology",
        ),
        governing_principles=(
            "entropy-energy competition",
            "free-energy minimisation",
            "mass conservation",
            "chain connectivity",
        ),
        conserved_quantities=(
            "polymer mass",
            "component composition",
            "topological constraints where relevant",
        ),
        symmetries_and_constraints=(
            "chain connectivity",
            "incompressibility approximation when justified",
            "processing-imposed anisotropy",
        ),
        state_variables=(
            "composition",
            "order parameters",
            "temperature",
            "strain/flow history",
            "molecular-weight distribution",
        ),
        thermodynamic_potential=("coarse-grained Helmholtz or Gibbs free-energy functional",),
        ensemble=(
            "canonical/semi-grand",
            "field-theoretic ensemble",
            "driven non-equilibrium under processing",
        ),
        equilibrium_status="mixed; processing often creates long-lived non-equilibrium structures",
        length_scales=("segment", "chain/lamella", "domain", "specimen and process scale"),
        time_scales=(
            "segmental motion",
            "reptation",
            "crystallisation/phase separation",
            "processing and ageing",
        ),
        scale_tests=(
            "chain size versus domain size",
            "Péclet/Weissenberg/Deborah numbers",
            "nucleation versus process time",
        ),
        reduction_assumptions=(
            "chosen order parameters retain the structure-property mechanism",
            "coarse-grained interactions remain state-relevant",
        ),
        methods=(
            _method(
                "scaling and free-energy functional analysis",
                ("Flory-Huggins-type thermodynamics", "scaling theory", "self-consistent field theory"),
                ("phase tendency", "domain scale", "conformation and segregation"),
                "Identify dominant entropy, interaction, and connectivity terms before selecting a numerical representation.",
                ("a small set of order parameters represents the dominant physics",),
                (
                    "composition",
                    "molecular architecture",
                    "interaction parameters",
                    "temperature/process history",
                ),
                ("phase boundaries", "limiting scaling", "independent structural data"),
                ("predicted morphology is inconsistent with symmetry, composition, or observed scaling",),
                ("interaction parameters", "order-parameter choice", "finite-chain corrections"),
                ("fluctuations, kinetics, or topology determine the observable",),
            ),
            _method(
                "mesoscopic structure evolution",
                (
                    "coarse-grained molecular dynamics",
                    "dissipative particle dynamics",
                    "phase-field/Cahn-Hilliard",
                    "kinetic Monte Carlo",
                ),
                ("domain evolution", "morphology", "interface dynamics", "processing response"),
                "Resolve collective structure and kinetics at the lowest resolution that retains chain, interface, and transport physics.",
                ("mapping and mobility models are calibrated", "finite-size and rate effects are controlled"),
                (
                    "coarse-grained potential or free-energy functional",
                    "initial morphology",
                    "mobility",
                    "processing conditions",
                ),
                (
                    "structure factor",
                    "domain-size kinetics",
                    "morphology statistics",
                    "hold-out processing histories",
                ),
                ("the same parameters cannot reproduce both equilibrium structure and kinetics",),
                ("mapping", "mobility", "finite size", "initial conditions"),
                ("local chemistry or macroscopic stress/transport controls the remaining question",),
            ),
            _method(
                "cross-scale polymer strategy",
                (
                    "quantum-informed interactions",
                    "atomistic calibration",
                    "homogenisation",
                    "process-structure continuum coupling",
                ),
                ("chemistry-to-morphology-to-property linkage",),
                "Bridge scales only through measurable state variables and propagate uncertainty across each reduction step.",
                ("bridge variables are observable and sufficiently informative",),
                ("reference chemistry", "mapping targets", "morphology descriptors", "property model"),
                (
                    "cross-scale closure tests",
                    "independent structure and property data",
                    "sensitivity analysis",
                ),
                (
                    "different parameter sets give indistinguishable intermediate structure but divergent properties",
                ),
                ("cross-scale closure", "parameter transfer", "structural heterogeneity"),
                ("bridge variables are not identifiable or the scale separation fails",),
            ),
        ),
    ),
    Regime(
        slug="continuum-transport",
        name_zh="流动、传热传质与连续介质输运",
        name_en="Flow, heat/mass transfer, and continuum transport",
        triggers=(
            "pressure drop",
            "fluid flow",
            "heat transfer",
            "mass transfer",
            "mixing",
            "temperature field",
            "non-newtonian",
            "cfd",
            "压降",
            "流场",
            "传热",
            "传质",
            "混合",
            "温度场",
            "非牛顿",
            "计算流体力学",
        ),
        degrees_of_freedom=("velocity", "pressure", "temperature", "species concentration", "phase fraction"),
        governing_principles=(
            "mass conservation",
            "momentum balance",
            "energy balance",
            "species conservation",
            "constitutive laws",
        ),
        conserved_quantities=("mass", "momentum", "energy", "species"),
        symmetries_and_constraints=(
            "geometry",
            "boundary conditions",
            "incompressibility or compressibility",
            "constitutive objectivity",
        ),
        state_variables=("density", "velocity", "pressure", "temperature", "composition", "stress"),
        thermodynamic_potential=(
            "local-equilibrium thermodynamic closure when justified",
            "entropy production for irreversible transport",
        ),
        ensemble=("not an equilibrium ensemble; continuum fields describe local averages",),
        equilibrium_status="non-equilibrium",
        length_scales=("mean free path or microstructure", "boundary layer", "device/reactor geometry"),
        time_scales=("diffusion", "advection", "relaxation", "forcing/process time"),
        scale_tests=(
            "Knudsen number",
            "Reynolds number",
            "Péclet number",
            "Deborah/Weissenberg number",
            "Biot number where relevant",
        ),
        reduction_assumptions=(
            "continuum hypothesis",
            "closure relation is valid",
            "unresolved fluctuations are not decision-critical",
        ),
        methods=(
            _method(
                "conservation-law scaling and reduced-order analysis",
                (
                    "control-volume balances",
                    "dimensional analysis",
                    "lubrication/plug-flow/1D models",
                    "network models",
                ),
                ("dominant resistances", "pressure drop", "heat/mass-transfer limits", "regime map"),
                "Start from conservation laws and dimensionless groups; use the cheapest model that can resolve the target observable.",
                ("geometry and constitutive regime permit reduction",),
                ("geometry", "material properties", "boundary/initial conditions", "source terms"),
                ("analytical limits", "global balances", "mesh-independent reference cases"),
                ("neglected gradients or couplings are comparable to retained terms",),
                ("property uncertainty", "closure correlations", "boundary conditions"),
                (
                    "three-dimensional, transient, multiphase, turbulent, or strongly coupled fields control the decision",
                ),
            ),
            _method(
                "continuum field simulation",
                (
                    "finite volume CFD",
                    "finite element transport",
                    "spectral or lattice methods when justified",
                ),
                (
                    "spatial fields",
                    "fluxes",
                    "mixing",
                    "residence time",
                    "thermal or concentration gradients",
                ),
                "Resolve continuum fields when lumped balances cannot represent the controlling gradients and couplings.",
                (
                    "continuum and constitutive assumptions remain valid",
                    "numerical discretisation is controlled",
                ),
                (
                    "geometry",
                    "mesh strategy",
                    "constitutive model",
                    "boundary/initial conditions",
                    "solver tolerances",
                ),
                (
                    "global conservation",
                    "mesh/time-step convergence",
                    "benchmark flow",
                    "independent field or integral data",
                ),
                ("solution violates balances or changes qualitatively with reasonable mesh/model choices",),
                ("mesh", "closure", "boundary conditions", "material properties"),
                ("microstructure, rarefaction, molecular effects, or unresolved multiphysics dominates",),
            ),
            _method(
                "multiphysics and sub-continuum escalation",
                (
                    "conjugate multiphysics",
                    "Eulerian-Lagrangian or population-balance coupling",
                    "mesoscale/particle-informed closure",
                ),
                ("coupled reaction-flow-heat-mass behaviour", "particle or microstructure effects"),
                "Add physics only when sensitivity or validation shows that a missing coupling controls the observable.",
                ("coupling variables and timescales are explicit",),
                ("submodel closures", "coupling interface", "calibration and validation data"),
                ("component-wise benchmarks", "coupled conservation", "cross-regime validation"),
                ("coupled model improves fit only through non-identifiable compensation",),
                ("coupling closure", "scale separation", "parameter covariance"),
                ("no validated closure exists for the relevant regime",),
            ),
        ),
    ),
    Regime(
        slug="solid-mechanics",
        name_zh="固体力学、断裂与多物理场失效",
        name_en="Solid mechanics, fracture, and multiphysics failure",
        triggers=(
            "stress concentration",
            "fracture",
            "crack",
            "fatigue",
            "deformation",
            "modulus",
            "failure",
            "finite element",
            "应力集中",
            "断裂",
            "裂纹",
            "疲劳",
            "变形",
            "模量",
            "失效",
            "有限元",
        ),
        degrees_of_freedom=(
            "displacement",
            "strain",
            "stress",
            "damage or crack phase field",
            "internal variables",
        ),
        governing_principles=(
            "linear/angular momentum balance",
            "energy balance",
            "constitutive thermodynamics",
            "fracture energetics",
        ),
        conserved_quantities=("momentum", "energy subject to dissipation"),
        symmetries_and_constraints=("frame indifference", "material symmetry", "kinematic constraints"),
        state_variables=("strain", "stress", "temperature", "damage", "history variables"),
        thermodynamic_potential=("strain-energy density", "free energy with dissipative internal variables"),
        ensemble=("not an equilibrium ensemble; deterministic or stochastic boundary-value problem",),
        equilibrium_status="quasi-static or dynamic depending on inertia and loading rate",
        length_scales=("microstructural flaw", "process zone", "component geometry"),
        time_scales=("wave propagation", "viscoelastic relaxation", "fatigue cycles", "loading time"),
        scale_tests=(
            "inertial versus loading time",
            "process-zone size versus mesh/component",
            "Deborah number for viscoelasticity",
        ),
        reduction_assumptions=(
            "constitutive law and damage variables capture the mechanism",
            "representative volume exists for homogenisation",
        ),
        methods=(
            _method(
                "mechanics scaling and constitutive selection",
                (
                    "free-body and energy analysis",
                    "beam/shell or homogenised models",
                    "constitutive identifiability study",
                ),
                ("load path", "dominant stress/strain", "failure-mode screening"),
                "Use balances, energy, and material symmetry to identify the minimum kinematics and constitutive complexity.",
                ("dominant deformation mode is known",),
                ("geometry", "loads", "constraints", "material data", "history"),
                ("analytical limits", "energy consistency", "independent material tests"),
                ("predicted mode contradicts observed localisation or rate dependence",),
                ("material parameters", "boundary conditions", "geometry"),
                ("local fields, nonlinear contact, fracture, or coupled physics control the decision",),
            ),
            _method(
                "finite-element field analysis",
                (
                    "linear/nonlinear FEM",
                    "viscoelastic/plastic constitutive simulation",
                    "cohesive-zone or phase-field fracture",
                ),
                ("stress/strain fields", "deformation", "damage initiation and growth"),
                "Resolve spatial fields when geometry, constraints, material nonlinearity, or fracture invalidates reduced models.",
                (
                    "constitutive and fracture parameters are identifiable",
                    "mesh-objectivity treatment is appropriate",
                ),
                ("geometry", "mesh", "loads", "contact", "material law", "failure parameters"),
                ("mesh and time-step convergence", "energy balance", "coupon and component validation"),
                ("failure path or load response changes under admissible constitutive/mesh choices",),
                ("constitutive model", "defect population", "mesh regularisation", "load history"),
                ("microstructure explicitly controls crack nucleation or macroscopic closure fails",),
            ),
            _method(
                "microstructure-informed mechanics",
                (
                    "representative-volume homogenisation",
                    "crystal plasticity",
                    "multiscale fracture or stochastic defect models",
                ),
                ("anisotropy", "heterogeneity", "scale-dependent damage"),
                "Escalate when the macroscopic law cannot reproduce path, anisotropy, or defect-sensitive failure.",
                ("representative microstructure and bridge variables are defined",),
                (
                    "microstructure statistics",
                    "local constitutive laws",
                    "boundary ensemble",
                    "validation hierarchy",
                ),
                (
                    "RVE convergence",
                    "cross-scale energy consistency",
                    "independent microstructure/property data",
                ),
                ("no representative scale exists or predictions are dominated by unobserved defects",),
                ("microstructure sampling", "local laws", "boundary ensemble"),
                (
                    "decision requires direct experimental characterisation rather than further model complexity",
                ),
            ),
        ),
    ),
    Regime(
        slug="charge-transport-dielectric",
        name_zh="电荷输运、介电响应与击穿",
        name_en="Charge transport, dielectric response, and breakdown",
        triggers=(
            "space charge",
            "charge transport",
            "dielectric",
            "breakdown",
            "hopping",
            "conductivity",
            "electric field",
            "空间电荷",
            "电荷输运",
            "介电",
            "击穿",
            "跳跃",
            "电导",
            "电场",
        ),
        degrees_of_freedom=(
            "electronic/trap states",
            "carrier populations",
            "polarisation",
            "electric and thermal fields",
        ),
        governing_principles=(
            "charge conservation",
            "Poisson equation",
            "detailed balance for hopping",
            "electrothermal energy balance",
        ),
        conserved_quantities=(
            "total charge including electrodes/reservoirs",
            "energy in coupled electrothermal models",
        ),
        symmetries_and_constraints=(
            "electrode geometry",
            "electrostatic boundary conditions",
            "charge neutrality or injection law",
        ),
        state_variables=(
            "carrier density",
            "trap occupancy",
            "potential",
            "polarisation",
            "temperature",
            "microstructure descriptors",
        ),
        thermodynamic_potential=(
            "electrochemical potential",
            "free-energy landscape for carriers and polarisation",
        ),
        ensemble=("open carrier reservoirs with driven non-equilibrium transport",),
        equilibrium_status="non-equilibrium under applied field; local equilibrium assumptions require justification",
        length_scales=("electronic localisation", "trap spacing and morphology", "insulation thickness"),
        time_scales=(
            "electronic transition",
            "hopping/trapping",
            "polarisation relaxation",
            "space-charge and thermal evolution",
        ),
        scale_tests=(
            "localisation length versus trap spacing",
            "carrier transit versus trapping time",
            "electrical versus thermal runaway time",
        ),
        reduction_assumptions=(
            "selected trap/transport states form an adequate coarse-grained network",
            "field and temperature coupling is represented",
        ),
        methods=(
            _method(
                "electronic and electrostatic state analysis",
                (
                    "electronic-structure defect/interface analysis",
                    "electrostatic barrier and image-force analysis",
                ),
                ("trap energetics", "injection barriers", "localisation", "dielectric response origins"),
                "Start from states and electrochemical driving forces when microscopic trapping or injection controls the observable.",
                ("representative chemistry and morphology are available",),
                ("local structures/interfaces", "charge states", "electrode model", "dielectric environment"),
                ("spectroscopy", "thermally stimulated measurements", "functional/supercell sensitivity"),
                ("calculated state hierarchy cannot explain temperature/field trends",),
                ("structural ensemble", "electronic method", "interface model"),
                ("mesoscopic carrier statistics and field redistribution dominate",),
            ),
            _method(
                "mesoscopic carrier transport",
                (
                    "master-equation or hopping model",
                    "kinetic Monte Carlo",
                    "multiple-trapping model",
                    "drift-diffusion-Poisson",
                ),
                ("mobility", "space charge", "current", "trap occupancy", "transients"),
                "Propagate microscopic states into observable transport while enforcing charge conservation and field self-consistency.",
                (
                    "transport states and transition rates are sufficient",
                    "injection and recombination laws are specified",
                ),
                (
                    "state distribution",
                    "rate model",
                    "electrode conditions",
                    "geometry",
                    "temperature and field history",
                ),
                (
                    "current-voltage-temperature trends",
                    "transient charge profiles",
                    "limiting laws",
                    "independent mobility data",
                ),
                ("one parameter set cannot reproduce both steady and transient observables",),
                ("state density", "rates", "injection", "morphology", "finite size"),
                ("collective polarisation, morphology evolution, or thermal feedback becomes controlling",),
            ),
            _method(
                "coupled electrothermal and failure strategy",
                (
                    "electrothermal drift-diffusion",
                    "phase-field/electrical-tree model",
                    "stochastic weakest-link or defect-network model",
                ),
                ("runaway", "field localisation", "breakdown probability and path"),
                "Add failure physics only after charge, heat, and defect couplings are independently constrained.",
                ("failure criterion and defect statistics are evidence-based",),
                (
                    "thermal/electrical properties",
                    "defect statistics",
                    "boundary conditions",
                    "failure observations",
                ),
                ("energy and charge balance", "thickness/temperature scaling", "hold-out breakdown data"),
                ("model fits only through unconstrained defect or threshold parameters",),
                ("defect population", "failure criterion", "electrothermal coupling"),
                ("failure remains dominated by unknown manufacturing defects requiring new measurement",),
            ),
        ),
    ),
    Regime(
        slug="process-kinetics-population",
        name_zh="工艺动力学、反应器与群体平衡",
        name_en="Process kinetics, reactors, and population balances",
        triggers=(
            "molecular weight distribution",
            "population balance",
            "reactor",
            "residence time distribution",
            "polymerization kinetics",
            "process simulation",
            "digital twin",
            "分子量分布",
            "群体平衡",
            "反应器",
            "停留时间分布",
            "聚合动力学",
            "流程模拟",
            "数字孪生",
        ),
        degrees_of_freedom=(
            "species inventories",
            "population distribution",
            "temperature/pressure",
            "reactor and controller states",
        ),
        governing_principles=(
            "mass and energy balances",
            "reaction kinetics",
            "population balance",
            "transport and residence-time closure",
        ),
        conserved_quantities=(
            "elements",
            "mass",
            "energy",
            "population moments subject to birth/death terms",
        ),
        symmetries_and_constraints=(
            "stoichiometry",
            "non-negative populations",
            "equipment and control constraints",
        ),
        state_variables=(
            "conversion",
            "composition",
            "temperature",
            "pressure",
            "population moments/distribution",
            "residence time",
        ),
        thermodynamic_potential=(
            "Gibbs free energy for equilibrium constraints",
            "entropy production for irreversible process steps",
        ),
        ensemble=("open, driven process system",),
        equilibrium_status="non-equilibrium process dynamics with possible local-equilibrium closures",
        length_scales=("molecular event", "particle/chain population", "reactor and plant"),
        time_scales=("elementary/chain kinetics", "mixing and residence", "thermal/control response"),
        scale_tests=(
            "reaction versus mixing time",
            "heat-removal versus generation time",
            "moment-closure adequacy",
        ),
        reduction_assumptions=(
            "kinetic network and population coordinates capture product quality",
            "lumped mixing/transport closure is justified",
        ),
        methods=(
            _method(
                "balance and identifiability analysis",
                ("stoichiometric balances", "lumped kinetic model", "moment and sensitivity analysis"),
                ("conversion", "selectivity", "heat release", "identifiable kinetic combinations"),
                "Use exact balances and identifiability to avoid over-parameterised process models.",
                ("measured inputs/outputs and operating histories are defined",),
                (
                    "flows",
                    "composition",
                    "temperature/pressure",
                    "candidate kinetics",
                    "measurement uncertainty",
                ),
                ("closure of balances", "parameter identifiability", "limiting operating cases"),
                ("model violates balances or parameters are structurally non-identifiable",),
                ("measurement error", "kinetic form", "parameter covariance"),
                ("product distribution or spatial gradients are decision-critical",),
            ),
            _method(
                "population and reactor modelling",
                (
                    "population-balance equation",
                    "method of moments/sections",
                    "CSTR/PFR/network dynamic model",
                ),
                (
                    "molecular-weight/particle distribution",
                    "conversion",
                    "reactor transients",
                    "product quality",
                ),
                "Resolve distributions and residence history when averages cannot answer the quality or mechanism question.",
                ("birth, growth, aggregation, breakage, or chain-event kernels are specified",),
                (
                    "kinetic kernels",
                    "feed and operating history",
                    "initial distribution",
                    "mixing/residence model",
                ),
                ("moment closure", "distribution measurements", "mass balance", "multi-condition validation"),
                ("one kernel set cannot reproduce both moments and full distributions",),
                ("kernel form", "closure", "residence distribution", "measurement resolution"),
                ("three-dimensional transport or control interactions dominate",),
            ),
            _method(
                "integrated process and uncertainty model",
                (
                    "reactor-CFD coupling",
                    "flowsheet/dynamic process model",
                    "Bayesian calibration or digital-twin surrogate",
                ),
                ("spatial non-uniformity", "plant dynamics", "operating policy and uncertainty"),
                "Integrate higher-fidelity process physics only after kinetic and balance models are constrained.",
                ("coupling and calibration data cover the operating envelope",),
                ("validated submodels", "equipment geometry", "control logic", "calibration/hold-out data"),
                ("component and integrated validation", "forecast calibration", "conservation and stability"),
                ("apparent accuracy comes from compensating non-identifiable submodels",),
                ("submodel discrepancy", "operating extrapolation", "sensor uncertainty"),
                ("the decision requires new experiments rather than further model complexity",),
            ),
        ),
    ),
    Regime(
        slug="multiscale-general",
        name_zh="跨尺度、混合机制或尚未充分定义的问题",
        name_en="Cross-scale, mixed-mechanism, or under-specified problem",
        triggers=(
            "multiscale",
            "multi-scale",
            "多尺度",
            "跨尺度",
            "first principles",
            "第一性原理",
            "simulation strategy",
            "仿真策略",
            "计算策略",
        ),
        degrees_of_freedom=("decision-specific microscopic, mesoscopic, and macroscopic variables",),
        governing_principles=(
            "conservation laws",
            "symmetry",
            "thermodynamic consistency",
            "causal link from model state to observable",
        ),
        conserved_quantities=("problem-dependent mass, charge, momentum, energy, and probability",),
        symmetries_and_constraints=(
            "problem geometry",
            "material symmetry",
            "boundary and admissibility constraints",
        ),
        state_variables=("only variables needed to predict the declared observable",),
        thermodynamic_potential=(
            "select from energy/free-energy/electrochemical potentials after the system and reservoirs are defined",
        ),
        ensemble=(
            "select from isolated, canonical, isothermal-isobaric, grand-canonical, or driven non-equilibrium descriptions",
        ),
        equilibrium_status="underdetermined until forcing, reservoirs, and observation time are specified",
        length_scales=("microscopic mechanism", "correlation or domain scale", "device/process scale"),
        time_scales=("fast local relaxation", "collective evolution", "observation/decision horizon"),
        scale_tests=(
            "separation of scales",
            "sensitivity of observable to unresolved degrees of freedom",
            "identifiability of bridge variables",
        ),
        reduction_assumptions=(
            "retain only degrees of freedom that are necessary for the declared observable",
        ),
        methods=(
            _method(
                "problem formulation and identifiability",
                (
                    "observable definition",
                    "dimensional analysis",
                    "causal/mechanistic diagram",
                    "sensitivity and identifiability analysis",
                ),
                ("minimum state description", "decision-sensitive mechanisms", "missing evidence"),
                "Do not choose a solver until the observable, reservoirs, scales, and falsification target are explicit.",
                ("the decision and acceptance criteria can be stated",),
                ("question", "observable", "conditions", "constraints", "available evidence"),
                ("unit/limit checks", "alternative mechanism comparison", "information-gap analysis"),
                ("multiple incompatible physical frames remain equally plausible",),
                ("model-class uncertainty", "missing observables", "scale ambiguity"),
                ("one physical regime becomes dominant and testable",),
            ),
            _method(
                "lowest-sufficient model",
                (
                    "analytical or reduced-order model",
                    "minimal statistical or continuum model",
                    "targeted quantum or molecular calculation if indispensable",
                ),
                ("the declared observable and discriminating trends",),
                "Choose the lowest-cost model whose state variables causally determine the observable and whose assumptions can be tested.",
                ("a falsifiable minimum model is available",),
                ("calibration data", "boundary conditions", "uncertainty model", "validation cases"),
                ("limiting cases", "hold-out data", "conservation and sensitivity"),
                ("model cannot distinguish competing mechanisms or misses decision-critical trends",),
                ("parameters", "model form", "boundary conditions"),
                ("validation identifies a specific missing scale or mechanism",),
            ),
            _method(
                "validated multiscale hierarchy",
                (
                    "sequential parameter passing",
                    "concurrent coupling only when necessary",
                    "surrogate or homogenised bridge",
                ),
                ("cross-scale mechanism and uncertainty propagation",),
                "Couple models through measurable bridge variables; never infer a scale link solely from visual agreement.",
                ("each model is validated at its own scale", "bridge variables are identifiable"),
                (
                    "scale-specific inputs",
                    "bridge definitions",
                    "uncertainty covariance",
                    "cross-scale validation data",
                ),
                ("closure tests", "uncertainty propagation", "independent cross-scale observables"),
                ("coupled predictions depend on unvalidated bridge variables or hidden calibration",),
                ("scale-transfer discrepancy", "surrogate error", "parameter covariance"),
                ("scale separation fails or evidence cannot constrain the bridge",),
            ),
        ),
    ),
)


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().strip()


def _clean_items(values: list[str] | tuple[str, ...] | None, *, field: str) -> list[str]:
    if values is None:
        return []
    if len(values) > MAX_ITEMS:
        raise ValidationError(f"{field} has more than {MAX_ITEMS} items")
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, str):
            raise TypeError(f"{field} items must be strings")
        text = " ".join(value.split())
        if not text:
            continue
        if len(text) > MAX_ITEM_CHARS:
            raise ValidationError(f"{field} item exceeds {MAX_ITEM_CHARS} characters")
        if text not in seen:
            seen.add(text)
            cleaned.append(text)
    return cleaned


@cache
def _compiled_trigger(trigger: str) -> tuple[str, Pattern[str] | None]:
    normalized = _normalize(trigger)
    pattern: Pattern[str] | None = None
    if normalized.isascii() and any(char.isalnum() for char in normalized):
        pattern = re.compile(rf"(?<!{_WORD_CHAR}){re.escape(normalized)}(?!{_WORD_CHAR})")
    return normalized, pattern


def _contains_trigger(text: str, trigger: str) -> bool:
    normalized, pattern = _compiled_trigger(trigger)
    if not normalized:
        return False
    if normalized not in text:
        return False
    return pattern.search(text) is not None if pattern is not None else True


def _compiled_trigger_matches(text: str, normalized: str, pattern: Pattern[str] | None) -> bool:
    """Match a precompiled trigger without repeating normalization or cache lookup."""

    if not normalized or normalized not in text:
        return False
    return pattern.search(text) is not None if pattern is not None else True


def _score(regime: Regime, text: str, observable_text: str) -> int:
    score = 0
    for trigger in regime.triggers:
        normalized, pattern = _compiled_trigger(trigger)
        if _compiled_trigger_matches(text, normalized, pattern):
            score += 4 if " " in normalized or any(ord(char) > 127 for char in normalized) else 3
        if _compiled_trigger_matches(observable_text, normalized, pattern):
            score += 3
    return score


def _equilibrium_status(primary: Regime, text: str) -> str:
    if any(marker in text for marker in _NON_EQUILIBRIUM_MARKERS):
        return "non-equilibrium or mixed; forcing and observation time must be explicit"
    if any(marker in text for marker in _EQUILIBRIUM_MARKERS):
        return "equilibrium, subject to metastability and sampling checks"
    return primary.equilibrium_status


def _marker_hits(text: str, markers: tuple[str, ...]) -> list[str]:
    return list(dict.fromkeys(marker for marker in markers if marker in text))


_UNAVAILABLE_EVIDENCE_PREFIX = re.compile(
    r"\b(?:no|not(?!\s+only\b)|without|lack(?:s|ing)?|absence\s+of|planned|proposed|"
    r"scheduled|future|pending|never|failed\s+to|(?:did|does|do|is|was|were|are)n['\u2019]t|"
    r"intend(?:ed)?|plans?\s+(?:for|to)|"
    r"(?:will|shall)\s+(?:perform|conduct|run|execute|collect|obtain|undertake))"
    r"(?:\s+[a-z-]+){0,4}\s*$"
    r"|(?:尚未|还未|未|没有|无|缺乏|计划|拟|打算|预定|无法|不能)"
    r"(?:进行|开展|完成|实施|独立|相关|任何|能|能够|的|了|\s)*$"
)
_UNAVAILABLE_EVIDENCE_SUFFIX = re.compile(
    r"^\s*(?:(?:validation|data|results?|evidence)\s+){0,2}"
    r"(?:(?:is|are|was|were|has|have|had)(?:\s+been)?\s+)?"
    r"(?:not\s+(?:yet\s+)?(?:been\s+)?(?:available|present|complete(?:d)?|performed|conducted|executed|"
    r"measured|obtained|collected|validated)|absent|unavailable|missing|planned|pending|proposed|scheduled)\b"
    r"|^\s*(?:will|shall)\s+be\s+(?:performed|conducted|executed|measured|obtained|collected|validated)\b"
    r"|^\s*(?:数据|结果|证据)?(?:尚未|还未|未|没有|暂无|计划|拟)"
    r"(?:完成|进行|开展|实施|获得|收集|验证|执行)"
)


def _affirmed_evidence_hits(
    text: str, markers: tuple[str, ...], *, exclude_failed_validation: bool = False
) -> list[str]:
    """Screen explicit declarations, never authenticate scientific evidence.

    Keep each clause independent and require Latin word boundaries. Explicitly
    absent, negated, or planned work cannot satisfy an available-evidence gate.
    Ambiguous prose still requires human review; this is not a language model.
    """
    hits: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        # In evidence status, 'not yet' is one negation, not the contrast 'yet'.
        sentence = re.sub(r"\bnot\s+yet\b", "not", sentence, flags=re.IGNORECASE)
        for clause in split_clauses(sentence):
            if exclude_failed_validation and _FAILED_VALIDATION.search(clause.normalized):
                continue
            for marker in markers:
                normalized, compiled = _compiled_trigger(marker)
                if normalized not in clause.normalized:
                    continue
                pattern = compiled if compiled is not None else re.compile(re.escape(normalized))
                for match in pattern.finditer(clause.normalized):
                    prefix = clause.normalized[: match.start()]
                    suffix = clause.normalized[match.end() :]
                    if (
                        trigger_is_negated(clause.normalized, match.start())
                        or _UNAVAILABLE_EVIDENCE_PREFIX.search(prefix)
                        or _UNAVAILABLE_EVIDENCE_SUFFIX.search(suffix)
                    ):
                        continue
                    hits.append(marker)
                    break
    return list(dict.fromkeys(hits))


def _detect_evidence_level(value: str) -> tuple[int, str, list[str]]:
    text = f" {_normalize(value)} "
    rank = 0
    level = "E0-hypothesis-only"
    matched: list[str] = []
    for candidate_rank, candidate_level, markers in _EVIDENCE_LEVELS:
        hits = _affirmed_evidence_hits(text, markers)
        if hits:
            matched.extend(hits)
            if candidate_rank > rank:
                rank = candidate_rank
                level = candidate_level
    return rank, level, list(dict.fromkeys(matched))


def _evidence_maturity(evidence: list[str]) -> dict[str, Any]:
    rank = 0
    level = "E0-hypothesis-only"
    detected: list[str] = []
    inventory: list[dict[str, Any]] = []
    for item in evidence:
        item_rank, item_level, matched = _detect_evidence_level(item)
        evidence_id = hashlib.sha256(item.encode("utf-8")).hexdigest()[:12]
        inventory.append(
            {
                "evidence_id": f"EVI-{evidence_id}",
                "statement": item,
                "declared_rank": item_rank,
                "declared_level": item_level,
                "matched_markers": matched,
                "verification_status": "declared-unverified",
            }
        )
        if item_level not in detected:
            detected.append(item_level)
        if item_rank > rank:
            rank = item_rank
            level = item_level
    if not detected:
        detected = ["E0-hypothesis-only"]
    next_evidence = {
        0: [
            "document the governing hypothesis and at least one plausible competing mechanism",
            "collect a literature, analytical, computational, or experimental baseline",
        ],
        1: [
            "test the hypothesis with a reproducible computation or experiment",
            "define an independent observable that could refute the proposed mechanism",
        ],
        2: [
            "obtain independent experimental measurements under declared conditions",
            "validate model transfer across at least one hold-out condition",
        ],
        3: [
            "demonstrate transferability across samples, operators, or operating conditions",
            "seek pilot, field, or manufacturing validation when the decision is industrial",
        ],
        4: [
            "monitor drift, domain shift, and failure cases in the operating environment",
            "retain independent audit and change-control evidence",
        ],
    }
    return {
        "classification_basis": "clause-local, word-bounded lexical classification of affirmed user-declared evidence; this is not independent validation",
        "declared_only": True,
        "maturity_rank": rank,
        "maturity_level": level,
        "levels_detected": detected,
        "evidence_items": evidence,
        "evidence_inventory": inventory,
        "minimum_next_evidence": next_evidence[rank],
    }


def _claim_contract(text: str, evidence_rank: int) -> dict[str, Any]:
    causal = _marker_hits(text, _STRICT_CAUSAL_MARKERS)
    mechanistic = _marker_hits(text, _MECHANISTIC_MARKERS)
    predictive = _marker_hits(text, _PREDICTIVE_MARKERS)
    if causal:
        claim_type = "causal"
        triggers = causal
        minimum_rank = 3
        required_evidence = [
            "temporal ordering, intervention, natural experiment, or explicit counterfactual logic",
            "independent measurement and at least one competing-mechanism test",
        ]
    elif mechanistic:
        claim_type = "mechanistic"
        triggers = mechanistic
        minimum_rank = 2
        required_evidence = [
            "a reproducible model or experiment that exposes the proposed mechanism",
            "a discriminating observable that can reject a plausible alternative mechanism",
        ]
    elif predictive:
        claim_type = "predictive"
        triggers = predictive
        minimum_rank = 2
        required_evidence = [
            "hold-out or prospective validation under declared conditions",
            "calibrated uncertainty against the decision threshold",
        ]
    else:
        claim_type = "descriptive"
        triggers = []
        minimum_rank = 1
        required_evidence = [
            "a traceable literature, analytical, computational, or measurement baseline",
            "explicit units, conditions, and scope for the descriptive statement",
        ]
    if evidence_rank < minimum_rank:
        status = "insufficient"
    elif claim_type in {"causal", "mechanistic"}:
        status = "guarded"
    else:
        status = "baseline-met"
    return {
        "claim_type": claim_type,
        "triggers": triggers,
        "minimum_evidence_rank": minimum_rank,
        "observed_evidence_rank": evidence_rank,
        "status": status,
        "required_evidence": required_evidence,
        "language_boundary": "The contract limits admissible wording; it does not independently verify the declared evidence or establish the claim.",
    }


def _decision_readiness(
    *,
    observables: list[str],
    conditions: list[str],
    evidence_contract: dict[str, Any],
    claim_contract: dict[str, Any],
    integrity_gates: dict[str, Any],
    ladder: list[dict[str, Any]],
) -> dict[str, Any]:
    blocking_codes: list[str] = []
    review_codes: list[str] = []
    if not observables:
        blocking_codes.append("OBSERVABLE_MISSING")
    if evidence_contract["maturity_rank"] == 0:
        blocking_codes.append("EVIDENCE_BASELINE_MISSING")
    if claim_contract["status"] == "insufficient":
        blocking_codes.append("CLAIM_EVIDENCE_INSUFFICIENT")
    scale_status = integrity_gates["scale_jump"]["status"]
    if scale_status == "blocked":
        blocking_codes.append("SCALE_BRIDGE_MISSING")
    elif scale_status == "review-required":
        review_codes.append("SCALE_BRIDGE_REVIEW_REQUIRED")
    if not conditions:
        review_codes.append("OPERATING_CONDITIONS_UNSPECIFIED")
    if claim_contract["status"] == "guarded":
        review_codes.append("CLAIM_LANGUAGE_REVIEW_REQUIRED")
    if integrity_gates["causal_claim"]["status"] == "review-required":
        review_codes.append("CAUSAL_IDENTIFICATION_REVIEW_REQUIRED")
    quantity_status = integrity_gates["quantity_dimension"]["status"]
    if quantity_status == "blocked":
        blocking_codes.append("QUANTITY_DIMENSION_CONFLICT")
    elif quantity_status == "review-required":
        review_codes.append("QUANTITY_UNIT_REVIEW_REQUIRED")
    applicability_status = integrity_gates["applicability_extrapolation"]["status"]
    if applicability_status == "blocked":
        blocking_codes.append("EXTRAPOLATION_UNVALIDATED")
    elif applicability_status == "review-required":
        review_codes.append("APPLICABILITY_REVIEW_REQUIRED")
    if integrity_gates["evidence_conflict"]["status"] == "review-required":
        review_codes.append("EVIDENCE_CONFLICT_REVIEW_REQUIRED")
    identifiability_status = integrity_gates["identifiability"]["status"]
    if identifiability_status == "blocked":
        blocking_codes.append("IDENTIFIABILITY_BLOCKED")
    elif identifiability_status == "review-required":
        review_codes.append("IDENTIFIABILITY_REVIEW_REQUIRED")
    if blocking_codes:
        status = "blocked"
    elif review_codes:
        status = "review-required"
    else:
        status = "ready-for-human-review"
    next_best = list(
        dict.fromkeys(
            [
                *evidence_contract["minimum_next_evidence"],
                *claim_contract["required_evidence"],
                *[item for method in ladder[:2] for item in method["validation"][:1]],
                "compare at least one plausible competing mechanism before accepting the preferred explanation",
                *integrity_gates["quantity_dimension"]["required_checks"][:1],
                *integrity_gates["applicability_extrapolation"]["required_checks"][:1],
                *integrity_gates["evidence_conflict"]["required_checks"][:1],
                *integrity_gates["identifiability"]["required_checks"][:1],
            ]
        )
    )[:8]
    return {
        "status": status,
        "automatic_approval": False,
        "human_review_required": True,
        "blocking_codes": blocking_codes,
        "review_codes": list(dict.fromkeys(review_codes)),
        "next_best_evidence": next_best,
        "handoff_rule": "External execution planning may proceed only after blockers are closed, review items are addressed, and a qualified human approves a checksum-bound handoff.",
    }


def _causal_claim_gate(text: str, evidence_rank: int) -> dict[str, Any]:
    triggers = _marker_hits(text, _CAUSAL_MARKERS)
    if not triggers:
        status = "not-triggered"
    elif evidence_rank >= 3:
        status = "guarded"
    else:
        status = "review-required"
    return {
        "status": status,
        "triggers": triggers,
        "rule": "Causal language requires temporal or intervention logic, competing-mechanism tests, and evidence beyond correlation.",
        "required_checks": [
            "state the causal intervention, counterfactual, or temporal ordering",
            "compare at least one plausible competing mechanism",
            "separate correlation, prediction, mechanism consistency, and causal identification",
        ],
    }


def _scale_jump_gate(
    primary: Regime, secondary: list[tuple[Regime, int]], text: str, bridge_variables: list[str]
) -> dict[str, Any]:
    source_tier = _REGIME_SCALE_TIER.get(primary.slug, 0)
    target_tier = source_tier
    target_markers: list[str] = []
    for tier, markers in _SCALE_TARGET_MARKERS:
        hits = _marker_hits(text, markers)
        if hits:
            target_tier = max(target_tier, tier)
            target_markers.extend(hits)
    target_markers = list(dict.fromkeys(target_markers))
    tier_gap = max(0, target_tier - source_tier)
    has_explicit_bridge = bool(secondary and bridge_variables)
    if tier_gap >= 2 and not has_explicit_bridge:
        status = "blocked"
    elif tier_gap >= 2:
        status = "review-required"
    else:
        status = "pass"
    missing = (
        [
            "identify measurable bridge variables for every skipped scale",
            "validate each submodel at its native scale before parameter transfer",
            "propagate bridge uncertainty to the final decision observable",
        ]
        if tier_gap >= 2
        else []
    )
    return {
        "status": status,
        "source_regime": primary.slug,
        "source_tier": source_tier,
        "target_tier": target_tier,
        "tier_gap": tier_gap,
        "target_markers": target_markers,
        "bridge_variables": bridge_variables,
        "missing_bridge_requirements": missing,
    }


def _quantity_label(statement: str, start: int, end: int) -> str:
    label = _normalize(f"{statement[:start]} {statement[end:]}")
    label = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", label).strip()
    return label or "declared quantity"


def _quantity_dimension_gate(statements: list[str]) -> dict[str, Any]:
    parsed: list[dict[str, Any]] = []
    missing_units: list[str] = []
    groups: dict[str, list[dict[str, Any]]] = {}
    for statement in statements:
        occupied: list[tuple[int, int]] = []
        for match in _UNIT_TOKEN_RE.finditer(statement):
            unit_key = _normalize(match.group("unit")).replace(" ", "")
            normalized_unit, dimension = _UNIT_DIMENSIONS[unit_key]
            label = _quantity_label(statement, match.start(), match.end())
            if label == "declared quantity":
                label = f"declared {dimension} quantity"
            record = {
                "statement": statement,
                "label": label,
                "value": match.group("value"),
                "unit": match.group("unit"),
                "normalized_unit": normalized_unit,
                "dimension": dimension,
            }
            parsed.append(record)
            groups.setdefault(record["label"], []).append(record)
            occupied.append(match.span())
        for number in _NUMBER_RE.finditer(statement):
            if not any(start <= number.start() and number.end() <= end for start, end in occupied):
                missing_units.append(statement)
                break
    dimension_conflicts: list[str] = []
    unit_variations: list[str] = []
    for label, records in groups.items():
        dimensions = {record["dimension"] for record in records}
        units = {record["normalized_unit"] for record in records}
        if len(dimensions) > 1:
            dimension_conflicts.append(label)
        elif len(units) > 1:
            unit_variations.append(label)
    if dimension_conflicts:
        status = "blocked"
    elif missing_units or unit_variations:
        status = "review-required"
    else:
        status = "pass"
    return {
        "status": status,
        "parsed_quantities": parsed,
        "missing_unit_statements": list(dict.fromkeys(missing_units)),
        "dimension_conflicts": dimension_conflicts,
        "unit_variations": unit_variations,
        "rule": "Every decision-critical numerical quantity must carry an interpretable unit and preserve dimensional consistency across comparisons and scale bridges.",
        "required_checks": [
            "declare units for every decision-critical numerical input and observable",
            "convert compared quantities to compatible dimensions before inference",
            "record any unit conversion and tolerance in the evidence trail",
        ],
    }


def _applicability_gate(text: str, conditions: list[str], evidence: list[str]) -> dict[str, Any]:
    extrapolation_markers = _marker_hits(text, _EXTRAPOLATION_MARKERS)
    transfer_markers = list(
        dict.fromkeys(
            marker
            for item in evidence
            for marker in _affirmed_evidence_hits(
                item, _TRANSFER_VALIDATION_MARKERS, exclude_failed_validation=True
            )
        )
    )
    explicit = bool(extrapolation_markers)
    if explicit and not transfer_markers:
        status = "blocked"
    elif explicit or not conditions:
        status = "review-required"
    else:
        status = "pass"
    return {
        "status": status,
        "explicit_extrapolation": explicit,
        "extrapolation_markers": extrapolation_markers,
        "declared_domain": conditions or ["not specified"],
        "transfer_evidence_markers": transfer_markers,
        "rule": "Predictions outside the declared calibration and validation domain require independent transfer evidence and uncertainty inflation; in-domain accuracy cannot be assumed to transfer.",
        "required_checks": [
            "state the calibrated and independently validated operating domain",
            "identify every requested target condition outside that domain",
            "obtain independent transfer validation before industrial or safety-critical use",
            "report extrapolation uncertainty separately from in-domain uncertainty",
        ],
    }


def _evidence_conflict_gate(evidence: list[str]) -> dict[str, Any]:
    supporting_ids: list[str] = []
    challenging_ids: list[str] = []
    neutral_ids: list[str] = []
    for item in evidence:
        evidence_id = f"EVI-{hashlib.sha256(item.encode('utf-8')).hexdigest()[:12]}"
        normalized = _normalize(item)
        # A substring match turns "inconsistent with" and "不一致" into
        # simultaneous support and refutation. Evaluate each clause separately
        # so one item can still report genuinely mixed results.
        supports = bool(_affirmed_evidence_hits(normalized, _SUPPORT_MARKERS))
        challenges = bool(
            _affirmed_evidence_hits(normalized, _CHALLENGE_MARKERS)
            or _NEGATIVE_FINDING.search(normalized)
            or _FAILED_VALIDATION.search(normalized)
        )
        if challenges:
            challenging_ids.append(evidence_id)
        if supports:
            supporting_ids.append(evidence_id)
        if not supports and not challenges:
            neutral_ids.append(evidence_id)
    conflict = bool(supporting_ids and challenging_ids)
    status = "review-required" if challenging_ids else "pass"
    return {
        "status": status,
        "conflict_detected": conflict,
        "supporting_evidence_ids": supporting_ids,
        "challenging_evidence_ids": challenging_ids,
        "neutral_evidence_ids": neutral_ids,
        "rule": "Supporting, null, negative, and contradictory evidence must remain visible; evidence maturity cannot erase disagreement or failed replication.",
        "required_checks": [
            "reconcile differences in specimen, method, boundary condition, and uncertainty",
            "retain negative, null, and failed-replication results in the evidence record",
            "avoid pooling incompatible evidence until the source of disagreement is tested",
        ],
    }


def _identifiability_gate(
    text: str, observables: list[str], evidence: list[str], claim_type: str
) -> dict[str, Any]:
    warning_markers = _marker_hits(text, _IDENTIFIABILITY_WARNING_MARKERS)
    comparison_text = _normalize(" ".join([text, *evidence]))
    comparison_markers = _marker_hits(comparison_text, _DISCRIMINATION_MARKERS)
    if warning_markers or not observables:
        status = "blocked"
    elif claim_type in {"causal", "mechanistic"} and not comparison_markers:
        status = "review-required"
    else:
        status = "pass"
    return {
        "status": status,
        "warning_markers": warning_markers,
        "comparison_markers": comparison_markers,
        "discriminating_observables": observables,
        "minimum_alternatives": 1,
        "rule": "A mechanism or parameter set is decision-usable only when the declared observables can distinguish it from at least one plausible alternative under the stated uncertainty.",
        "required_checks": [
            "test at least one plausible alternative mechanism or model class",
            "evaluate structural and practical parameter identifiability",
            "use observables that change differently under competing explanations",
            "report equivalence classes when the available data cannot identify a unique mechanism",
        ],
    }


def _method_record(template: MethodTemplate, rank: int) -> dict[str, Any]:
    return {
        "rank": rank,
        "role": "minimum-sufficient" if rank == 1 else "escalation",
        "family": template.family,
        "representative_methods": list(template.methods),
        "target_observables": list(template.targets),
        "rationale": template.rationale,
        "assumptions": list(template.assumptions),
        "required_inputs": list(template.required_inputs),
        "validation": list(template.validation),
        "falsification": list(template.falsification),
        "uncertainty": list(template.uncertainty),
        "escalate_if": list(template.escalate_if),
    }


def advise_computation_strategy(
    question: str,
    observables: list[str] | tuple[str, ...] | None = None,
    conditions: list[str] | tuple[str, ...] | None = None,
    constraints: list[str] | tuple[str, ...] | None = None,
    available_evidence: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Return a deterministic, first-principles method strategy without executing a solver."""

    if not isinstance(question, str):
        raise TypeError("question must be a string")
    clean_question = " ".join(question.split())
    if len(clean_question) < 3:
        raise ValidationError("question must contain at least three characters")
    if len(clean_question) > MAX_QUESTION_CHARS:
        raise ValidationError(f"question exceeds {MAX_QUESTION_CHARS} characters")
    clean_observables = _clean_items(observables, field="observables")
    clean_conditions = _clean_items(conditions, field="conditions")
    clean_constraints = _clean_items(constraints, field="constraints")
    clean_evidence = _clean_items(available_evidence, field="available_evidence")
    normalized_observables = _normalize(" ".join(clean_observables))
    combined = _normalize(
        " ".join([clean_question, *clean_observables, *clean_conditions, *clean_constraints])
    )

    scored = sorted(
        ((regime, _score(regime, combined, normalized_observables)) for regime in REGIMES),
        key=lambda item: (-item[1], item[0].slug),
    )
    positive = [(regime, score) for regime, score in scored if score > 0]
    if not positive:
        primary = next(regime for regime in REGIMES if regime.slug == "multiscale-general")
        primary_score = 1
        secondary: list[tuple[Regime, int]] = []
    else:
        primary, primary_score = positive[0]
        secondary = [
            (regime, score) for regime, score in positive[1:] if score >= max(3, int(primary_score * 0.5))
        ][:2]

    selected = [(primary, primary_score), *secondary]
    selected_slugs = [regime.slug for regime, _ in selected]
    ambiguous = primary.slug == "multiscale-general" or not clean_observables
    if len(positive) > 1 and positive[0][1] == positive[1][1]:
        ambiguous = True

    frame = {
        "degrees_of_freedom": list(primary.degrees_of_freedom),
        "governing_principles": list(primary.governing_principles),
        "conserved_quantities": list(primary.conserved_quantities),
        "symmetries_and_constraints": list(primary.symmetries_and_constraints),
        "state_variables": list(primary.state_variables),
        "thermodynamic_potential": list(primary.thermodynamic_potential),
        "statistical_ensemble": list(primary.ensemble),
        "equilibrium_status": _equilibrium_status(primary, combined),
        "length_scales": list(primary.length_scales),
        "time_scales": list(primary.time_scales),
        "dimensionless_or_scale_tests": list(primary.scale_tests),
        "reduction_assumptions": list(primary.reduction_assumptions),
    }

    ladder = [_method_record(template, rank) for rank, template in enumerate(primary.methods, 1)]
    intrinsically_multiscale = primary.slug in {
        "charge-transport-dielectric",
        "soft-matter-polymer",
        "process-kinetics-population",
        "multiscale-general",
    }
    bridge_variables: list[str] = (
        list(dict.fromkeys([*primary.state_variables[:4], *clean_observables]))
        if intrinsically_multiscale
        else []
    )
    if secondary:
        bridge_variables = list(
            dict.fromkeys(
                [*primary.state_variables[:3], *secondary[0][0].state_variables[:3], *clean_observables]
            )
        )
        ladder.append(
            {
                "rank": len(ladder) + 1,
                "role": "cross-regime-bridge",
                "family": f"bridge {primary.slug} with {secondary[0][0].slug}",
                "representative_methods": [
                    "sequential parameter passing with validation at each scale",
                    "joint inference only when bridge variables are identifiable",
                ],
                "target_observables": clean_observables or ["declared decision observable"],
                "rationale": "The question activates more than one physical regime; coupling must use measurable bridge variables and propagate uncertainty.",
                "assumptions": ["each submodel is independently valid in its regime"],
                "required_inputs": [
                    "scale-specific inputs",
                    "bridge-variable definitions",
                    "cross-scale validation data",
                ],
                "validation": [
                    "closure tests",
                    "uncertainty propagation",
                    "independent cross-regime observables",
                ],
                "falsification": [
                    "coupled result depends on an unvalidated or non-identifiable bridge variable"
                ],
                "uncertainty": ["model discrepancy at each scale", "bridge-variable covariance"],
                "escalate_if": ["scale separation fails or concurrent coupling is demonstrably required"],
            }
        )

    request = {
        "question": clean_question,
        "observables": clean_observables,
        "conditions": clean_conditions,
        "constraints": clean_constraints,
        "available_evidence": clean_evidence,
    }
    digest = hashlib.sha256(canonical_json(request).encode("utf-8")).hexdigest()[:16]
    selected_scores = {regime.slug: score for regime, score in selected}
    clarification = (
        ["Define the decision-critical observable, unit, acceptable error, and comparison baseline."]
        if ambiguous
        else []
    )
    if not clean_conditions:
        clarification.append(
            "Specify temperature, pressure, composition, geometry, forcing, and observation time where relevant."
        )
    if not clean_evidence:
        clarification.append(
            "Identify existing measurements or literature that can calibrate and falsify the proposed models."
        )

    strategy_id = f"FPS-{digest}"
    evidence_contract = _evidence_maturity(clean_evidence)
    claim_contract = _claim_contract(combined, evidence_contract["maturity_rank"])
    quantity_dimension_contract = _quantity_dimension_gate(
        [clean_question, *clean_observables, *clean_conditions]
    )
    applicability_contract = _applicability_gate(combined, clean_conditions, clean_evidence)
    evidence_conflict_contract = _evidence_conflict_gate(clean_evidence)
    identifiability_contract = _identifiability_gate(
        combined, clean_observables, clean_evidence, claim_contract["claim_type"]
    )
    integrity_gates = {
        "causal_claim": _causal_claim_gate(combined, evidence_contract["maturity_rank"]),
        "scale_jump": _scale_jump_gate(primary, secondary, combined, bridge_variables),
        "quantity_dimension": quantity_dimension_contract,
        "applicability_extrapolation": applicability_contract,
        "evidence_conflict": evidence_conflict_contract,
        "identifiability": identifiability_contract,
        "mechanism_competition": {
            "status": "required",
            "rule": "A preferred mechanism must be tested against at least one plausible alternative.",
            "minimum_alternatives": 1,
        },
    }
    decision_readiness = _decision_readiness(
        observables=clean_observables,
        conditions=clean_conditions,
        evidence_contract=evidence_contract,
        claim_contract=claim_contract,
        integrity_gates=integrity_gates,
        ladder=ladder,
    )
    scientific_passport = {
        "passport_version": "1.2",
        "strategy_id": strategy_id,
        "model_contract": {
            "state_variables": list(primary.state_variables),
            "governing_principles": list(primary.governing_principles),
            "assumptions": list(
                dict.fromkeys([*primary.reduction_assumptions, *primary.methods[0].assumptions])
            ),
            "applicability_domain": clean_conditions
            or ["not specified; clarification and qualified review required"],
            "failure_conditions": list(
                dict.fromkeys([item for method in ladder[:2] for item in method["falsification"][:2]])
            ),
        },
        "bridge_contract": {
            "required": bool(secondary) or intrinsically_multiscale,
            "source_regimes": selected_slugs,
            "bridge_variables": bridge_variables,
            "acceptance_tests": [
                "bridge variables are measurable or independently inferable",
                "each scale-specific model is validated before coupling",
                "uncertainty is propagated across every scale bridge",
            ],
        },
        "evidence_contract": evidence_contract,
        "claim_contract": claim_contract,
        "quantity_dimension_contract": quantity_dimension_contract,
        "applicability_contract": applicability_contract,
        "evidence_conflict_contract": evidence_conflict_contract,
        "identifiability_contract": identifiability_contract,
        "uncertainty_contract": {
            "categories": [
                "parameter",
                "numerical",
                "sampling",
                "boundary-condition",
                "measurement",
                "model-form",
                "scale-transfer",
            ],
            "propagation_target": clean_observables or ["declared decision observable"],
            "acceptance_rule": "Report uncertainty against the decision threshold and declare extrapolation outside the calibration and validation domain.",
        },
    }

    return {
        "schema_version": "1.3",
        "strategy_id": strategy_id,
        "status": "advisory-only",
        "question": clean_question,
        "observables": clean_observables,
        "conditions": clean_conditions,
        "constraints": clean_constraints,
        "available_evidence": clean_evidence,
        "classification": {
            "primary_regime": primary.slug,
            "primary_name_zh": primary.name_zh,
            "primary_name_en": primary.name_en,
            "selected_regimes": selected_slugs,
            "scores": selected_scores,
            "clarification_required": ambiguous,
            "clarification_questions": clarification,
        },
        "first_principles_frame": frame,
        "method_ladder": ladder,
        "cross_scale_plan": {
            "required": bool(secondary) or intrinsically_multiscale,
            "secondary_regimes": [regime.slug for regime, _ in secondary],
            "bridge_variables": bridge_variables,
            "coupling_rule": "Prefer sequential, uncertainty-aware coupling; use concurrent coupling only when scale separation fails and validation data exist.",
        },
        "scientific_passport": scientific_passport,
        "integrity_gates": integrity_gates,
        "decision_readiness": decision_readiness,
        "validation_plan": list(
            dict.fromkeys(
                [
                    "test conservation laws, symmetries, units, and limiting cases",
                    "demonstrate numerical and model convergence appropriate to the method",
                    "validate against independent experiment, benchmark, or higher/lower-fidelity model",
                    "compare at least one plausible competing mechanism",
                    *[item for method in ladder[:2] for item in method["validation"][:2]],
                ]
            )
        ),
        "uncertainty_plan": list(
            dict.fromkeys(
                [
                    "separate parameter, numerical, sampling, boundary-condition, and model-form uncertainty",
                    "propagate uncertainty to the declared observable and decision threshold",
                    "report extrapolation beyond the calibration and validation domain",
                    *[item for method in ladder[:2] for item in method["uncertainty"][:2]],
                ]
            )
        ),
        "decision_rules": [
            "start with the lowest-fidelity method that can predict the declared observable and be falsified",
            "escalate resolution only when a failed validation identifies a missing degree of freedom or scale",
            "do not treat agreement with one dataset as mechanism proof",
            "retain negative, null, and contradictory results in the evidence record",
            "do not convert a planned strategy into a completed, checked, validated, or accepted result without execution evidence",
        ],
        "human_review": [
            "qualified domain review of governing physics, assumptions, and method hierarchy before external execution",
            "approval of computational cost, data egress, software licence, safety, and acceptance criteria where applicable",
        ],
        "execution_boundary": {
            "solver_executed": False,
            "external_execution_required": True,
            "statement": "TsaoSciResearcher generated an advisory strategy only; no DFT, MD, FEM, CFD, process simulation, or other solver was run.",
            "next_step": "Convert an approved strategy into a checksum-bound external handoff, then review returned receipts and results separately.",
        },
    }


__all__ = ["REGIMES", "advise_computation_strategy"]
