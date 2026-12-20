window.controls = window.parent.controls || {held:()=>"",read:()=>""};
// One ordered outbox for all runs. Commit each event before attempting delivery.
(() => {
  const results = new Map();
  let sequence = 0, busy = false;
  const status = text => parent.postMessage({scores: text}, location.origin);
  const database = new Promise((resolve, reject) => {
    const open = indexedDB.open("blasters", 1);
    open.onupgradeneeded = () => open.result.createObjectStore("events", {keyPath:"key", autoIncrement:true});
    open.onsuccess = () => resolve(open.result);
    open.onerror = () => reject(open.error);
  });

  async function transaction(action) {
    const db = await database;
    return new Promise((resolve, reject) => {
      const tx = db.transaction("events", "readwrite");
      const request = action(tx.objectStore("events"));
      tx.oncomplete = () => resolve(request.result);
      tx.onabort = () => reject(tx.error);
    });
  }

  async function send(path, body) {
    const response = await fetch("/api/" + path, {
      method: body ? "POST" : "GET", body, cache:"no-store",
      headers: {"Content-Type":"application/json"}, signal:AbortSignal.timeout(10000)
    });
    return {ok:response.ok, status:response.status, data:await response.json()};
  }

  const storageError = () => status("Storage unavailable • scores at risk");
  let changed = false;
  async function sync() {
    if (busy) return;
    busy = true;
    changed = false;
    try {
      const blocked = new Set();
      const events = await transaction(store => store.getAll());
      for (const event of events) {
        const {path, body, key, created} = event;
        if (blocked.has(body.id)) continue;
        const payload = path === "start" ? {...body, delay_ms:Math.max(0, Date.now()-created)} : body;
        let response;
        try {
          if (!navigator.onLine) break;
          response = await send(path, JSON.stringify(payload));
        } catch { break; }
        if (!response.ok) {
          if (response.status >= 500 || response.status === 429) break;
          blocked.add(body.id);
          status(response.data.error);
          continue;
        }
        await transaction(store => store.delete(key));
        if (path === "finish") results.set(body.id, JSON.stringify(response));
      }
      const pending = await transaction(store => store.count());
      if (!blocked.size) status(pending ? pending + " updates saved locally" : "Scores synced");
    } catch { storageError(); }
    finally {
      busy = false;
      if (changed) sync();
    }
  }

  window.gameScores = {
    async enqueue(path, serialized) {
      const body = JSON.parse(serialized);
      try {
        await transaction(store => store.add({path, body, created:Date.now()}));
        if (path === "finish") results.set(body.id, JSON.stringify({queued:true}));
        changed = true;
        sync();
      } catch {
        storageError();
        if (path === "finish") results.set(body.id, JSON.stringify({error:true}));
      }
    },
    request(path) {
      const id = ++sequence;
      send(path).then(response => results.set(id, JSON.stringify(response)))
        .catch(() => results.set(id, '{"ok":false,"status":0}'));
      return id;
    },
    poll(id) {
      const value = results.get(id) || "";
      results.delete(id);
      return value;
    }
  };
  addEventListener("online", sync);
  addEventListener("pageshow", sync);
  setInterval(sync, 15000);
  sync();
})();
