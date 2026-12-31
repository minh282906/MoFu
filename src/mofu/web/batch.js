// Reading a whole chapter: progress, pause and stop.
'use strict';
// ------------------------------------------------------------ reading a whole chapter: the page is scanned, the mark is the progress
const quiet = () => (!!batch && !batch.paused) || !!singleRun;
const newBatch = from => ({paused:false, redo:false, from, total:0, finished:0, sec:0, done:new Set(), failed:[], latest:null, timer:0});
const clock = s => {s = Math.max(0, Math.round(s)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), r = s % 60, two = n => String(n).padStart(2, '0');
  return h ? `${h}:${two(m)}:${two(r)}` : `${m}:${two(r)}`};
function startTimer(){if (batch && !batch.timer) batch.timer = setInterval(() => {if (!batch) return; if (!batch.paused && model.state !== 'loading') batch.sec++; paintRun()}, 1000)}
const RING = 2 * Math.PI * 122;
// the Home screen's mark, copied: with an arc on top of its ring when it shows progress
function markSvg(progress){
  const svg = $('#mark svg').cloneNode(true); svg.setAttribute('class', 'mk' + (progress ? ' ring' : ''));
  if (progress){
    const arc = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    arc.setAttribute('class', 'arc'); arc.setAttribute('cx', 128); arc.setAttribute('cy', 128); arc.setAttribute('r', 122);
    arc.style.strokeDasharray = `0 ${RING}`; svg.insertBefore(arc, svg.children[1]);
  }
  return svg.outerHTML;
}
function buildRun(){
  const w = t();
  $('#runcard').innerHTML = `
    <div class="loading-only"><div class="single-title">${w.loading}</div><div class="single-sub" id="rLoading">0:00</div><p>${w.loadingNote}</p></div>
    <div class="count batch-only"><b id="rNow">0</b> / <span id="rTotal">0</span></div>
    <dl class="batch-only"><div><dt>${w.elapsed}</dt><dd id="rElapsed">0:00</dd></div><div><dt>${w.remaining}</dt><dd id="rRemain">–</dd></div><div><dt>${w.speed}</dt><dd id="rSpeed">–</dd></div></dl>
    <p id="rFailed" class="batch-only" hidden></p>
    <div class="runbtns batch-only"><button data-run="pause"><span class="i">&#xE769;</span>${w.pauseBtn}</button><button data-run="stop"><span class="i">&#xE71A;</span>${w.stopBtn}</button></div>
    <div class="single-only"><div class="single-title" id="rSingleTitle"></div><div class="single-sub" id="rSingleSub">0:00</div><div class="runbtns" id="rSingleStop" hidden><button data-run="stop-single"><span class="i">&#xE71A;</span>${w.stopBtn}</button></div></div>`;
  $('#sleeper').innerHTML = markSvg(true);
  paintRun(); paintSingle();
}
// how long the models have been loading, on a clock of its own
let loadingSince = 0;
function paintLoading(){const el = $('#rLoading'); if (el && loadingSince) el.textContent = clock((Date.now() - loadingSince) / 1000)}
function paintRun(){
  paintLoading();
  const b = batch, w = t(); if (!b || !$('#rNow')) return;
  const frac = b.total ? Math.min(1, b.finished / b.total) : 0, per = b.finished && b.sec ? b.sec / b.finished : 0;
  $('#sleeper .arc').style.strokeDasharray = `${RING * frac} ${RING}`;
  $('#rNow').textContent = b.total ? Math.min(b.finished + 1, b.total) : 0; $('#rTotal').textContent = b.total;
  $('#rElapsed').textContent = clock(b.sec);
  $('#rRemain').textContent = per ? '≈ ' + clock((b.total - b.finished) * per) : '–';
  $('#rSpeed').textContent = per ? w.perMin(String(Math.round(600 / per) / 10).replace('.', lang === 'vi' ? ',' : '.')) : '–';
  const f = $('#rFailed'); f.hidden = !b.failed.length; f.textContent = b.failed.length ? `${w.failedPages}: ${b.failed.map(i => i + 1).join(', ')}` : '';
}
const ICON_PLAY = '<svg class="ic" viewBox="0 0 20 20"><path d="M6.5 4.2L15.8 10L6.5 15.8Z"/></svg>';
const ICON_RELOAD = '<svg class="ic" viewBox="0 0 20 20"><path d="M15.8 10.3a5.8 5.8 0 1 1-1.5-4"/><path d="M15.2 3.8v3.1h-3.1"/></svg>';
const ICON_PLAY_ALL = '<svg class="ic" viewBox="0 0 20 20"><path d="M7.0 2.0L14.5 6.8L7.0 11.6Z"/><text class="all" x="10" y="18.6" text-anchor="middle">ALL</text></svg>';
const ICON_RELOAD_ALL = '<svg class="ic" viewBox="0 0 20 20"><path d="M14.0 7.2a4.2 4.2 0 1 1-1.1-2.9"/><path d="M13.6 2.2v2.3h-2.3"/><text class="all" x="10" y="18.6" text-anchor="middle">ALL</text></svg>';
function paintReadButtons(){
  const ocrBtn = $('header [data-tip="ocr"]'), pageBtn = $('header [data-tip="reread"]');
  if (!ocrBtn || !pageBtn) return;
  const multi = !!chapter && chapter.labels.length > 1;
  const allDone = multi && chapter.counts.every(c => c != null);
  const pageDone = !!chapter && chapter.counts[index] != null;
  ocrBtn.innerHTML = allDone ? ICON_RELOAD_ALL : ICON_PLAY_ALL;
  ocrBtn.disabled = quiet() || !multi;
  pageBtn.innerHTML = pageDone ? ICON_RELOAD : ICON_PLAY;
  pageBtn.disabled = quiet();
}
const paintDone = () => {
  $$('#pages figure').forEach(f => {
    const i = +f.dataset.i;
    f.classList.toggle('read', batch?.redo ? batch.done.has(i) : chapter?.counts[i] != null);
  });
  paintReadButtons();
};
// a new page: the scan starts again from its top
function restartScan(){const s = $('#scan'); s.style.animation = 'none'; void s.offsetWidth; s.style.animation = ''}
function togglePause(){
  if (!batch) return;
  batch.paused = !batch.paused;
  api.pause_batch(batch.paused); lock();
  $('#pause .i').textContent = batch.paused ? '' : '';
  if (batch.paused) $('#ptext').textContent = t().paused;
  else if (batch.latest !== null) showPage(batch.latest, true);
}
$('#runcard').addEventListener('click', e => {const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.run === 'pause') togglePause();
  else if (b.dataset.run === 'stop') api.stop_batch();
  else if (b.dataset.run === 'stop-single' && singleRun){singleRun.stopped = true; paintSingle()}});

