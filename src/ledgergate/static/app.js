"use strict";
// Ledger text is untrusted: it is only ever inserted with textContent, never as HTML.
let token = "";
const $ = (id) => document.getElementById(id);

async function api(path, body) {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || response.statusText);
  return data;
}

function table(target, records) {
  target.replaceChildren();
  if (!records.length) {
    target.textContent = "No records.";
    return;
  }
  const el = document.createElement("table");
  const columns = Object.keys(records[0]);
  const head = el.createTHead().insertRow();
  for (const name of columns) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = name.replaceAll("_", " ");
    head.append(th);
  }
  const body = el.createTBody();
  for (const record of records) {
    const row = body.insertRow();
    for (const name of columns) {
      const value = record[name];
      const cell = row.insertCell();
      cell.className = name;
      if (name === "reasons" || name === "outcome") {
        for (const item of [].concat(value)) {
          const chip = document.createElement("span");
          chip.className = name === "outcome" ? `chip ${item}` : "chip";
          chip.textContent = item.replaceAll("_", " ");
          cell.append(chip);
        }
      } else if (name === "amount" || name === "amount_outstanding") {
        cell.textContent = value.toLocaleString("en-US", { minimumFractionDigits: 2 });
      } else {
        cell.textContent = Array.isArray(value) ? value.join(", ") : value;
        if (name === "record_ids") cell.title = cell.textContent;
      }
    }
  }
  target.append(el);
}

async function show(target, tool, args) {
  try {
    table(target, (await api(`/api/tools/${encodeURIComponent(tool)}`, args)).records);
  } catch (error) {
    target.textContent = error.message;
  }
}

$("login").addEventListener("submit", async (event) => {
  event.preventDefault();
  token = $("token").value.trim();
  for (const id of ["flagged-section", "try-section", "audit-section"]) $(id).hidden = true;
  try {
    const me = await api("/api/me");
    $("status").textContent = `Signed in as ${me.role}.`;
    $("tool").replaceChildren(...me.tools.map((name) => new Option(name)));
    $("result").replaceChildren();
    $("try-section").hidden = false;
    if (me.tools.includes("suspicious_payments")) {
      $("flagged-section").hidden = false;
      await show($("flagged"), "suspicious_payments", { limit: 25 });
    }
    if (me.tools.includes("read_audit_log")) {
      $("audit-section").hidden = false;
      await show($("audit"), "read_audit_log", { limit: 25 });
    }
  } catch (error) {
    token = "";
    $("status").textContent = error.message;
  }
});

$("try").addEventListener("submit", async (event) => {
  event.preventDefault();
  let args;
  try {
    args = JSON.parse($("args").value || "{}");
  } catch {
    $("result").textContent = "Arguments must be valid JSON.";
    return;
  }
  await show($("result"), $("tool").value, args);
});

$("refresh").addEventListener("click", () => show($("audit"), "read_audit_log", { limit: 25 }));
