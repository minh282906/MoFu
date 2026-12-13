// The list of lines and the boxes on the page: selecting, editing, undo, notes, moving lines.
'use strict';
// ------------------------------------------------------------ lines and boxes
function paintBoxes(){
  sheet.replaceChildren($('#page'), $('#scan'));
  const put = (box, cls, label, i) => {
    const [y1, x1, y2, x2] = box, b = document.createElement('div');
    b.className = 'box ' + cls; if (i !== undefined) b.dataset.i = i; b.innerHTML = `<b>${label}</b>`;
    Object.assign(b.style, {top: y1/10+'%', left: x1/10+'%', height: (y2-y1)/10+'%', width: (x2-x1)/10+'%'});
    sheet.append(b);
  };
  if (seen){
    seen.forEach(s => put(s.box, 'seen ' + s.state + (s.sfx ? ' sfx' : ''), s.conf.toFixed(2)));
    lines.forEach(line => {
      if (line.box && line.manual){
        const tag = line.conf != null ? `M ${line.conf.toFixed(2)}` : 'M';
        put(line.box, 'seen manual' + (line.sfx ? ' sfx' : ''), tag);
      }
    });
  } else lines.forEach((line, i) => {if (line.box) put(line.box, (line.sfx ? 'sfx ' : '') + (i === current ? 'on' : ''), label(i), i)});
  paintPicks();
}
// dialogue is numbered 1, 2, 3; sound effects, kept after it, S1, S2
const label = i => lines[i].sfx ? 'S' + (i - lines.findIndex(l => l.sfx) + 1) : i + 1;
const rowOf = i => list.querySelector(`li[data-i="${i}"]`);
// In the browser a line is read before it is edited: extensions (Yomitan, Jiten) work on it and text is selected
// in it, so one click leaves it as it is; a double click or Enter opens it. In the app window one click edits.
// Proofreaders who work in the browser can turn one-click editing back on in Settings.
const inBrowser = () => document.documentElement.dataset.mode === 'browser';
const reading = () => inBrowser() && !prefs.one_click_edit;
function paint(){
  const row = (line, i) => `<li data-i="${i}" class="${line.sfx ? 'sfx' : ''}"><span class="n" tabindex="0" data-tip="row">${label(i)}</span>
    <div class="t" lang="ja" contenteditable="${quiet() || reading() ? 'false' : 'plaintext-only'}" spellcheck="false">${ruby(line.s)}</div><div class="note" contenteditable="${quiet() ? 'false' : 'plaintext-only'}" spellcheck="false" data-ph="${esc(t().notePh)}">${esc(line.note || '')}</div></li>`;
  const first = lines.findIndex(l => l.sfx), talk = first < 0 ? lines.length : first;
  let html = lines.slice(0, talk).map(row).join('');
  if (first >= 0) html += `<li class="sfxhead"><button aria-expanded="${!!prefs.sfx_open}"><span class="i">${prefs.sfx_open ? '\uE70D' : '\uE76C'}</span>SFX <small>${lines.length - first}</small></button></li>`
    + (prefs.sfx_open ? lines.slice(first).map((line, k) => row(line, first + k)).join('') : '');
  list.innerHTML = html || (unread ? '' : `<li class="none">${esc(t().nothing)}</li>`);
  paintBoxes(); syncSelection(); paintStatus(); paintNotes();
}
function openEffects(open){
  if (!open && lines[current]?.sfx){current = -1; anchor = -1; pickedRows = new Set()}           // a selected effect would open the list again
  prefs.sfx_open = open; api.set_setting('sfx_open', open); paint();
}
function syncSelection(reveal){
  $$('#list li[data-i]').forEach(r => r.classList.toggle('on', pickedRows.has(+r.dataset.i)));
  $$('.box[data-i]').forEach(b => b.classList.toggle('on', pickedRows.has(+b.dataset.i)));
  rowOf(current)?.scrollIntoView({block:'nearest'});
  if (reveal) $(`.box[data-i="${current}"]`)?.scrollIntoView({block:'nearest', inline:'nearest'});
}
function select(i, reveal){
  current = i >= 0 ? Math.min(lines.length - 1, +i) : -1;
  anchor = current;
  pickedRows = current >= 0 ? new Set([current]) : new Set();
  if (lines[current]?.sfx && !prefs.sfx_open) return openEffects(true);
  syncSelection(reveal);
}
function selectRange(to, reveal){
  if (to < 0 || !lines[to]) return;
  const base = anchor >= 0 && lines[anchor] ? anchor : (current >= 0 ? current : to);
  anchor = base;
  const lo = Math.min(base, to), hi = Math.max(base, to);
  const visible = new Set(visibleLineIndices());
  pickedRows = new Set();
  for (let k = lo; k <= hi; k++) if (visible.has(k)) pickedRows.add(k);
  if (!pickedRows.size) pickedRows.add(to);
  current = to;
  if (lines[current]?.sfx && !prefs.sfx_open) return openEffects(true);
  syncSelection(reveal);
}
const isContiguous = sel => sel.length <= 1 || sel.every((v, k) => k === 0 || v === sel[k - 1] + 1);
function togglePick(i, reveal){
  if (i < 0 || !lines[i]) return;
  if (pickedRows.has(i)){
    pickedRows.delete(i);
    if (current === i) current = pickedRows.size ? [...pickedRows].pop() : -1;
  } else {
    pickedRows.add(i);
    current = i;
  }
  anchor = current;
  if (current >= 0 && lines[current]?.sfx && !prefs.sfx_open) return openEffects(true);
  syncSelection(reveal);
}
function edit(i, at){
  if (lines[i]?.sfx && !prefs.sfx_open) openEffects(true);
  const field = rowOf(i)?.querySelector('.t'); if (!field) return;
  if (reading()) field.contentEditable = 'plaintext-only';
  field.focus({preventScroll:true});
  const text = lines[i].s; field.textContent = text;
  const range = document.createRange(), node = field.firstChild || field;
  range.setStart(node, node.nodeType === 3 ? Math.min(at ?? text.length, text.length) : 0); range.collapse(true);
  getSelection().removeAllRanges(); getSelection().addRange(range);
  select(i, true);
}
const caret = field => {const s = getSelection(); if (!s.rangeCount) return [0, 0];
  const r = s.getRangeAt(0), before = r.cloneRange(); before.selectNodeContents(field); before.setEnd(r.startContainer, r.startOffset);
  return [before.toString().length, r.toString().length]};

