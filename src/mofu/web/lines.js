// The list of lines and the boxes on the page: selecting, editing, undo, notes, moving lines.
'use strict';
// ------------------------------------------------------------ lines and boxes
function paintBoxes(){
  sheet.replaceChildren($('#page'), $('#scan'));
  const put = (box, cls, label, i, quad) => {
    const [y1, x1, y2, x2] = box, b = document.createElement('div');
    if (i !== undefined) b.dataset.i = i;
    const bw = Math.max(1, x2 - x1), bh = Math.max(1, y2 - y1);
    Object.assign(b.style, {top: y1/10+'%', left: x1/10+'%', height: bh/10+'%', width: bw/10+'%'});
    if (quad && quad.length === 4){
      b.className = 'box quad ' + cls;
      const pts = quad.map(p => `${p[0] - x1},${p[1] - y1}`).join(' ');
      const topPt = quad.reduce((best, p) => (p[1] < best[1] || (p[1] === best[1] && p[0] > best[0])) ? p : best, quad[1]);
      const lx = ((topPt[0] - x1) / bw * 100).toFixed(2), ly = ((topPt[1] - y1) / bh * 100).toFixed(2);
      b.innerHTML = `<svg viewBox="0 0 ${bw} ${bh}" preserveAspectRatio="none"><polygon points="${pts}"/></svg>` +
        `<b style="left:${lx}%;top:${ly}%">${label}</b>`;
    } else {
      b.className = 'box ' + cls;
      b.innerHTML = `<b>${label}</b>`;
    }
    sheet.append(b);
  };
  if (seen){
    seen.forEach(s => put(s.box, 'seen ' + s.state + (s.sfx ? ' sfx' : ''), s.conf.toFixed(2)));
    editor.lines.forEach(line => {
      if (line.box && line.manual){
        const tag = line.conf != null ? `M ${line.conf.toFixed(2)}` : 'M';
        put(line.box, 'seen manual' + (line.sfx ? ' sfx' : ''), tag, undefined, line.quad);
      }
    });
  } else editor.lines.forEach((line, i) => {if (line.box) put(line.box, (line.sfx ? 'sfx ' : '') + (editor.isPicked(i) ? 'on ' : '') + (editingBox && i === editingBox.idx ? 'editing-box' : ''), label(i), i, line.quad)});
  paintPicks();
}
// dialogue is numbered 1, 2, 3; sound effects, kept after it, S1, S2
// The lines of a group are 4a, 4b, 4c on the page; the list says 4 once and a, b, c before the lines
const itemNumber = i => (editor.lines[i].sfx ? 'S' : '') + editor.countItems(editor.lines[i].sfx, i + 1);
const groupLetter = i => {const [a, b] = editor.span(i); return a === b ? '' : String.fromCharCode(97 + (i - a) % 26)};
const label = i => itemNumber(i) + groupLetter(i);
const rowOf = i => list.querySelector(`li[data-i="${i}"]`);
// In the browser one-click editing defaults off so extensions and text selection work without entering edit mode;
// in the app window it defaults on. Configurable separately in Settings for each mode.
const inBrowser = () => document.documentElement.dataset.mode === 'browser';
const oneClickKey = () => inBrowser() ? 'one_click_edit' : 'app_one_click_edit';
const reading = () => !prefs[oneClickKey()];
function paint(){
  const lines = editor.lines;
  const place = i => {const [a, b] = editor.span(i); return a === b ? '' : ' grp' + (i === a ? '' : ' grp-next') + (i === b ? '' : ' grp-more')};
  const row = (line, i) => `<li data-i="${i}" data-letter="${groupLetter(i)}" class="${line.sfx ? 'sfx' : ''}${place(i)}"><span class="n" tabindex="${editor.span(i)[0] === i ? 0 : -1}" data-tip="row">${editor.span(i)[0] === i ? itemNumber(i) : ''}</span>
    <div class="t" lang="ja" contenteditable="${quiet() || reading() ? 'false' : 'plaintext-only'}" spellcheck="false">${ruby(line.s)}</div><button type="button" class="sfxbtn" tabindex="-1" aria-pressed="${!!line.sfx}" data-tip="toggleSfx">SFX</button><div class="note" contenteditable="${quiet() ? 'false' : 'plaintext-only'}" spellcheck="false" data-ph="${esc(t().notePh)}">${esc(line.note || '')}</div></li>`;
  const first = lines.findIndex(l => l.sfx), talk = first < 0 ? lines.length : first;
  let html = lines.slice(0, talk).map(row).join('');
  if (first >= 0) html += `<li class="sfxhead"><button aria-expanded="${!!prefs.sfx_open}"><span class="i">${prefs.sfx_open ? '\uE70D' : '\uE76C'}</span>SFX <small>${editor.countItems(true)}</small></button></li>`
    + (prefs.sfx_open ? lines.slice(first).map((line, k) => row(line, first + k)).join('') : '');
  list.innerHTML = html || (editor.unread ? '' : `<li class="none">${esc(t().nothing)}</li>`);
  paintBoxes(); syncSelection(); paintStatus(); paintNotes();
}
function openEffects(open){
  if (!open) editor.clearSfxSelection();
  prefs.sfx_open = open; api.set_setting('sfx_open', open); paint();
}
function syncSelection(reveal){
  $$('#list li[data-i]').forEach(r => r.classList.toggle('on', editor.isPicked(+r.dataset.i)));
  $$('.box[data-i]').forEach(b => b.classList.toggle('on', editor.isPicked(+b.dataset.i)));
  rowOf(editor.current)?.scrollIntoView({block:'nearest'});
  if (reveal) $(`.box[data-i="${editor.current}"]`)?.scrollIntoView({block:'nearest', inline:'nearest'});
  syncBoxEditPill();
}
function select(i, reveal){
  editor.select(i);
  if (editor.lines[editor.current]?.sfx && !prefs.sfx_open) return openEffects(true);
  syncSelection(reveal);
}
function selectRange(to, reveal){
  if (!editor.selectRange(to, visibleLineIndices())) return;
  if (editor.lines[editor.current]?.sfx && !prefs.sfx_open) return openEffects(true);
  syncSelection(reveal);
}
function togglePick(i, reveal){
  if (!editor.togglePick(i)) return;
  if (editor.current >= 0 && editor.lines[editor.current]?.sfx && !prefs.sfx_open) return openEffects(true);
  syncSelection(reveal);
}
function edit(i, at){
  if (editor.lines[i]?.sfx && !prefs.sfx_open) openEffects(true);
  const field = rowOf(i)?.querySelector('.t'); if (!field) return;
  if (reading()) field.contentEditable = 'plaintext-only';
  field.focus({preventScroll:true});
  const text = editor.lines[i].s; field.textContent = text;
  const range = document.createRange(), node = field.firstChild || field;
  range.setStart(node, node.nodeType === 3 ? Math.min(at ?? text.length, text.length) : 0); range.collapse(true);
  getSelection().removeAllRanges(); getSelection().addRange(range);
  select(i, true);
}
const caret = field => {const s = getSelection(); if (!s.rangeCount) return [0, 0];
  const r = s.getRangeAt(0), before = r.cloneRange(); before.selectNodeContents(field); before.setEnd(r.startContainer, r.startOffset);
  return [before.toString().length, r.toString().length]};

