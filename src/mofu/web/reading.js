// Reading a page or marked areas, looking for a new version, saving.
'use strict';
// ------------------------------------------------------------ reading
function startSingle(kind, title, stoppable = false){
  endSingle();
  singleRun = {kind, title, sec: 0, timer: 0, stoppable, stopped: false};
  singleRun.timer = setInterval(() => {if (!singleRun) return; if (model.state !== 'loading') singleRun.sec++; paintSingle()}, 1000);
  hideUnreadHint();
  lock();
  if (kind === 'page') restartScan();
  paintSingle();
}
function updateSingle(title){
  if (!singleRun) return;
  singleRun.title = title;
  paintSingle();
}
function endSingle(){
  if (!singleRun) return;
  clearInterval(singleRun.timer);
  singleRun = null;
  lock();
  paintNotes();
}
function paintSingle(){
  paintLoading();
  if (!singleRun) return;
  const titleEl = $('#rSingleTitle'), subEl = $('#rSingleSub'), stopWrap = $('#rSingleStop');
  if (titleEl) titleEl.textContent = singleRun.stopped ? t().stopping : singleRun.title;
  if (subEl) subEl.textContent = clock(singleRun.sec);
  if (stopWrap){
    stopWrap.hidden = !singleRun.stoppable;
    const btn = stopWrap.querySelector('button');
    if (btn) btn.disabled = !!singleRun.stopped;
  }
}
// whether two boxes [y1, x1, y2, x2] are the same piece of lettering
const boxesMeet = (a, b) => {
  const high = Math.min(a[2], b[2]) - Math.max(a[0], b[0]), wide = Math.min(a[3], b[3]) - Math.max(a[1], b[1]);
  const area = x => Math.max(1, (x[2] - x[0]) * (x[3] - x[1]));
  return high > 0 && wide > 0 && high * wide >= 0.6 * area(a) && high * wide >= 0.5 * area(b);
};
// The upright boxes of tilted table rows cover one another. Two readings of one row also lie on one line: measured
// across the row only, since one reading may reach further along it (a label at the edge) than the other.
const samePlace = (a, b) => {
  if (!boxesMeet(a.box, b.box)) return false;
  if (!a.quad || !b.quad) return true;
  const [o, e, , s] = a.quad, long = Math.hypot(e[0] - o[0], e[1] - o[1]) || 1;
  const across = (x, y) => Math.abs(x * (e[1] - o[1]) - y * (e[0] - o[0])) / long;
  const centre = l => [(l.quad[0][0] + l.quad[2][0]) / 2, (l.quad[0][1] + l.quad[2][1]) / 2], [ax, ay] = centre(a), [bx, by] = centre(b);
  return across(ax - bx, ay - by) < across(s[0] - o[0], s[1] - o[1]) / 2;
};
let readingPicks = false;
async function readPicks(){
  if (!picks.length || readingPicks || editingBox || quiet()) return;
  if (!ensureModelsReady()) return;
  const page = index, key = chapter, areas = picks.slice(), added = [];
  let found = 0, stopped = false;
  readingPicks = true; marking(false);
  startSingle('picks', areas.length === 1 ? t().readingPickOne : t().readingPick(1, areas.length), true);
  try {
    for (const [k, area] of areas.entries()){
      if (singleRun?.stopped){stopped = true; break}
      updateSingle(areas.length === 1 ? t().readingPickOne : t().readingPick(k + 1, areas.length));
      const region = area.pts && area.pts.length === 4
        ? area.pts.flat()
        : (area.angle ? [area.x1, area.y1, area.x2, area.y2, area.angle] : [area.x1, area.y1, area.x2, area.y2]);
      const result = await api.read_region(page, region);
      if (key !== chapter || page !== index) return;
      if (result.error){await tell(t().error, result.error); break}
      // Lines already there are never touched. A wide area adds only what is missing; an area holding nothing
      // new was drawn to have it read again, which is worth a line only where the reading now differs.
      const have = [...editor.lines, ...added].filter(l => l.box);
      const fresh = result.lines.filter(n => !have.some(l => samePlace(n, l)));
      added.push(...(fresh.length ? fresh : result.lines.filter(n => !have.some(l => l.s === n.s && samePlace(n, l)))));
      found += result.lines.length;
      if (singleRun?.stopped){stopped = true; break}
    }
  } finally {readingPicks = false; endSingle()}
  if (key !== chapter || page !== index) return;
  picks = []; selectedPicks.clear();
  if (!added.length){paintPicks(); return toast(stopped ? t().stopped : found ? t().nothingNew : t().nothing)}
  editor.appendReadLines(added); changed(); paint();     // at the end; effects stay last
  if (stopped) toast(t().stopped);
}
async function confirmDevOverwrite(){
  if (!prefs.dev || prefs.dev_warn_skip) return true;
  const res = await ask(t().devWarnTitle, t().devWarnBody, [[t().cancel, false, false], [t().devWarnOk, true, true]], t().dontAskAgain);
  if (!res || !res.value) return false;
  if (res.checked){prefs.dev_warn_skip = true; api.set_setting('dev_warn_skip', true)}
  return true;
}
async function reread(){
  if (!chapter || quiet()) return;
  if (!ensureModelsReady()) return;
  if ((chapter.counts[index] != null || editor.lines.length) && !(await confirmDevOverwrite())) return;
  cancelBoxEdit();
  await flush();
  const page = index, key = chapter;
  startSingle('page', t().readingPage);
  let result;
  try {result = await api.read_page(page)} finally {endSingle()}
  if (key !== chapter) return;
  if (result.error) return tell(t().error, result.error);
  chapter.counts[page] = result.lines.length;
  if (page !== index) return;
  editor.replaceFromOcr(result.lines, {keepUndo: true}); paint(); paintDone();
}
// developer aid: one box, read online, to compare with the models here
async function askAI(){
  if (!prefs.dev_env || !chapter || quiet()) return;
  const line = editor.lines[editor.current], page = index, key = chapter;
  if (!line?.box) return toast(t().pickLine);
  await flush();
  startSingle('picks', t().readingAI);
  let result;
  try {result = await api.ask_ai(page, line.box)} finally {endSingle()}
  if (result.error) return tell(t().error, result.error);
  const at = editor.lines.indexOf(line);
  if (key !== chapter || page !== index || at < 0 || !result.text) return;
  editor.replaceLine(at, {s: result.text}); changed(); paint();
}
async function resetPage(){
  if (!chapter) return;
  if (!(await confirmDevOverwrite())) return;
  cancelBoxEdit();
  await flush();                                        // the notes come back with the machine's lines
  const page = index, original = await api.original(page);
  if (page !== index) return;
  if (!original) return toast(t().noOriginal);
  editor.resetToOriginal(original); changed(); paint();
}
async function readChapter(forceRedo = false){
  if (!chapter || batch || singleRun || chapter.labels.length <= 1) return;
  if (!ensureModelsReady()) return;
  cancelBoxEdit();
  await flush();
  batch = newBatch(index);
  const totalPages = chapter.labels.length;
  let redo = false, total = 0;
  if (forceRedo){
    const readCount = chapter.counts.filter(c => c != null).length;
    if (readCount > 0){
      const allRead = readCount === totalPages;
      const go = prefs.dev && !prefs.dev_warn_skip
        ? await confirmDevOverwrite()
        : await ask(
            t().rereadAllTitle,
            allRead ? t().rereadAll(totalPages) : t().rereadSome(readCount, totalPages),
            [[t().cancel, false], [t().again, true]],
          );
      if (!go){batch = null; return}
    }
    redo = true;
    total = await api.start_batch(true);
  } else {
    total = await api.start_batch(false);
    if (total === 0){
      const go = prefs.dev && !prefs.dev_warn_skip
        ? await confirmDevOverwrite()
        : await ask(t().allReadTitle(totalPages), t().allRead(totalPages), [[t().cancel, false], [t().again, true]]);
      if (go){redo = true; total = await api.start_batch(true)}
    }
  }
  if (total <= 0){batch = null; return}
  batch.redo = redo;
  $('#pfill').style.width = '0'; batch.total = total; startTimer(); lock();
  $('#pause .i').textContent = '';
}

