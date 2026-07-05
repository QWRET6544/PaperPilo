const sourceText = document.getElementById("sourceText");
const analyzeForm = document.getElementById("analyzeForm");
const analyzeButton = document.getElementById("analyzeButton");
const resultArea = document.getElementById("resultArea");
const emptyState = document.getElementById("emptyState");
const loadDemo = document.getElementById("loadDemo");
const askButton = document.getElementById("askButton");
const questionInput = document.getElementById("questionInput");
let currentText = "";

function escapeHtml(value) {
  return String(value).replace(/[&<>'"]/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;","\"":"&quot;"}[char]));
}

function renderResults(data) {
  document.getElementById("docTitle").textContent = data.title;
  document.getElementById("modeNote").textContent = data.mode_note;
  document.getElementById("wordCount").textContent = data.stats.words;
  document.getElementById("chunkCount").textContent = data.stats.evidence_chunks;
  document.getElementById("coverage").textContent = `${data.reflection.coverage}%`;
  document.getElementById("baselineCompare").textContent = `初检 ${data.reflection.initial_coverage}% → 最终 ${data.reflection.coverage}%`;
  document.getElementById("planList").innerHTML = data.plan.map(item => `<li>${escapeHtml(item)}</li>`).join("");
  document.getElementById("keywords").innerHTML = data.keywords.map(item => `<span>${escapeHtml(item)}</span>`).join("");
  document.getElementById("traceList").innerHTML = data.traces.map(item => `
    <div class="trace-item"><div class="trace-head"><b>${escapeHtml(item.name)}</b><span class="trace-tag">${escapeHtml(item.action)}</span></div><p>${escapeHtml(item.output)}</p></div>
  `).join("");
  document.getElementById("readingCards").innerHTML = data.cards.map(card => {
    const good = card.status === "证据充分";
    const revision = card.revised ? `<p class="revision">第 ${card.retrieval_round} 轮 · 初检 ${Math.round(card.initial_support * 100)}% → 当前 ${card.confidence}%<br>${escapeHtml(card.revision_note)}</p>` : `<p class="revision">第 ${card.retrieval_round} 轮 · 初检已通过门控阈值</p>`;
    return `<article class="reading-card"><h3>${escapeHtml(card.label)}</h3><p>${escapeHtml(card.content)}</p>${revision}<div class="reading-footer"><span>证据：${escapeHtml(card.evidence_ids.join("、"))}</span><span class="status ${good ? "good" : "warn"}">${escapeHtml(card.status)} · ${card.confidence}%</span></div></article>`;
  }).join("");
  document.getElementById("reflectionBox").innerHTML = `
    <p class="reflection-value">${data.reflection.coverage}%</p>
    <div class="reflection-meta"><span>初检 ${data.reflection.initial_coverage}%</span><span>二次检索 ${data.reflection.retry_count} 项</span><span>最终核对 ${data.reflection.warning_claims} 项</span></div>
    <p class="rule">${escapeHtml(data.reflection.rule)}</p>
  `;
  resultArea.classList.remove("hidden");
  emptyState.classList.add("hidden");
}

loadDemo.addEventListener("click", async () => {
  loadDemo.textContent = "加载中...";
  try {
    const response = await fetch("/api/demo");
    const data = await response.json();
    sourceText.value = data.text;
  } catch (error) {
    alert("演示文献加载失败。");
  } finally {
    loadDemo.textContent = "加载演示文献";
  }
});

analyzeForm.addEventListener("submit", async event => {
  event.preventDefault();
  analyzeButton.disabled = true;
  analyzeButton.textContent = "正在精读...";
  const formData = new FormData(analyzeForm);
  try {
    const response = await fetch("/api/analyze", {method: "POST", body: formData});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "处理失败");
    currentText = data.source_text;
    renderResults(data);
    resultArea.scrollIntoView({behavior: "smooth", block: "start"});
  } catch (error) {
    alert(error.message);
  } finally {
    analyzeButton.disabled = false;
    analyzeButton.textContent = "开始精读";
  }
});

askButton.addEventListener("click", async () => {
  const question = questionInput.value.trim();
  if (!question) return;
  if (!currentText) {
    alert("请先完成一次文献精读。");
    return;
  }
  askButton.disabled = true;
  askButton.textContent = "检索中...";
  try {
    const response = await fetch("/api/ask", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({text: currentText, question})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "问答失败");
    const evidence = data.evidence.map(item => `<div><b>[${escapeHtml(item.id)}]</b> ${escapeHtml(item.text.slice(0, 180))}${item.text.length > 180 ? "..." : ""}</div>`).join("");
    const answerBox = document.getElementById("answerBox");
    answerBox.innerHTML = `<h3>回答 · ${escapeHtml(data.status)} · ${data.confidence}%</h3><p>${escapeHtml(data.answer)}</p><div class="answer-evidence">${evidence}</div>`;
    answerBox.classList.remove("hidden");
  } catch (error) {
    alert(error.message);
  } finally {
    askButton.disabled = false;
    askButton.textContent = "提问";
  }
});
