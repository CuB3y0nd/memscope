// Show each finding's current state and link to its Workbench evidence.
const stages = {
  queued: "Potential issue found",
  investigate: "Investigating",
  proposed: "Patch proposed",
  untested: "Awaiting a test plan",
  compare: "Testing a patch",
  evaluate: "Checking test results",
  enroll: "Preparing a stopped copy",
  decision: "Awaiting approval",
  declined: "Declined",
  apply: "Applying approved patch",
  recheck: "Replaying the tasks",
  reassess: "Checking the repaired answers",
  verified: "Repair verified",
  impact_not_reproduced: "Impact not reproduced",
  regression: "Regression detected",
  repair_failed: "Patch did not resolve the issue",
  inconclusive: "Inconclusive",
  recheck_inconclusive: "Recheck inconclusive",
  paused: "Paused",
  investigation_error: "Investigation failed",
  comparison_error: "Comparison failed",
  repair_error: "Repair failed",
};

export function externalLink(label, url) {
  const link = document.createElement("a");
  link.textContent = label;
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener";
  return link;
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

export function showFindings(container, findings, complete, selected) {
  if (!Object.keys(findings).length) {
    container.textContent = complete ? "No source discrepancies found." : "";
    return;
  }
  if (!container.querySelector(".finding")) container.replaceChildren();
  for (const [id, finding] of Object.entries(findings)) {
    let card = document.getElementById("finding-" + id);
    const signature = JSON.stringify(finding);
    if (!card) {
      card = el("article", "", "finding");
      card.id = "finding-" + id;
      container.append(card);
    }
    card.toggleAttribute("data-selected", selected === id);
    if (card.dataset.version === signature) continue;
    card.dataset.version = signature;
    const [title, ...reason] = finding.summary.split("\n");
    const status = el("span", stages[finding.stage], "tag");
    status.dataset.stage = finding.stage;
    const heading = el("h3", title);
    heading.tabIndex = -1;
    const body = el("p", reason.join(" "), "finding-body");
    card.replaceChildren(status, heading);
    if (reason.length) card.append(body);
    card.append(externalLink("Open finding ↗", finding.summary_url));
  }
}