// ------------------------------------------------------------ new versions
let appVersion = '';
// newer: what was found; state: '' not looked yet, 'checking', 'same', or what went wrong
const release = {newer: null, state: '', installing: false};
async function lookForUpdate(asked){
  if (release.state === 'checking') return;
  release.state = 'checking'; paintVersion();
  const found = await api.check_update();
  release.state = found.error ? found.error : found.version ? '' : 'same';
  if (!found.error) release.newer = found.version ? found : null;
  paintVersion();
  // at start, a new version shows itself once; "later" leaves only the dot beside the menu entry
  if (!asked && release.newer && release.newer.version !== prefs.update_skipped && !$('dialog[open]')) openVersion();
}

function paintVersion(){
  const w = t(), {newer, state} = release, failed = !['', 'same', 'checking'].includes(state), d = $('#about');
  $('#ver small').textContent = appVersion; $('#ver i').hidden = !newer;
  // the number in use, large; with a newer one, where it would go
  const num = d.querySelector('.num');
  if (newer){const old = document.createElement('span'); old.textContent = appVersion + ' → '; num.replaceChildren(old, newer.version)}
  else num.textContent = appVersion;
  d.querySelector('p').textContent = newer ? (newer.package ? w.keepNote : w.newPage) : state === 'checking' ? w.checking :
    state === 'same' ? w.newest : failed ? `${w.checkFailed} ${state}` : w.unchecked;
  $('#whatsNew').hidden = !newer?.package; if (newer) $('#whatsNew').textContent = w.whatsNew(newer.version);
  $('#autoCheck').checked = !!prefs.update_check; $('#autoCheck').parentElement.title = w.autoCheckNote;
  const button = (label, main, act) => {const b = document.createElement('button'); b.textContent = label;
    if (main) b.className = 'main'; b.onclick = act; return b};
  const go = button(newer ? (newer.package ? w.updateNow : w.openPage) : w.checkUpdate, true,
    newer ? installUpdate : () => lookForUpdate(true));
  go.disabled = state === 'checking' || release.installing;
  d.querySelector('.actions').replaceChildren(button(newer ? w.later : w.ok, false, newer ? later : () => d.close()), go);
}