// saving what was typed: shortly after the last key, and before leaving the page
let pending = null, timer = 0, flushing = Promise.resolve();
function changed(){
  pending = {index, lines: editor.serialize()};
  chapter.counts[index] = editor.lines.length; clearTimeout(timer); timer = setTimeout(flush, 400); paintFuri();
}
async function flush(){
  clearTimeout(timer);
  if (pending){
    const job = pending; pending = null;
    const prev = flushing;
    flushing = prev.catch(() => {}).then(() => api.set_lines(job.index, job.lines));
  }
  await flushing;
}
const undo = () => {cancelBoxEdit(); if (editor.undo()){document.activeElement?.blur(); changed(); paint()}};
const redo = () => {cancelBoxEdit(); if (editor.redo()){document.activeElement?.blur(); changed(); paint()}};
function removeLine(i = editor.current){
  cancelBoxEdit();
  const keepSelect = !document.activeElement?.matches?.('.t');
  if (!editor.removeLines(i)) return;
  changed(); paint();
  if (keepSelect && editor.current >= 0) rowOf(editor.current)?.querySelector('.n')?.focus({preventScroll: true});
}
function moveLine(step){
  cancelBoxEdit();
  const wasEditing = document.activeElement?.matches?.('.t');
  const at = wasEditing ? caret(document.activeElement)[0] : undefined;
  if (!editor.moveLines(step)) return;
  changed(); paint();
  if (at !== undefined && editor.current >= 0) edit(editor.current, at);
  if (!wasEditing) rowOf(editor.current)?.querySelector('.n')?.focus({preventScroll: true});
}
function visibleLineIndices(){
  return $$('#list > li[data-i]').map(el => +el.dataset.i);
}
function stepSelect(step, extend){
  const visible = visibleLineIndices().filter(i => editor.span(i)[0] === i);     // a group is one step
  if (!visible.length) return;
  const pos = editor.current < 0 ? -1 : visible.indexOf(editor.span(editor.current)[0]);
  const next = pos < 0 ? (step > 0 ? visible[0] : visible[visible.length - 1])
    : visible[Math.max(0, Math.min(visible.length - 1, pos + step))];
  const inList = list.contains(document.activeElement);
  if (extend) selectRange(next, true); else select(next, true);
  if (inList) rowOf(next)?.querySelector('.n')?.focus({preventScroll: true});
}
function toggleSfxLines(targets){
  if (editingBox || quiet()) return;
  const res = editor.toggleSfx(targets);
  if (!res) return;
  if (res === 'sfx' && !prefs.sfx_open){prefs.sfx_open = true; api.set_setting('sfx_open', true)}
  changed(); paint();
  if (editor.current >= 0) rowOf(editor.current)?.querySelector('.n')?.focus({preventScroll: true});
}
function toggleGroup(){
  if (editingBox || quiet() || picks.length || !editor.toggleGroup()) return;
  changed(); paint();
  rowOf(editor.current)?.querySelector('.n')?.focus({preventScroll: true});
}
function addLine(){if (!chapter) return; cancelBoxEdit(); const at = editor.addLine(); changed(); paint(); if (at >= 0) edit(at, 0)}

