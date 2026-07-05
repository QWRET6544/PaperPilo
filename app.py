from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Optional

from flask import Flask, jsonify, render_template, request

from core.orchestrator import CoordinatorAgent

BASE_DIR = Path(__file__).resolve().parent
ALLOWED_SUFFIXES = {".txt", ".md", ".pdf"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
coordinator = CoordinatorAgent()


def read_uploaded_text() -> str:
    upload = request.files.get("file")
    if not upload or not upload.filename:
        return ""
    suffix = Path(upload.filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise ValueError("仅支持 TXT、MD 或 PDF 文件。")
    payload = upload.read()
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(BytesIO(payload))
            pages = [page.extract_text() or "" for page in reader.pages[:60]]
            text = "\n".join(pages).strip()
            if not text:
                raise ValueError("PDF 未检测到可提取正文；扫描件请先完成 OCR 后再上传。")
            return text
        except Exception as exc:
            raise ValueError(f"PDF 文本提取失败：{exc}") from exc
    for encoding in ("utf-8", "utf-8-sig", "gb18030"):
        try:
            return payload.decode(encoding).strip()
        except UnicodeDecodeError:
            continue
    raise ValueError("文件编码无法识别，请另存为 UTF-8 后重试。")


def get_text() -> str:
    typed_text = (request.form.get("text") or "").strip()
    uploaded_text = read_uploaded_text()
    text = typed_text or uploaded_text
    if len(text) < 80:
        raise ValueError("请粘贴至少 80 个字符的文本，或上传包含正文的文件。")
    return text


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/demo")
def demo():
    sample_path = BASE_DIR / "samples" / "demo_ai_agent_reading.txt"
    return jsonify({"text": sample_path.read_text(encoding="utf-8")})


@app.post("/api/analyze")
def analyze():
    try:
        text = get_text()
        result = coordinator.run(text=text)
        # The browser keeps this returned source so a PDF upload can also be queried afterwards.
        result["source_text"] = text
        return jsonify(result)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"系统处理失败：{exc}"}), 500


@app.post("/api/ask")
def ask():
    try:
        payload = request.get_json(force=True)
        text = (payload.get("text") or "").strip()
        question = (payload.get("question") or "").strip()
        if len(text) < 80:
            raise ValueError("请先完成一次文献精读。")
        if len(question) < 2:
            raise ValueError("请输入一个具体问题。")
        result = coordinator.answer_question(text=text, question=question)
        return jsonify(result)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"问答失败：{exc}"}), 500


@app.errorhandler(413)
def request_too_large(_: Optional[Exception]):
    return jsonify({"error": "文件超过 10MB 限制。"}), 413


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
