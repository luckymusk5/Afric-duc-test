const RETRY_LIMIT_SECONDS = 60;
const WORKER_RESPONSE_TIMEOUT_MS = 65000;

let retryDelaySeconds = 2;
let retryTimer = null;
let authenticationBlocked = false;
let refreshQueueCount = () => {};
let onAuthenticationRequired = () => {};

class AuthenticationRequired extends Error {}

async function registerBackgroundSync() {
  try {
    const registration = await navigator.serviceWorker.ready;
    if (registration.sync?.register) await registration.sync.register('passage-sync');
  } catch {
    // Browsers without Background Sync retry while the scanner page is open.
  }
}

function requestWorkerSync() {
  return new Promise((resolve, reject) => {
    if (!('serviceWorker' in navigator) || !('MessageChannel' in window)) {
      reject(new Error('Le Service Worker du scanner n’est pas disponible.'));
      return;
    }

    const channel = new MessageChannel();
    const timeout = setTimeout(() => {
      channel.port1.close();
      reject(new Error('Le Service Worker ne répond pas encore. Les scans restent en attente.'));
    }, WORKER_RESPONSE_TIMEOUT_MS);

    channel.port1.onmessage = event => {
      clearTimeout(timeout);
      channel.port1.close();
      resolve(event.data || {});
    };

    navigator.serviceWorker.ready.then(registration => {
      const worker = navigator.serviceWorker.controller || registration.active;
      if (!worker) throw new Error('Aucun Service Worker actif pour le scanner.');
      worker.postMessage({ type: 'SYNC_PENDING' }, [channel.port2]);
    }).catch(error => {
      clearTimeout(timeout);
      channel.port1.close();
      reject(error);
    });
  });
}

function scheduleRetry() {
  if (retryTimer !== null) clearTimeout(retryTimer);
  retryTimer = setTimeout(() => {
    retryTimer = null;
    synchronizePending();
  }, retryDelaySeconds * 1000);
  retryDelaySeconds = Math.min(retryDelaySeconds * 2, RETRY_LIMIT_SECONDS);
  registerBackgroundSync();
}

function handleWorkerResult(result) {
  if (result.unauthorized) {
    authenticationBlocked = true;
    throw new AuthenticationRequired(result.error || 'Terminal non autorisé.');
  }
  if (result.error) throw new Error(result.error);
  return result;
}

export async function synchronizePending() {
  if (authenticationBlocked) return [];
  try {
    const result = handleWorkerResult(await requestWorkerSync());
    await refreshQueueCount();
    if (result.pending > 0) scheduleRetry();
    else {
      retryDelaySeconds = 2;
      if (retryTimer !== null) {
        clearTimeout(retryTimer);
        retryTimer = null;
      }
    }
    return result.acknowledgements || [];
  } catch (error) {
    await refreshQueueCount().catch(() => {});
    if (error instanceof AuthenticationRequired) onAuthenticationRequired(error.message);
    else scheduleRetry();
    return [];
  }
}

export async function queueAndSend(event, onVerdict) {
  if (authenticationBlocked) return;
  try {
    const result = handleWorkerResult(await requestWorkerSync());
    await refreshQueueCount();
    const ack = (result.acknowledgements || []).find(item => item.event_id === event.event_id);
    if (ack) onVerdict(ack.resultat);
    else if (result.pending > 0) scheduleRetry();
    return ack;
  } catch (error) {
    await refreshQueueCount().catch(() => {});
    if (error instanceof AuthenticationRequired) onAuthenticationRequired(error.message);
    else scheduleRetry();
    return null;
  }
}

export function startSynchronization({ onQueueCount, onAuthenticationRequired: onAuthRequired } = {}) {
  authenticationBlocked = false;
  refreshQueueCount = onQueueCount || refreshQueueCount;
  onAuthenticationRequired = onAuthRequired || onAuthenticationRequired;

  const sync = () => { synchronizePending(); };
  const handleWorkerMessage = event => {
    if (event.data?.type === 'PASSAGE_SYNC_COMPLETE') refreshQueueCount();
  };
  navigator.serviceWorker?.addEventListener('message', handleWorkerMessage);
  window.addEventListener('online', sync);
  const interval = setInterval(sync, 15000);
  sync();
  return () => {
    navigator.serviceWorker?.removeEventListener('message', handleWorkerMessage);
    window.removeEventListener('online', sync);
    clearInterval(interval);
    if (retryTimer !== null) {
      clearTimeout(retryTimer);
      retryTimer = null;
    }
  };
}
