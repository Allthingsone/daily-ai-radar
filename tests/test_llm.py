import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from daily_radar.config import LLMSettings
from daily_radar.db import Database
from daily_radar.llm import (
    DeepSeekScreener,
    LLMBudgetExceeded,
    LLMResponseError,
    estimate_deepseek_cost,
)
from daily_radar.models import RadarItem
from daily_radar.paper_policy import PAPER_FLAGS, PAPER_DIMENSION_LABELS


ROOT = Path(__file__).resolve().parents[1]


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return json.dumps(self.payload, ensure_ascii=False).encode("utf-8")


def make_item(kind="news"):
    return RadarItem(
        kind=kind,
        title=(
            "Lab releases a new multimodal reasoning model"
            if kind == "news"
            else "Action Representations for Vision-Language-Action Models"
        ),
        summary=(
            "The model weights and benchmark results are now available."
            if kind == "news"
            else "We study learned action representations in a VLA policy for generalization to unseen objects and robust manipulation."
        ),
        url="https://example.com/item",
        canonical_url="https://example.com/item",
        source_id="official",
        source_name="Official Lab",
        source_tier=1,
        source_type="official" if kind == "news" else "paper-api",
        source_focus=1.0,
        published_at=datetime(2026, 8, 29, tzinfo=timezone.utc),
        metadata={"provenance": {"status": "verified-primary"}},
    )


def llm_settings(**overrides):
    values = {
        "api_key": "secret-for-test",
        "max_retries": 0,
        # Existing fixture suites exercise the legacy two-stage path; the
        # enabled production scope gate is covered by test_scope_gate.py.
        "paper_scope_gate_enabled": False,
        "system_prompt_path": ROOT / "prompts" / "system.md",
        "news_prompt_path": ROOT / "prompts" / "news_screening.md",
        "paper_prompt_path": ROOT / "prompts" / "paper_screening.md",
    }
    values.update(overrides)
    return LLMSettings(**values)


def news_decision(category, **overrides):
    value = {
        "selected": True,
        "is_ai": True,
        "is_major_foundation_model": False,
        "is_significant_product_tool_or_hardware": False,
        "is_autonomous_driving_dataset_or_benchmark": False,
        "is_important_research_result": False,
        "is_community_trending": False,
        "has_verifiable_heat_signal": False,
        "importance_score": 80,
        "confidence": 0.9,
        "category": category,
        "summary_zh": "社区正在讨论一项具有技术价值的 AI 议题。",
        "why_important": "互动指标达到配置门槛。",
        "evidence": ["multimodal reasoning model"],
        "tags": [],
        "dimension_scores": {
            "semantic_relevance": 90,
            "novelty": 70,
            "impact": 80,
            "community_heat": 85,
            "evidence_quality": 75,
        },
    }
    value.update(overrides)
    return value


def paper_decision(**overrides):
    value = {
        "selected": True,
        **dict.fromkeys(PAPER_FLAGS, False),
        "is_vla": True,
        "is_generalization_research": True,
        "is_representation_research": True,
        "is_substantive_contribution": True,
        "importance_score": 85,
        "confidence": 0.9,
        "category": "vla-generalization-robustness",
        "summary_zh": "研究提升 VLA 泛化能力的动作表征。",
        "why_important": "通过实验分析动作表征对新物体泛化的影响。",
        "transfer_note": "",
        "evidence": ["learned action representations"],
        "tags": [],
        "dimension_scores": {
            **dict.fromkeys(PAPER_DIMENSION_LABELS, 0),
            "vla_wam_relevance": 90,
            "generalization_relevance": 90,
            "representation_relevance": 90,
            "method_novelty": 80,
            "evidence_quality": 80,
            "reproducibility": 60,
        },
    }
    value.update(overrides)
    return value


