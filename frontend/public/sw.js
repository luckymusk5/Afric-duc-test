const CACHE_NAME = 'passage-shell-v7';
const DATABASE_NAME = 'afric-educ-passage';
const DATABASE_VERSION = 1;
const EVENT_STORE = 'events';
const SETTINGS_STORE = 'settings';
const BATCH_SIZE = 20;
const REQUEST_TIMEOUT_MS = 10000;
const SHELL_FILES = [
  '/',
  '/index.html',
  '/assets/app.js',
  '/assets/app.css',
  '/assets/jsqr.js',
  '/manifest.webmanifest',
  '/offline.html',
];

let syncInProgress = null;

function openDatabase() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE_NAME, DATABASE_VERSION);
    request.onupgradeneeded = () => {
      const database = request.result;
      if (!database.objectStoreNames.contains(EVENT_STORE)) {
        const events = database.createObjectStore(EVENT_STORE, { keyPath: 'event_id' });
        events.createIndex('token', 'token', { unique: false });
        events.createIndex('local_time', 'local_time', { unique: false });
      }
      if (!database.objectStoreNames.contains(SETTINGS_STORE)) {
        database.createObjectStore(SETTINGS_STORE, { keyPath: 'key' });
      }
    };
    request.onsuccess = () => {
      const database = request.result;
      database.onversionchange = () => database.close();
      resolve(database);
    };
    request.onerror = () => reject(request.error || new Error('IndexedDB indisponible.'));
    request.onblocked = () => reject(new Error('IndexedDB bloquée par un autre onglet.'));
  });
}

async function readQueueState() {
  const database = await openDatabase();
  return new Promise((resolve, reject) => {
    const transaction = database.transaction([EVENT_STORE, SETTINGS_STORE], 'readonly');
    const eventsRequest = transaction.objectStore(EVENT_STORE).getAll();
    const deviceRequest = transaction.objectStore(SETTINGS_STORE).get('deviceConfiguration');
    const apiRequest = transaction.objectStore(SETTINGS_STORE).get('apiUrl');
    let events = [];
    let deviceConfiguration = null;
    let apiUrl = null;
    eventsRequest.onsuccess = () => { events = eventsRequest.result || []; };
    deviceRequest.onsuccess = () => { deviceConfiguration = deviceRequest.result?.value || null; };
    apiRequest.onsuccess = () => { apiUrl = apiRequest.result?.value || null; };
    transaction.oncomplete = () => {
      database.close();
      events.sort((left, right) => left.local_time.localeCompare(right.local_time));
      resolve({ events, deviceConfiguration, apiUrl });
    };
    transaction.onerror = () => { database.close(); reject(transaction.error || new Error('Lecture de la file impossible.')); };
    transaction.onabort = () => { database.close(); reject(transaction.error || new Error('Lecture de la file annulée.')); };
  });
}

async function deleteAcknowledgedEvents(eventIds) {
  if (!eventIds.length) return;
  const database = await openDatabase();
  await new Promise((resolve, reject) => {
    const transaction = database.transaction(EVENT_STORE, 'readwrite');
    const store = transaction.objectStore(EVENT_STORE);
    eventIds.forEach(eventId => store.delete(eventId));
    transaction.oncomplete = resolve;
    transaction.onerror = () => reject(transaction.error || new Error('Suppression des scans acquittés impossible.'));
    transaction.onabort = () => reject(transaction.error || new Error('Suppression des scans acquittés annulée.'));
  }).finally(() => database.close());
}

async function saveServerTime(serverTime) {
  if (!serverTime || !Number.isFinite(Date.parse(serverTime))) return;
  const database = await openDatabase();
  await new Promise((resolve, reject) => {
    const transaction = database.transaction(SETTINGS_STORE, 'readwrite');
    transaction.objectStore(SETTINGS_STORE).put({
      key: 'lastServerTime',
      value: { serverTime, localTime: Date.now() },
    });
    transaction.oncomplete = resolve;
    transaction.onerror = () => reject(transaction.error || new Error('Enregistrement de l’heure serveur impossible.'));
    transaction.onabort = () => reject(transaction.error || new Error('Enregistrement de l’heure serveur annulé.'));
  }).finally(() => database.close());
}

async function pendingCount() {
  const { events } = await readQueueState();
  return events.length;
}

async function notifyClients(result) {
  const clients = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
  clients.forEach(client => client.postMessage({ type: 'PASSAGE_SYNC_COMPLETE', ...result }));
}

async function scheduleBackgroundSync() {
  try {
    if (self.registration.sync?.register) await self.registration.sync.register('passage-sync');
  } catch {
    // The open scanner page retries on its timer where Background Sync is unavailable.
  }
}

