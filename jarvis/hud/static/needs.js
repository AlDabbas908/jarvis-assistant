"use strict";
/* What needs the user, most urgent first (jarvis/needs.py). His window and the phone page both draw it with this. */

const needsTitle = (n) => n === 1 ? "1 thing needs you" : `${n} things need you`;
const needsNone = (sure) => sure ? "Nothing needs you just now." : "Nothing that I can see. I haven't been able to look at Toddle. Check your sign-in.";
const needsOpen = new Set();  // the drafts being read, so that a fresh list leaves them open
function needsRows(items) {
  return `<ul class="needs">${items.map((i) => `<li class="${i.hot ? "hot" : ""}"><div class="need-top"><b>${esc(i.title)}</b><span class="need-when">${esc(i.when)}</span>` +
    `<button class="skip" type="button" data-skip="${esc(i.key)}" aria-label="Leave out ${esc(i.title)}" title="Leave this out">${svg('<path d="M6 6l12 12M18 6L6 18"/>')}</button></div>` +
    `<p>${esc(i.note)}</p>` +
    (i.text ? `<button class="need-do" type="button" data-read="${esc(i.key)}" aria-expanded="${needsOpen.has(i.key)}">${needsOpen.has(i.key) ? "Close it" : "Read it"}</button><div class="need-text"${needsOpen.has(i.key) ? "" : " hidden"}>${esc(i.text)}</div>` : "") +
    (i.ask ? `<button class="need-do" type="button" data-say="${esc(i.ask)}">${i.kind === "reply" ? "Answer" : "Hear it"}</button>` : "") + "</li>").join("")}</ul>`;
}
/* A press on "Read it": opens the draft where it is, in every list that has it. */
function needsRead(button) {
  const key = button.dataset.read, open = !needsOpen.has(key);
  open ? needsOpen.add(key) : needsOpen.delete(key);
  for (const b of document.querySelectorAll("[data-read]")) if (b.dataset.read === key) { b.setAttribute("aria-expanded", open); b.textContent = open ? "Close it" : "Read it"; b.nextElementSibling.hidden = !open; }
}