function commitEdit(field, i){
  editor.endEdit(i);
  getSelection()?.removeAllRanges();
  field.blur();
  flush();
  if (i >= 0) rowOf(i)?.querySelector('.n')?.focus({preventScroll: true});
}
function discardEdit(field){
  const li = field.closest('li[data-i]');
  const i = li ? +li.dataset.i : -1;
  const res = editor.discardEdit(i);
  if (res.changed){field.textContent = res.text; changed(); flush()}
  getSelection()?.removeAllRanges();
  field.blur();
  if (i >= 0) rowOf(i)?.querySelector('.n')?.focus({preventScroll: true});
}

// a note is what a person writes under a line (a translation, a remark); it is never read from the page
list.addEventListener('focusin', e => {const li = e.target.closest('li[data-i]'); if (!li) return;
  const idx = +li.dataset.i; editor.resetTyping();
  if (e.target.matches('.t')){
    select(idx);
    editor.beginEdit(idx);
    if (e.target.querySelector('ruby')) e.target.textContent = editor.lines[editor.current].s;
  } else {
    editor.focusPicked(idx);
    if (editor.lines[editor.current]?.sfx && !prefs.sfx_open) return openEffects(true);
    syncSelection();
  }
});
list.addEventListener('focusout', e => {
  if (e.target.matches('.note')){const i = +e.target.closest('li').dataset.i; if (editor.lines[i]) e.target.textContent = editor.lines[i].note || ''; return}
  if (!e.target.matches('.t')) return;
  const idx = +e.target.closest('li').dataset.i;
  editor.endEdit(idx);
  const line = editor.lines[idx]; if (line) e.target.innerHTML = ruby(line.s);
  if (reading()) e.target.contentEditable = 'false'});
