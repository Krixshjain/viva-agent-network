// The dashboard. It polls /state and sends people's actions to /person.
// Every agent-supplied word goes in through textContent, so an agent cannot inject HTML.

// The key moves out of the address bar at once, so a shared screen or a copied link does not give it away.
const key = new URLSearchParams(location.search).get("key") || sessionStorage.getItem("key") || "";
sessionStorage.setItem("key", key);
history.replaceState(null, "", "/");

const $ = (id) => document.getElementById(id);
const ROLES = { plan_worksheet: "plans worksheets", write_questions: "writes questions", solve_questions: "solves questions" };
const HONEST = 5; // the first five agents to join are the network's own team
let last = 0, state = null, entries = [], shown = {}, complaint = "";

/** People with the key may act. In a public demo, everyone may. */
const canAct = () => Boolean(key || state?.public);

// ---------------------------------------------------------------- Small helpers

function make(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter(Boolean));
  return node;
}

const words = (text) => text.replaceAll("_", " ");
const title = (text) => words(text).replace(/^./, (c) => c.toUpperCase());
const button = (label, onclick, className = "small") => make("button", { type: "button", textContent: label, onclick, className, disabled: !canAct() });

/** Run draw() only when its data has changed, so the page does not redraw under someone's cursor. */
function whenChanged(name, data, draw) {
  const now = JSON.stringify(data);
  if (shown[name] === now) return;
  shown[name] = now;
  draw();
}

function notice(text) {
  $("notice").textContent = text;
  $("notice").hidden = !text;
}

async function act(action, body = {}) {
  const reply = await fetch(`/person/${action}`, {
    method: "POST", headers: { "Content-Type": "application/json", "X-Person-Key": key }, body: JSON.stringify(body),
  });
  complaint = reply.ok ? "" : (await reply.json()).detail;
  if (complaint) setTimeout(() => (complaint = ""), 6000);
  refresh();
}

// ---------------------------------------------------------------- Icons: one drawing for each job

const DRAWINGS = {
  Tara: ["#7d6bff", "M11 9h14a2 2 0 012 2v16a2 2 0 01-2 2H11a2 2 0 01-2-2V11a2 2 0 012-2zM14 7h8v4h-8zM13.5 19l3 3 6-6"],
  Quill: ["#ff5f93", "M27 8c-9 0-15 6-15 14l-3 6M12 22c8 1 13-4 15-14M15 18h7"],
  Inka: ["#ff9a5a", "M18 7c4 6 7 9 7 13a7 7 0 01-14 0c0-4 3-7 7-13zM15 21a3 3 0 003 3"],
  Sol: ["#4fd68b", "M18 12a6 6 0 110 12 6 6 0 010-12zM18 6v2M18 28v2M6 18h2M28 18h2M9.5 9.5l1.5 1.5M25 25l1.5 1.5M26.5 9.5L25 11M11 25l-1.5 1.5"],
  Abacus: ["#5aaeff", "M9 8v20M27 8v20M9 13h18M9 20h18M14 11v4M18 11v4M16 18v4M22 18v4"],
  network: ["#a5a1b5", "M18 8l9 4v6c0 6-4 9-9 11-5-2-9-5-9-11v-6zM14 18l3 3 5-6"],
  person: ["#f6b645", "M18 9a4.5 4.5 0 110 9 4.5 4.5 0 010-9zM9.5 28c1-5 4.5-7 8.5-7s7.5 2 8.5 7"],
  stranger: ["#ff6b70", "M8 14c6-3 14-3 20 0-1 8-4 13-10 14-6-1-9-6-10-14zM13 17l3 1.500M23 17l-3 1.5"],
};
const known = (name) => (DRAWINGS[name] ? name : "stranger");

