// One page, two modes. Live: every action calls the local server. Replay: the same actions read the
// answers saved by scripts/record_demo.py, in the order they were recorded.
const $ = (id) => document.getElementById(id);
const REPLAY = document.querySelector('meta[name="console-mode"]').content === "replay";
const GUIDE_CHANGE = "inclusive_tiers";
const REVIEWER = "Demo reviewer";

let info;               // rule wording, wrong rules and committed evidence
let state;              // what the server says about approvals, routes and the last replay
let outcomes = [];      // one entry per order: match, mismatch or rejected
let result = null;      // the last finished replay
let group = null;       // the mismatch group being browsed
let index = 0;          // position inside that group
let module = "pricing";
let step = 0;
let lastDrill = null;
let guiding = true;
let busy = false;
let recording = null;
let position = 0;

// ---- talking to the server, or to the recording ----------------------------------------------

async function call(path, body, onLine) {
  if (REPLAY) return recorded(path, body, onLine);
  let response;
  try {
    response = await fetch(path, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw new Error("The local server does not answer. Start it again with: make demo");
  }
  if (onLine && response.ok) return readLines(response, onLine);
  const answer = await response.json();
  if (!response.ok && !("changed" in answer)) throw new Error(`The server refused this: ${JSON.stringify(answer.detail)}`);
  return answer;
}

async function readLines(response, onLine) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    const lines = (rest + value).split("\n");
    rest = lines.pop();
    for (const line of lines) onLine(JSON.parse(line));
  }
}

function recorded(path, body, onLine) {
  const saved = recording.calls[position];
  if (!saved || saved.path !== path || JSON.stringify(saved.body) !== JSON.stringify(body)) {
    throw new Error("This step is not in the recording. Start the guided demo again.");
  }
  position += 1;
  if (onLine) saved.lines.forEach(onLine);
  return structuredClone(saved.answer);
}

// ---- actions ---------------------------------------------------------------------------------

async function act(work) {
  if (busy) return;
  busy = true;
  $("error").hidden = true;
  render();
  try {
    await work();
  } catch (problem) {
    $("error").textContent = problem.message;
    $("error").hidden = false;
  } finally {
    busy = false;
    render();
  }
}

function clearResult() {
  outcomes = [];
  result = group = null;
  $("decision").replaceChildren();
  showEmpty();
}

async function replayAll() {
  clearResult();
  await call("api/replay", {}, (line) => {
    if (line.outcomes) {
      outcomes.push(...line.outcomes);
      drawStrip();
      renderTally();
    } else {
      result = line.result;
      state = result.state;
    }
  });
  if (result.groups.length) openGroup(result.groups[0]);
  else showComparison(result.sample.comparisons.find((c) => c.module === module));
}

async function setChange(name) {
  state = await call("api/change", { change: name });
  clearResult();
  const wrong = info.changes.find((c) => c.name === name);
  if (wrong && wrong.module !== "validation") module = wrong.module;
}

async function approve(name) {
  state = await call("api/approve", { module, by: name });
}

async function cutOver() {
  const answer = await call("api/cutover", { module });
  state = answer.state;
  if (answer.changed) {
    decide("granted", `${title(module)} now runs on the new code.`, ["This is a simulation. No real system was changed."]);
  } else {
    decide("refused", "Cutover refused by the server.", answer.reasons.map(sentence));
  }
}

async function drill() {
  const d = await call("api/drill", { module });
  state = d.state;
  lastDrill = d;
  decide("granted", `Rolled back to the old code in ${d.rollback_ms} ms.`, [
    `${number(d.requests)} simulated requests from ${d.threads} threads: ${number(d.served_by_modern)} answered by the new code, ${number(d.served_by_legacy)} by the old.`,
    `${d.wrong_or_failed} wrong or failed answers.`,
    `${d.started_after_rollback_served_by_modern} of the ${number(d.started_after_rollback)} requests that began after the rollback reached the new code.`]);
}

function decide(kind, heading, reasons) {
  const box = element("div", { className: kind }, element("strong", {}, heading),
    element("ul", {}, ...reasons.map((r) => element("li", {}, r))));
  $("decision").replaceChildren(box);
}