// Selecting a line can move the ones below it (the empty note field of the line left closes), so the second click
// of a double click may land elsewhere: the line of the first click is the one meant.
let clicked = {i: -1, at: 0};
list.addEventListener('click', e => {
  const sfxBtn = e.target.closest('.sfxbtn');
  if (sfxBtn){
    e.preventDefault(); e.stopPropagation();
    const row = sfxBtn.closest('li[data-i]'); if (!row) return;
    const i = +row.dataset.i;
    toggleSfxLines(editor.selectedIndices(i));
    return;
  }
  const field = e.target.closest('.t');
  if (!reading() || !field || field.isContentEditable || e.shiftKey || e.ctrlKey || e.metaKey) return;
  const i = +field.closest('li').dataset.i;
  if (e.detail === 1) clicked = {i, at: performance.now()};
  select(e.detail === 1 ? i : clicked.i);
});
list.addEventListener('dblclick', e => {
  if (!reading() || quiet() || e.target.isContentEditable && e.target.matches('.t')) return;
  const i = performance.now() - clicked.at < 800 ? clicked.i : +(e.target.closest('.t')?.closest('li').dataset.i ?? -1);
  if (i < 0 || !editor.lines[i]) return;
  getSelection().removeAllRanges();
  edit(i);
});
list.addEventListener('beforeinput', e => {
  if (e.target.matches('.t') && e.inputType === 'insertParagraph') e.preventDefault();
});
list.addEventListener('keypress', e => {
  if (e.key === 'Enter' && !e.shiftKey && e.target.matches('.t, .note')) e.preventDefault();
});
list.addEventListener('input', e => {
  const i = +e.target.closest('li').dataset.i;
  if (e.target.matches('.note')) editor.setNote(i, e.target.innerText.replace(/\n+$/, ''));
  else editor.setText(i, e.target.innerText.replace(/\r\n?/g, '\n').replace(/\n+$/, ''));
  changed();
});
list.addEventListener('paste', e => {                     // keep explicit line breaks in dialogue and notes
  if (!e.target.closest('.t, .note')) return;
  e.preventDefault();
  const text = e.clipboardData.getData('text/plain');
  document.execCommand('insertText', false, text.replace(/\r\n?/g, '\n'));
});
list.addEventListener('keydown', e => {
  if (quiet()) return;
  const li = e.target.closest('li[data-i]'); if (!li || e.ctrlKey || e.altKey || e.isComposing) return;
  const i = +li.dataset.i;
  if (e.target.matches('.note')){
    if (e.key === 'Enter' && !e.shiftKey){e.preventDefault(); e.stopPropagation(); commitEdit(e.target, i)}   // Shift+Enter: a new line
    return;                                                  // Delete, Backspace and arrows belong to the text
  }
  if (!e.target.matches('.t')){
    if (e.key === 'Delete'){e.preventDefault(); removeLine(i)}
    return;
  }
  const [at, picked] = caret(e.target);
  if (e.key === 'Enter' && !e.shiftKey){                     // Enter saves and returns to Select mode; Shift+Enter inserts a line break
    e.preventDefault(); e.stopPropagation();
    commitEdit(e.target, i);
  } else if (e.key === 'Backspace' && at === 0 && !picked){   // join to the line above
    const joint = editor.joinWithPrevious(i);
    if (joint !== null){e.preventDefault(); changed(); paint(); if (editor.current >= 0) edit(editor.current, joint)}
  } else if (e.key === 'ArrowUp' || e.key === 'ArrowDown'){
    const text = e.target.textContent.replace(/\n$/, '');
    if (e.key === 'ArrowUp' && text.slice(0, at).includes('\n')) return;
    if (e.key === 'ArrowDown' && text.slice(at + picked).includes('\n')) return;
    // stopped here: the line left behind is no longer editable, and the window's handler would move once more
    e.preventDefault(); e.stopPropagation(); const to = i + (e.key === 'ArrowUp' ? -1 : 1); if (editor.lines[to]){e.target.blur(); edit(to, at)}
  }
});
// right click on a line copies it as plain text, without the furigana marks, ready to look up. In a line being
// typed in (or with some text selected) the browser's own menu stays, for cut and paste.
const rowToCopy = e => {
  const row = e.target.closest('li[data-i]');
  return row && !e.target.closest('.note') && !row.querySelector('.t:focus') && getSelection().isCollapsed ? row : null;
};
list.addEventListener('mousedown', e => {if (e.button === 2 && rowToCopy(e)) e.preventDefault()});   // no editing on the way
list.addEventListener('contextmenu', async e => {
  const row = rowToCopy(e); if (!row) return;
  e.preventDefault();
  const [first, last] = editor.span(+row.dataset.i);
  await navigator.clipboard.writeText(editor.lines.slice(first, last + 1).map(l => stripRuby(l.s)).join('\n'));
  toast(t().copied, e);
});
// instant drag-to-reorder via Pointer Events + Shift-click range selection
list.addEventListener('pointerdown', e => {
  if (e.button !== 0 || quiet() || e.target.closest('.sfxbtn')) return;
  const row = e.target.closest('li[data-i]');
  if (!row) return;
  if (e.shiftKey){
    e.preventDefault();
    document.activeElement?.blur();
    const to = +row.dataset.i;
    selectRange(to, true);
    rowOf(to)?.querySelector('.n')?.focus({preventScroll: true});
    return;
  }
  if (e.ctrlKey || e.metaKey){
    e.preventDefault();
    document.activeElement?.blur();
    const to = +row.dataset.i;
    togglePick(to, true);
    if (editor.current >= 0) rowOf(editor.current)?.querySelector('.n')?.focus({preventScroll: true});
    return;
  }
  const handle = e.target.closest('.n');
  if (!handle) return;
  e.preventDefault();
  document.activeElement?.blur();
  const from = +row.dataset.i, startY = e.clientY;
  const moving = editor.selectedIndices(from);
  let dragging = false, targetLi = null, dropAfter = false;
  handle.setPointerCapture(e.pointerId);

  const clearMarks = () => {
    $$('#list li.over, #list li.over-after').forEach(r => r.classList.remove('over', 'over-after'));
  };
  const updateTarget = clientY => {
    const rect = list.getBoundingClientRect();
    if (clientY < rect.top + 28) list.scrollTop -= 10;
    else if (clientY > rect.bottom - 28) list.scrollTop += 10;
    const rows = $$('#list > li:not(.none)');
    targetLi = null; dropAfter = false;
    for (const r of rows){
      const box = r.getBoundingClientRect();
      if (clientY < box.bottom){
        targetLi = r;
        dropAfter = !r.classList.contains('sfxhead') && clientY > box.top + box.height / 2;
        break;
      }
    }
    if (!targetLi && rows.length){targetLi = rows[rows.length - 1]; dropAfter = !targetLi.classList.contains('sfxhead')}
    if (targetLi?.dataset.i){                                // a group takes nothing in: before it or after it
      const [a, b] = editor.span(+targetLi.dataset.i);
      if (a !== b){
        const top = rowOf(a).getBoundingClientRect().top, bottom = rowOf(b).getBoundingClientRect().bottom;
        dropAfter = clientY > (top + bottom) / 2; targetLi = rowOf(dropAfter ? b : a);
      }
    }
    clearMarks();
    if (targetLi) targetLi.classList.add(dropAfter ? 'over-after' : 'over');
  };

  const move = ev => {
    if (!editor.isContiguous(moving)) return;
    if (!dragging && Math.abs(ev.clientY - startY) < 4) return;
    if (!dragging){
      dragging = true;
      moving.forEach(k => rowOf(k)?.classList.add('dragging'));
      body.classList.add('dragging-row');
    }
    updateTarget(ev.clientY);
  };
  const finish = commit => {
    handle.removeEventListener('pointermove', move);
    handle.removeEventListener('pointerup', up);
    handle.removeEventListener('pointercancel', cancel);
    moving.forEach(k => rowOf(k)?.classList.remove('dragging'));
    body.classList.remove('dragging-row');
    clearMarks();
    if (!dragging){
      select(from, true);
      handle.focus({preventScroll: true});
      return;
    }
    if (!commit || !targetLi) return;
    const head = targetLi.classList.contains('sfxhead');
    if (head){
      if (editor.dragToSfx(moving, from)){changed(); paint()}
    } else {
      const idx = +targetLi.dataset.i;
      const res = editor.dragToIndex(moving, from, idx, dropAfter);
      if (res === 'noop'){
        if (moving.length === 1) select(from, true); else selectRange(moving[moving.length - 1], true);
        rowOf(editor.current)?.querySelector('.n')?.focus({preventScroll: true});
        return;
      }
      if (res === 'moved'){changed(); paint()}
    }
    rowOf(editor.current)?.querySelector('.n')?.focus({preventScroll: true});
  };
  const up = () => finish(true);
  const cancel = () => finish(false);
  handle.addEventListener('pointermove', move);
  handle.addEventListener('pointerup', up);
  handle.addEventListener('pointercancel', cancel);
});
list.addEventListener('click', e => {if (e.target.closest('.sfxhead button')) openEffects(!prefs.sfx_open)});
// files dragged in from outside must be allowed to drop; Python then receives their paths
// While files are dragged over the window nothing under the pointer lights up: the whole window takes the drop.
// dragover keeps coming as long as they are over it, so its silence means they have left.
let dragOver = 0;
const dragDone = () => body.classList.remove('dragging-files');
addEventListener('dragover', e => {
  if (!e.dataTransfer.types.includes('Files')) return;
  e.preventDefault();
  body.classList.add('dragging-files'); clearTimeout(dragOver); dragOver = setTimeout(dragDone, 200);
});
addEventListener('drop', dragDone);

