// Notes on all lines, the size of the text, the how-to and settings windows.
'use strict';
// every line shows its note field, for going through a page writing them
function showNotes(on){
  body.classList.toggle('notes', on); $('#notes').setAttribute('aria-pressed', on);
  if (prefs.notes_all !== on){prefs.notes_all = on; api.set_setting('notes_all', on)}
}

// ------------------------------------------------------------ size of the text in the list
const SIZES = [15, 17, 19, 21, 24, 27, 30, 34];
function setTextSize(px){
  prefs.textsize = SIZES.includes(+px) ? +px : 21;
  body.style.setProperty('--textsize', prefs.textsize + 'px');
}
$('aside').addEventListener('wheel', e => {
  if (!e.ctrlKey) return;
  e.preventDefault();                                     // the browser would zoom the whole window
  const at = SIZES.indexOf(prefs.textsize), next = SIZES[Math.max(0, Math.min(SIZES.length - 1, at + (e.deltaY < 0 ? 1 : -1)))];
  if (next !== prefs.textsize){setTextSize(next); api.set_setting('textsize', next)}
}, {passive: false});

// ---------------------------------------------------------------- the settings window
let draft = null, category = 'general', catching = null;
// ---- the how-to dialog: the same frame as Settings, with the keys the user really has
const kbd = name => pretty(keyOf(name)).split(/\s*\+\s*/).filter(Boolean).map(k => `<kbd>${esc(k)}</kbd>`).join('+') || '–';
const caps = (...k) => k.map(x => `<kbd>${esc(x)}</kbd>`).join('+');
const howStep = (n, title, ...paras) => `<div class="step"><span class="num">${n}</span><div><h5>${title}</h5>${paras.map(p => `<p>${p}</p>`).join('')}</div></div>`;
const GUIDE = {
  vi: {
    start: () => `<h2>Bắt đầu nhanh</h2><p class="lead">Đọc một chương manga tiếng Nhật, kèm furigana, ngay trên máy bạn.</p>` +
      howStep(1, 'Mở chương', `Bấm ${kbd('open')} hoặc kéo thả thư mục (hay ảnh) vào cửa sổ.`) +
      howStep(2, 'Đọc', `${kbd('ocr')} đọc tất cả trang, ${kbd('reread')} đọc lại trang đang xem.`, 'Lần đầu mở, app mất vài giây để nạp model.') +
      howStep(3, 'Soát từng trang', `Mỗi khung chữ trên trang là một dòng, đúng thứ tự đọc. Bấm vào khung để chọn, bấm đúp (hoặc nhấn ${kbd('editLine')}) để sửa; ${caps('Enter')} lưu và quay lại chế độ chọn, ${caps('Esc')} huỷ thay đổi đang gõ.`, 'Cách đọc furigana viết là <code>漢字《かんじ》</code>.') +
      howStep(4, 'Lưu', `${kbd('save')} ghi file <code>tên-thư-mục.txt</code> vào thư mục chương (chữ thuần hoặc kèm furigana).`),
    edit: () => `<h2>Chỉnh sửa</h2><p class="lead">Mỗi dòng ứng với một khung chữ; sửa trực tiếp trong danh sách bên phải.</p>` +
      howStep(1, 'Xuống dòng và gộp câu', `${caps('Shift', 'Enter')} xuống dòng trong cùng câu. ${caps('Backspace')} ở đầu câu gộp với câu trên. Một câu nằm ở nhiều khung: chọn các dòng rồi ${kbd('toggleGroup')} để nhóm lại, khung vẫn rời nhau.`) +
      howStep(2, 'Đổi thứ tự và xoá', `${caps('↑')} ${caps('↓')} chuyển giữa các dòng (${caps('Shift')}+bấm hoặc ${caps('Shift')}+${caps('↑')} ${caps('↓')} để chọn nhiều dòng), ${kbd('editLine')} để sửa, ${kbd('up')} ${kbd('down')} dời dòng; kéo cột số cũng được. ${kbd('remove')} xoá, ${kbd('undo')} / ${kbd('redo')} hoàn tác.`) +
      howStep(3, 'Furigana', `${kbd('furi')} bật hoặc tắt hiển thị. Khi một cách đọc ứng với nhiều chữ liền nhau, dùng <code>｜今世《こんせ》</code> để đánh dấu chỗ bắt đầu.`) +
      howStep(4, 'Đọc thêm chỗ bị sót', `Giữ ${caps('Shift')} và kéo chuột quanh chữ (khoanh nhiều chỗ được), rồi ${caps('Space')} để đọc. ${caps('Esc')} bỏ các khung đang chờ.`),
    keys: () => `<h2>Phím tắt hay dùng</h2><p class="lead">Đây là phím hiện tại của bạn; đổi trong Cài đặt, mục Phím tắt.</p><div class="keys2">` +
      [['Phóng to / thu nhỏ', 'lăn chuột'], ['Di chuyển trang', 'kéo chuột'], ['Vừa khung', kbd('fit')], ['Hiện / ẩn khung', kbd('boxes')],
       ['Lưới trang', kbd('pages')], ['Trang trước / sau', kbd('prev') + ' ' + kbd('next')], ['Đổi sáng / tối', kbd('theme')], ['Toàn màn hình', kbd('full')],
       ['Lưu', kbd('save')], ['Lưu thành…', kbd('saveAs')], ['Cài đặt', kbd('settings')], ['Cỡ chữ (trên cột thoại)', caps('Ctrl', 'lăn chuột')]]
      .map(([l, k]) => `<div><span>${l}</span><b>${k}</b></div>`).join('') + '</div>',
  },
  en: {
    start: () => `<h2>Quick start</h2><p class="lead">Read a chapter of Japanese manga, furigana included, on your own computer.</p>` +
      howStep(1, 'Open a chapter', `Press ${kbd('open')} or drag a folder (or images) into the window.`) +
      howStep(2, 'Read', `${kbd('ocr')} reads all pages, ${kbd('reread')} reads the page you are viewing again.`, 'On first launch the app needs a few seconds to load its models.') +
      howStep(3, 'Check each page', `Each text box on the page is one row, in reading order. Click a box to select it, double-click (or press ${kbd('editLine')}) to edit; ${caps('Enter')} saves and returns to selection, ${caps('Esc')} discards unsaved typing.`, 'Furigana is written <code>漢字《かんじ》</code>.') +
      howStep(4, 'Save', `${kbd('save')} writes <code>folder-name.txt</code> into the chapter folder (plain text or with furigana).`),
    edit: () => `<h2>Editing</h2><p class="lead">One row per text box; edit directly in the list on the right.</p>` +
      howStep(1, 'Line breaks and joining', `${caps('Shift', 'Enter')} inserts a line break inside the current row. ${caps('Backspace')} at the start of a row joins it to the row above. For a sentence spread over several boxes, select the rows and press ${kbd('toggleGroup')} to group them; the boxes stay apart.`) +
      howStep(2, 'Reorder and delete', `${caps('↑')} ${caps('↓')} move between rows (${caps('Shift')}+click or ${caps('Shift')}+${caps('↑')} ${caps('↓')} selects a range), ${kbd('editLine')} edits, ${kbd('up')} ${kbd('down')} move rows; dragging the number column works too. ${kbd('remove')} deletes, ${kbd('undo')} / ${kbd('redo')} undo and redo.`) +
      howStep(3, 'Furigana', `${kbd('furi')} shows or hides it. When one reading belongs to several consecutive characters, use <code>｜今世《こんせ》</code> to mark where the base text starts.`) +
      howStep(4, 'Read what was missed', `Hold ${caps('Shift')} and drag around the text (as many areas as you like), then press ${caps('Space')} to read. ${caps('Esc')} clears the pending boxes.`),
    keys: () => `<h2>Everyday keys</h2><p class="lead">These are your current keys; change them in Settings, under Keyboard shortcuts.</p><div class="keys2">` +
      [['Zoom', 'mouse wheel'], ['Move the page', 'drag'], ['Fit to window', kbd('fit')], ['Show / hide boxes', kbd('boxes')],
       ['Page grid', kbd('pages')], ['Previous / next page', kbd('prev') + ' ' + kbd('next')], ['Light / dark', kbd('theme')], ['Full screen', kbd('full')],
       ['Save', kbd('save')], ['Save as…', kbd('saveAs')], ['Settings', kbd('settings')], ['Line text size (over text panel)', caps('Ctrl', 'wheel')]]
      .map(([l, k]) => `<div><span>${l}</span><b>${k}</b></div>`).join('') + '</div>',
  },
};
let guidePage = 'start';
function paintGuide(){
  const w = t();
  $('#howto .cats').innerHTML = `<h3>${w.howto}</h3>` + [['start', w.howStart], ['edit', w.howEdit], ['keys', w.howKeys]]
    .map(([c, label]) => `<button data-page="${c}" aria-selected="${c === guidePage}">${label}</button>`).join('');
  $('#howto .pane').innerHTML = GUIDE[lang][guidePage](); $('#howto .pane').scrollTop = 0;
  $('#howto [data-act=close]').textContent = w.howClose;
}
function openGuide(){guidePage = 'start'; paintGuide(); $('#howto').showModal(); $('#howto .cats [aria-selected=true]').focus()}
$('#howto').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.page){guidePage = b.dataset.page; paintGuide()} else if (b.dataset.act === 'close') $('#howto').close();
});