// saving what was typed: shortly after the last key, and before leaving the page
let pending = null, timer = 0;
function changed(){
  unread = false; pending = {index, lines: lines.map(l => ({
    s: l.s, box: l.box, sfx: !!l.sfx,
    ...(l.manual ? {manual: true} : {}),
    ...(l.conf != null ? {conf: l.conf} : {}),
    ...(l.note ? {note: l.note} : {}),
  }))};
  chapter.counts[index] = lines.length; clearTimeout(timer); timer = setTimeout(flush, 400); paintFuri();
}
async function flush(){
  clearTimeout(timer);
  if (!pending) return;
  const job = pending; pending = null; await api.set_lines(job.index, job.lines);
}
// undo keeps whole copies: one per change of lines, and one per row typed in
function remember(){undos.push(JSON.stringify(lines)); if (undos.length > 100) undos.shift(); redos = []; typed = false}
function travel(from, to){
  if (!from.length) return;
  document.activeElement?.blur(); to.push(JSON.stringify(lines)); lines = JSON.parse(from.pop()); typed = false;
  current = Math.min(current, lines.length - 1); anchor = current; pickedRows = current >= 0 ? new Set([current]) : new Set();
  changed(); paint();
}
const undo = () => travel(undos, redos), redo = () => travel(redos, undos);
function rearrange(work, focusAt, keepSelection){
  remember(); work();
  const picked = lines[current];                          // sound effects stay after the dialogue
  const keptRefs = keepSelection ? [...pickedRows].map(k => lines[k]).filter(Boolean) : [];
  const anchorRef = keepSelection && anchor >= 0 ? lines[anchor] : null;
  lines = [...lines.filter(l => !l.sfx), ...lines.filter(l => l.sfx)]; current = lines.indexOf(picked);
  if (keepSelection && keptRefs.length){
    pickedRows = new Set(keptRefs.map(r => lines.indexOf(r)).filter(k => k >= 0));
    anchor = anchorRef ? lines.indexOf(anchorRef) : current;
  } else {
    anchor = current;
    pickedRows = current >= 0 ? new Set([current]) : new Set();
  }
  changed(); paint(); if (focusAt !== undefined && current >= 0) edit(current, focusAt);
}
const talkEnd = () => {const first = lines.findIndex(l => l.sfx); return first < 0 ? lines.length : first};
function removeLine(i = current){
  if (!lines[i] && !pickedRows.size) return;
  const keepSelect = !document.activeElement?.matches?.('.t');
  const targets = pickedRows.size > 1 && pickedRows.has(i)
    ? [...pickedRows].filter(k => lines[k]).sort((a, b) => a - b)
    : (lines[i] ? [i] : []);
  if (!targets.length) return;
  rearrange(() => {
    for (let k = targets.length - 1; k >= 0; k--) lines.splice(targets[k], 1);
    current = Math.min(targets[0], lines.length - 1);
  });
  if (keepSelect && current >= 0) rowOf(current)?.querySelector('.n')?.focus({preventScroll: true});
}
function moveLine(step){
  const sel = pickedRows.size > 1 && pickedRows.has(current)
    ? [...pickedRows].filter(k => lines[k]).sort((a, b) => a - b)
    : (lines[current] ? [current] : []);
  if (!sel.length || !isContiguous(sel)) return;
  const kind = !!lines[sel[0]].sfx;
  if (sel.some(k => !!lines[k].sfx !== kind)) return;
  const edge = step < 0 ? sel[0] + step : sel[sel.length - 1] + step;
  if (!lines[edge] || !!lines[edge].sfx !== kind) return;
  const wasEditing = document.activeElement?.matches?.('.t');
  const at = wasEditing ? caret(document.activeElement)[0] : undefined;
  rearrange(() => {
    const moved = sel.map(k => lines[k]);
    const currentRef = lines[current], anchorRef = anchor >= 0 ? lines[anchor] : currentRef;
    for (let k = sel.length - 1; k >= 0; k--) lines.splice(sel[k], 1);
    const insertAt = Math.max(0, Math.min(lines.length, sel[0] + step));
    lines.splice(insertAt, 0, ...moved);
    current = lines.indexOf(currentRef);
    anchor = lines.indexOf(anchorRef);
    pickedRows = new Set(moved.map(m => lines.indexOf(m)));
  }, at, true);
  if (!wasEditing) rowOf(current)?.querySelector('.n')?.focus({preventScroll: true});
}
function visibleLineIndices(){
  return $$('#list > li[data-i]').map(el => +el.dataset.i);
}
function stepSelect(step, extend){
  const visible = visibleLineIndices();
  if (!visible.length) return;
  const pos = visible.indexOf(current);
  const next = pos < 0 ? (step > 0 ? visible[0] : visible[visible.length - 1])
    : visible[Math.max(0, Math.min(visible.length - 1, pos + step))];
  const inList = list.contains(document.activeElement);
  if (extend) selectRange(next, true); else select(next, true);
  if (inList) rowOf(next)?.querySelector('.n')?.focus({preventScroll: true});
}
function addLine(){if (chapter) rearrange(() => {const sfx = !!lines[current]?.sfx; current = current >= 0 ? current + 1 : talkEnd(); lines.splice(current, 0, {s:'', box:null, sfx})}, 0)}
const union = (a, b) => !a ? b : !b ? a : [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])];

