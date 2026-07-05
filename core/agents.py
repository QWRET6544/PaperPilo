from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.text_processing import Chunk, compact_summary, infer_title, rank_chunks, top_keywords, word_count


@dataclass
class AgentTrace:
    name: str
    action: str
    output: str


class PlanningAgent:
    """Turn a paper-reading goal into a small, inspectable task plan."""

    task_specs = {
        "研究问题": {
            "query": "research problem background motivation challenge aim goal purpose 问题 背景 动机 挑战 目标",
            "retry_query": "research problem background motivation challenge goal limitation purpose 研究问题 背景 动机 挑战 目标 痛点",
            "sections": {"摘要", "引言"},
            "goal": "定位作者要解决的阅读对象、痛点和研究目标。",
        },
        "核心方法": {
            "query": "method approach framework model workflow agent retrieval planning reflection 方法 框架 模型 流程 智能体 检索",
            "retry_query": "method approach framework workflow agent retrieval planning reflection component procedure 方法 框架 流程 智能体 检索 组件",
            "sections": {"摘要", "方法"},
            "goal": "梳理方法结构、关键组件和处理流程。",
        },
        "实验依据": {
            "query": "experiment evaluation dataset metric result benchmark 实验 数据集 指标 对比 结果 评估",
            "retry_query": "evaluation experiment dataset benchmark baseline metric result citation coverage response time test set 实验 评估 数据集 基线 指标 结果 覆盖率 响应时间",
            "sections": {"实验", "结果"},
            "goal": "提取实验设置、比较方式和支撑结论的实验信息。",
        },
        "主要结论": {
            "query": "conclusion finding contribution limitation improve future work 结论 发现 贡献 局限 提升 展望",
            "retry_query": "conclusion finding contribution limitation future work implication 结论 发现 贡献 局限 展望",
            "sections": {"摘要", "结论"},
            "goal": "归纳作者结论，并保留限制或适用范围。",
        },
    }

    def run(self, text: str, chunks: list[Chunk]) -> dict[str, Any]:
        available_sections: list[str] = []
        for chunk in chunks:
            if chunk.section not in available_sections:
                available_sections.append(chunk.section)

        tasks = []
        plan = ["识别标题、章节线索和材料规模，建立可追溯阅读任务。"]
        for label, spec in self.task_specs.items():
            tasks.append(
                {
                    "label": label,
                    "query": spec["query"],
                    "retry_query": spec["retry_query"],
                    "preferred_sections": sorted(spec["sections"]),
                    "goal": spec["goal"],
                }
            )
            plan.append(f"{label}：{spec['goal']}")
        plan.append("对初检分数不足的卡片扩展查询并进行第二轮检索，再生成最终阅读卡片。")
        return {
            "title": infer_title(text),
            "sections": available_sections,
            "tasks": tasks,
            "plan": plan,
            "keywords": top_keywords(text),
            "stats": {"characters": len(text), "words": word_count(text), "evidence_chunks": len(chunks)},
        }


class EvidenceRetrievalAgent:
    """Retrieve numbered source chunks for one reading task."""

    def _rank_task(
        self,
        task: dict[str, Any],
        chunks: list[Chunk],
        query: str,
        retrieval_round: int,
    ) -> list[dict[str, Any]]:
        ranked = rank_chunks(query, chunks, limit=len(chunks))
        preferred_sections = set(task["preferred_sections"])
        candidates: list[tuple[Chunk, float]] = []
        for chunk, base_score in ranked:
            section_bonus = 0.16 if chunk.section in preferred_sections else 0.0
            # The second round must improve only when expanded query terms actually match
            # stronger evidence; no artificial round-dependent score uplift is applied.
            score = min(0.96, round(base_score + section_bonus, 2))
            candidates.append((chunk, score))
        candidates.sort(key=lambda item: (item[1], -item[0].order), reverse=True)
        return [
            {
                "id": chunk.evidence_id,
                "section": chunk.section,
                "text": chunk.text,
                "score": score,
                "retrieval_round": retrieval_round,
            }
            for chunk, score in candidates[:2]
        ]

    def run(self, tasks: list[dict[str, Any]], chunks: list[Chunk]) -> dict[str, list[dict[str, Any]]]:
        return {
            task["label"]: self._rank_task(task, chunks, task["query"], retrieval_round=1)
            for task in tasks
        }

    def retry(
        self,
        task: dict[str, Any],
        chunks: list[Chunk],
    ) -> list[dict[str, Any]]:
        return self._rank_task(task, chunks, task["retry_query"], retrieval_round=2)


