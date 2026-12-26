// Loaded last: buttons, panel widths, hover help and the start of the page.
'use strict';
press('#gohome', () => {closeSaveMenu(); goHome()});
press('#webmode', () => api.open_in_browser());
press('#picks .read', () => editingBox ? commitBoxEdit() : readPicks());
press('#picks .keep', keepPicks);
press('#picks .drop', dropPicks);
press('#boxedit .group', toggleGroup);
press('#boxedit .editbox', () => {if (editor.current >= 0) startBoxEdit(editor.current)});
press('#openFolder', opener('open_folder'));
press('#drop', () => {if (inBrowser()) opener('open_folder')()});
press('#openImages', opener('open_images'));
press('#navbtn', turnNav);
for (const name of ['open', 'ocr', 'reread', 'reset', 'region', 'prev', 'next', 'seeBoxes', 'askAI'])
  press(`[data-tip="${name}"]`, () => ACTIONS.find(a => a[1] === name)[3]());
press('[data-tip="save"]', () => {hide(); toggleSaveMenu($('[data-tip="save"]'))});
press('[data-tip="settings"]', () => {closeSaveMenu(); openSettings()});
press('#minus', () => step(.8));
press('#plus', () => step(1.25));
press('#fit', fitPage);
press('#zoom', fitPage);
press('#pager', pageGrid);
press('#boxes', () => ACTIONS.find(a => a[1] === 'boxes')[3]());
press('#furi', () => ACTIONS.find(a => a[1] === 'furi')[3]());
press('#notes', () => ACTIONS.find(a => a[1] === 'notes')[3]());
press('#theme', () => ACTIONS.find(a => a[1] === 'theme')[3]());
press('#lang', () => fade(() => setLang(lang === 'vi' ? 'en' : 'vi')));
press('#filename', async () => {
  if (!chapter || !chapter.can_reveal || quiet()) return;
  const res = await api.reveal_page(index);
  if (res?.error) toast(res.error);
});
press('#pause', togglePause);
press('#stop', () => api.stop_batch());
press('#keys', () => openSettings());
press('#guide', openGuide);
press('#model', () => {
  if (model.state === 'missing') openModelsDialog();
  else if (model.state === 'error') tell(t().error, model.detail).then(() => api.load_models());
});
$('#recent').addEventListener('click', async e => {const b = e.target.closest('button[data-key]');
  if (b) openChapter(await api.open_recent(b.dataset.key))});
$('#pages').addEventListener('click', e => {const f = e.target.closest('figure'); if (f){f.focus({preventScroll: true}); showPage(+f.dataset.i)}});
$('#pages').addEventListener('keydown', e => {
  const f = e.target.closest('figure'); if (!f) return;
  if (e.key === 'Enter') showPage(+f.dataset.i);
  else if (e.key === 'Delete'){e.preventDefault(); e.stopPropagation(); removePage(+f.dataset.i)}
  else if (e.key === 'ArrowUp' || e.key === 'ArrowDown'){
    e.preventDefault();
    const next = +f.dataset.i + (e.key === 'ArrowUp' ? -1 : 1);
    if (next >= 0 && next < (chapter?.labels.length || 0)){
      showPage(next);
      $(`#pages figure[data-i="${next}"]`)?.focus({preventScroll: true});
    }
  }
});

function splitter(handle, name, measure, low, high){
  const set = w => body.style.setProperty('--' + name, Math.round(Math.max(low, Math.min(high(), w))) + 'px');
  const keep = () => api.set_setting(name, parseInt(body.style.getPropertyValue('--' + name)) || (name === 'navw' ? 140 : 400));
  handle.onpointerdown = e => {handle.setPointerCapture(e.pointerId); handle.classList.add('held'); body.classList.remove('sliding')};
  handle.onpointermove = e => {if (handle.hasPointerCapture(e.pointerId)) set(measure(e))};
  handle.onpointerup = () => {handle.classList.remove('held'); keep()};
  handle.ondblclick = () => {body.style.removeProperty('--' + name); keep()};
}
splitter($('#split'), 'right', e => innerWidth - e.clientX - 2, 280, () => innerWidth * .65);
splitter($('#navsplit'), 'navw', e => e.clientX - 2, 110, () => 260);