function openVersion(){paintVersion(); $('#about').showModal(); $('#about .main').focus()}
function later(){
  if (release.newer){prefs.update_skipped = release.newer.version; api.set_setting('update_skipped', release.newer.version)}
  $('#about').close();
}
async function installUpdate(){
  $('#about').close();
  if (!release.newer.package) return api.open_release_page();
  release.installing = true; progress(t().downloading(0));
  const done = await api.install_update();
  release.installing = false;
  if (done.error) tell(t().error, done.error);
}
$('#ver').onclick = openVersion;
$('#whatsNew').onclick = () => api.open_release_page();
$('#about').oncancel = later;                                                  // Esc says "later" too
$('#autoCheck').onchange = e => {prefs.update_check = e.target.checked; api.set_setting('update_check', prefs.update_check)};

// ------------------------------------------------------------ on-demand model packs
const packState = {downloading: false};
const fmtMb = bytes => (bytes / (1024 * 1024)).toFixed(bytes >= 100 * 1024 * 1024 ? 0 : 1);
function ensureModelsReady(){
  if (model.state !== 'missing' && modelPacks.base !== false) return true;
  openModelsDialog();
  return false;
}
function packSizes(){
  return modelPacks.sizes || {base: {download_mb: 547}, furi: {download_mb: 804}};
}
function openModelsDialog(){
  const d = $('#models'); if (!d) return;
  if (!packState.downloading){
    d.querySelector('.mprog').hidden = true;
    d.querySelector('.mbar i').style.width = '0';
  }
  paintModelsDialog();
  if (!d.open) d.showModal();
  d.querySelector('.main')?.focus();
}
function paintModelsDialog(){
  const w = t(), d = $('#models'), sizes = packSizes();
  const baseMb = sizes.base?.download_mb || 547, furiMb = sizes.furi?.download_mb || 804;
  const bothMissing = !modelPacks.base && !modelPacks.furi;
  d.querySelector('h3').textContent = w.modelsTitle;
  d.querySelector('.lead').textContent = w.modelsLead;
  $('#openModelsDir').textContent = w.openModelsDir;
  $('#recheckModels').textContent = w.recheckModels;
  $('#openModelsDir').disabled = packState.downloading;
  $('#recheckModels').disabled = packState.downloading;
  const lowLink = $('#downloadBaseOnly');
  if (bothMissing){
    d.querySelector('.mpacks').innerHTML =
      `<div class="mpack featured">` +
      `<span class="mtitle">${esc(w.packFullTitle)}</span>` +
      `<span class="mbadge req">${esc(w.packRequired)} · ${esc(w.packDownloadSize(baseMb + furiMb))}</span>` +
      `<span class="mnote">${esc(w.packFullNote)}</span>` +
      `<span class="mwhy">${esc(w.packFullWhy)}</span></div>`;
    lowLink.hidden = packState.downloading;
    lowLink.disabled = packState.downloading;
    lowLink.textContent = w.packBaseOnlyLink(baseMb);
  } else {
    lowLink.hidden = true;
    const rows = [
      ['base', w.packBaseTitle, w.packBaseNote, !!modelPacks.base, baseMb],
      ['furi', w.packFuriTitle, w.packFuriNote, !!modelPacks.furi, furiMb],
    ];
    d.querySelector('.mpacks').innerHTML = rows.map(([id, title, note, installed, mb]) => {
      const badge = installed
        ? `<span class="mbadge ok">${esc(w.packInstalled)}</span>`
        : `<span class="mbadge req">${esc(w.packDownloadSize(mb))}</span>`;
      const extra = id === 'furi' && !installed ? `<span class="mwhy">${esc(w.packFullWhy)}</span>` : '';
      return `<div class="mpack${installed ? ' done' : ' featured'}">` +
        `<span class="mtitle">${esc(title)}</span>${badge}` +
        `<span class="mnote">${esc(note)}</span>${extra}</div>`;
    }).join('');
  }
  const actions = d.querySelector('.actions');
  const btn = (label, main, act, dis = false) => {
    const b = document.createElement('button');
    b.textContent = label;
    if (main) b.className = 'main';
    b.disabled = !!dis;
    b.onclick = act;
    return b;
  };
  if (packState.downloading){
    actions.replaceChildren(btn(w.cancelDownload, false, () => api.cancel_model_download()));
  } else if (bothMissing){
    actions.replaceChildren(
      btn(w.cancel, false, () => d.close()),
      btn(w.downloadModels(baseMb + furiMb), true, () => startModelsDownload(['base', 'furi'])),
    );
  } else if (!modelPacks.furi){
    actions.replaceChildren(
      btn(w.cancel, false, () => d.close()),
      btn(w.downloadFuri(furiMb), true, () => startModelsDownload(['furi'])),
    );
  } else if (!modelPacks.base){
    actions.replaceChildren(
      btn(w.cancel, false, () => d.close()),
      btn(w.downloadBase(baseMb), true, () => startModelsDownload(['base'])),
    );
  } else {
    actions.replaceChildren(btn(w.ok, true, () => d.close()));
  }
}
function onModelDownloadEvent(data){
  const w = t(), d = $('#models'); if (!d) return;
  const prog = d.querySelector('.mprog'); prog.hidden = false;
  const phaseLabel = data.phase === 'verifying' ? w.phaseVerifying
    : data.phase === 'extracting' ? w.phaseExtracting : w.phaseDownloading;
  const step = data.count > 1 ? ` (${data.index + 1}/${data.count})` : '';
  const name = data.pack === 'furi' ? w.packFuriTitle : w.packBaseTitle;
  d.querySelector('.mprog-phase').textContent = `${name}${step} · ${phaseLabel}`;
  const pct = data.percent || 0;
  let meta = `${pct}%`;
  if (data.phase === 'downloading' && data.total > 0){
    const spd = data.speed > 0 ? ` · ${fmtMb(data.speed)} MB/s` : '';
    meta = `${fmtMb(data.done)} / ${fmtMb(data.total)} MB (${pct}%)${spd}`;
  }
  d.querySelector('.mprog-meta').textContent = meta;
  d.querySelector('.mbar i').style.width = `${pct}%`;
}
async function startModelsDownload(selected){
  if (!selected?.length || packState.downloading) return;
  const onlyBase = !modelPacks.base && !modelPacks.furi && selected.length === 1 && selected[0] === 'base';
  if (onlyBase && prefs.furigana_read){
    prefs.furigana_read = false;
    api.set_setting('furigana_read', false);
  }
  packState.downloading = true;
  const d = $('#models');
  d.querySelector('.mprog').hidden = false;
  d.querySelector('.mprog-phase').textContent = t().phaseDownloading;
  d.querySelector('.mprog-meta').textContent = '0%';
  d.querySelector('.mbar i').style.width = '0';
  paintModelsDialog();
  let res = null, callError = null;
  try {
    res = await api.download_models(selected);
  } catch (err){
    callError = err;
  } finally {
    packState.downloading = false;
  }
  if (res?.packs) modelPacks = res.packs;
  if (callError){
    paintModelsDialog();
    await tell(t().error, String(callError?.message || callError));
    if (modelPacks.base && model.state === 'missing') await api.load_models();
    return;
  }
  if (res?.cancelled){
    paintModelsDialog();
    toast(t().downloadCancelled);
    if (modelPacks.base && model.state === 'missing') await api.load_models();
    return;
  }
  if (res?.error){
    paintModelsDialog();
    await tell(t().error, res.error);
    if (modelPacks.base && model.state === 'missing') await api.load_models();
    return;
  }
  if (selected.includes('furi') && modelPacks.furi && !prefs.furigana_read){
    prefs.furigana_read = true;
    api.set_setting('furigana_read', true);
  }
  d.close();
  toast(t().downloadDone);
  await api.load_models();
}
$('#downloadBaseOnly').onclick = () => startModelsDownload(['base']);
$('#models').addEventListener('cancel', e => {
  if (packState.downloading){
    e.preventDefault();
    api.cancel_model_download();
  }
});
$('#openModelsDir').onclick = async () => {
  const res = await api.open_models_folder();
  if (res?.error) toast(res.error);
};
$('#recheckModels').onclick = async () => {
  const res = await api.model_packs();
  if (res){
    modelPacks = res;
    paintModelsDialog();
    if (modelPacks.base && model.state === 'missing'){
      $('#models').close();
      await api.load_models();
    }
  }
};