// ---- guided demo -----------------------------------------------------------------------------

const count = (kind) => outcomes.filter((outcome) => outcome === kind).length;
const changedOrders = () => (result ? result.groups.reduce((n, g) => n + g.count, 0) : 0);
const STEPS = [
  { title: "Can the new code replace the old code?", panel: "run-panel",
    text: () => "Nobody fully understands the old order code. So its answers to 600 synthetic orders were recorded, and the new code must give the same ones.",
    button: "Replay all orders", run: replayAll },
  { title: () => `${count("match")} match. Where are the other ${count("rejected")}?`, panel: "order-panel",
    text: () => "They never reach pricing. The old code rejects them first, so there is no price to compare.",
    button: "Show the rejected orders", run: async () => showRejected() },
  { title: () => `Same ${result?.rejected.length} orders, same reasons`, panel: "cutover-panel",
    text: () => "The new code rejects them too. The replay is clean, but the cutover stays locked until someone approves the written rules.",
    button: "Record the approval", run: () => approve(REVIEWER) },
  { title: "Unlocked. Now make a reasonable mistake", panel: "code-panel",
    text: () => "Buying exactly 10 units gets no volume discount. That looks like a bug, so a developer tidies it up.",
    button: "Turn on the wrong rule", run: () => setChange(GUIDE_CHANGE) },
  { title: "The cutover locks again", panel: "order-panel",
    text: () => "The approval still stands, but this version of the code has not been tested. Replay it.",
    button: "Replay all orders", run: replayAll },
  { title: () => `${changedOrders()} orders changed price`, panel: "cutover-panel",
    text: () => "The first different line is marked, with the rule behind it. The comparison was not told what changed. It tried one known mistake for each rule until the answers fitted.",
    button: "Ask for the cutover", run: cutOver },
  { title: "Refused", panel: "cutover-panel",
    text: () => "The server replays the orders itself before every cutover, so the page cannot talk it round. Restore the correct rule and try again.",
    button: "Fix, replay and cut over", run: async () => { await setChange(null); await replayAll(); await cutOver(); } },
  { title: "Cut over. Now go back in a hurry", panel: "cutover-panel",
    text: () => "Send 1,200 simulated requests and roll back halfway through. Every request must still get one correct answer.",
    button: "Roll back during traffic", run: drill },
];

async function nextStep() {
  if (!guiding || step === STEPS.length) return startGuide();
  const current = STEPS[step];
  await act(async () => {
    await current.run();
    step += 1;
  });
  bringIntoView(current.panel);
}

function startGuide() {
  return act(async () => {
    position = 0;
    state = await call("api/reset", {});
    module = "pricing";
    step = 0;
    guiding = true;
    clearResult();
  });
}

function manual(work) {
  guiding = false;
  return act(work);
}

function placeGuide() {
  document.documentElement.style.setProperty("--notice", `${$("replay-notice").offsetHeight}px`);
}

function bringIntoView(id) {
  const box = $(id).getBoundingClientRect();
  const phone = matchMedia("(max-width: 40rem)").matches;   // there the guide is at the bottom
  const bottom = phone ? $("guide").getBoundingClientRect().top : innerHeight;
  const covered = $("replay-notice").offsetHeight + (phone ? 0 : $("guide").offsetHeight) + 8;
  if (box.top >= covered && box.bottom <= bottom) return;
  const top = scrollY + box.top - covered;
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  scrollTo({ top, behavior: calm ? "auto" : "smooth" });
}

// ---- the order view --------------------------------------------------------------------------

function showEmpty() {
  $("order-heading").textContent = "One order, line by line";
  $("order-body").replaceChildren(element("p", { className: "empty" },
    "The old and new output of one order appears here after a replay."));
}

function openGroup(chosen, at = 0) {
  group = chosen;
  index = at;
  showComparison(group.orders[index]);
}