// hover help: after half a second, then at once while moving along the buttons
const tip = $('#tip'); let wait = 0, shownAt = 0, over = null;
function hide(){clearTimeout(wait); if (tip.classList.contains('on')) shownAt = Date.now(); tip.classList.remove('on'); over = null}
function show(el){
  if (!$('#savemenu').hidden) return;
  const text = el.dataset.tipText || (el.dataset.tip ? helpFor(el.dataset.tip) : '');
  if (!text) return;
  tip.textContent = text; const r = el.getBoundingClientRect();
  tip.style.left = Math.max(4, Math.min(innerWidth - tip.offsetWidth - 4, r.left + r.width/2 - tip.offsetWidth/2)) + 'px';
  const below = r.bottom + 6, h = tip.offsetHeight;
  tip.style.top = (r.height > 200 ? Math.min(r.top + 40, r.bottom - 36)
    : below + h + 4 > innerHeight ? Math.max(4, r.top - h - 6) : below) + 'px';
  tip.classList.add('on');
}
function offer(el){
  if (!$('#savemenu').hidden){hide(); return}
  if (el === over) return;
  const warm = tip.classList.contains('on') || Date.now() - shownAt < 300; hide(); over = el;
  if (el) wait = setTimeout(() => show(el), warm ? 0 : 500);
}
addEventListener('pointerover', e => offer(e.target.closest('[data-tip], [data-tip-text]')));
addEventListener('pointerdown', hide);
document.documentElement.onpointerleave = hide;

// ------------------------------------------------------------ start
async function start(){
  api = window.pywebview.api;
  const boot = await api.boot(), s = boot.settings;
  lang = s.lang === 'en' ? 'en' : 'vi'; furiExport = s.furigana_export; recent = boot.recent; model = boot.model;
  if (boot.packs) modelPacks = boot.packs;
  document.documentElement.dataset.theme = s.theme === 'light' ? 'light' : 'dark';
  body.style.setProperty('--navw', s.navw + 'px'); body.style.setProperty('--right', s.right + 'px');
  body.classList.toggle('nonav', s.nonav);
  keymap = s.keys || {}; prefs = {furigana_read: s.furigana_read, sound: s.sound, one_click_edit: s.one_click_edit, app_one_click_edit: s.app_one_click_edit, update_check: s.update_check, update_skipped: s.update_skipped, shift_mark: s.shift_mark === 'hover' ? 'hover' : 'drag', sfx_read: s.sfx_read, sfx_export: s.sfx_export, note_export: s.note_export, notes_all: s.notes_all, sfx_open: s.sfx_open, dev_env: !!boot.dev_env, dev_mode: !!s.dev_mode, dev_warn_skip: !!s.dev_warn_skip, dev: !!(boot.dev || s.dev_mode), seeAll: false};
  setTextSize(s.textsize);
  showNotes(!!s.notes_all);
  $('[data-tip="seeBoxes"]').hidden = !prefs.dev_env;
  $('[data-tip="askAI"]').hidden = !prefs.dev_env;
  words();
  if (model.state !== 'ready'){
    api.load_models().then(res => {
      if (res?.packs) modelPacks = res.packs;
      if (!$('dialog[open]')){
        if (res?.state === 'missing') openModelsDialog();
        else if (res?.state === 'ready' && prefs.furigana_read && res.packs && !res.packs.furi) openModelsDialog({forFuri: true});
      }
    });
  }
  api.app_info().then(info => {appVersion = info.version; paintVersion(); if (prefs.update_check) lookForUpdate(false)});
}
window.addEventListener('pywebviewready', start);
