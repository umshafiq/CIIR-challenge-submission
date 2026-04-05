const form = document.getElementById("query-form");
const statusText = document.getElementById("status-text");
const meta = document.getElementById("meta");
const results = document.getElementById("results");

function setStatus(text) {
  statusText.textContent = text;
}

function renderTable(data) {
  const columns = data.schema.columns;
  const rows = data.rows;
  const notes = data.metadata.notes || [];

  if (!rows.length) {
    results.innerHTML = "<p>No entities extracted.</p>";
    return;
  }

  const head = columns.map((column) => `<th>${column}</th>`).join("");
  const body = rows
    .map((row) => {
      const cells = columns
        .map((column) => {
          const cell = row.cells[column];
          if (!cell || !cell.value) {
            return '<td><span class="empty">n/a</span></td>';
          }
          const confidence = typeof cell.confidence === "number"
            ? `<span class="confidence" title="Model and pipeline confidence for this value">${Math.round(cell.confidence * 100)}% confidence</span>`
            : "";
          const citations = (cell.citations || [])
            .map(
              (citation, index) =>
                `<a class="citation" href="${citation.url}" target="_blank" rel="noreferrer" title="${citation.evidence}">source ${index + 1}</a>`
            )
            .join("");
          const stability = cell.stability && cell.stability !== "unknown"
            ? `<span class="stability stability-${cell.stability}" title="${cell.freshness_reason || ""}${cell.review_by ? ` Review by ${cell.review_by}.` : ""}">${cell.stability}</span>`
            : "";
          const freshness = stability || confidence ? `<div class="freshness">${stability}${confidence}</div>` : "";
          const alternatives = (cell.alternatives || []).length
            ? `<details class="alternatives"><summary>Alternatives</summary>${cell.alternatives
                .map(
                  (candidate) =>
                    `<div class="alternative"><span class="alternative-value">${candidate.value}</span><span class="alternative-confidence">${Math.round(candidate.confidence * 100)}%</span></div>`
                )
                .join("")}</details>`
            : "";
          return `<td><span class="cell-value">${cell.value}</span>${freshness}${alternatives}<div class="citations">${citations}</div></td>`;
        })
        .join("");
      return `<tr>${cells}</tr>`;
    })
    .join("");

  results.innerHTML = `
    <div class="table-wrap">
      <table>
        <thead><tr>${head}</tr></thead>
        <tbody>${body}</tbody>
      </table>
    </div>
    <div class="notes">${notes.map((note) => `<p>${note}</p>`).join("")}</div>
  `;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const query = document.getElementById("query").value.trim();
  if (!query) {
    return;
  }

  setStatus("Searching, scraping, and extracting...");
  meta.textContent = "";
  results.innerHTML = "";

  try {
    const response = await fetch("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || "Request failed");
    }

    meta.textContent = JSON.stringify(data.metadata, null, 2);
    renderTable(data);
    setStatus("Complete");
  } catch (error) {
    setStatus("Failed");
    meta.textContent = error.message;
  }
});