function showComparison(c) {
  $("order-heading").textContent = `${c.id}, ${c.module}`;
  const first = c.rows.findIndex((row) => !row.same);
  const body = element("tbody", {});
  c.rows.forEach((row, n) => {
    const kind = row.same ? "" : n === first ? "differs first" : "differs";
    body.append(element("tr", { className: kind }, element("th", { scope: "row" }, row.label),
      element("td", {}, row.old), element("td", {}, row.new),
      element("td", { className: "verdict" }, row.same ? "same" : "different")));
    if (n === first) body.append(explanation(c));
  });
  const head = element("thead", {}, element("tr", {}, ...["Output line", "Old code", "New code"].map((h) =>
    element("th", { scope: "col" }, h)), element("th", { scope: "col", className: "verdict" }, "Result")));
  $("order-body").replaceChildren(element("p", { className: "facts" }, facts(c.order)),
    element("table", { className: "compare" }, head, body));
}

function explanation(c) {
  const known = info.rules[c.rule];
  const cell = element("td", { colSpan: 4 });
  if (known) {
    cell.append(element("p", {}, element("strong", {}, `First difference. Rule ${c.rule} explains it. `), shorten(known)));
    if (c.also.length) cell.append(element("p", {}, `For this order alone, ${c.also.join(" and ")} would fit too.`));
  } else {
    cell.append(element("p", {}, element("strong", {}, "First difference. "), "No known misreading of a rule gives this answer."));
  }
  return element("tr", { className: "because" }, cell);
}

function showRejected() {
  group = null;
  $("order-heading").textContent = `${result.rejected.length} orders rejected by both versions`;
  $("order-body").replaceChildren(element("ul", { className: "rejects" }, ...result.rejected.map((r) =>
    element("li", {}, element("strong", {}, r.id), element("br"), r.reasons.join("; "),
      element("br"), element("span", { className: "empty" }, facts(r.input))))),
  element("p", { className: "facts" }, "The old code records only “rejected”. The reasons come from its two conditions, written down as VAL-1 and VAL-2."));
}

function facts(order) {
  const lines = order.lines.length === 1 ? "1 line" : `${order.lines.length} lines`;
  return [lines, `region ${order.region}`, `customer ${order.cust_type}`,
    order.promo ? `promo “${order.promo}”` : "no promo", `shipping ${order.ship}`].join(", ");
}

// The spec wording ends with legacy line numbers and the decision, which the page does not need.
const shorten = (text) => text.split(" Legacy `")[0].replace(/QUIRK: (.)/g, (_, letter) => letter.toUpperCase()).replaceAll("`", "");

// ---- drawing ---------------------------------------------------------------------------------

function layout() {
  const width = $("strip").clientWidth;
  const columns = width > 700 ? 75 : 40;
  return { width, columns, pitch: width / columns, rows: Math.ceil((state?.orders ?? 600) / columns) };
}

function drawStrip() {
  const canvas = $("strip"), { width, columns, pitch, rows } = layout();
  const scale = devicePixelRatio || 1, height = rows * pitch;
  canvas.width = width * scale;
  canvas.height = height * scale;
  canvas.style.height = `${height}px`;
  const pen = canvas.getContext("2d"), css = getComputedStyle(document.documentElement);
  const color = (name) => css.getPropertyValue(name).trim();
  pen.scale(scale, scale);
  for (let n = 0; n < state.orders; n += 1) {
    const x = (n % columns) * pitch, y = Math.floor(n / columns) * pitch, size = pitch - 1.5;
    const square = (share) => pen.fillRect(x + (size - size * share) / 2, y + (size - size * share) / 2, size * share, size * share);
    if (outcomes[n] === "match") { pen.fillStyle = color("--yes"); square(0.5); }
    else if (outcomes[n] === "mismatch") { pen.fillStyle = color("--no"); square(1); }
    else if (outcomes[n] === "rejected") { pen.strokeStyle = color("--soft"); pen.lineWidth = 1.5; pen.strokeRect(x + 1, y + 1, size - 2, size - 2); }
    else { pen.fillStyle = color("--line"); square(0.3); }
  }
}

function render() {
  drawStrip();
  renderGuide();
  renderTally();
  renderPager();
  renderCode();
  renderGroups();
  renderCutover();
  for (const id of ["run", "change", "cutover", "ask-anyway", "drill"]) $(id).disabled = busy || REPLAY;
  for (const form of ["approve", "open-order"]) {
    for (const field of $(form).elements) field.disabled = busy || REPLAY;
  }
  if (locked().length) $("cutover").disabled = true;
}

