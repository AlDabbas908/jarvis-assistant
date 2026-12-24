/* Shows an alert that came while the page was shut, on phones that don't by themselves (before iOS 18.4, and Android).
   What is in it is written by jarvis/phone_alerts.py. Something must always be shown, or the phone stops taking them. */
self.addEventListener("push", (e) => {
  let it = {};
  try { it = e.data.json().notification; } catch { /* not readable: say that something came */ }
  e.waitUntil(self.registration.showNotification(it.title || "Jarvis", { body: it.body || "Open me to see what came.", icon: "/icon.png" }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window" }).then((open) => (open.length ? open[0].focus() : self.clients.openWindow("/"))));
});