async function csrfToken(apiBase) {
  const response = await fetch(`${apiBase}/auth/csrf/`, { credentials: 'same-origin' });
  if (!response.ok) throw new Error('Impossible de renouveler le jeton CSRF.');
  const { csrfToken: token } = await response.json();
  if (!token) throw new Error('Le serveur n’a pas fourni de jeton CSRF.');
  return token;
}

async function runSync() {
  const { events: initialEvents, deviceConfiguration, apiUrl } = await readQueueState();
  if (!initialEvents.length) return { acknowledgements: [], pending: 0 };
  if (!deviceConfiguration?.device_token) {
    return { acknowledgements: [], pending: initialEvents.length, error: 'Terminal non enrôlé.' };
  }

  const apiBase = (apiUrl || new URL('/api', self.location.origin).href).replace(/\/+$/, '');
  const acknowledgements = [];
  let latestServerTime = null;
  let offset = 0;

  while (offset < initialEvents.length) {
    const batch = initialEvents.slice(offset, offset + BATCH_SIZE);
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    let response;
    try {
      const csrf = await csrfToken(apiBase);
      response = await fetch(`${apiBase}/passages/sync`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrf,
          'X-Device-Token': deviceConfiguration.device_token,
        },
        body: JSON.stringify({ events: batch }),
        signal: controller.signal,
      });
    } finally {
      clearTimeout(timer);
    }

    if (response.status !== 200) {
      const unauthorized = response.status === 401 || response.status === 403;
      return {
        acknowledgements,
        pending: await pendingCount(),
        error: unauthorized
          ? 'Terminal non autorisé. Demandez à l’administrateur de le réenrôler.'
          : `Synchronisation refusée (${response.status}).`,
        unauthorized,
      };
    }

    let result;
    try {
      result = await response.json();
    } catch {
      return { acknowledgements, pending: await pendingCount(), error: 'Réponse du serveur invalide.' };
    }
    latestServerTime = result.server_time || latestServerTime;

    const batchIds = new Set(batch.map(event => event.event_id));
    const confirmed = (Array.isArray(result.acks) ? result.acks : []).filter(ack => (
      batchIds.has(ack.event_id) && ['created', 'duplicate'].includes(ack.status)
    ));

    // A passage leaves IndexedDB only after HTTP 200 and an explicit server ACK.
    if (confirmed.length) {
      await deleteAcknowledgedEvents(confirmed.map(ack => ack.event_id));
      acknowledgements.push(...confirmed);
    }
    if (confirmed.length !== batch.length) break;
    offset += batch.length;
  }

  if (latestServerTime) await saveServerTime(latestServerTime).catch(() => {});
  return { acknowledgements, pending: await pendingCount(), server_time: latestServerTime };
}

function syncPending() {
  if (!syncInProgress) {
    syncInProgress = runSync().finally(() => { syncInProgress = null; });
  }
  return syncInProgress;
}

self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE_NAME).then(cache => cache.addAll(SHELL_FILES)));
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names
      .filter(name => name.startsWith('passage-shell-') && name !== CACHE_NAME)
      .map(name => caches.delete(name)));
    await self.clients.claim();
  })());
});

self.addEventListener('message', event => {
  if (event.data?.type === 'SKIP_WAITING') {
    self.skipWaiting();
    return;
  }
  if (event.data?.type !== 'SYNC_PENDING') return;

  const work = syncPending()
    .catch(async error => ({ acknowledgements: [], pending: await pendingCount().catch(() => null), error: error.message }))
    .then(async result => {
      if (result.pending > 0 && !result.unauthorized) await scheduleBackgroundSync();
      event.ports[0]?.postMessage({ type: 'SYNC_RESULT', ...result });
      await notifyClients(result);
    });
  event.waitUntil(work);
});

self.addEventListener('sync', event => {
  if (event.tag !== 'passage-sync') return;
  event.waitUntil(syncPending().then(async result => {
    await notifyClients(result);
    if (result.error && !result.unauthorized) throw new Error(result.error);
    if (result.pending > 0 && !result.unauthorized) await scheduleBackgroundSync();
  }));
});

self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (
    request.method !== 'GET' ||
    url.origin !== self.location.origin ||
    url.pathname === '/api' ||
    url.pathname.startsWith('/api/')
  ) return;

  if (request.mode === 'navigate') {
    event.respondWith((async () => {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 3000);
      try {
        return await fetch(request, { signal: controller.signal });
      } catch {
        const cache = await caches.open(CACHE_NAME);
        return await cache.match('/index.html') || await cache.match('/offline.html');
      } finally {
        clearTimeout(timeout);
      }
    })());
    return;
  }

  if (SHELL_FILES.includes(url.pathname)) {
    event.respondWith((async () => {
      const cache = await caches.open(CACHE_NAME);
      return await cache.match(request, { ignoreSearch: true }) || fetch(request);
    })());
  }
});