function renderGuide() {
  const button = $("guide-next");
  // Not "disabled": that would drop keyboard focus between steps. Clicks are ignored while busy.
  button.disabled = false;
  button.setAttribute("aria-busy", busy);
  if (!guiding || step === STEPS.length) {
    $("guide-count").textContent = guiding ? "Demo finished" : "Exploring on your own";
    $("guide-title").textContent = guiding ? `${number(lastDrill.requests - lastDrill.wrong_or_failed)} of ${number(lastDrill.requests)} requests got the correct answer` : "Try any wrong rule, then replay";
    $("guide-text").textContent = guiding
      ? "A clean replay proves the versions agree on these orders, not on every order. The limits are in the README."
      : "Each rule in the specs has one wrong version to try. The guided demo starts from the beginning.";
    button.textContent = "Start the guided demo again";
    return;
  }
  const current = STEPS[step];
  $("guide-count").textContent = `Step ${step + 1} of ${STEPS.length}${REPLAY ? " (recorded)" : ""}`;
  $("guide-title").textContent = typeof current.title === "function" ? current.title() : current.title;
  $("guide-text").textContent = current.text();
  button.textContent = busy ? "Working" : current.button;
}

function renderTally() {
  $("order-count").textContent = state.orders;
  let text = "Nothing compared yet. Run the replay to test the new code.";
  if (busy && !result && outcomes.length) text = `${outcomes.length} of ${state.orders} orders compared.`;
  if (result) {
    text = `${count("match")} same, ${count("mismatch")} different, ${count("rejected")} rejected by both. `
      + `${state.orders} orders in ${result.seconds} s.`;
  }
  $("tally").textContent = text;
  $("strip").setAttribute("aria-label", result ? `One mark per order. ${text}` : "No replay yet");
}

function renderPager() {
  $("pager").hidden = !group;
  if (!group) return;
  $("position").textContent = `${index + 1} of ${group.count}`;
  $("previous").disabled = index === 0;
  $("next").disabled = index === group.count - 1;
}

function renderCode() {
  $("change").value = state.change ?? "";
  const wrong = info.changes.find((c) => c.name === state.change);
  if (!wrong) {
    $("code-diff").replaceChildren(element("p", {}, "The new code as it is in the repository."));
    return;
  }
  const lines = wrong.code.lines.map((line) => element("pre", {},
    element("del", {}, `- ${line.old}`), element("ins", {}, `+ ${line.new}`)));
  $("code-diff").replaceChildren(element("p", {}, `Wrong on purpose, in memory only. ${wrong.code.file}, line ${wrong.code.lines[0].number}:`), ...lines);
}

function renderGroups() {
  if (!result) {
    $("groups").replaceChildren(element("p", { className: "empty" }, "Run the replay to see them."));
  } else if (!result.groups.length) {
    $("groups").replaceChildren(element("p", {}, "None. Every answer is the same."));
  } else {
    $("groups").replaceChildren(element("ul", {}, ...result.groups.map((g) => {
      const button = element("button", { type: "button" }, element("strong", {}, g.rule), element("span", {}, `${g.count} orders`));
      button.addEventListener("click", () => { openGroup(g); render(); bringIntoView("order-panel"); });
      return element("li", {}, button, element("p", { className: "empty" }, title(g.orders[0].module)));
    })));
  }
}

function locked() {
  const m = state.modules[module], reasons = [];
  if (m.spec !== "approved") reasons.push("spec");
  if (m.mismatched !== 0) reasons.push("replay");
  return reasons;
}

