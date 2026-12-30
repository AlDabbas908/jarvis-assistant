"use strict";
/* The page of one longer job (jarvis/thread_page.py): what is done of it, what happened, what it made, and a line to tell it something.
   It is drawn again while the job goes on, so what is being typed and a "Stop?" that is up are kept here. */
const Thread = (() => {
  const ICON = { todo: "todo", doing: "doing", done: "done", stuck: "failed", waiting: "waiting", skipped: "skipped" };
  const SAID = { todo: "To do", doing: "At it now", done: "Done", stuck: "Stopped. Check the steps.", waiting: "Waiting", skipped: "Skipped" };
  let of = "", questionId = "", draft = "", stopping = false, sending = false, wrong = "", caret = null;
  let revision = 0;
  const over = (t) => t.state === "done" || t.state === "failed";

  function step(s) {
    return `<li class="${esc(s.state)}">${svg(STEP_ICON[ICON[s.state]] || STEP_ICON.todo)}<span dir="auto">${esc(s.what)}<i class="unseen">. ${SAID[s.state] || ""}</i>${s.note ? `<small dir="auto">${esc(s.note)}</small>` : ""}</span></li>`;
  }
  function buttons(t) {
    if (over(t)) return "";
    if (stopping) return `<div class="row"><p>${t.person ? `Stop hands-free for ${esc(t.person)}? I'll tell them.` : "Stop this job? What it made so far stays."}</p><button class="btn" type="button" data-thread="keep" data-hold="stop">Keep going</button><button class="btn" type="button" data-thread="stop">Stop now</button></div>`;
    const hold = t.state === "cloud" ? "" : t.state === "paused" ? '<button class="btn" type="button" data-thread="resume" data-hold="pause">Carry on</button>' : '<button class="btn" type="button" data-thread="pause" data-hold="pause">Pause</button>';
    return `<div class="row">${hold}<button class="btn" type="button" data-thread="ask" data-hold="stop">Stop</button></div>`;
  }
  function html(t) {
    const label = t.question ? "Your answer" : "Tell this job something";
    const form = over(t) || t.person ? "" : `<form class="ask" data-question="${esc(t.question ? t.question.id : "")}"><input name="text" maxlength="6000" autocomplete="off" dir="auto" data-hold="say" placeholder="${label}" aria-label="${label}"><button${sending ? " disabled" : ""}>Send</button></form>`;
    return `<div class="thread" data-state="${esc(t.state)}">${t.question ? `<p class="asks" dir="auto">${esc(t.question.q)}</p>${form}` : ""}${t.now ? `<p class="now" dir="auto">${esc(t.now)}</p>` : ""}${t.said ? `<p dir="auto">${esc(t.said)}</p>` : ""}<div class="cols"><section>${t.lately?.length ? `<h3>Just now</h3><ol class="log soon">${t.lately.map((n) => `<li><time>${esc(n.at)}</time><span dir="auto">${esc(n.what)}</span></li>`).join("")}</ol>` : ""}<h3>${t.person ? "Jobs" : "Steps"}</h3>${t.person && !t.steps.length ? '<p class="empty">None yet.</p>' : ""}<ol class="does">${t.steps.map(step).join("")}</ol></section><div>` +
      (t.waiting.length ? `<section><h3>Waiting for your yes</h3><ul class="kept">${t.waiting.map((w) => `<li dir="auto">${t.person ? esc(w.how) : `${esc(w.how)} to ${esc(w.to)}`}<small dir="auto">${esc(w.about)}</small></li>`).join("")}</ul></section>` : "") +
      `<section><h3>${t.person ? "What we said" : "What happened"}</h3>${t.log.length ? `<ol class="log" tabindex="0" aria-label="What happened">${t.log.map((r) => `<li><time>${esc(r.at)}</time><span dir="auto">${r.yours ? "<b>You:</b> " : r.by ? `<b>${esc(r.by)}:</b> ` : ""}${esc(r.what)}</span></li>`).join("")}</ol>` : '<p class="empty">Nothing yet.</p>'}</section>` +
      (t.files.length ? `<section><h3>${t.files.length > 1 ? "Files" : "File"}${t.where ? ", " + esc(t.where) : ""}</h3><p class="made">${t.files.map((f, i) => `<button class="btn small" type="button" data-thread="open" data-n="${i}" data-hold="file ${i}" dir="auto">${esc(f)}</button>`).join("")}</p></section>` : "") + "</div></div>" +
      (t.question ? "" : form) +
      `<p class="wrong" role="alert"${wrong ? "" : " hidden"}>${esc(wrong)}</p>${buttons(t)}</div>`;
  }

  async function tell(t, sent) {
    if (sending) return;
    const submitted = revision;
    sending = true; wrong = "";
    let ok = false, said = "";
    try {
      if (DEMO) { demoThread(t, sent); ok = true; } else ({ ok, said = "" } = await (await post("/api/thread", { id: t.id, ...sent })).json());
    } catch { /* said below */ }
    sending = false;
    if (of !== t.id) return;
    if (ok) { stopping = false; if (sent.do === "say" && submitted === revision) draft = ""; }
    else wrong = said || (sent.do === "open" ? "I couldn't open that file. Check it's still there." : "That didn't reach the job. Try again.");
    drawPanel("card");
  }

  function after(body, c) {
    const t = c.thread, field = body.querySelector(".thread input");
    body.job = t;
    if (field) {
      if (field.value !== draft) field.value = draft;
      if (document.activeElement === field && caret) field.setSelectionRange(...caret);
    }
    if (body.threads) return;
    body.threads = true;
    body.addEventListener("input", (e) => { if (e.target.closest(".thread")) { draft = e.target.value; revision++; } });
    for (const on of ["input", "keyup", "click"]) body.addEventListener(on, (e) => { if (e.target.matches(".thread input")) caret = [e.target.selectionStart, e.target.selectionEnd]; });
    body.addEventListener("submit", (e) => {
      if (!e.target.closest(".thread")) return;
      e.preventDefault();
      const text = draft.trim(), question = e.target.dataset.question;
      if (text) tell(body.job, question ? { do: "say", text, question } : { do: "say", text });
    });
    body.addEventListener("click", (e) => {
      const b = e.target.closest("[data-thread]");
      if (!b) return;
      const what = b.dataset.thread;
      if (what === "ask" || what === "keep") { stopping = what === "ask"; drawPanel("card"); }
      else tell(body.job, what === "open" ? { do: what, n: +b.dataset.n, fileId: body.job.fileIds?.[+b.dataset.n] } : what === "stop" ? { do: what, confirmed: true } : { do: what });
    });
  }

  return {
    card(c, turn) {
      const question = c.thread.question?.id || "";
      if (of !== c.thread.id || questionId !== question) {
        of = c.thread.id; questionId = question; draft = wrong = ""; stopping = false; caret = null;
      }
      return { title: c.title, side: c.thread.status, tool: turn, html: html(c.thread), after: (body) => after(body, c) };
    },
  };
})();