// ------------------------------------------------------------ saving
async function saveText(saveAs){
  if (!chapter) return;
  document.activeElement?.blur(); await flush();
  let result = await api.save_text(furiExport, false, saveAs === true);
  if (result.exists){
    if (!await ask(t().existsTitle, t().exists(result.exists), [[t().cancel, false], [t().overwrite, true]])) return;
    result = await api.save_text(furiExport, true);
  }
  if (result.error) return tell(t().error, result.error);
  if (result.saved) toast(t().saved(result.saved));
}
async function saveProject(saveAs){
  if (!chapter) return;
  document.activeElement?.blur(); await flush();
  const kept = await api.save_project(saveAs === true);
  if (kept.error) return tell(t().error, kept.error);
  if (kept.saved) toast(t().saved(kept.saved));
}
const save = saveAs => saveText(saveAs);
function closeSaveMenu(){
  const menu = $('#savemenu');
  if (menu && !menu.hidden){menu.hidden = true; $('[data-tip="save"]')?.removeAttribute('aria-expanded')}
}
function toggleSaveMenu(anchor){
  const menu = $('#savemenu');
  if (!chapter || !menu) return;
  if (!menu.hidden) return closeSaveMenu();
  const w = t();
  menu.innerHTML =
    `<button type="button" role="menuitem" data-save="txt"><span>${esc(w.saveTxt(furiExport))}</span><span class="k">${esc(pretty(keyOf('save')))}</span></button>` +
    `<button type="button" role="menuitem" data-save="txtAs"><span>${esc(w.saveTxtAs)}</span><span class="k">${esc(pretty(keyOf('saveAs')))}</span></button>` +
    `<hr><button type="button" role="menuitem" data-save="project"><span>${esc(w.saveProject)}<small>${esc(w.saveProjectNote)}</small></span></button>`;
  menu.hidden = false;
  const r = anchor.getBoundingClientRect();
  menu.style.left = Math.max(4, Math.min(innerWidth - menu.offsetWidth - 4, r.left)) + 'px';
  menu.style.top = (r.bottom + 4) + 'px';
  anchor.setAttribute('aria-expanded', 'true');
}
$('#savemenu').addEventListener('click', e => {
  const b = e.target.closest('button[data-save]'); if (!b) return;
  const act = b.dataset.save;
  closeSaveMenu();
  if (act === 'txt') saveText(false);
  else if (act === 'txtAs') saveText(true);
  else if (act === 'project') saveProject(false);
});
addEventListener('pointerdown', e => {
  if (!e.target.closest('#savemenu, [data-tip="save"]')) closeSaveMenu();
});

