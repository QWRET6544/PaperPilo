from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Iterable


STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "into", "their", "have", "has",
    "can", "will", "using", "used", "use", "our", "we", "they", "such", "than", "also", "not", "but", "about",
    "通过", "以及", "对于", "一个", "进行", "本文", "我们", "系统", "方法", "可以", "为了", "并且", "具有", "实现",
    "相关", "该", "其", "中", "和", "的", "了", "是", "在", "与", "对", "将", "由", "从", "到",
}

SECTION_ALIASES = {
    "abstract": "摘要",
    "摘要": "摘要",
    "introduction": "引言",
    "背景": "引言",
    "引言": "引言",
    "method": "方法",
    "methods": "方法",
    "approach": "方法",
    "方法": "方法",
    "实验": "实验",
    "experiment": "实验",
    "experiments": "实验",
    "evaluation": "实验",
    "results": "结果",
    "结果": "结果",
    "conclusion": "结论",
    "conclusions": "结论",
    "结论": "结论",
}


@dataclass
class Chunk:
    evidence_id: str
    section: str
    text: str
    order: int


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\t\u00a0]+", " ", text)
    text = re.sub(r" {2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def infer_title(text: str) -> str:
    for line in normalize_text(text).splitlines()[:10]:
        clean = re.sub(r"^\s*(?:#|\d+(?:\.\d+)*[.、]?)\s*", "", line).strip()
        if 5 <= len(clean) <= 90 and not clean.endswith(("。", ".", "?", "？")):
            return clean
    return "未命名阅读材料"


def detect_section(line: str) -> str | None:
    clean = re.sub(r"^\s*(?:#|\d+(?:\.\d+)*[.、]?)\s*", "", line).strip().lower().rstrip(":：")
    if not clean or len(clean) > 40:
        return None
    for key, value in SECTION_ALIASES.items():
        if clean == key or clean.startswith(key + " "):
            return value
    return None


def sentence_split(text: str) -> list[str]:
    compact = re.sub(r"\s+", " ", text).strip()
    raw = re.split(r"(?<=[。！？!?；;])\s*|(?<=[.])\s+(?=[A-Z\d])", compact)
    return [item.strip() for item in raw if len(item.strip()) >= 12]


def chunk_text(text: str, max_chars: int = 560) -> list[Chunk]:
    text = normalize_text(text)
    section = "正文"
    chunks: list[Chunk] = []
    buffer: list[str] = []
    current_length = 0

    def flush() -> None:
        nonlocal buffer, current_length
        if not buffer:
            return
        body = " ".join(buffer).strip()
        if body:
            chunks.append(Chunk(f"E{len(chunks)+1:02d}", section, body, len(chunks) + 1))
        buffer = []
        current_length = 0

    for line in text.splitlines():
        candidate_section = detect_section(line)
        if candidate_section:
            flush()
            section = candidate_section
            continue
        sentences = sentence_split(line)
        if not sentences and line.strip():
            sentences = [line.strip()]
        for sentence in sentences:
            if current_length + len(sentence) + 1 > max_chars and buffer:
                flush()
            buffer.append(sentence)
            current_length += len(sentence) + 1
    flush()
    if not chunks:
        chunks = [Chunk("E01", "正文", text[:max_chars], 1)]
    return chunks


def tokenize(text: str) -> set[str]:
    english = [item.lower() for item in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", text)]
    chinese = re.findall(r"[\u4e00-\u9fff]{2,6}", text)
    return {item for item in english + chinese if item not in STOPWORDS}


def top_keywords(text: str, limit: int = 8) -> list[str]:
    words = [item.lower() for item in re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}", text)]
    words += re.findall(r"[\u4e00-\u9fff]{2,6}", text)
    counts = Counter(item for item in words if item not in STOPWORDS)
    return [item for item, _ in counts.most_common(limit)]


def rank_chunks(query: str, chunks: Iterable[Chunk], limit: int = 3) -> list[tuple[Chunk, float]]:
    query_tokens = tokenize(query)
    ranked: list[tuple[Chunk, float]] = []
    for chunk in chunks:
        tokens = tokenize(chunk.text)
        overlap = len(query_tokens & tokens)
        exact_bonus = sum(1 for token in query_tokens if token in chunk.text.lower())
        density = overlap / max(len(query_tokens), 1)
        score = min(0.96, 0.25 + density * 0.55 + min(exact_bonus, 4) * 0.04)
        if overlap == 0:
            score = 0.08
        ranked.append((chunk, round(score, 2)))
    ranked.sort(key=lambda item: (item[1], -item[0].order), reverse=True)
    return ranked[:limit]


def compact_summary(text: str, max_sentences: int = 2) -> str:
    sentences = sentence_split(text)
    if not sentences:
        return text[:260]
    selected = sentences[:max_sentences]
    return " ".join(selected)[:420]


def word_count(text: str) -> int:
    english = re.findall(r"[A-Za-z0-9]+", text)
    chinese = re.findall(r"[\u4e00-\u9fff]", text)
    return len(english) + len(chinese)