function commitEdit(field, i){
  editOrigin = null;
  getSelection()?.removeAllRanges();
  field.blur();
  flush();
  if (i >= 0) rowOf(i)?.querySelector('.n')?.focus({preventScroll: true});
}
function discardEdit(field){
  const li = field.closest('li[data-i]');
  const i = li ? +li.dataset.i : -1;
  if (editOrigin && editOrigin.i === i && lines[i]){
    if (lines[i].s !== editOrigin.s){
      lines[i].s = editOrigin.s;
      field.textContent = editOrigin.s;
      if (typed){undos.pop(); typed = false}
      changed(); flush();
    }
  }
  editOrigin = null;
  getSelection()?.removeAllRanges();
  field.blur();
  if (i >= 0) rowOf(i)?.querySelector('.n')?.focus({preventScroll: true});
}

// a note is what a person writes under a line (a translation, a remark); it is never read from the page
const join = (...notes) => notes.filter(Boolean).join('\n') || undefined;
list.addEventListener('focusin', e => {const li = e.target.closest('li[data-i]'); if (!li) return;
  const idx = +li.dataset.i; typed = false;
  if (e.target.matches('.t')){
    select(idx);
    editOrigin = {i: idx, s: lines[idx]?.s ?? ''};
    if (e.target.querySelector('ruby')) e.target.textContent = lines[current].s;
  } else if (pickedRows.has(idx) && pickedRows.size > 1){
    current = idx; syncSelection();
  } else select(idx);
});
list.addEventListener('focusout', e => {
  if (e.target.matches('.note')){const i = +e.target.closest('li').dataset.i; if (lines[i]) e.target.textContent = lines[i].note || ''; return}
  if (!e.target.matches('.t')) return;
  const idx = +e.target.closest('li').dataset.i;
  if (editOrigin && editOrigin.i === idx) editOrigin = null;
  const line = lines[idx]; if (line) e.target.innerHTML = ruby(line.s);
  if (reading()) e.target.contentEditable = 'false'});