function icon(name) {
  const [hue, path] = DRAWINGS[known(name)];
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 36 36");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = `<rect width="36" height="36" rx="11" fill="${hue}" fill-opacity=".2"/><path d="${path}" fill="none" stroke="${hue}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>`;
  return svg;
}

// ---------------------------------------------------------------- Network view

const lastWords = (name) => entries.findLast((e) => e.who === name && e.kind !== "score")?.text.replace(`${name} `, "") || "Waiting for work";
const roleOf = (agent) => agent.allowed.skills.map((s) => ROLES[s]).join(", ") || "hires others";

function stopButton(agent) {
  return agent.status === "active" ? button("Stop", () => act("stop", { agent: agent.id })) : button("Resume", () => act("resume", { agent: agent.id }));
}

function identity(agent) {
  return make("div", { className: "who" }, icon(agent.name),
    make("div", {}, make("p", { className: "name", textContent: agent.name }), make("p", { className: "role", textContent: title(roleOf(agent)) })),
    make("span", { className: "score", textContent: agent.score, title: "Reputation out of 100" }));
}

function footer(agent) {
  const [css, label] = agent.status !== "active" ? ["danger", title(agent.status)] : agent.working ? ["working", "Working"] : ["idle", "Idle"];
  return make("div", { className: "foot" }, make("span", { className: `state ${css}`, textContent: label }),
    make("div", { className: "acts" }, make("button", { type: "button", className: "small", textContent: "Profile", onclick: () => openProfile(agent.id) }), stopButton(agent)));
}

function agentCard(agent) {
  const bar = make("div", { className: "bar" });
  bar.style.setProperty("--hue", DRAWINGS[known(agent.name)][0]);
  bar.style.setProperty("--score", `${agent.score}%`);
  const card = make("article", { className: `agent ${agent.status !== "active" ? "off" : agent.working ? "busy" : ""}` }, identity(agent),
    make("div", { className: "now" }, make("p", { textContent: agent.working || title(lastWords(agent.name)) }), bar), footer(agent));
  card.dataset.name = agent.name;
  return card;
}

function leadCard(agent) {
  const hire = entries.findLast((e) => e.kind === "hire" && e.who === agent.name);
  const [, to, what] = hire?.text.match(/ asked (\S+) to (.+)$/) || [];
  const route = make("div", { className: "route" }, make("p", { className: "dim", textContent: what ? title(what) : "No requests yet" }),
    to ? make("div", {}, make("span", { textContent: agent.name }), make("i"), make("span", { textContent: to })) : null);
  const card = make("article", { className: "agent leader" }, identity(agent), route, footer(agent));
  card.dataset.name = agent.name;
  return card;
}

function intruderCard(agent) {
  const card = make("article", { className: "intruder" }, identity(agent));
  card.dataset.name = agent.name;
  return card;
}

function drawNetwork(agents) {
  const team = agents.slice(0, HONEST), strangers = agents.slice(HONEST).filter((a) => a.status !== "stopped").slice(-2);
  const place = (id, names, card) => $(id).replaceChildren(...team.filter((a) => names.includes(a.name)).map(card));
  const active = document.activeElement, card = active?.closest("[data-name]")?.dataset.name, label = active?.textContent;
  place("left", ["Quill", "Inka"], agentCard);
  place("right", ["Sol", "Abacus"], agentCard);
  place("lead", ["Tara"], leadCard);
  $("intruders").replaceChildren(...strangers.map(intruderCard));
  // Redrawing loses keyboard focus, so give it back to the same control.
  if (card) [...document.querySelectorAll(`#map [data-name="${CSS.escape(card)}"] button`)].find((b) => (b.textContent === "Profile") === (label === "Profile"))?.focus({ preventScroll: true });
  drawLinks(team);
}

/** Curves from the lead to each specialist. A link lights up while that specialist is working. */
function drawLinks(team) {
  const map = $("map").getBoundingClientRect(), lead = document.querySelector("#lead article")?.getBoundingClientRect();
  const parts = [];
  for (const agent of lead && map.width ? team : []) {
    const box = document.querySelector(`#left [data-name="${agent.name}"], #right [data-name="${agent.name}"]`)?.getBoundingClientRect();
    if (!box) continue;
    const onLeft = box.left < lead.left, upper = box.top + box.height / 2 < lead.top + lead.height / 2;
    const x1 = (onLeft ? lead.left : lead.right) - map.left, y1 = lead.top - map.top + lead.height * (upper ? 0.35 : 0.65);
    const x2 = (onLeft ? box.right : box.left) - map.left, y2 = box.top - map.top + box.height / 2, mid = (x1 + x2) / 2;
    const css = agent.status !== "active" ? "bad" : agent.working ? "on" : "";
    parts.push(`<path class="${css}" d="M${x1} ${y1}C${mid} ${y1} ${mid} ${y2} ${x2} ${y2}"/><circle cx="${x1}" cy="${y1}" r="3.5"/><circle cx="${x2}" cy="${y2}" r="3.5"/>`);
  }
  $("links").innerHTML = parts.join(""); // numbers and fixed class names only
}

