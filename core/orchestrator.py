from __future__ import annotations

from typing import Any

from core.agents import (
    AgentTrace,
    EvidenceRetrievalAgent,
    PlanningAgent,
    QuestionAnswerAgent,
    ReflectionAgent,
    StructuredReadingAgent,
)
from core.text_processing import chunk_text, normalize_text


class CoordinatorAgent:
    """Coordinate planning, retrieval, reading, feedback, and refinement."""

    def __init__(self) -> None:
        self.planner = PlanningAgent()
        self.retriever = EvidenceRetrievalAgent()
        self.reader = StructuredReadingAgent()
        self.refiner = ReflectionAgent()
        self.qa = QuestionAnswerAgent()

    def run(self, text: str) -> dict[str, Any]:
        clean_text = normalize_text(text)
        chunks = chunk_text(clean_text)
        planning = self.planner.run(clean_text, chunks)

        evidence_map = self.retriever.run(planning["tasks"], chunks)
        initial_cards = self.reader.run(evidence_map)
        initial_reflection = self.refiner.assess(initial_cards)
        initial_support = {item["label"]: item["support"] for item in initial_cards}

        retried_labels = set(initial_reflection["retry_labels"])
        final_evidence_map = dict(evidence_map)
        if retried_labels:
            task_lookup = {task["label"]: task for task in planning["tasks"]}
            for label in retried_labels:
                final_evidence_map[label] = self.retriever.retry(task_lookup[label], chunks)

        final_cards = self.reader.run(final_evidence_map)
        reflection = self.refiner.finalize(final_cards, initial_support, retried_labels)

        retry_message = (
            f"初检发现 {len(retried_labels)} 个低分任务，已完成查询扩展、二次检索和卡片重建。"
            if retried_labels
            else "初检全部通过门控阈值，无需进入二次检索。"
        )
        traces = [
            AgentTrace("任务规划智能体", "Plan", "根据论文阅读目标生成问题、方法、实验、结论四类可检查子任务。"),
            AgentTrace("证据检索智能体", "Act", f"从正文生成 {len(chunks)} 个带编号证据片段，并执行第 1 轮 Top-2 检索。"),
            AgentTrace("结构化阅读智能体", "Observe", "依据选中的证据片段生成初始阅读卡片，不直接输出无来源的泛化结论。"),
            AgentTrace("证据自检智能体", "Reflect", f"初检覆盖率为 {initial_reflection['coverage']}%，{retry_message}"),
            AgentTrace("协调智能体", "Revise", f"最终覆盖率为 {reflection['coverage']}%；对外提供带证据的追问接口。"),
        ]

        return {
            "title": planning["title"],
            "stats": planning["stats"],
            "keywords": planning["keywords"],
            "sections": planning["sections"],
            "plan": planning["plan"],
            "cards": reflection["cards"],
            "evidence_map": final_evidence_map,
            "reflection": {
                "coverage": reflection["coverage"],
                "initial_coverage": initial_reflection["coverage"],
                "supported_claims": reflection["supported_claims"],
                "warning_claims": reflection["warning_claims"],
                "retry_count": reflection["retry_count"],
                "rule": reflection["rule"],
            },
            "traces": [trace.__dict__ for trace in traces],
            "baseline": {
                "citation_coverage": 0,
                "description": "直接单轮摘要只输出内容，不生成证据编号、检索轮次或支撑状态。",
            },
            "mode_note": "本地证据链工作流：无需外部 API；支持初检、二次检索、卡片重建与证据追问。",
        }

    def answer_question(self, text: str, question: str) -> dict[str, Any]:
        chunks = chunk_text(normalize_text(text))
        local = self.qa.run(question, chunks)
        local["mode_note"] = "答案依据当前材料中的 Top-3 检索证据生成，适合离线演示。"
        return local