async function openSettings(first){
  const found = await api.detect_settings();
  draft = {lang, theme: document.documentElement.dataset.theme, furigana_export: furiExport, furigana_read: prefs.furigana_read,
           sound: prefs.sound, one_click_edit: prefs[oneClickKey()], shift_mark: prefs.shift_mark, sfx_read: prefs.sfx_read, sfx_export: prefs.sfx_export, note_export: prefs.note_export, dev_mode: !!prefs.dev_mode, keys: {...keymap}, detect: found, seeAll: !!prefs.seeAll, textsize: prefs.textsize, touched: false};
  category = first || 'general'; paintSettings(); $('#settings').showModal();
  $('#settings .cats [aria-selected=true]').focus();     // not the first button, which would look picked too
}
const option = (label, control, note) => `<div class="opt plain"><span>${label}${note ? `<small>${note}</small>` : ''}</span>${control}</div>`;
const dropdown = (name, value, choices) => `<select data-set="${name}">${choices.map(([v, label]) => `<option value="${v}" ${String(value) === String(v) ? 'selected' : ''}>${label}</option>`).join('')}</select>`;
const check = (name, value) => `<input type="checkbox" data-set="${name}" ${value ? 'checked' : ''}>`;
const number = (name, value) => `<input type="number" step="any" data-det="${name}" value="${value}">`;
function paintSettings(){
  const w = t(), d = draft.detect;
  $('#settings .cats').innerHTML = `<h3>${w.settings}</h3>` + ['general', 'detect', 'shortcuts'].filter(c => c !== 'detect' || prefs.dev_env)
    .map(c => `<button data-cat="${c}" aria-selected="${c === category}">${w[c]}</button>`).join('');
  $('#settings [data-act=cancel]').textContent = w.cancel; $('#settings [data-act=ok]').textContent = w.apply;
  const pane = $('#settings .pane');
  if (category === 'general') pane.innerHTML =
    `<h4>${w.gDisplay}</h4>` +
    option(w.language, dropdown('lang', draft.lang, [['vi', 'Tiếng Việt'], ['en', 'English']])) +
    option(w.themeName, dropdown('theme', draft.theme, [['dark', w.dark], ['light', w.light]])) +
    option(w.textSize, dropdown('textsize', draft.textsize, SIZES.map(s => [s, s + ' px'])), w.textNote) +
    `<h4>${w.gInteract}</h4>` +
    option(w.shiftMark, dropdown('shift_mark', draft.shift_mark, [['drag', w.shiftDrag], ['hover', w.shiftHover]]), w.shiftNote) +
    option(w.oneClick, dropdown('one_click_edit', draft.one_click_edit, [[true, w.oneClickSingle], [false, w.oneClickDouble]]), w.oneClickNote) +
    `<h4>${w.gReadSave}</h4>` +
    option(w.exportDefault, dropdown('furigana_export', draft.furigana_export, [[true, w.withFuri], [false, w.plain]])) +
    option(w.furiRead, check('furigana_read', draft.furigana_read), w.furiNote) +
    option(w.sfxRead, check('sfx_read', draft.sfx_read), w.sfxNote) +
    option(w.sfxExport, check('sfx_export', draft.sfx_export)) +
    option(w.noteExport, check('note_export', draft.note_export)) +
    option(w.sound, check('sound', draft.sound), w.soundNote) +
    option(w.modelsLabel, `<button type="button" data-act="manageModels">${esc(w.manageModels)}</button>`,
      modelPacks.base ? (modelPacks.furi ? w.modelsStateBoth : w.modelsStateBase) : w.modelsStateNone) +
    option(`${w.devMode} <button type="button" class="help-dot" data-act="devInfo" aria-label="?">?</button>`, check('dev_mode', draft.dev_mode), w.devNote);
  else if (category === 'detect') pane.innerHTML =
    option(w.detector, `<select data-det="detector">${[['yolo+ogkalu', 'YOLO + ogkalu'], ['yolo', 'YOLO'], ['ogkalu', 'ogkalu']].map(([v, l]) => `<option value="${v}" ${d.detector === v ? 'selected' : ''}>${l}</option>`).join('')}</select>`) +
    option(w.conf, number('conf', d.conf)) + option(w.conf2, number('conf2', d.conf2)) + option(w.sfx_conf, number('sfx_conf', d.sfx_conf)) + option(w.iou, number('iou', d.iou)) +
    option(w.imgsz, number('imgsz', d.imgsz)) + option(w.pad_cap, number('pad_cap', d.pad_cap)) +
    option(w.tighten, `<input type="checkbox" data-det="tighten" ${d.tighten ? 'checked' : ''}>`) +
    option(w.seeAll, check('seeAll', draft.seeAll), w.seeNote) +
    `<p style="margin-top:12px"><button data-act="recommended">${w.recommended}</button></p>`;
  else {
    pane.innerHTML = `<p class="dim">${w.keyHelp}</p><div class="keybar"><input id="keysearch" type="text" placeholder="${w.search}"><button data-act="resetkeys">${w.resetAll}</button></div><div id="keylist"></div>`;
    paintKeys(); $('#keysearch').oninput = paintKeys;
  }
}
function paintKeys(){
  const w = t(), wanted = ($('#keysearch')?.value || '').toLowerCase();
  let group = '', html = '';
  for (const [g, name] of ACTIONS){
    if (name === 'seeBoxes' && !prefs.dev_env) continue;
    if (name === 'askAI' && !prefs.dev_env) continue;
    if (name === 'editBox' && !(prefs.dev_env || draft.dev_mode)) continue;
    const key = keyOf(name, draft.keys);
    if (wanted && !(w[name] + ' ' + pretty(key)).toLowerCase().includes(wanted)) continue;
    if (g !== group){group = g; html += `<h4>${w[g]}</h4>`}
    html += `<div class="opt"><span>${w[name]}</span><button class="key${catching === name ? ' catching' : ''}" data-key="${name}">${catching === name ? w.press : key ? esc(pretty(key)) : w.none}</button><button class="clear" data-clear="${name}">×</button></div>`;
  }
  $('#keylist').innerHTML = html;
}
$('#settings').addEventListener('click', async e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.cat){category = b.dataset.cat; catching = null; paintSettings()}
  else if (b.dataset.key){catching = b.dataset.key; paintKeys(); $(`[data-key="${catching}"]`)?.focus()}
  else if (b.dataset.clear){draft.keys[b.dataset.clear] = ''; paintKeys()}
  else if (b.dataset.act === 'resetkeys'){draft.keys = {}; paintKeys()}
  else if (b.dataset.act === 'recommended'){draft.detect = await api.detect_settings(draft.detect.detector); draft.touched = true; paintSettings()}
  else if (b.dataset.act === 'devInfo') tell(t().devInfoTitle, t().devInfoBody);
  else if (b.dataset.act === 'manageModels'){$('#settings').close(); openModelsDialog()}
  else if (b.dataset.act === 'cancel') $('#settings').close();
  else if (b.dataset.act === 'ok') applySettings();
});
$('#settings').addEventListener('change', async e => {
  const el = e.target;
  if (el.dataset.set){
    const name = el.dataset.set, value = el.type === 'checkbox' ? el.checked : el.value;
    draft[name] = (name === 'furigana_export' || name === 'one_click_edit') ? value === 'true' : value;
  } else if (el.dataset.det){
    draft.touched = true;
    if (el.dataset.det === 'detector'){draft.detect = await api.detect_settings(el.value); paintSettings()}
    else draft.detect[el.dataset.det] = el.type === 'checkbox' ? el.checked : Number(el.value);
  }
});
$('#settings').addEventListener('keydown', e => {
  if (!catching) return;
  e.preventDefault(); e.stopPropagation();
  const combo = comboOf(e); if (!combo) return;
  if (combo !== 'Escape'){
    for (const [, name] of ACTIONS) if (name !== catching && keyOf(name, draft.keys) === combo) draft.keys[name] = '';   // one key, one action
    draft.keys[catching] = combo;
  }
  catching = null; paintKeys();
});
$('#settings').addEventListener('cancel', e => {if (catching) e.preventDefault()});
function applySettings(){
  $('#settings').close(); catching = null;
  keymap = draft.keys; api.set_setting('keys', keymap);
  const wantFuri = !!draft.furigana_read;
  const needFuriPack = wantFuri && !modelPacks.furi;
  if (!needFuriPack){
    prefs.furigana_read = wantFuri;
    api.set_setting('furigana_read', wantFuri);
  }
  prefs.sound = draft.sound; api.set_setting('sound', draft.sound);
  const clickKey = oneClickKey();
  if (prefs[clickKey] !== draft.one_click_edit){prefs[clickKey] = draft.one_click_edit; api.set_setting(clickKey, draft.one_click_edit); if (chapter) paint()}
  prefs.shift_mark = draft.shift_mark === 'hover' ? 'hover' : 'drag'; api.set_setting('shift_mark', prefs.shift_mark);
  setTextSize(draft.textsize); api.set_setting('textsize', prefs.textsize);
  for (const name of ['sfx_read', 'sfx_export', 'note_export']){prefs[name] = draft[name]; api.set_setting(name, draft[name])}
  furiExport = draft.furigana_export; api.set_setting('furigana_export', furiExport);
  prefs.dev_mode = !!draft.dev_mode; api.set_setting('dev_mode', prefs.dev_mode);
  prefs.dev = !!(prefs.dev_env || prefs.dev_mode);
  $('[data-tip="seeBoxes"]').hidden = !prefs.dev_env;
  $('[data-tip="askAI"]').hidden = !prefs.dev_env;
  if (!prefs.dev_env) draft.seeAll = false;
  if (!prefs.dev && editingBox) cancelBoxEdit();
  const d = draft.detect;
  if (draft.touched && d.conf >= 0 && d.conf < 1 && d.iou > 0 && d.iou <= 1 && d.imgsz >= 320 && d.imgsz <= 2560 && d.imgsz % 32 === 0)
    api.set_setting('detect', d);
  prefs.seeAll = draft.seeAll; seen = null;
  $('[data-tip="seeBoxes"]').setAttribute('aria-pressed', !!prefs.seeAll);
  if (chapter){paintBoxes(); paintPicks(); if (prefs.seeAll) lookAtAll()}
  fade(() => {setTheme(draft.theme); setLang(draft.lang)});
  if (needFuriPack) openModelsDialog({forFuri: true});
}

