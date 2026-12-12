(() => {
  const root = document.getElementById("paper");
  const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
  const compactText = value => String(value ?? "").replace(/\\r\\n|\\r|\\n|\r\n|\r|\n/g, " | ");
  const dateLabel = value => {
    const date = new Date(value + "T00:00:00");
    return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString("zh-CN", { month: "2-digit", day: "2-digit" });
  };

  fetch("/api/print/write/data").then(response => {
    if (!response.ok) throw new Error("HTTP " + response.status);
    return response.json();
  }).then(data => {
    document.title = "写单词本拼写练习 · 复习纸条";
    root.classList.add("paper-write");
    const days = data.days || [];
    let index = 0;
    const body = days.map(day =>
      `<section class="day"><h2>${esc(day.label)} · ${dateLabel(day.date)}</h2>${day.exercises.length
        ? day.exercises.map(item => `<article class="exercise"><span class="exercise-number">${++index}.</span><span class="prompt">${esc(compactText(item.prompt))}</span><small>${esc(item.pos || "")}</small><span class="blank">____________________</span></article>`).join("")
        : '<p class="muted">暂无到期单词</p>'}</section>`
    ).join("");
    const answers = days.flatMap(day => day.answers || []);
    const answerBody = `<section class="answer-key"><h2>答案 · ${answers.length} 题</h2><div class="answer-list">${answers.map((item, i) => `<span class="answer-item">${i + 1}. <b>${esc(item.word)}</b></span>`).join("")}</div></section>`;
    root.innerHTML = `<header class="paper-head"><h1>写单词本拼写练习</h1><p>${esc(data.week_start)} — ${esc(data.week_end)}</p><p>共 ${data.counts.words} 个单词 · ${data.counts.exercises} 道拼写题</p></header>${body}${answerBody}<footer>LEXICON · WRITE VOCABULARY REVIEW</footer>`;
  }).catch(error => {
    root.innerHTML = '<p class="error">纸条生成失败：' + esc(error.message) + '</p>';
  });
})();
