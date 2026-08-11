/**
 * Service worker d'Alma.
 *
 * Deux roles seulement, volontairement:
 *  - recevoir les notifications Web Push et les afficher, application fermee;
 *  - servir une page de repli quand la navigation echoue faute de reseau.
 *
 * Aucune mise en cache des reponses de l'API: des donnees personnelles perimees affichees comme
 * actuelles seraient pires qu'un message d'erreur honnete.
 */

const VERSION = "alma-v1";
const REPLI = "/hors-ligne.html";

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(VERSION).then((cache) => cache.addAll([REPLI, "/icone-192.png"])),
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((cles) => Promise.all(cles.filter((cle) => cle !== VERSION).map((cle) => caches.delete(cle))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return;
  event.respondWith(fetch(event.request).catch(() => caches.match(REPLI)));
});

self.addEventListener("push", (event) => {
  let charge = { title: "Alma", body: "Tu as un rappel.", url: "/" };
  if (event.data) {
    try {
      charge = { ...charge, ...event.data.json() };
    } catch (erreur) {
      charge.body = event.data.text();
    }
  }
  event.waitUntil(
    self.registration.showNotification(charge.title, {
      body: charge.body,
      icon: "/icone-192.png",
      badge: "/icone-192.png",
      lang: "fr",
      tag: charge.tag || "alma-rappel",
      renotify: true,
      requireInteraction: true,
      vibrate: [120, 60, 120],
      data: { url: charge.url || "/" },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const cible = (event.notification.data && event.notification.data.url) || "/";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((fenetres) => {
      for (const fenetre of fenetres) {
        if ("focus" in fenetre) {
          fenetre.navigate(cible);
          return fenetre.focus();
        }
      }
      return self.clients.openWindow(cible);
    }),
  );
});
