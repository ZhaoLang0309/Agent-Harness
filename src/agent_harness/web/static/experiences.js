"use strict";
window.HarnessExperiences = (() => {
  const $ = id => document.getElementById(id);
  let api, record = null, busy = false, timer;
  const stepNames = {
    read_current: "Read the current file after a conflict.",
    check_goal: "Check that the authorized goal is still clear.",
    edit_target: "Edit the target while preserving unrelated changes.",
    verify_result: "Read back and verify the result.",
  };
  const actions = ["extract", "stop", "revalidate", "delete", "cancel"];
  async function refresh() {
    clearTimeout(timer);
    try {
      const data = await api("/api/experiences");
      record = data.record;
      const running = data.job.status === "running";
      $("experience-status").textContent = running ? "Processing experience…"
        : data.job.status === "error" ? "Processing failed. No new experience was activated."
        : data.job.status === "cancelled" ? "Processing cancelled."
        : record ? "Experience state: " + record.state : "No extracted experience.";
      $("experience-record").replaceChildren();
      if (record && record.state !== "deleted") {
        const title = document.createElement("strong");
        title.textContent = record.recipe.title;
        const list = document.createElement("ol");
        for (const step of record.recipe.steps) {
          const item = document.createElement("li");
          item.textContent = stepNames[step];
          list.append(item);
        }
        const validation = document.createElement("p");
        validation.textContent = record.state === "active" ? "Mechanism verified · Actual benefit not evaluated."
          : "Actual benefit not evaluated. " + (record.reason || "Mechanism verification pending.");
        $("experience-record").append(title, list, validation);
      }
      $("experience-extract").disabled = busy || running || Boolean(record);
      $("experience-stop").hidden = !record || record.state !== "active";
      $("experience-revalidate").hidden = !record || !["inactive", "stale", "candidate", "rejected"].includes(record.state);
      $("experience-delete").hidden = !record || record.state === "deleted";
      $("experience-cancel").hidden = !running;
      for (const action of actions.slice(1)) $("experience-" + action).disabled = busy;
      if ($("work-experience").open || running) timer = setTimeout(refresh, 700);
    } catch (error) {
      $("experience-error").textContent = error.message;
      $("experience-error").hidden = false;
    }
  }
  async function perform(action) {
    if (busy) return;
    busy = true;
    $("experience-error").hidden = true;
    for (const name of actions) $("experience-" + name).disabled = true;
    try {
      await api("/api/experiences", {action, ...(record && ["stop", "delete", "revalidate"].includes(action)
        ? {revision: record.revision} : {})});
    } catch (error) {
      $("experience-error").textContent = error.message;
      $("experience-error").hidden = false;
    } finally {
      busy = false;
      await refresh();
    }
  }
  return {
    init(request) {
      api = request;
      $("work-experience").addEventListener("toggle", async () => {
        if ($("work-experience").open) {
          await refresh();
          try { $("experience-source").textContent = JSON.stringify(await api("/api/experiences/source"), null, 2); }
          catch (error) { $("experience-source").textContent = error.message; }
        } else clearTimeout(timer);
      });
      for (const action of actions) $("experience-" + action).addEventListener("click", () => perform(action));
    },
    renderHistory(history) { $("experience-history").textContent = JSON.stringify(history, null, 2); },
  };
})();
