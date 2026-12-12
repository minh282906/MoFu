// Browser mode (mofu --browser): stands in for window.pywebview, which only the app window has. Only the address
// MoFu opens carries ?k=, so inside the app window this file does nothing. The key is kept for this site and taken
// out of the address bar; a key from an earlier run is simply refused.
(() => {
  if (!location.protocol.startsWith('http')) return;
  let key = new URLSearchParams(location.search).get('k');
  if (key) { localStorage.setItem('mofu-key', key); history.replaceState(null, '', '/') }
  else key = localStorage.getItem('mofu-key');
  if (!key) return;
  document.documentElement.dataset.mode = 'browser';   // the button that opens this mode has no use here

  const call = async (name, args) => {
    const answer = await fetch('/api/' + name, {method: 'POST', body: JSON.stringify(args),
      headers: {'Content-Type': 'application/json', 'X-MoFu-Key': key}});
    if (!answer.ok) throw new Error(await answer.text() || answer.status);
    return answer.json();
  };
  // the browser owns its window, so full screen is asked of the page itself
  const local = {full_screen: async () => {
    await (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen());
  }};
  window.pywebview = {api: new Proxy({}, {get: (_, name) =>
    name === 'then' ? undefined : local[name] || ((...args) => call(name, args))})};

  // A browser does not say where a dropped file lies, only what is in it: the files are sent to MoFu, which finds
  // the originals when it knows their folder and keeps copies otherwise (core/dropped.py).
  const OPENS = /\.(png|jpe?g|webp|bmp|tiff?|mofu)$/i;
  const inside = async (entry, path, found) => {
    if (entry.isFile){
      if (OPENS.test(entry.name)) found.push([path + entry.name, await new Promise((ok, no) => entry.file(ok, no))]);
      return;
    }
    const reader = entry.createReader();
    for (;;){                                                // a folder is listed a batch at a time
      const batch = await new Promise((ok, no) => reader.readEntries(ok, no));
      if (!batch.length) return;
      for (const child of batch) await inside(child, path + entry.name + '/', found);
    }
  };
  let sending = false;
  addEventListener('drop', async e => {
    if (!e.dataTransfer.types.includes('Files')) return;
    e.preventDefault();                                      // or the browser leaves MoFu to show the picture
    // the entries have to be taken before anything is awaited: afterwards the drop is empty
    const entries = [...e.dataTransfer.items].map(item => item.webkitGetAsEntry?.()).filter(Boolean);
    if (sending || !entries.length || window.app.busy()) return;
    sending = true;
    try {
      const found = [];
      for (const entry of entries) await inside(entry, '', found);
      const token = Math.random().toString(36).slice(2, 12) + Date.now().toString(36);
      for (const [n, [path, file]] of found.entries()){
        window.app.on('dropping', {done: n + 1, total: found.length});
        const answer = await fetch('/drop?t=' + token + '&p=' + encodeURIComponent(path),
          {method: 'POST', body: file, headers: {'X-MoFu-Key': key}});
        if (!answer.ok) throw new Error(await answer.text() || answer.status);
      }
      window.app.on('opened', found.length ? await call('open_dropped', [token]) : null);
    } catch (error){
      window.app.on('drop-failed', String(error.message || error));
    } finally {sending = false}
  });

  // MoFu has left this tab (back to its window, or quit). A browser only lets a page close its own tab in some
  // cases, so a cover stays behind in the others: the page under it can do nothing any more.
  let cover = null;
  const gone = text => {
    cover ??= document.body.appendChild(document.createElement('div'));
    cover.id = 'gone';
    cover.textContent = text;
  };

  addEventListener('load', () => {
    const events = new EventSource('/events?k=' + encodeURIComponent(key));
    events.onmessage = e => {
      const [event, data] = JSON.parse(e.data);
      if (event !== 'bye') return window.app.on(event, data);
      events.close();
      gone(data.text);
      window.close();
    };
    // cut off without a goodbye (MoFu was ended from outside): say so if it does not come back
    events.onerror = () => setTimeout(() => {if (events.readyState === 0) gone('MoFu không còn chạy · MoFu is no longer running')}, 4000);
    events.onopen = () => {cover?.remove(); cover = null};
    window.dispatchEvent(new Event('pywebviewready'));
  });
})();
