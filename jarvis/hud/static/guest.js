"use strict";
// A PIN never goes through say(), its history, or the general request queue.
function guestFrame(guest) {
  $("guest").hidden = !guest;
  if (!guest) {
    $("guest-pin").value = $("guest-result").textContent = "";
    if (hud.stage.show?.guest) {
      $("answer").textContent = $("ask-input").value = "";
      asked.length = back = 0;
    }
    return;
  }
  if (!hud.stage.show?.guest || guest.page !== hud.stage.show.guest.page) {
    if (typeof setRecord === "function") setRecord(false);
    if (typeof Known !== "undefined") Known.close(true);
    if (typeof setLyrics !== "undefined") {
      setLyrics(null); lyr.drawn = ""; $("lyric-lines").replaceChildren();
    }
    if (typeof setMatch !== "undefined") setMatch(null);
    fault(null); delete $("again").dataset.next;
    $("guest-pin").value = $("guest-result").textContent = "";
    $("said").hidden = true; $("said-text").textContent = $("said-who").textContent = "";
    setRecording({}); setRemote(null);
  }
  $("guest-back").hidden = !!guest.proof;
  $("guest-proof").hidden = !guest.proof;
  $("guest-pin").parentElement.hidden = $("guest-check").hidden = !guest.pin;
  $("guest-device").hidden = !guest.device;
  $("guest-device").textContent = guest.device;
  $("guest-phone").hidden = !guest.phone;
  if (guest.proof && guest.pin && !hud.stage.show?.guest?.proof) $("guest-pin").focus();
}

async function guestCheck(action) {
  const pin = $("guest-pin"), result = $("guest-result");
  const body = { do: action };
  if (action === "try") body.pin = pin.value;
  pin.value = result.textContent = "";
  try {
    const reply = await (await post("/api/guest", body)).json();
    if (!reply.ok) result.textContent = reply.said || "Couldn't verify. Try again.";
  } catch { result.textContent = "Couldn't reach Jarvis. Check the connection and try again."; }
}
$("guest-back").addEventListener("click", () => guestCheck("back"));
$("guest-device").addEventListener("click", () => guestCheck("verify"));
$("guest-proof").addEventListener("submit", (e) => { e.preventDefault(); guestCheck("try"); });
