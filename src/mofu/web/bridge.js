// Browser mode (mofu --browser): stands in for window.pywebview, which only the app window has. Only the address
// MoFu opens carries ?k=, so inside the app window this file does nothing.
(() => {
  const key = new URLSearchParams(location.search).get('k');
  if (!key || !location.protocol.startsWith('http')) return;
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

  // a browser does not say where a dropped file lies; without this it would leave MoFu to show the picture
  addEventListener('drop', e => {if (e.dataTransfer.types.includes('Files')) e.preventDefault()});

  addEventListener('load', () => {
    new EventSource('/events?k=' + encodeURIComponent(key)).onmessage = e => window.app.on(...JSON.parse(e.data));
    window.dispatchEvent(new Event('pywebviewready'));
  });
})();