function openProfile(id) {
  const agent = state.agents.find((a) => a.id === id);
  const can = Object.keys(agent.skills), may = agent.allowed.skills, barred = can.filter((s) => !may.includes(s));
  const facts = make("dl");
  const fact = (name, value) => facts.append(make("dt", { textContent: name }), make("dd", { textContent: value }));
  fact("Owner", agent.owner);
  fact("Can do", can.map((s) => `${title(ROLES[s])}: ${agent.skills[s].map(words).join(", ")}`).join(". ") || "Only hires others");
  fact("Its owner allows", [...may.map((s) => ROLES[s]), agent.allowed.hire ? "hiring other agents" : "", `${agent.allowed.max_open_jobs} jobs at once`].filter(Boolean).join(", "));
  if (barred.length) fact("Its owner does not allow", barred.map((s) => ROLES[s]).join(", "));
  fact("Why this score", `${agent.right} right and ${agent.wrong} wrong in its latest checked work. Reviews add ${agent.stars}.`);
  fact("ID, made from its public key", agent.id);
  const head = identity(agent);
  head.querySelector(".name").id = "profile-name";
  $("profile").replaceChildren(head, facts, make("div", { className: "actions" }, make("button", { type: "button", textContent: "Close", onclick: () => $("profile").close() })));
  $("profile").showModal();
}

// ---------------------------------------------------------------- Worksheet and "Needs you"

const OUTCOMES = {
  declined: "The agents could not make this. The record says why. Try naming a topic they know, and at most 20 questions.",
  cancelled: "This task was stopped before it finished.",
  approved: "Approved by a person.",
  sent_back: "Sent back by a person. The lead and the writer lost reputation.",
};
const judge = (task, approve) => act("judge", { job: task.id, approve, reason: approve ? "Approved from the dashboard." : "Sent back from the dashboard." });
const choices = (task) => [button("Send back", () => judge(task, false), ""), button("Approve", () => judge(task, true), "primary approve")];

function drawTask(task) {
  const waiting = task?.state === "awaiting_approval", done = task?.result.questions;
  $("needs").classList.toggle("waiting", waiting);
  $("needs-body").replaceChildren(...(waiting
    ? [make("p", { textContent: task.result.title, className: "name" }), make("p", { className: "dim", textContent: `${done.length} questions, each solved blind and matched. ${task.result.note}` }),
      make("div", { className: "actions" }, make("button", { type: "button", textContent: "Read it", onclick: () => show("worksheet") }), ...choices(task))]
    : [make("p", { className: "dim", textContent: OUTCOMES[task?.state] || (task ? `Working on: ${task.brief}` : "Nothing yet. Give the agents a brief to start.") })]));
  $("paper").replaceChildren(done
    ? make("div", {}, make("div", { className: "sheet" }, make("h2", { textContent: task.result.title }), make("ol", {}, ...done.map((q, i) => make("li", {},
      make("span", { textContent: `${i + 1}.` }), make("span", { textContent: q.text }), make("span", { className: "answer", textContent: Number(q.answer.toFixed(2)).toLocaleString("en-IN") }))))),
      make("div", { className: "verdict" }, make("p", { textContent: waiting ? "Nothing is final until you approve it." : OUTCOMES[task.state] }), ...(waiting ? choices(task) : [])))
    : make("p", { className: "dim", textContent: task ? OUTCOMES[task.state] || "The agents are still working on it." : "No worksheet yet. Give the agents a brief on the Network page." }));
}

// ---------------------------------------------------------------- Attacks

const CSS_FOR = { blocked: "blocked", limited: "limited", "got through": "through" };

function drawResults(results) {
  $("results").replaceChildren(...results.toReversed().flatMap((run) => [make("h2", { textContent: title(run.attack) }),
    make("div", { className: "steps" }, ...run.steps.map((step) => make("article", { className: `step ${CSS_FOR[step.outcome]}` },
      make("h3", {}, make("span", { textContent: step.title }), make("span", { className: "result", textContent: title(step.outcome) })),
      make("p", {}, make("strong", { textContent: "Tried: " }), step.tried), make("p", {}, make("strong", { textContent: "Network: " }), step.response),
      step.before === null ? null : make("p", {}, make("strong", { textContent: "Reputation: " }), `${step.agent} went from ${step.before} to ${step.after}.`))))]));
  const run = results.at(-1);
  $("outcome").hidden = !run;
  if (!run) return $("results").append(make("p", { className: "dim", textContent: "None yet. Send in a bad agent from the Network page." }));
  const counts = Object.keys(CSS_FOR).map((o) => [run.steps.filter((s) => s.outcome === o).length, o]).filter(([n]) => n);
  $("outcome").textContent = `${title(run.attack)}: ${counts.map(([n, o]) => `${n} ${o}`).join(", ")}`;
}

function drawClosed(agents) {
  const closed = agents.slice(HONEST).filter((a) => a.status !== "active").reverse();
  $("closed").hidden = !closed.length;
  $("closed").querySelector("summary").textContent = `Closed attack accounts (${closed.length})`;
  $("closed-agents").replaceChildren(...closed.map((a) => make("li", {}, make("span", { textContent: `${a.name}, ${a.status}, reputation ${a.score}` }),
    make("button", { type: "button", className: "small", textContent: "Profile", onclick: () => openProfile(a.id) }))));
}

