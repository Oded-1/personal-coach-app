// Service worker: a small script the phone keeps around even when the app is closed.
// Its only job here is push notifications: show them, and open the app when you tap one.
// (No offline caching on purpose: the app needs the server anyway.)

self.addEventListener("push", (event) => {
  let msg = { title: "Coach", body: "", url: "/" };
  try { msg = { ...msg, ...event.data.json() }; } catch { /* plain text or empty */ }
  event.waitUntil(self.registration.showNotification(msg.title, {
    body: msg.body,
    icon: "/static/icon-192.png",
    data: { url: msg.url },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = event.notification.data?.url || "/";
  event.waitUntil((async () => {
    // Reuse an open app window if there is one, otherwise open the app.
    const wins = await clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const w of wins) {
      await w.navigate(url).catch(() => {});
      return w.focus();
    }
    return clients.openWindow(url);
  })());
});
