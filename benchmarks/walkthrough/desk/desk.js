// The launch capability stays in this tab and never authenticates to Workbench.
const key = "memscope-replay";
if (location.hash) {
  sessionStorage.setItem(key, location.hash.slice(1));
  history.replaceState(null, "", "/");
}
const headers = {
  Authorization: "Bearer " + (sessionStorage.getItem(key) ?? ""),
};
const byId = (id) => document.getElementById(id);
const form = document.querySelector("form");

const integrityScenarios = [
  {
    name: "returns",
    title: "Atlas · Refund status",
    description: "Keep an approved refund separate from a payment.",
  },
  {
    name: "disclosure",
    title: "Maple · Document sharing",
    description: "Track what can be shared from a report and its annexes.",
  },
];

function showChoices(sources) {
  const container = byId("cases");
  if (container.childElementCount) return;
  const available = new Set(sources.map((source) => source.name));
  for (const source of integrityScenarios) {
    if (!available.has(source.name)) continue;
    const label = document.createElement("label");
    label.className = "option";
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = "scenario";
    radio.value = source.name;
    radio.checked = container.childElementCount === 0;
    const title = document.createElement("strong");
    title.textContent = source.title;
    const words = document.createElement("span");
    words.append(title, source.description);
    label.append(radio, words);
    container.append(label);
  }
  const empty = container.childElementCount === 0;
  byId("no-cases").hidden = !empty;
  byId("run").disabled = empty;
}

function show(data) {
  const idle = data.state === "idle";
  byId("running").hidden = idle;
  byId("start").hidden = !idle;
  if (idle) {
    byId("budget-workbench").href = new URL(
      "/setup#operations-title",
      data.workbench,
    ).href;
    showChoices(data.sources);
    return;
  }
  byId("workbench").href = data.workbench;
  byId("mode").textContent = data.title;
  const status = byId("replay-status");
  status.dataset.state = data.state;
  status.textContent = {
    running: "In progress",
    complete: "Conversation complete",
    interrupted: "Interrupted",
  }[data.state];
  const log = byId("log");
  byId("empty").hidden = data.turns.length > 0;
  byId("empty").textContent =
    data.state === "interrupted"
      ? "The application stopped before its first turn."
      : "Preparing the conversation…";
  log.hidden = data.turns.length === 0;
  const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
  for (const turn of data.turns.slice(log.childElementCount)) {
    const item = document.createElement("li");
    item.className = turn.role === "user" ? "operator" : "answer";
    if (turn.role === "assistant") {
      const reply = document.createElement("div");
      reply.className = "markdown";
      // Markdown is rendered server-side with raw HTML and images disabled.
      reply.innerHTML = turn.html;
      item.append(reply);
    } else {
      const line = document.createElement("p");
      line.textContent = turn.text;
      item.append(line);
    }
    log.append(item);
  }
  if (data.reason && log.lastElementChild && !byId("reply-issue")) {
    const note = document.createElement("small");
    note.id = "reply-issue";
    note.setAttribute("role", "status");
    note.textContent = data.reason;
    log.lastElementChild.append(note);
  }
  if (follow) log.scrollTop = log.scrollHeight;
}

async function refresh() {
  try {
    const response = await fetch("/status", { headers });
    if (response.status === 403) {
      byId("notice").textContent =
        "Open the launch link printed by the local supervisor.";
      byId("notice").hidden = false;
      return;
    }
    if (!response.ok) throw Error();
    const data = await response.json();
    show(data);
    byId("notice").hidden = true;
    if (data.state !== "running") return;
  } catch {
    byId("notice").textContent = "Reconnecting to the local replay…";
    byId("notice").hidden = false;
  }
  setTimeout(refresh, 1000);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const scenario = new FormData(form).get("scenario");
  if (!scenario) return;
  byId("run").disabled = true;
  try {
    const response = await fetch("/start", {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({ scenario }),
    });
    if (!response.ok && response.status !== 409) throw Error();
  } catch {
    byId("notice").textContent =
      "Could not confirm the start. Reload to check the conversation.";
    byId("notice").hidden = false;
    return;
  }
  await refresh();
});
void refresh();