def method_reference_decision(**overrides):
    value = paper_decision(
        **dict.fromkeys(PAPER_FLAGS, False),
        category="method-reference",
        summary_zh="用成败差异选择机器人模仿学习的训练片段。",
        why_important="提供可复用的失败样本选择机制。",
        transfer_note="借鉴成败差异选择失败片段；对 VLA 泛化的作用仍需验证。",
        dimension_scores={**dict.fromkeys(PAPER_DIMENSION_LABELS, 0), "transfer_relevance": 90},
    )
    value.update(
        is_control_learning_research=True,
        has_transferable_contribution=True,
        is_failure_data_learning=True,
        is_substantive_contribution=True,
    )
    value.update(overrides)
    return value


class DeepSeekScreenerTests(unittest.TestCase):
    def test_direct_paper_routes_require_vla_or_wam_and_generalization_or_robustness(self):
        cases = [
            ("VLA generalization", {}, True),
            ("WAM generalization without language", {
                "is_vla": False, "is_world_action_model": True, "category": "wam-generalization-robustness",
            }, True),
            ("VLA robustness without a generalization claim", {
                "is_generalization_research": False, "is_robustness_research": True,
            }, True),
            ("representation, failure data and few-shot are preferences, not gates", {
                "is_representation_research": False, "is_failure_data_learning": False,
                "is_data_efficient": False,
            }, True),
            ("VLA representation alone is insufficient", {"is_generalization_research": False}, False),
            ("WAM representation alone is insufficient", {
                "is_vla": False, "is_world_action_model": True,
                "is_generalization_research": False, "category": "wam-generalization-robustness",
            }, False),
            ("failure data cannot replace the main research direction", {
                "is_generalization_research": False, "is_failure_data_learning": True, "is_data_efficient": True,
            }, False),
            ("generic representation without VLA or WAM", {"is_vla": False}, False),
            ("WAM flags cannot bypass the VLA category", {"is_vla": False, "is_world_action_model": True}, False),
            ("VLA flags cannot bypass the WAM category", {"category": "wam-generalization-robustness"}, False),
            ("old driving or VLN flags cannot bypass the new gate", {
                "is_vla": False, "is_mllm_vla": True, "is_autonomous_driving": True,
                "is_vln": True, "is_indoor_navigation": True,
            }, False),
            ("incidental generalization mention", {"is_substantive_contribution": False}, False),
            ("other category cannot borrow a valid VLA route", {"category": "other"}, False),
            ("model rejection remains rejected", {"selected": False}, False),
        ]
        for label, flags, expected in cases:
            with self.subTest(label=label):
                decision = DeepSeekScreener._normalize_decision(
                    paper_decision(**flags), "paper"
                )
                self.assertEqual(decision["selected"], expected)

    def test_method_references_accept_each_topic_without_vla_wam_or_ood_experiments(self):
        for topic in (
            "is_failure_data_learning", "is_representation_research",
            "is_credit_assignment_research", "is_data_efficient", "is_targeted_benchmark",
        ):
            with self.subTest(topic=topic):
                raw = method_reference_decision(is_failure_data_learning=False)
                raw[topic] = True
                decision = DeepSeekScreener._normalize_decision(raw, "paper")
                self.assertTrue(decision["selected"])
                self.assertEqual(decision["transfer_note"], raw["transfer_note"])
                for flag in ("is_vla", "is_world_action_model", "is_generalization_research", "is_robustness_research"):
                    self.assertFalse(decision["flags"][flag])
                self.assertEqual(decision["dimensions"]["vla_wam_relevance"], 0)

    def test_method_reference_requires_control_context_specific_utility_and_topic(self):
        cases = [
            ("generic representation outside control", {"is_control_learning_research": False}),
            ("vague sample efficiency claim", {"has_transferable_contribution": False, "is_data_efficient": True}),
            ("ordinary manipulation benchmark", {"is_failure_data_learning": False, "is_benchmark": True}),
            ("incidental mechanism mention", {"is_substantive_contribution": False}),
            ("model rejects item", {"selected": False}),
            ("other category", {"category": "other"}),
            ("reference flags cannot bypass the VLA route", {"category": "vla-generalization-robustness"}),
        ]
        for label, overrides in cases:
            with self.subTest(label=label):
                decision = DeepSeekScreener._normalize_decision(method_reference_decision(**overrides), "paper")
                self.assertFalse(decision["selected"])

    def test_selected_method_reference_requires_a_concrete_transfer_note(self):
        for invalid in (None, "", " \n ", 42, True):
            with self.subTest(invalid=invalid):
                raw = method_reference_decision(transfer_note=invalid)
                if invalid is None:
                    raw.pop("transfer_note")
                with self.assertRaisesRegex(LLMResponseError, "transfer_note"):
                    DeepSeekScreener._normalize_decision(raw, "paper")
        rejected = method_reference_decision(selected=False, transfer_note="")
        self.assertFalse(DeepSeekScreener._normalize_decision(rejected, "paper")["selected"])
        # A VLA paper without generalization experiments can still be a reference
        # if it supplies a concrete control-learning mechanism.
        self.assertTrue(DeepSeekScreener._normalize_decision(
            method_reference_decision(is_vla=True), "paper"
        )["selected"])

    def test_old_independent_routes_cannot_bypass_the_narrowed_scope(self):
        for legacy_flag in ("is_embedding_model", "is_model_release", "is_robot_manipulation", "is_benchmark"):
            raw = paper_decision(
                is_vla=False, **{legacy_flag: True, "is_significant_contribution": True},
            )
            with self.subTest(legacy_flag=legacy_flag):
                self.assertFalse(DeepSeekScreener._normalize_decision(raw, "paper")["selected"])

    def test_legacy_paper_categories_are_not_current_routes(self):
        for category in ("vla-policy", "vision-language-navigation", "world-model", "benchmark-dataset", "vla-representation", "wam-representation", "embedding-model", "manipulation-benchmark"):
            with self.subTest(category=category), self.assertRaisesRegex(LLMResponseError, "unsupported paper category"):
                DeepSeekScreener._normalize_decision(paper_decision(category=category), "paper")

    def test_paper_fields_require_json_booleans(self):
        for field in PAPER_FLAGS:
            for invalid in (None, "true", 1):
                with self.subTest(field=field, invalid=invalid):
                    raw = paper_decision()
                    if invalid is None:
                        raw.pop(field)
                    else:
                        raw[field] = invalid
                    with self.assertRaisesRegex(LLMResponseError, field):
                        DeepSeekScreener._normalize_decision(raw, "paper")

    def test_paper_scores_are_required_and_bounded(self):
        for field in PAPER_DIMENSION_LABELS:
            for invalid in (None, -1, 101, True):
                with self.subTest(field=field, invalid=invalid):
                    raw = paper_decision()
                    if invalid is None:
                        raw["dimension_scores"].pop(field)
                    else:
                        raw["dimension_scores"][field] = invalid
                    with self.assertRaises(LLMResponseError):
                        DeepSeekScreener._normalize_decision(raw, "paper")

    def test_news_routes_enforce_the_user_specific_hard_gates(self):
        routine_model = DeepSeekScreener._normalize_decision(
            news_decision("model-release"), "news"
        )
        unrelated_dataset = DeepSeekScreener._normalize_decision(
            news_decision("dataset-benchmark"), "news"
        )
        unheated_research = DeepSeekScreener._normalize_decision(
            news_decision(
                "research-result",
                is_important_research_result=True,
                has_verifiable_heat_signal=True,
            ),
            "news",
            verified_heat_signal=False,
        )

        self.assertFalse(routine_model["selected"])
        self.assertFalse(unrelated_dataset["selected"])
        self.assertFalse(unheated_research["selected"])
        self.assertFalse(
            unheated_research["flags"]["has_verifiable_heat_signal"]
        )

    def test_community_route_requires_collector_verified_heat(self):
        accepted = DeepSeekScreener._normalize_decision(
            news_decision(
                "community-trending",
                is_community_trending=True,
                has_verifiable_heat_signal=True,
            ),
            "news",
            verified_heat_signal=True,
        )
        self.assertTrue(accepted["selected"])

    def test_community_source_cannot_become_release_proof(self):
        rejected = DeepSeekScreener._normalize_decision(
            news_decision(
                "model-release",
                is_major_foundation_model=True,
                has_verifiable_heat_signal=True,
            ),
            "news",
            verified_heat_signal=True,
            community_source=True,
        )
        self.assertFalse(rejected["selected"])

    def test_domestic_publishers_and_community_use_the_existing_news_gates(self):
        # Run actual screened decisions on domestic-source candidates: source
        # reputation cannot bypass the category gates or fabricate article heat.
        cases = [
            ("量子位", "media", "model-release", {"is_major_foundation_model": True}, False, True),
            ("量子位", "media", "model-release", {}, False, False),
            ("新智元", "media", "dataset-benchmark", {}, False, False),
            ("新智元", "media", "research-result", {
                "is_important_research_result": True, "has_verifiable_heat_signal": True,
            }, False, False),
            ("掘金", "community", "model-release", {"is_major_foundation_model": True}, True, False),
            ("掘金", "community", "community-trending", {
                "is_community_trending": True, "has_verifiable_heat_signal": True,
            }, True, True),
            ("掘金", "community", "community-trending", {
                "is_community_trending": True, "has_verifiable_heat_signal": True,
            }, False, False),
        ]
        items, decisions = [], []
        for index, (name, source_type, category, flags, heat, selected) in enumerate(cases):
            item = make_item()
            item.source_name, item.source_type = name, source_type
            item.source_tier = 3 if source_type == "community" else 2
            item.url = item.canonical_url = f"https://example.com/domestic/{index}"
            if source_type == "community":
                item.metadata["community_signals"] = [{
                    "platform": "掘金", "points": 400 if heat else 1,
                    "comments": 0, "qualified": heat,
                }]
            items.append(item)
            decisions.append(news_decision(category, id=f"n001-{index:03d}", **flags))

        captured = []
        def opener(request, timeout):
            captured.append(json.loads(request.data))
            return FakeResponse({
                "choices": [{"finish_reason": "stop", "message": {
                    "content": json.dumps({"items": decisions}),
                }}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 100, "total_tokens": 200},
            })

        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "test.db")
            database.initialize()
            screener = DeepSeekScreener(llm_settings(), database, "Asia/Shanghai", opener=opener)
            screened = screener.screen(items, "news")
        self.assertEqual([i.metadata["llm_screening"]["selected"] for i in screened],
                         [case[-1] for case in cases])
        self.assertEqual(len(captured), 1)
        prompt = captured[0]["messages"][1]["content"]
        for name in ("量子位", "新智元", "掘金"):
            self.assertIn(name, prompt)
        self.assertIn("仅限自动驾驶", prompt)

    def test_rejects_model_evidence_not_present_in_source_text(self):
        with self.assertRaises(LLMResponseError):
            DeepSeekScreener._validate_evidence(
                [make_item()],
                [{"selected": True, "evidence": ["a result never supplied"]}],
            )

    def test_uses_v4_pro_thinking_max_and_records_usage(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            database.initialize()
            captured = {}
            decision = {
                "items": [
                    {
                        "id": "n001-000",
                        "selected": True,
                        "is_ai": True,
                        "is_major_foundation_model": True,
                        "is_significant_product_tool_or_hardware": False,
                        "is_autonomous_driving_dataset_or_benchmark": False,
                        "is_important_research_result": False,
                        "is_community_trending": False,
                        "has_verifiable_heat_signal": False,
                        "importance_score": 91,
                        "confidence": 0.95,
                        "category": "model-release",
                        "summary_zh": "一个新的多模态推理模型已正式发布。",
                        "why_important": "权重与评测结果同时开放。",
                        "evidence": [
                            "model weights and benchmark results are now available"
                        ],
                        "tags": ["multimodal", "open-weights"],
                        "dimension_scores": {
                            "semantic_relevance": 98,
                            "novelty": 90,
                            "impact": 88,
                            "community_heat": 0,
                            "evidence_quality": 85,
                        },
                    }
                ]
            }
            response = {
                "id": "response-test",
                "model": "deepseek-v4-pro",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(decision)},
                    }
                ],
                "usage": {
                    "prompt_tokens": 1000,
                    "completion_tokens": 500,
                    "prompt_cache_hit_tokens": 400,
                    "prompt_cache_miss_tokens": 600,
                    "total_tokens": 1500,
                    "completion_tokens_details": {"reasoning_tokens": 300},
                },
            }

            def opener(request, timeout):
                captured["url"] = request.full_url
                captured["timeout"] = timeout
                captured["body"] = json.loads(request.data.decode("utf-8"))
                return FakeResponse(response)

            clock = lambda: datetime(2026, 8, 29, 0, 37, tzinfo=timezone.utc)
            screener = DeepSeekScreener(
                llm_settings(), database, "Asia/Shanghai", opener=opener, clock=clock
            )
            item = make_item()
            screened = screener.screen([item], "news")

            self.assertEqual(screened, [item])
            self.assertTrue(item.metadata["llm_screening"]["selected"])
            self.assertEqual(item.metadata["llm_screening"]["reasoning_effort"], "max")
            self.assertEqual(len(item.metadata["llm_screening"]["prompt_sha256"]), 64)
            self.assertEqual(item.score, 91)
            self.assertEqual(captured["url"], "https://api.deepseek.com/chat/completions")
            self.assertEqual(captured["body"]["model"], "deepseek-v4-pro")
            self.assertEqual(captured["body"]["thinking"], {"type": "enabled"})
            self.assertEqual(captured["body"]["reasoning_effort"], "max")
            self.assertEqual(captured["body"]["max_tokens"], 32768)
            self.assertEqual(
                captured["body"]["response_format"], {"type": "json_object"}
            )
            self.assertNotIn("temperature", captured["body"])

            usage = database.llm_usage_summary("2026-08-29")
            self.assertEqual(usage["total_tokens"], 1500)
            self.assertEqual(usage["reasoning_tokens"], 300)
            self.assertGreater(usage["estimated_cost_usd"], 0)

    def test_length_truncation_splits_batch_without_identical_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            database.initialize()
            calls = []

            def payload(finish_reason, identifier=""):
                content = ""
                if finish_reason == "stop":
                    content = json.dumps(
                        {
                            "items": [
                                {
                                    "id": identifier,
                                    "selected": False,
                                    "is_ai": True,
                                    "is_major_foundation_model": False,
                                    "is_significant_product_tool_or_hardware": False,
                                    "is_autonomous_driving_dataset_or_benchmark": False,
                                    "is_important_research_result": False,
                                    "is_community_trending": False,
                                    "has_verifiable_heat_signal": False,
                                    "importance_score": 20,
                                    "confidence": 0.9,
                                    "category": "not-relevant",
                                    "summary_zh": "",
                                    "why_important": "",
                                    "evidence": [],
                                    "tags": [],
                                    "dimension_scores": {
                                        "semantic_relevance": 40,
                                        "novelty": 10,
                                        "impact": 10,
                                        "community_heat": 0,
                                        "evidence_quality": 50,
                                    },
                                }
                            ]
                        }
                    )
                return {
                    "id": f"response-{len(calls)}",
                    "model": "deepseek-v4-pro",
                    "choices": [
                        {
                            "finish_reason": finish_reason,
                            "message": {"content": content},
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 100,
                        "completion_tokens": 100,
                        "total_tokens": 200,
                    },
                }

            responses = [
                payload("length"),
                payload("stop", "n001a-000"),
                payload("stop", "n001b-000"),
            ]

            def opener(request, timeout):
                calls.append(json.loads(request.data.decode("utf-8")))
                return FakeResponse(responses[len(calls) - 1])

            screener = DeepSeekScreener(
                llm_settings(max_retries=1),
                database,
                "Asia/Shanghai",
                opener=opener,
                clock=lambda: datetime(2026, 8, 29, tzinfo=timezone.utc),
            )
            first, second = make_item(), make_item()
            second.canonical_url += "-second"
            screened = screener.screen([first, second], "news")

            self.assertEqual(len(screened), 2)
            self.assertEqual(len(calls), 3)
            self.assertIn("n001a-000", calls[1]["messages"][1]["content"])
            self.assertIn("n001b-000", calls[2]["messages"][1]["content"])
            usage = database.llm_usage_summary("2026-08-29")
            self.assertEqual(usage["total_tokens"], 600)
            self.assertEqual(usage["failed_calls"], 1)
            self.assertEqual(usage["successful_calls"], 2)

    def test_paper_cannot_pass_when_contribution_is_not_substantive(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            database.initialize()
            decision = {
                "items": [
                    paper_decision(id="p001-000", is_substantive_contribution=False, evidence=[])
                ]
            }
            payload = {
                "id": "response-paper",
                "model": "deepseek-v4-pro",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(decision)},
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 100, "total_tokens": 200},
            }
            screener = DeepSeekScreener(
                llm_settings(),
                database,
                "Asia/Shanghai",
                opener=lambda request, timeout: FakeResponse(payload),
                clock=lambda: datetime(2026, 8, 29, tzinfo=timezone.utc),
            )
            item = make_item("paper")
            screener.screen([item], "paper")
            self.assertFalse(item.metadata["llm_screening"]["selected"])

    def test_all_daily_papers_get_compact_triage_before_strict_screening(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            database.initialize()
            calls = []
            triage = {
                "items": [
                    {"id": "t001-000", "candidate": True, "confidence": 0.72},
                    {"id": "t001-001", "candidate": False, "confidence": 0.98},
                ]
            }
            final = {
                "items": [
                    paper_decision(id="p001-000")
                ]
            }

            def response(content, index):
                return FakeResponse(
                    {
                        "id": f"response-{index}",
                        "model": "deepseek-v4-pro",
                        "choices": [
                            {
                                "finish_reason": "stop",
                                "message": {"content": json.dumps(content)},
                            }
                        ],
                        "usage": {
                            "prompt_tokens": 100,
                            "completion_tokens": 50,
                            "total_tokens": 150,
                        },
                    }
                )

            full_triage = {"items": [{"id": "tfull001-000", "candidate": True, "confidence": 0.9}]}
            responses = [response(triage, 1), response(full_triage, 2), response(final, 3)]

            def opener(request, timeout):
                calls.append(json.loads(request.data.decode("utf-8")))
                return responses[len(calls) - 1]

            screener = DeepSeekScreener(
                llm_settings(
                    paper_triage_batch_size=10,
                    paper_triage_abstract_chars=80,
                ),
                database,
                "Asia/Shanghai",
                opener=opener,
                clock=lambda: datetime(2026, 8, 29, tzinfo=timezone.utc),
            )
            relevant = make_item("paper")
            unrelated = make_item("paper")
            unrelated.title = "A theorem about prime numbers"
            unrelated.summary = "We prove a result in analytic number theory."

            screened = screener.screen_papers_two_stage([relevant, unrelated])

            self.assertEqual(screened, [relevant, unrelated])
            self.assertEqual(len(calls), 3)
            self.assertEqual(calls[0]["thinking"], {"type": "disabled"})
            self.assertNotIn("reasoning_effort", calls[0])
            self.assertEqual(calls[0]["max_tokens"], 8192)
            self.assertEqual(calls[1]["thinking"], {"type": "disabled"})
            self.assertIn(relevant.summary, calls[1]["messages"][1]["content"])
            self.assertEqual(calls[2]["thinking"], {"type": "enabled"})
            self.assertEqual(calls[2]["reasoning_effort"], "max")
            self.assertTrue(relevant.metadata["paper_triage"]["candidate"])
            self.assertTrue(relevant.metadata["llm_screening"]["selected"])
            self.assertFalse(unrelated.metadata["paper_triage"]["candidate"])
            self.assertEqual(
                unrelated.metadata["llm_screening"]["stage"], "paper-triage"
            )
            usage = database.llm_usage_summary("2026-08-29")
            self.assertEqual(usage["calls"], 3)
            self.assertEqual(usage["request_items"], 4)
            stages = {
                item["stage"]: item
                for item in database.llm_usage_breakdown("2026-08-29")
            }
            self.assertEqual(stages["paper_triage"]["request_items"], 3)
            self.assertEqual(stages["paper_final"]["request_items"], 1)

    def test_two_stage_feed_includes_direct_and_reference_routes_and_rejects_unrelated_topics(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            database.initialize()
            settings = llm_settings(paper_batch_size=20)
            calls = []
            specs = [
                ("Tactile Representations in Vision-Language-Action Policies",
                 "We analyze tactile representations for VLA generalization to unseen objects.",
                 "vla-generalization-robustness", ("is_vla", "is_generalization_research", "is_representation_research")),
                ("Spatial Latent States in a World Action Model",
                 "We learn world action model latent states for robust control under visual distractors.",
                 "wam-generalization-robustness", ("is_world_action_model", "is_robustness_research", "is_representation_research")),
                ("Generalizing VLA Policies to New Tasks",
                 "We evaluate VLA transfer to held-out tasks without a representation learning objective.",
                 "vla-generalization-robustness", ("is_vla", "is_generalization_research")),
                ("A Robustness Benchmark for World Action Models",
                 "We compare world action models under execution perturbations with reusable evaluation protocols.",
                 "wam-generalization-robustness", ("is_world_action_model", "is_robustness_research")),
                ("Failure Selection for Robot Imitation Learning",
                 "We select failed robot demonstrations by contrasting successful and unsuccessful action outcomes.",
                 "method-reference", ("is_failure_data_learning",)),
                ("Object Affordances for Manipulation",
                 "We learn object affordance representations linking robot actions to environmental changes.",
                 "method-reference", ("is_representation_research",)),
                ("Learning Progress from Suboptimal Control Trajectories",
                 "We localize consequential actions using task progress supervision in offline robot reinforcement learning.",
                 "method-reference", ("is_credit_assignment_research",)),
                ("Requesting Corrections under an Interaction Budget",
                 "We select robot states for human correction using uncertainty under a fixed interaction budget.",
                 "method-reference", ("is_data_efficient",)),
                ("Action-Level Failure Annotations for Manipulation",
                 "We provide manipulation failure events linked to action segments for evaluating recovery and task progress.",
                 "method-reference", ("is_targeted_benchmark",)),
                ("Multilingual Multimodal Embedding Model Release",
                 "We release a reusable embedding model with broad multilingual retrieval gains and public weights.",
                 "other", ()),
                ("Compressing VLA Action Tokens",
                 "We compress action representations in a VLA policy solely for faster inference.",
                 "vla-generalization-robustness", ("is_vla", "is_representation_research")),
                ("A Larger Robot Task Leaderboard",
                 "We add more robot manipulation tasks and report aggregate success rates.",
                 "method-reference", ()),
            ]
            accepted_count = 9
            papers = [make_item("paper") for _ in specs]
            final_decisions = []
            for index, (item, spec) in enumerate(zip(papers, specs)):
                item.title, item.summary, category, active_flags = spec
                item.url = item.canonical_url = f"https://arxiv.org/abs/2611.0000{index}"
                flags = dict.fromkeys(PAPER_FLAGS, False)
                flags.update(dict.fromkeys(active_flags, True))
                flags["is_substantive_contribution"] = True
                if category == "method-reference":
                    flags["is_control_learning_research"] = True
                    flags["has_transferable_contribution"] = bool(active_flags)
                dimensions = dict.fromkeys(PAPER_DIMENSION_LABELS, 0)
                dimensions.update(method_novelty=80, evidence_quality=80, reproducibility=60)
                dimensions.update(vla_wam_relevance=100 if flags["is_vla"] or flags["is_world_action_model"] else 0,
                                  transfer_relevance=90 if flags["has_transferable_contribution"] else 0,
                                  generalization_relevance=100 if index in (0, 2) else 0,
                                  robustness_relevance=100 if index in (1, 3) else 0,
                                  representation_relevance=100 if flags["is_representation_research"] else 0)
                final_decisions.append(paper_decision(
                    id=f"p001-{index:03d}",
                    **flags, category=category, evidence=[item.summary.rstrip(".")],
                    dimension_scores=dimensions,
                    transfer_note=f"借鉴 {item.title} 中的方法；VLA/WAM 迁移仍需验证。" if category == "method-reference" else "",
                ))
            contents = [
                {"items": [
                    {"id": f"t001-{index:03d}", "candidate": True, "confidence": 0.9}
                    for index in range(len(papers))
                ]},
                {"items": final_decisions},
            ]

            def opener(request, timeout):
                calls.append(json.loads(request.data.decode("utf-8")))
                return FakeResponse({
                    "id": f"new-policy-response-{len(calls)}",
                    "model": "deepseek-v4-pro",
                    "choices": [{
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(contents[len(calls) - 1])},
                    }],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
                })

            screener = DeepSeekScreener(
                settings, database, "Asia/Shanghai", opener=opener,
                clock=lambda: datetime(2026, 11, 2, tzinfo=timezone.utc),
            )
            screened = screener.screen_papers_two_stage(papers)
            self.assertEqual(len(calls), 2)
            for call in calls:
                prompt = call["messages"][1]["content"]
                for route in ("VLA/WAM", "泛化", "鲁棒性", "失败", "表征", "方法参考", "信用分配", "预算"):
                    self.assertIn(route, prompt)
                for item in papers:
                    self.assertIn(item.title, prompt)
            for index, (item, spec) in enumerate(zip(screened, specs)):
                self.assertEqual(item.metadata["llm_screening"]["selected"], index < accepted_count)
                self.assertEqual(item.category, spec[2])
                if 4 <= index < accepted_count:
                    self.assertIn("迁移仍需验证", item.metadata["transfer_note"])
                    self.assertFalse(item.metadata["llm_screening"]["flags"]["is_vla"])
                database.upsert_item(item)
            stored = database.list_items(
                kind="paper", eligible_only=True, verified_only=True,
                prompt_version=settings.prompt_version,
            )
            self.assertEqual({item["title"] for item in stored}, {item.title for item in papers[:accepted_count]})
            self.assertEqual(papers[2].component_scores["representation_relevance"], 0)
            self.assertEqual(papers[0].score, 85)

    def test_daily_token_limit_stops_before_network_call(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            database.initialize()
            settings = llm_settings()
            database.record_llm_usage(
                {
                    "occurred_at": "2026-08-29T00:00:00+00:00",
                    "local_date": "2026-08-29",
                    "provider": "deepseek",
                    "model": "deepseek-v4-pro",
                    "purpose": "existing",
                    "total_tokens": settings.daily_token_limit - 100,
                    "estimated_cost_usd": 0.1,
                    "status": "success",
                }
            )
            called = []
            screener = DeepSeekScreener(
                settings,
                database,
                "Asia/Shanghai",
                opener=lambda request, timeout: called.append(request),
                clock=lambda: datetime(2026, 8, 29, tzinfo=timezone.utc),
            )
            with self.assertRaises(LLMBudgetExceeded):
                screener.screen([make_item()], "news")
            self.assertEqual(called, [])

    def test_peak_price_is_double_off_peak(self):
        off_peak = estimate_deepseek_cost(
            at=datetime(2026, 8, 29, 0, tzinfo=timezone.utc),
            cache_hit_tokens=1000,
            cache_miss_tokens=1000,
            completion_tokens=1000,
        )
        peak = estimate_deepseek_cost(
            at=datetime(2026, 8, 31, 1, tzinfo=timezone.utc),
            cache_hit_tokens=1000,
            cache_miss_tokens=1000,
            completion_tokens=1000,
        )
        self.assertAlmostEqual(peak, off_peak * 2)


if __name__ == "__main__":
    unittest.main()
