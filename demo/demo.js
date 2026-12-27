"use strict";
// Static demo only: answers app.js from responses the real server gave at build time (demo.json).
// The "token" here is just the name of the chosen role; there is nothing secret in this site.
const realFetch = window.fetch.bind(window);
const recorded = realFetch("demo.json").then((r) => r.json());

window.fetch = async (path, options) => {
  if (path === "health") return Response.json({ status: "ok", data: "synthetic" });
  const role = options.headers.Authorization.replace("Bearer ", "");
  const answer = (await recorded)[role]?.[`${path} ${options.body || ""}`.trim()];
  if (!answer) return Response.json({ detail: "not recorded in this demo" }, { status: 404 });
  return Response.json(answer[1], { status: answer[0] });
};

document.addEventListener("DOMContentLoaded", () => {
  // Say what actually happened: the server logged these calls when they were recorded, not now.
  const show = window.light;
  window.light = (state, message) =>
    show(state, message.replace(/Logged\.|The attempt is logged\./, "Recorded answer from the real server.")
      .replace("Sign in,", "Pick a role,"));
  for (const button of document.querySelectorAll("#roles button")) {
    button.addEventListener("click", () => {
      document.getElementById("token").value = button.dataset.role;
      document.getElementById("login").requestSubmit();
      // Stacked layout: the gate and its answer start below the buttons, so bring them into view.
      if (matchMedia("(max-width: 62rem)").matches) {
        // Keyboard focus follows the view, otherwise the next Tab jumps back up.
        const verdict = document.getElementById("verdict");
        verdict.tabIndex = -1;
        verdict.focus({ preventScroll: true });
        document.querySelector(".stage").scrollIntoView();
      }
    });
  }
});