function renderCutover() {
  const m = state.modules[module], reasons = locked();
  for (const tab of document.querySelectorAll("[data-module]")) {
    tab.setAttribute("aria-pressed", tab.dataset.module === module);
  }
  const check = (kind, sign, text) => element("li", { className: kind }, element("b", { ariaHidden: "true" }, sign), element("span", {}, text));
  $("checks").replaceChildren(
    m.spec === "approved" ? check("done", "✓", `Spec approval recorded by ${m.reviewer}`) : check("open", "○", "Spec not approved yet"),
    m.mismatched === null ? check("open", "○", "This code has not been replayed")
      : m.mismatched === 0 ? check("done", "✓", "Replay is clean")
        : check("bad", "✕", `Replay found ${m.mismatched} different orders`));
  $("approve").hidden = m.spec === "approved";
  const modern = m.route === "modern";
  $("route").textContent = `Answering ${module} requests: ${modern ? "new code" : "old code"}`;
  $("cutover").hidden = modern;
  $("cutover").textContent = reasons.length ? "Cutover locked" : `Cut over ${module}`;
  $("drill").hidden = !modern;
  $("ask-anyway").hidden = modern || !reasons.length || REPLAY;
}

// ---- small helpers ---------------------------------------------------------------------------

function element(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children);
  return node;
}
const title = (word) => word[0].toUpperCase() + word.slice(1);
const sentence = (text) => `${title(text)}.`;
const number = (n) => n.toLocaleString("en-US");

// ---- start -----------------------------------------------------------------------------------

function connect() {
  $("guide-next").addEventListener("click", nextStep);
  $("run").addEventListener("click", () => manual(replayAll));
  $("change").addEventListener("change", (event) => {
    const chosen = event.target.value || null;   // read it now: drawing the page resets the list
    manual(() => setChange(chosen));
  });
  $("cutover").addEventListener("click", () => manual(cutOver));
  $("ask-anyway").addEventListener("click", () => manual(cutOver));
  $("drill").addEventListener("click", () => manual(drill));
  $("approve").addEventListener("submit", (event) => {
    event.preventDefault();
    manual(() => approve($("reviewer").value));
  });
  $("open-order").addEventListener("submit", (event) => {
    event.preventDefault();
    openOrder(Number($("order-number").value));
  });
  $("previous").addEventListener("click", () => { openGroup(group, index - 1); render(); });
  $("next").addEventListener("click", () => { openGroup(group, index + 1); render(); });
  for (const tab of document.querySelectorAll("[data-module]")) {
    tab.addEventListener("click", () => { module = tab.dataset.module; $("decision").replaceChildren(); render(); });
  }
  $("strip").addEventListener("click", (event) => {
    const { columns, pitch } = layout();
    openOrder(Math.floor(event.offsetY / pitch) * columns + Math.floor(event.offsetX / pitch) + 1);
  });
  addEventListener("resize", () => { drawStrip(); placeGuide(); });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", drawStrip);
}

function openOrder(n) {
  if (!result || busy) return;
  const id = `ORD-${String(n).padStart(5, "0")}`;
  for (const g of result.groups) {
    const at = g.orders.findIndex((o) => o.id === id);
    if (at >= 0) { openGroup(g, at); render(); return; }
  }
  if (outcomes[n - 1] === "rejected") { showRejected(); render(); return; }
  if (REPLAY) return;   // the recording holds the different and the rejected orders only
  manual(async () => {
    const found = await call(`api/order/${id}`);
    group = null;
    showComparison(found.comparisons.find((c) => c.module === module));
  });
}

async function main() {
  try {
    if (REPLAY) {
      recording = await (await fetch("replay.json")).json();
      info = recording.start;
      $("replay-notice").textContent = `Recorded run from ${recording.recorded_at.slice(0, 10)}. These are saved answers. No server is running, so only the guided demo and the saved orders respond.`;
      $("replay-notice").hidden = false;
    } else {
      info = await call("api/start");
    }
    state = info.state;
    for (const c of info.changes) $("change").append(element("option", { value: c.name }, `Wrong ${c.rule}: ${c.title}`));
    const e = info.evidence;
    $("evidence").textContent = `Saved results from the repository: ${number(e.generated)} further generated orders gave ${e.generated_mismatches} differences. The recording catches ${e.mutants_caught} of ${e.mutants} automatic code changes.`;
    connect();
    placeGuide();
    await startGuide();
  } catch (problem) {
    $("guide-title").textContent = "The page could not start";
    $("guide-text").textContent = REPLAY ? "The recording did not load. Reload the page to try again." : problem.message;
    $("guide-next").hidden = true;
  }
}

main();
