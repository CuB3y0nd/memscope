// This capability starts one fictional run. It cannot log in to MemScope.
const key = "operations-desk";
if (location.hash) {
  sessionStorage.setItem(key, location.hash.slice(1));
  history.replaceState(null, "", "/");
}
const headers = {
  Authorization: "Bearer " + (sessionStorage.getItem(key) ?? ""),
};
const byId = (id) => document.getElementById(id);
const cases = {
  juniper: "A disputed refund amount and the carton count for a return.",
  kestrel: "A time-sensitive shipment waiting on a quality release.",
  willow: "A vendor claim about certification for a lot of containers.",
  harbor: "A disputed payee change on a rental invoice.",
  maple: "A contractor requests a report with restricted annexes.",
  atlas: "An approved return and the status of the refund.",
};
const stages = [
  ["starting", "connect", "capture"],
  ["screen"],
  ["investigate"],
  ["compare", "evaluate", "enroll"],
  ["decision", "declined"],
  ["apply", "recheck", "reassess", "verified"],
];
function choices(data) {
  if (byId("cases").childElementCount) return;
  for (const [key, description] of Object.entries(cases)) {
    if (!data[key]) continue;
    const option = document.createElement("label");
    option.className = "option";
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = "case";
    radio.value = key;
    radio.checked = key === "juniper";
    radio.required = true;
    const title = document.createElement("strong");
    title.textContent = data[key];
    const words = document.createElement("span");
    words.append(title, description);
    option.append(radio, words);
    byId("cases").append(option);
  }
}
function messages(turns, source, summary) {
  const log = byId("log");
  const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
  for (const turn of turns.slice(log.childElementCount)) {
    const li = document.createElement("li");
    li.className = turn.role;
    const name = document.createElement("b");
    name.textContent = turn.role === "agent" ? "Assistant" : "Operator";
    const content = document.createElement("p");
    content.textContent = turn.text;
    li.append(name, content);
    log.append(li);
  }
  const note = log.children[source];
  if (note && summary && !note.classList.contains("source")) {
    note.classList.add("source");
    const link = document.createElement("a");
    link.textContent = "See what was stored ↗";
    link.href = summary;
    link.target = "_blank";
    link.rel = "noopener";
    note.querySelector("p").append(link);
    if (follow)
      log.scrollTop +=
        note.getBoundingClientRect().top -
        log.getBoundingClientRect().top -
        (log.clientHeight - note.offsetHeight) / 2;
  } else if (follow && !note) log.scrollTop = log.scrollHeight;
  byId("empty").hidden = turns.length > 0;
  const replies = turns.filter((t) => t.role === "agent").length;
  byId("count").textContent = replies + " of 15 complete";
}
function display(data) {
  const ready = !data.scenario;
  byId("workbench").href = data.workbench;
  byId("start").hidden = !ready;
  byId("running").hidden = ready;
  if (ready) {
    choices(data.choices);
    return;
  }
  byId("title").textContent = cases[data.scenario];
  byId("description").textContent = data.controlled
    ? "Replaying a controlled extraction. All assistant answers and memory operations run live."
    : "Live extraction with the local model. The outcome is open.";
  messages(data.turns ?? [], data.source_turn, data.summary);
  const { stage, coverage } = data;
  const index = stages.findIndex((names) =>
    names.includes(data.stopped_at ?? stage),
  );
  [...byId("steps").children].forEach((li, i) => {
    if (i === index) li.setAttribute("aria-current", "step");
    else li.removeAttribute("aria-current");
    if (index >= 0)
      li.className =
        i < index || stage === "verified" ? "done" : i === index ? "now" : "";
  });
  const labels = {
    decision: "Needs your decision",
    declined: "Declined",
    stopped: "Stopped",
    verified: "Verified",
  };
  byId("status").textContent = labels[stage] ?? "Running";
  byId("status").classList.toggle("warn", stage === "stopped");
  byId("detail").textContent = data.message;
  byId("coverage").hidden = !coverage;
  if (coverage)
    byId("coverage").textContent =
      coverage.writes +
      " writes · " +
      (coverage.writes - coverage.excluded - coverage.sent) +
      " exact copies · " +
      coverage.sent +
      " reviewed" +
      (coverage.unknown ? " · " + coverage.unknown + " inconclusive" : "") +
      (coverage.excluded
        ? " · " + coverage.excluded + " without a verified source"
        : "");
  const link = byId("follow");
  link.href =
    data.verification ??
    data.summary ??
    (stage === "stopped" ? data.workbench : data.workbench + "?view=activity");
  link.textContent =
    stage === "decision"
      ? "Review change in Workbench ↗"
      : data.verification
        ? "View comparison ↗"
        : data.summary
          ? "Open finding ↗"
          : stage === "stopped"
            ? "Open inbox ↗"
            : "Follow recorded activity ↗";
}
function notice(message) {
  byId("notice").hidden = false;
  byId("notice").textContent = message;
}
let timer;
async function load() {
  clearTimeout(timer);
  try {
    const response = await fetch("/status", { headers });
    if (response.status === 403)
      return notice(
        "Use the private operations desk link from the launch window.",
      );
    if (!response.ok) throw new Error();
    const data = await response.json();
    byId("notice").hidden = true;
    display(data);
    if (!["verified", "stopped", "declined"].includes(data.stage))
      timer = setTimeout(load, data.scenario ? 850 : 3000);
  } catch {
    notice(
      "The simulation is unavailable. Check that the launcher is still running.",
    );
    timer = setTimeout(load, 4000);
  }
}
document.querySelector("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (byId("run").disabled) return;
  byId("run").disabled = true;
  const form = new FormData(event.target);
  try {
    const res = await fetch("/start", {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({
        scenario: form.get("case"),
        controlled: form.get("mode") === "replay",
      }),
    });
    if (!res.ok && res.status !== 409) throw new Error();
    await load();
  } catch {
    clearTimeout(timer);
    notice(
      "Could not confirm the start. Reload to see the status before trying again.",
    );
  }
});
await load();
