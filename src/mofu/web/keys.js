// What Python sends, what is locked while it reads, and every action that can have a key.
'use strict';
// ------------------------------------------------------------ messages from Python
const app = {busy: () => !!(batch || singleRun), on(event, data){
  if (event === 'dropping') return progress(t().dropping(data.done, data.total));
  if (event === 'drop-failed') return tell(t().error, data);
  if (event === 'model'){
    loadingSince = data.state !== 'loading' ? 0 : loadingSince || Date.now();
    model = data; if (data.packs) modelPacks = data.packs;
    paintStatus(); if (batch || singleRun) lock();
  }
  else if (event === 'model-download') onModelDownloadEvent(data);
  else if (event === 'update') progress(t().downloading(data.percent));
  else if (event === 'opened') openChapter(data);
  else if (event === 'progress'){
    $('#progress').hidden = false; batch = batch || newBatch(undefined); startTimer(); batch.total = data.total; lock();
    $('#ptext').textContent = t().progress(data.index + 1, data.done + 1, data.total);
    $('#pfill').style.width = (data.done / data.total * 100) + '%';
    if (data.index !== index || !list.contains(document.activeElement)) showPage(data.index, true);      // the page being read is the one on screen
  } else if (event === 'page'){
    if (!chapter) return;
    chapter.counts[data.index] = data.lines.length;
    if (data.index !== index) editor.dropHistory(pageIds[data.index]);
    if (batch){batch.finished++; batch.done.add(data.index); batch.latest = data.index; paintRun(); paintDone()}
    // the view stays on the page just read until the next one is ready; never pull text from under typing
    if (list.contains(document.activeElement)) return;
    if (data.index === index){editor.replaceFromOcr(data.lines, {keepUndo: false}); paint()}
    else if (quiet()) showPage(data.index, true);
  } else if (event === 'failed'){
    if (batch){batch.finished++; batch.failed.push(data.index); paintRun()}
    toast(t().pageFailed(data.index + 1) + ' ' + data.error);
  }
  else if (event === 'finished'){
    const from = batch?.from;
    clearInterval(batch?.timer); batch = null; $('#progress').hidden = true; lock();
    if (!data.stopped && from !== undefined) showPage(from);
    if (!document.hasFocus()) api.beep();
    toast(data.stopped ? t().stopped : data.failed.length ? data.failed.map(i => t().pageFailed(i + 1)).join(' ') : t().done);
  }
}};
window.app = app;

// ------------------------------------------------------------ buttons, keys, panel widths
const turnNav = () => {body.classList.add('sliding'); const hidden = body.classList.toggle('nonav');
  $('#navbtn').setAttribute('aria-expanded', !hidden); api.set_setting('nonav', hidden)};
body.addEventListener('transitionend', e => {if (e.target === body) body.classList.remove('sliding')});
const press = (selector, fn) => $(selector).onclick = fn;
// while pages are being read the view follows them: nothing that moves or reads may be used
const LOCKED = ['open', 'openImages', 'prev', 'next', 'pages', 'ocr', 'ocrAgain', 'reread', 'reset', 'region', 'askAI', 'undo', 'redo', 'editLine', 'editBox', 'toggleSfx', 'toggleGroup', 'up', 'down', 'remove', 'add'];
function lock(){
  const on = quiet(), single = !!singleRun, picksMode = singleRun?.kind === 'picks';
  body.classList.toggle('locked', on);
  body.classList.toggle('reading', on);
  body.classList.toggle('reading-single', single);
  body.classList.toggle('reading-picks', picksMode);
  const loading = on && model.state === 'loading';
  body.classList.toggle('loading', loading);                       // the wait is for the models: no page is being read yet
  $('#sleeper').classList.toggle('spinning', single || loading);
  LOCKED.forEach(name => $$(`header [data-tip="${name}"]`).forEach(b => b.disabled = on));
  $('#pager').classList.toggle('off', on);
  if (on) marking(false);
  $('#picks').hidden = !picks.length || single;
  if (on || single) $('#boxedit').hidden = true; else syncBoxEditPill();
  $('#progress').hidden = !batch || on;
  paintRun(); paintSingle(); paintDone();
  if (!on){const arc = $('#sleeper .arc'); if (arc) arc.style.strokeDasharray = `0 ${RING}`}
}
const opener = method => async () => {const opened = await api[method](); if (opened) openChapter(opened)};
const flip = (button, fn) => {const on = button.getAttribute('aria-pressed') !== 'true'; button.setAttribute('aria-pressed', on); fn(on)};
const setTheme = name => {document.documentElement.dataset.theme = name; api.set_setting('theme', name)};
const setLang = name => {lang = name; words(); if (chapter) paintPicks(); api.set_setting('lang', name)};