class StructuredReadingAgent:
    def run(self, evidence_map: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
        cards: list[dict[str, Any]] = []
        for label, evidence_list in evidence_map.items():
            strongest = evidence_list[0]
            content = compact_summary(strongest["text"], max_sentences=2)
            cards.append(
                {
                    "label": label,
                    "content": content,
                    "evidence_ids": [item["id"] for item in evidence_list],
                    "support": strongest["score"],
                    "retrieval_round": strongest["retrieval_round"],
                }
            )
        return cards


class ReflectionAgent:
    threshold = 0.52

    def assess(self, cards: list[dict[str, Any]]) -> dict[str, Any]:
        reviewed: list[dict[str, Any]] = []
        retry_labels: list[str] = []
        supported = 0
        for card in cards:
            score = float(card["support"])
            if score >= self.threshold:
                status = "证据充分"
                supported += 1
            elif score >= 0.30:
                status = "触发二次检索"
                retry_labels.append(card["label"])
            else:
                status = "证据不足，触发二次检索"
                retry_labels.append(card["label"])
            reviewed.append(
                {
                    **card,
                    "status": status,
                    "confidence": int(round(score * 100)),
                    "initial_support": score,
                }
            )
        total = max(len(reviewed), 1)
        return {
            "cards": reviewed,
            "coverage": round(supported / total * 100, 1),
            "supported_claims": supported,
            "warning_claims": len(retry_labels),
            "retry_labels": retry_labels,
        }

    def finalize(
        self,
        cards: list[dict[str, Any]],
        initial_support: dict[str, float],
        retried_labels: set[str],
    ) -> dict[str, Any]:
        reviewed: list[dict[str, Any]] = []
        supported = 0
        warnings = 0
        for card in cards:
            score = float(card["support"])
            if score >= self.threshold:
                status = "证据充分"
                supported += 1
            elif score >= 0.30:
                status = "建议回看原文"
                warnings += 1
            else:
                status = "证据不足，需人工核对"
                warnings += 1
            was_retried = card["label"] in retried_labels
            revision_note = "初检不足后，已扩展检索词并完成第 2 轮证据检索与卡片重建。" if was_retried else "初检已达到证据门控阈值，无需二次检索。"
            reviewed.append(
                {
                    **card,
                    "status": status,
                    "confidence": int(round(score * 100)),
                    "initial_support": initial_support.get(card["label"], score),
                    "revised": was_retried,
                    "revision_note": revision_note,
                }
            )
        total = max(len(reviewed), 1)
        coverage = round(supported / total * 100, 1)
        return {
            "cards": reviewed,
            "coverage": coverage,
            "supported_claims": supported,
            "warning_claims": warnings,
            "retry_count": len(retried_labels),
            "rule": "初检按证据检索分数执行门控：分数低于 0.52 时，系统先扩展查询词并进行第 2 轮检索，再重建阅读卡片；最终仍不足时才提示回看原文。",
        }


class QuestionAnswerAgent:
    query_expansions = {
        "核心方法": "method approach framework workflow agent retrieval planning reflection 方法 框架 流程 智能体 检索",
        "研究问题": "research problem background motivation challenge aim goal 问题 背景 动机 挑战",
        "实验": "experiment evaluation dataset metric baseline result benchmark 实验 评估 数据集 指标 基线 结果",
        "结论": "conclusion finding contribution limitation future work 结论 发现 贡献 局限 展望",
    }

    def run(self, question: str, chunks: list[Chunk]) -> dict[str, Any]:
        expanded = question
        for trigger, terms in self.query_expansions.items():
            if trigger in question:
                expanded = f"{question} {terms}"
                break
        picks = rank_chunks(expanded, chunks, limit=3)
        evidence = [
            {"id": chunk.evidence_id, "section": chunk.section, "text": chunk.text, "score": score}
            for chunk, score in picks
        ]
        top = evidence[0]
        answer = compact_summary(top["text"], max_sentences=2)
        confidence = int(round(top["score"] * 100))
        status = "证据充分" if top["score"] >= 0.52 else "建议结合原文进一步确认"
        return {"answer": answer, "evidence": evidence, "confidence": confidence, "status": status}