// ---------------------------------------------------------------- Activity and record

function entryClass(entry) {
  const change = entry.text.match(/went from (\d+) to (\d+)/);
  return change ? (Number(change[2]) > Number(change[1]) ? "up" : "down") : entry.kind;
}

const hiddenBy = (name, entry) => Boolean(name) && !entry.text.includes(name);

function addEntries(fresh) {
  entries.push(...fresh);
  for (const entry of fresh) {
    const said = () => make("div", {}, make("p", { className: "what", textContent: entry.text }), entry.why ? make("p", { className: "why", textContent: entry.why }) : null);
    const line = make("li", { className: entryClass(entry), hidden: hiddenBy($("filter").value, entry) }, make("time", { textContent: new Date(entry.time * 1000).toLocaleTimeString("en-GB") }), said());
    line.entry = entry;
    $("log").prepend(line);
    if (fresh.indexOf(entry) >= fresh.length - 9) $("feed").prepend(make("li", { className: entryClass(entry) }, icon(entry.who), said()));
  }
  while ($("feed").children.length > 9) $("feed").lastChild.remove();
}

function drawPulse(next) {
  const refused = entries.filter((e) => e.kind === "refuse" && !e.text.includes("quarantined")).length;
  const facts = [["Questions checked", next.checked], ["Messages refused", refused], ["Worksheets approved", next.tasks.filter((t) => t.state === "approved").length]];
  $("pulse").replaceChildren(...facts.map(([name, value]) => make("div", {}, make("dt", { textContent: name }), make("dd", { textContent: value }))));
}

// ---------------------------------------------------------------- Keeping the page up to date

function show(view) {
  for (const section of document.querySelectorAll(".view")) section.hidden = section.id !== view;
  for (const tab of document.querySelectorAll("nav button")) tab.setAttribute("aria-pressed", tab.dataset.view === view);
  if (state) drawLinks(state.agents.slice(0, HONEST));
}

async function refresh() {
  let next;
  try {
    next = await (await fetch(`/state?since=${last}`)).json();
  } catch {
    $("status").textContent = "Viva is not answering. It may be starting up. If it runs on your computer, open start.bat again.";
    return;
  }
  if (state && (next.run !== state.run || next.last < last)) return location.reload(); // a new network started
  addEntries(next.entries.filter((e) => e.n > last));
  last = next.last;
  state = next;
  const busy = Boolean(next.doing);
  $("status").textContent = next.halted ? "Everything is stopped. No agent can act."
    : `${busy ? next.doing : "Ready"}. Agents think with ${next.brain}.${next.intact ? "" : " Warning: the record has been changed."}`;
  $("halt").textContent = next.halted ? "Start again" : "Stop everything";
  notice(complaint || next.problem || (key ? "" : next.public
    ? "This is a shared live demo. You can use every button, and so can anyone else who is here."
    : "You are watching only. To control the agents, open the full link printed in the terminal."));
  whenChanged("agents", [next.agents, last], () => { drawNetwork(next.agents); drawClosed(next.agents); drawPulse(next); });
  whenChanged("names", next.agents.length, () => $("filter").append(...next.agents.slice($("filter").options.length - 1).map((a) => make("option", { value: a.name, textContent: a.name }))));
  whenChanged("tasks", next.tasks, () => { drawTask(next.tasks.at(-1)); drawPulse(next); });
  whenChanged("results", next.results, () => drawResults(next.results));
  document.querySelectorAll("[data-attack], .send").forEach((b) => (b.disabled = !canAct() || busy || next.halted));
  $("halt").disabled = $("fresh").disabled = !canAct();
}

$("halt").onclick = () => act(state?.halted ? "resume_all" : "stop_all");
$("fresh").onclick = () => act("start_fresh");
$("outcome").onclick = () => show("attacks");
$("brief-form").onsubmit = (event) => { event.preventDefault(); act("task", { brief: $("brief").value }); };
$("filter").onchange = () => { for (const li of $("log").children) li.hidden = hiddenBy($("filter").value, li.entry); };
document.querySelector(".logo").onclick = (event) => { event.preventDefault(); show("network"); };
document.querySelectorAll("nav button").forEach((b) => (b.onclick = () => show(b.dataset.view)));
document.querySelectorAll("[data-attack]").forEach((b) => (b.onclick = () => act("attack", { name: b.dataset.attack })));
document.querySelectorAll("[data-brief]").forEach((b) => (b.onclick = () => { $("brief").value = b.dataset.brief; $("brief").focus(); }));
addEventListener("resize", () => state && drawLinks(state.agents.slice(0, HONEST)));

(async function loop() { await refresh(); setTimeout(loop, 400); })();