function pageGrid(){
  if (!chapter || batch || singleRun) return;
  const box = $('#grid'), holder = box.firstElementChild;
  holder.innerHTML = chapter.labels.map((name, i) => `<button data-i="${i}" ${i === index ? 'aria-current="page"' : ''}><img alt=""><span>${i+1}</span></button>`).join('');
  box.showModal(); holder.children[index]?.focus();
  const small = $$('#pages img');
  gridSeen?.disconnect();
  gridSeen = new IntersectionObserver(seen => seen.forEach(async entry => {
    if (!entry.isIntersecting) return;
    const b = entry.target, i = +b.dataset.i; gridSeen.unobserve(b);
    b.firstChild.src = small[i]?.getAttribute('src') || await api.thumb(i);
  }), {root: box, rootMargin: '300px'});
  [...holder.children].forEach(b => gridSeen.observe(b));
}
let gridSeen = null;
$('#grid').addEventListener('click', e => {const b = e.target.closest('button[data-i]'); $('#grid').close(); if (b) showPage(+b.dataset.i)});

// ---- every action that can have a key: [group, name, default key, what it does, usable without a chapter]
const ACTIONS = [
  ['gFile', 'open', 'Ctrl+O', opener('open_folder'), true],
  ['gFile', 'openImages', 'Ctrl+Shift+O', opener('open_images'), true],
  ['gFile', 'save', 'Ctrl+S', () => saveText(false)],
  ['gFile', 'saveAs', 'Ctrl+Shift+S', () => saveText(true)],
  ['gFile', 'settings', 'Ctrl+,', () => openSettings(), true],
  ['gPage', 'prev', 'ArrowLeft', () => showPage(index - 1)],
  ['gPage', 'next', 'ArrowRight', () => showPage(index + 1)],
  ['gPage', 'pages', 'Ctrl+G', pageGrid],
  ['gPage', 'nav', 'Ctrl+B', turnNav],
  ['gView', 'zoomin', 'Ctrl+=', () => step(1.25)],
  ['gView', 'zoomout', 'Ctrl+-', () => step(.8)],
  ['gView', 'fit', 'Ctrl+0', fitPage],
  ['gView', 'boxes', 'B', () => flip($('#boxes'), on => sheet.classList.toggle('noboxes', !on))],
  ['gView', 'furi', 'R', () => {if (!$('#furi').disabled){furiShown = !furiShown; paintFuri()}}],
  ['gView', 'notes', '', () => flip($('#notes'), showNotes)],
  ['gView', 'seeBoxes', 'Ctrl+D', toggleSeen],
  ['gView', 'full', 'F11', () => api.full_screen(), true],
  ['gView', 'theme', 'Ctrl+T', () => fade(() => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark')), true],
  ['gRead', 'ocr', 'F5', () => readChapter(false)],
  ['gRead', 'ocrAgain', 'Shift+F5', () => readChapter(true)],
  ['gRead', 'reread', 'F6', reread],
  ['gRead', 'region', 'M', () => marking(!body.classList.contains('marking'))],
  ['gRead', 'askAI', 'F7', askAI],
  ['gEdit', 'undo', 'Ctrl+Z', undo],
  ['gEdit', 'redo', 'Ctrl+Y', redo],
  ['gEdit', 'editLine', 'Enter', () => {if (editor.current >= 0 && editor.lines[editor.current]) edit(editor.current)}],
  ['gEdit', 'editBox', 'E', () => {if (prefs.dev && !editingBox && !picks.length && editor.isOneItem() && editor.current >= 0) startBoxEdit(editor.current)}],
  ['gEdit', 'toggleSfx', 'S', () => {if (!editingBox && !picks.length && editor.current >= 0) toggleSelectedSfx()}],
  ['gEdit', 'toggleGroup', 'G', toggleGroup],
  ['gEdit', 'up', 'Ctrl+ArrowUp', () => moveLine(-1)],
  ['gEdit', 'down', 'Ctrl+ArrowDown', () => moveLine(1)],
  ['gEdit', 'remove', 'Ctrl+Delete', () => removeLine()],
  ['gEdit', 'add', 'Ctrl+Enter', addLine],
  ['gEdit', 'reset', '', resetPage],
];
// developer view: every box the detector proposes, with its confidence
function toggleSeen(){
  if (!prefs.dev_env || !chapter) return;
  prefs.seeAll = !prefs.seeAll; seen = null;
  $('[data-tip="seeBoxes"]').setAttribute('aria-pressed', prefs.seeAll);
  paintBoxes(); if (prefs.seeAll) lookAtAll();
}
const keyOf = (name, map = keymap) => map[name] ?? ACTIONS.find(a => a[1] === name)?.[2] ?? '';
const pretty = combo => combo.replace('ArrowLeft', '←').replace('ArrowRight', '→').replace('ArrowUp', '↑').replace('ArrowDown', '↓').replace('Delete', 'Del');
function helpFor(name){
  const key = keyOf(name);
  let label = t()[name];
  if (name === 'ocr' && chapter && chapter.labels.length > 1 && chapter.counts.every(c => c != null)) label = t().ocrAgain;
  else if (name === 'reread' && chapter && chapter.counts[index] == null) label = t().readPage;
  return label + (key ? ` (${pretty(key)})` : '');
}
function comboOf(e){
  if (['Control', 'Shift', 'Alt', 'Meta'].includes(e.key)) return '';
  let key = /^Key[A-Z]$/.test(e.code) ? e.code[3]          // the letter on the key, whatever a Vietnamese or
    : e.key === '+' ? '=' : e.key === ' ' ? 'Space' : e.key.length === 1 ? e.key.toUpperCase() : e.key;   // Japanese input method makes of it
  return [e.ctrlKey && 'Ctrl', e.altKey && 'Alt', e.shiftKey && 'Shift', key].filter(Boolean).join('+');
}

function setShiftMarking(on){
  const active = !!on && !!chapter && !quiet() && !$('dialog[open]');
  body.classList.toggle('shift-marking', active);
}
addEventListener('keyup', e => {if (e.key === 'Shift' || !e.shiftKey){setShiftMarking(false); finishShiftDraw()}});
addEventListener('blur', () => {setShiftMarking(false); cancelShiftDraw()});
addEventListener('keydown', e => {
  if (e.key === 'Shift'){
    setShiftMarking(true);
    const typingShift = e.target.isContentEditable || !!e.target.closest?.('input, textarea, select');
    if (!e.repeat && !e.ctrlKey && !e.altKey && !typingShift) startShiftDraw();
  } else if (shiftDraw){
    cancelShiftDraw();
  }
  if (e.key === 'F5' || (e.ctrlKey && e.key.toLowerCase() === 'r') || e.key === 'F7' || e.key === 'F11') e.preventDefault();  // never reload
  if ($('#ask').open || $('#settings').open || $('#grid').open || $('#about').open || $('#models').open || e.isComposing) return;
  const combo = comboOf(e); if (!combo) return;
  if (combo === 'Escape'){
    if (!$('#savemenu').hidden){e.preventDefault(); return closeSaveMenu()}
    if (e.target.isContentEditable){e.preventDefault(); return discardEdit(e.target)}
    if (editingBox){e.preventDefault(); return cancelBoxEdit()}
    select(-1); return dropPicks();
  }
  const typing = e.target.isContentEditable || !!e.target.closest?.('input, textarea, select'), home = body.classList.contains('home');
  if (editingBox && !typing && combo === 'Enter'){e.preventDefault(); return commitBoxEdit()}
  if (editingBox && !typing && combo === 'Space'){e.preventDefault(); return}
  if (combo === 'Space' && picks.length && !typing){e.preventDefault(); return readPicks()}
  if ((e.key === 'Delete' || e.key === 'Backspace') && !e.ctrlKey && !e.metaKey && !e.altKey && selectedPicks.size && !typing && !quiet()){
    e.preventDefault(); return deleteSelectedPicks();
  }
  if (typing && !e.ctrlKey && !e.altKey && !/^(?:Shift\+)?F\d+$/.test(combo)) return;           // that is text being typed
  if (!typing && !home && !quiet()){
    if (!$('#pages').contains(e.target) && (combo === 'ArrowUp' || combo === 'ArrowDown' || combo === 'Shift+ArrowUp' || combo === 'Shift+ArrowDown') && editor.lines.length){
      e.preventDefault(); return stepSelect(e.key === 'ArrowUp' ? -1 : 1, e.shiftKey);
    }
  }
  if (combo === 'Ctrl+Shift+Z'){e.preventDefault(); return redo()}
  const action = ACTIONS.find(a => keyOf(a[1]) === combo);
  if (!action || (home && !action[4])) return;
  e.preventDefault();
  if (!(quiet() && LOCKED.includes(action[1]))) action[3]();
});

