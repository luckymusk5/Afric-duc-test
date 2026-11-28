import { setSetting } from './db';

let reloadOnControllerChange = false;

export async function registerServiceWorker(onNotice = () => {}, apiUrl = '/api', { autoActivate = false } = {}) {
  if (!window.isSecureContext) {
    onNotice('Le mode hors ligne et la caméra exigent HTTPS ou localhost.');
    return null;
  }
  if (!('serviceWorker' in navigator)) {
    onNotice('Ce navigateur ne prend pas en charge le mode hors ligne.');
    return null;
  }

  try {
    await navigator.storage?.persist?.();
    await setSetting('apiUrl', new URL(apiUrl, window.location.origin).href.replace(/\/+$/, ''));
    const registration = await navigator.serviceWorker.register('/sw.js', {
      scope: '/',
      updateViaCache: 'none',
    });
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (reloadOnControllerChange) {
        reloadOnControllerChange = false;
        window.location.reload();
      }
    });
    if (autoActivate && registration.waiting) activateWaitingWorker(registration);
    registration.addEventListener('updatefound', () => {
      const installing = registration.installing;
      installing?.addEventListener('statechange', () => {
        if (installing.state === 'installed' && navigator.serviceWorker.controller) {
          if (autoActivate) activateWaitingWorker(registration);
          else onNotice('Une mise à jour est prête.');
        }
      });
    });
    return registration;
  } catch (error) {
    onNotice(`Le Service Worker n’a pas pu être activé : ${error.message}`);
    return null;
  }
}

export async function unregisterServiceWorker() {
  if (!('serviceWorker' in navigator)) return;

  const registration = await navigator.serviceWorker.getRegistration('/');
  if (registration) await registration.unregister();

  // Keep the IndexedDB database intact: it contains pending passage scans.
  // Only remove the static shell cached by this application's service worker.
  if ('caches' in window) {
    const cacheNames = await caches.keys();
    await Promise.all(cacheNames
      .filter(name => name.startsWith('passage-shell-'))
      .map(name => caches.delete(name)));
  }
}

export function activateWaitingWorker(registration) {
  if (!registration?.waiting) return false;
  reloadOnControllerChange = true;
  registration.waiting.postMessage({ type: 'SKIP_WAITING' });
  return true;
}
