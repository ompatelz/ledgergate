"use strict";
// Ledger text is untrusted: it is only ever inserted with textContent, never as HTML.
let token = "";
let role = "";
let flags = [];
const $ = (id) => document.getElementById(id);
const TOOLS = ["who_owes_us", "search_payments", "suspicious_payments", "bank_change_history", "read_audit_log"];
const DEFAULTS = {
  who_owes_us: { limit: 5 },
  search_payments: { limit: 5 },
  suspicious_payments: { limit: 5 },
  bank_change_history: {},
  read_audit_log: { limit: 10 },
};
const REASONS = {
  duplicate: "Same invoice reference, or same amount within 7 days",
  bank_change: "First payment to this account, or a changed account first paid in the last 30 days",
  unusual_amount: "Over 3 times the vendor's usual or earliest amounts",
  unusual_time: "Weekend, or outside 07:00 to 19:00",
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const money = (value) => value.toLocaleString("en-US", { minimumFractionDigits: 2 });

async function api(path, body, method = body === undefined ? "GET" : "POST") {
  const session = token;
  const response = await fetch(path, {
    method,
    headers: { Authorization: `Bearer ${session}`, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json();
  // A reply that arrives after sign-out or a role change must never be drawn.
  if (session !== token) throw new Error("session changed");
  if (!response.ok) throw Object.assign(new Error(data.detail || response.statusText), { status: response.status });
  return data;
}

// Gate diagram: only ever driven by what the server actually answered.
function light(state, message) {
  const gate = $("gate");
  gate.dataset.state = "idle";
  void gate.offsetWidth; // restart the CSS animations
  gate.dataset.state = state;
  $("verdict").dataset.state = state;
  $("verdict").textContent = message;
}

async function gated(label, request) {
  const caller = role;
  try {
    const data = await request();
    const count = data.count === undefined ? "" : `, ${data.count} record${data.count === 1 ? "" : "s"}`;
    light("allow", `Allowed: ${caller} ran ${label}${count}. Logged.`);
    return data;
  } catch (error) {
    if (error.status === 403) light("deny", `Denied: ${error.message}. The attempt is logged.`);
    else if (error.status === 422) light("warn", `Rejected: ${error.message}. The attempt is logged.`);
    else if (error.message !== "session changed") light("warn", `Failed: ${error.message}`);
    throw error;
  }
}

const tool = (name, args) => gated(name, () => api(`api/tools/${encodeURIComponent(name)}`, args));

function table(target, records) {
  target.replaceChildren();
  if (!records.length) {
    target.textContent = "No records matched.";
    return;
  }
  const grid = el("table");
  const columns = Object.keys(records[0]);
  const head = grid.createTHead().insertRow();
  for (const name of columns) {
    const th = el("th", "", name.replaceAll("_", " "));
    th.scope = "col";
    head.append(th);
  }
  const body = grid.createTBody();
  for (const record of records) {
    const row = body.insertRow();
    for (const name of columns) {
      const value = record[name];
      const cell = row.insertCell();
      cell.className = name;
      if (name === "amount" || name === "amount_outstanding") cell.textContent = money(value);
      else cell.textContent = Array.isArray(value) ? value.join(", ") : value;
      if (name === "record_ids" || name === "hash" || name === "prev_hash") cell.title = cell.textContent;
    }
  }
  target.append(grid);
}

async function run(name, args) {
  $("result-section").hidden = false;
  $("result-title").textContent = `Result of ${name}`;
  try {
    table($("result"), (await tool(name, args)).records);
  } catch (error) {
    $("result").textContent = error.message;
  }
  // Stacked layout: the answer is below the fold, so take the reader (and keyboard focus) to it.
  if (matchMedia("(max-width: 62rem)").matches) {
    $("result").focus({ preventScroll: true });
    $("result-section").scrollIntoView();
  }
}

function caseFile(r) {
  const card = el("article", "case");
  card.append(el("p", "tab", `Payment ${r.payment_id}`));
  const body = el("div", "sheet");
  body.append(el("h3", "", r.counterparty), el("p", "sum", money(r.amount)));
  const facts = el("dl");
  for (const [term, value] of [
    ["Paid", r.paid_at.replace("T", " ").slice(0, 16)],
    ["Invoice", r.invoice_ref],
    ["Account", r.account_ref],
    ["Model score", r.score === null ? "rules only" : r.score.toFixed(2)],
  ]) {
    const pair = el("div");
    pair.append(el("dt", "", term), el("dd", "", value));
    facts.append(pair);
  }
  const reasons = el("ul", "reasons");
  for (const reason of r.reasons) {
    const item = el("li");
    item.append(el("strong", "", reason.replaceAll("_", " ")), el("span", "", REASONS[reason] || ""));
    reasons.append(item);
  }
  body.append(facts, reasons);
  if (r.untrusted_memo) body.append(el("p", "memo", `Memo (untrusted): ${r.untrusted_memo}`));
  card.append(body);
  return card;
}

function drawCases(all) {
  $("flagged").replaceChildren(...(all ? flags : flags.slice(0, 6)).map(caseFile));
  $("more").hidden = all || flags.length <= 6;
  $("more").textContent = `Show all ${flags.length}`;
}

async function loadCases(args) {
  try {
    flags = (await tool("suspicious_payments", args)).records;
    $("flagged-hint").textContent =
      `${flags.length} newest flagged payments, for a person to check. Model score means "resembles the training anomalies" and can be low for a payment the rules flag.`;
    drawCases(false);
  } catch (error) {
    $("flagged-hint").textContent = error.message;
  }
}

function block(entry, older, brokenId) {
  const item = el("li", "block");
  if (entry.id === brokenId) item.classList.add("broken");
  if (older && entry.prev_hash !== older.hash) item.classList.add("unlinked");
  const top = el("p", "line");
  top.append(el("span", `chip ${entry.outcome}`, entry.outcome), el("strong", "", entry.tool),
    el("span", "meta", `#${entry.id}, ${entry.role} via ${entry.channel}, ${entry.at.slice(11, 19)} UTC`));
  const hashes = el("p", "hashes", `prev ${entry.prev_hash.slice(0, 12) || "(first entry)"}   hash ${entry.hash.slice(0, 12)}`);
  item.append(top, hashes);
  if (entry.id === brokenId) item.append(el("p", "why", "Contents no longer match this hash."));
  return item;
}

async function loadChain(brokenId) {
  try {
    const records = (await tool("read_audit_log", { limit: 25 })).records;
    $("audit").replaceChildren(...records.map((entry, i) => block(entry, records[i + 1], brokenId)));
    const bad = $("audit").querySelector(".broken");
    if (bad) $("audit").scrollTop = bad.offsetTop - $("audit").offsetTop - 60;
  } catch (error) {
    $("audit").replaceChildren(el("li", "", error.message));
  }
}

function reset() {
  token = role = "";
  flags = [];
  for (const id of ["console", "result-section", "flagged-section", "audit-section", "signout", "more"]) $(id).hidden = true;
  for (const id of ["result", "flagged", "audit", "keys", "seal", "flagged-hint"]) $(id).replaceChildren();
  delete $("seal").dataset.state;
  $("who").textContent = "Locked";
  $("who").classList.remove("open");
  $("gate-role").textContent = "role check";
  light("idle", "Sign in, then make a call. The gate shows the server's answer.");
}

$("login").addEventListener("submit", async (event) => {
  event.preventDefault();
  const entered = $("token").value.trim();
  reset();
  token = entered;
  $("token").value = "";
  try {
    const me = await api("api/me");
    role = me.role;
    $("status").textContent = `Signed in as ${role}.`;
    $("who").textContent = `Role: ${role}`;
    $("who").classList.add("open");
    $("gate-role").textContent = role;
    $("signout").hidden = false;
    $("tool").replaceChildren(...TOOLS.map((name) => new Option(name)));
    for (const name of TOOLS) {
      const allowed = me.tools.includes(name);
      const key = el("button", allowed ? "key" : "key locked", name);
      key.type = "button";
      // Locked keys stay clickable: the refusal comes from the server, not from this page.
      key.title = allowed ? `Run ${name}` : `${name}: not in your role. Press to see the gate refuse it.`;
      key.setAttribute("aria-label", key.title);
      key.addEventListener("click", () => {
        $("tool").value = name;
        // Built per press, so a vendor name seen by one role is never carried into the next.
        const args = name === "bank_change_history" ? { vendor: flags[0]?.counterparty || "vendor name" } : DEFAULTS[name];
        $("args").value = JSON.stringify(args);
        run(name, args);
      });
      $("keys").append(key);
    }
    $("console").hidden = false;
    light("idle", "Unlocked. Press a tool. Dashed ones are outside your role.");
    if (me.tools.includes("suspicious_payments")) {
      $("flagged-section").hidden = false;
      await loadCases({ limit: 25 });
    }
    if (me.tools.includes("read_audit_log")) {
      $("audit-section").hidden = false;
      await loadChain();
    }
  } catch (error) {
    if (error.message === "session changed") return;
    reset();
    $("status").textContent = error.message;
  }
});

$("signout").addEventListener("click", () => {
  reset();
  $("status").textContent = "Signed out.";
  $("token").focus();
});

$("try").addEventListener("submit", (event) => {
  event.preventDefault();
  let args;
  try {
    args = JSON.parse($("args").value || "{}");
  } catch {
    light("warn", "Not sent: arguments must be valid JSON.");
    return;
  }
  run($("tool").value, args);
});

$("more").addEventListener("click", () => {
  drawCases(true);
  // The button hides itself; move focus to the first newly shown case so it is not lost.
  const next = $("flagged").children[6];
  next.tabIndex = -1;
  next.focus();
});
$("refresh").addEventListener("click", () => loadChain());

$("verify").addEventListener("click", async () => {
  try {
    const result = await gated("verify_audit_chain", () => api("api/audit/verify", undefined, "POST"));
    await loadChain(result.first_broken_id);
    $("seal").dataset.state = result.intact ? "allow" : "deny";
    $("seal").textContent = result.intact
      ? `Chain intact: ${result.entries} entries checked.`
      : `Chain broken at entry #${result.first_broken_id} (${result.entries} entries checked).`;
  } catch (error) {
    $("seal").textContent = error.message;
  }
});

fetch("health").then((r) => r.json()).then((health) => {
  if (health.data === "loaded") $("source").textContent = "Your loaded data";
});
