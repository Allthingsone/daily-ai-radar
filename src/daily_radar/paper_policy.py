"""Shared schema and display labels for the current paper-screening policy."""

PAPER_FLAGS = (
    "is_vla",
    "is_world_action_model",
    "is_generalization_research",
    "is_robustness_research",
    "is_representation_research",
    "is_failure_data_learning",
    "is_data_efficient",
    "is_control_learning_research",
    "has_transferable_contribution",
    "is_credit_assignment_research",
    "is_targeted_benchmark",
    "is_substantive_contribution",
)

PAPER_REFERENCE_TOPIC_FLAGS = (
    "is_failure_data_learning",
    "is_representation_research",
    "is_credit_assignment_research",
    "is_data_efficient",
    "is_targeted_benchmark",
)

PAPER_DIMENSION_LABELS = {
    "vla_wam_relevance": "VLA/WAM 相关性",
    "transfer_relevance": "方法借鉴价值",
    "generalization_relevance": "泛化研究相关性",
    "robustness_relevance": "鲁棒性研究相关性",
    "representation_relevance": "表征研究相关性",
    "failure_learning_relevance": "失败经验学习相关性",
    "data_efficiency_relevance": "数据效率相关性",
    "method_novelty": "方法新颖性",
    "evidence_quality": "证据质量",
    "reproducibility": "可复现性",
}

PAPER_CATEGORY_LABELS = {
    "vla-generalization-robustness": "VLA 泛化与鲁棒性",
    "wam-generalization-robustness": "WAM 泛化与鲁棒性",
    "method-reference": "方法参考",
    "other": "其他论文（不入选）",
}

PAPER_HEADING = "VLA/WAM 泛化与鲁棒性及方法参考论文"