// Selecting a line can move the ones below it (the empty note field of the line left closes), so the second click
// of a double click may land elsewhere: the line of the first click is the one meant.
let clicked = {i: -1, at: 0};
list.addEventListener('click', e => {
  const field = e.target.closest('.t');
  if (!reading() || !field || field.isContentEditable || e.shiftKey || e.ctrlKey || e.metaKey) return;
  const i = +field.closest('li').dataset.i;
  if (e.detail === 1) clicked = {i, at: performance.now()};
  select(e.detail === 1 ? i : clicked.i);
});
list.addEventListener('dblclick', e => {
  if (!reading() || quiet() || e.target.isContentEditable && e.target.matches('.t')) return;
  const i = performance.now() - clicked.at < 800 ? clicked.i : +(e.target.closest('.t')?.closest('li').dataset.i ?? -1);
  if (i < 0 || !lines[i]) return;
  getSelection().removeAllRanges();
  edit(i);
});
list.addEventListener('beforeinput', e => {
  if (e.target.matches('.t') && (e.inputType === 'insertLineBreak' || e.inputType === 'insertParagraph')) e.preventDefault();
});
list.addEventListener('keypress', e => {
  if (e.key === 'Enter' && (e.target.matches('.t') || e.target.matches('.note') && !e.shiftKey)) e.preventDefault();
});
list.addEventListener('input', e => {
  const i = +e.target.closest('li').dataset.i;
  if (!typed){remember(); typed = true}
  if (e.target.matches('.note')){                          // a note may run over several lines, a line of the page not
    const note = e.target.innerText.replace(/\n+$/, '');
    if (note) lines[i].note = note; else delete lines[i].note;
  } else lines[i].s = e.target.textContent.replace(/\n/g, '');
  changed();
});
list.addEventListener('paste', e => {                     // whatever is pasted stays on one line
  if (!e.target.closest('.t, .note')) return;
  e.preventDefault();
  const text = e.clipboardData.getData('text/plain');
  document.execCommand('insertText', false, e.target.closest('.note') ? text.replace(/\r\n?/g, '\n') : text.replace(/\s*[\r\n]+\s*/g, ''));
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
  const [at, picked] = caret(e.target), text = lines[i].s;
  if (e.key === 'Enter'){
    e.preventDefault(); e.stopPropagation();
    if (e.shiftKey){                                       // Shift+Enter splits strictly inside the text
      if (at <= 0 || at >= text.length) return;
      editOrigin = null;
      rearrange(() => {lines[i] = {...lines[i], s: text.slice(0, at)}; lines.splice(i + 1, 0, {...lines[i], s: text.slice(at), note: undefined}); current = i + 1}, 0);
    } else {                                               // Enter saves and returns to Select mode
      commitEdit(e.target, i);
    }
  } else if (e.key === 'Backspace' && at === 0 && !picked && i > 0 && !lines[i - 1].sfx === !lines[i].sfx){   // join to the line above
    e.preventDefault(); const joint = lines[i - 1].s.length;
    rearrange(() => {lines[i - 1] = {...lines[i - 1], s: lines[i - 1].s + text, box: union(lines[i - 1].box, lines[i].box), note: join(lines[i - 1].note, lines[i].note)}; lines.splice(i, 1); current = i - 1}, joint);
  } else if (e.key === 'ArrowUp' || e.key === 'ArrowDown'){
    // stopped here: the line left behind is no longer editable, and the window's handler would move once more
    e.preventDefault(); e.stopPropagation(); const to = i + (e.key === 'ArrowUp' ? -1 : 1); if (lines[to]){e.target.blur(); edit(to, at)}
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
  await navigator.clipboard.writeText(lines[+row.dataset.i].s.replace(/｜([^《｜]+)《[^》]*》/g, '$1'));
  toast(t().copied, e);
});
// instant drag-to-reorder via Pointer Events + Shift-click range selection
list.addEventListener('pointerdown', e => {
  if (e.button !== 0 || quiet()) return;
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
    if (current >= 0) rowOf(current)?.querySelector('.n')?.focus({preventScroll: true});
    return;
  }
  const handle = e.target.closest('.n');
  if (!handle) return;
  e.preventDefault();
  document.activeElement?.blur();
  const from = +row.dataset.i, startY = e.clientY;
  const moving = pickedRows.has(from) && pickedRows.size > 1
    ? [...pickedRows].filter(k => lines[k]).sort((a, b) => a - b)
    : [from];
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
    clearMarks();
    if (targetLi) targetLi.classList.add(dropAfter ? 'over-after' : 'over');
  };

  const move = ev => {
    if (!isContiguous(moving)) return;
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
      if (moving.every(k => lines[k]?.sfx)) return;
      rearrange(() => {
        const items = moving.map(k => ({...lines[k], sfx: true}));
        const currentRef = items[moving.indexOf(from)] || items[0];
        for (let k = moving.length - 1; k >= 0; k--) lines.splice(moving[k], 1);
        lines.push(...items);
        current = lines.indexOf(currentRef);
        anchor = lines.indexOf(items[0]);
        pickedRows = new Set(items.map(it => lines.indexOf(it)));
      }, undefined, true);
    } else {
      const idx = +targetLi.dataset.i;
      const sfx = !!lines[idx]?.sfx;
      const rawInsert = dropAfter ? idx + 1 : idx;
      const insertAt = rawInsert - moving.filter(k => k < rawInsert).length;
      if (insertAt === moving[0] && moving.length === moving[moving.length - 1] - moving[0] + 1 && moving.every(k => !!lines[k]?.sfx === sfx)){
        selectRange(moving[moving.length - 1], true);
        if (moving.length === 1) select(from, true);
        rowOf(current)?.querySelector('.n')?.focus({preventScroll: true});
        return;
      }
      rearrange(() => {
        const items = moving.map(k => ({...lines[k], sfx}));
        const currentRef = items[moving.indexOf(from)] || items[0];
        for (let k = moving.length - 1; k >= 0; k--) lines.splice(moving[k], 1);
        lines.splice(insertAt, 0, ...items);
        current = lines.indexOf(currentRef);
        anchor = lines.indexOf(items[0]);
        pickedRows = new Set(items.map(it => lines.indexOf(it)));
      }, undefined, true);
    }
    rowOf(current)?.querySelector('.n')?.focus({preventScroll: true});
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

