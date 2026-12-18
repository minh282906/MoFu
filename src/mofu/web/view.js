// Zooming and panning the page, and marking areas on it to be read.
'use strict';
// ------------------------------------------------------------ viewing the page
function draw(){
  const [w, h] = size;
  if (!view.clientWidth) return 1;
  const fit = Math.min((view.clientWidth - 24) / w, (view.clientHeight - 24) / h), s = zoom || fit;
  Object.assign(sheet.style, {width: w*s+'px', height: h*s+'px'});
  $('#zoom').textContent = Math.round(s * 100) + '%';
  return s;
}
// zoom so that the point under (x, y) stays where it is
function step(k, x, y){
  const frame = view.getBoundingClientRect(); x ??= frame.left + frame.width/2; y ??= frame.top + frame.height/2;
  const old = sheet.getBoundingClientRect(), fx = (x - old.left) / old.width, fy = (y - old.top) / old.height;
  zoom = Math.min(5, Math.max(.1, draw() * k)); draw();
  const now = sheet.getBoundingClientRect();
  view.scrollLeft += now.left + fx * now.width - x; view.scrollTop += now.top + fy * now.height - y;
}
const fitPage = () => {zoom = 0; draw()};
new ResizeObserver(draw).observe(view);
// a mouse wheel zooms; a touchpad's two fingers scroll and its pinch (Ctrl) zooms; Shift moves sideways
view.addEventListener('wheel', e => {
  cancelShiftDraw();
  const notch = !e.deltaX && Math.abs(e.deltaY) >= 50;
  if (e.shiftKey && !e.ctrlKey){e.preventDefault(); view.scrollLeft += e.deltaY || e.deltaX; return}
  if (!e.ctrlKey && !notch) return;
  e.preventDefault(); step(Math.pow(1.15, -e.deltaY / (notch ? 100 : 40)), e.clientX, e.clientY);
}, {passive:false});

const marking = on => {body.classList.toggle('marking', on); $('[data-tip="region"]').setAttribute('aria-pressed', on)};
// areas marked on this page and not read yet, as {x1, y1, x2, y2, angle} shares of the page
let picks = [];
const selectedPicks = new Set();
const placedRect = (el, a) => Object.assign(el.style, {
  left: a.x1 * 100 + '%', top: a.y1 * 100 + '%',
  width: (a.x2 - a.x1) * 100 + '%', height: (a.y2 - a.y1) * 100 + '%',
  transform: a.angle ? `rotate(${a.angle}deg)` : '',
});
const placedBox = (el, a) => Object.assign(el.style, {
  left: a[0] * 100 + '%', top: a[1] * 100 + '%',
  width: (a[2] - a[0]) * 100 + '%', height: (a[3] - a[1]) * 100 + '%',
});
function paintPicks(){
  $$('.pick').forEach(p => p.remove());
  const singleSel = selectedPicks.size === 1;
  picks.forEach((p, k) => {
    const el = document.createElement('div');
    const sel = selectedPicks.has(k);
    el.className = 'pick' + (sel ? ' selected' : '');
    el.dataset.pickIdx = String(k);
    placedRect(el, p);
    let inner = `<button data-pick="${k}" aria-label="×">×</button>`;
    if (sel && singleSel){
      inner += ['n', 's', 'e', 'w'].map(h => `<span class="pick-h" data-handle="${h}"></span>`).join('') +
        ['rot-nw', 'rot-ne', 'rot-se', 'rot-sw'].map(h => `<span class="pick-rot" data-handle="${h}"></span>`).join('') +
        `<span class="pick-angle" hidden></span>`;
    }
    el.innerHTML = inner;
    sheet.append(el);
  });
  $('#picks').hidden = !picks.length || !!singleRun;
  $('#picks .read').innerHTML = `${esc(t().readPicks(picks.length))} <kbd>Space</kbd>`;
  $('#picks .drop').innerHTML = `${esc(t().dropPicks)} <kbd>Esc</kbd>`;
}
function deleteSelectedPicks(){
  if (!selectedPicks.size) return;
  picks = picks.filter((_, k) => !selectedPicks.has(k));
  selectedPicks.clear();
  paintPicks();
}
const dropPicks = () => {cancelShiftDraw(); picks = []; selectedPicks.clear(); marking(false); paintPicks()};
let panned = false, lastPointer = null, shiftDraw = null;
const shareOf = pt => {
  const frame = sheet.getBoundingClientRect();
  return [Math.min(1, Math.max(0, (pt.x - frame.left) / frame.width)),
          Math.min(1, Math.max(0, (pt.y - frame.top) / frame.height))];
};
const onSheet = pt => {
  if (!pt) return false;
  const r = sheet.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && pt.x >= r.left && pt.x <= r.right && pt.y >= r.top && pt.y <= r.bottom;
};
function cancelShiftDraw(){
  if (!shiftDraw) return;
  shiftDraw.mark.remove();
  shiftDraw = null;
}
function startShiftDraw(){
  if (shiftDraw || prefs.shift_mark !== 'hover' || !chapter || quiet() || !onSheet(lastPointer)) return;
  if ($('dialog[open]')) return;
  const from = shareOf(lastPointer), mark = document.createElement('div');
  mark.id = 'marquee';
  sheet.append(mark);
  shiftDraw = {from, mark, area: null};
}
function finishShiftDraw(){
  if (!shiftDraw) return;
  const {area, mark} = shiftDraw;
  shiftDraw = null;
  mark.remove();
  const frame = sheet.getBoundingClientRect();
  if (area && (area[2]-area[0]) * frame.width > 8 && (area[3]-area[1]) * frame.height > 8){
    picks.push({x1: area[0], y1: area[1], x2: area[2], y2: area[3], angle: 0});
    selectedPicks.clear(); selectedPicks.add(picks.length - 1);
    paintPicks();
  }
}
addEventListener('pointermove', e => {
  lastPointer = {x: e.clientX, y: e.clientY};
  if (!shiftDraw) return;
  const to = shareOf(lastPointer);
  shiftDraw.area = [Math.min(shiftDraw.from[0], to[0]), Math.min(shiftDraw.from[1], to[1]),
                    Math.max(shiftDraw.from[0], to[0]), Math.max(shiftDraw.from[1], to[1])];
  placedBox(shiftDraw.mark, shiftDraw.area);
});
function editPick(e, idx, mode, el){
  e.preventDefault();
  panned = true;
  const frame = sheet.getBoundingClientRect(), W = frame.width, H = frame.height;
  const p = picks[idx], orig = {...p}, sx = e.clientX, sy = e.clientY;
  const cx0 = (orig.x1 + orig.x2) / 2 * W, cy0 = (orig.y1 + orig.y2) / 2 * H;
  const bw0 = (orig.x2 - orig.x1) * W, bh0 = (orig.y2 - orig.y1) * H;
  const rad = (orig.angle || 0) * Math.PI / 180;
  const ux = Math.cos(rad), uy = Math.sin(rad), vx = -Math.sin(rad), vy = Math.cos(rad);
  const startPtrAngle = Math.atan2(sy - (frame.top + cy0), sx - (frame.left + cx0)) * 180 / Math.PI;
  const badge = el.querySelector('.pick-angle');
  el.classList.add('dragging');
  if (mode.startsWith('rot-') && badge){badge.hidden = false; badge.textContent = `${Math.round(p.angle || 0)}°`}
  const move = ev => {
    const dx = ev.clientX - sx, dy = ev.clientY - sy;
    if (mode === 'move'){
      const wShare = orig.x2 - orig.x1, hShare = orig.y2 - orig.y1;
      const nx1 = Math.min(Math.max(0, 1 - wShare), Math.max(0, orig.x1 + dx / W));
      const ny1 = Math.min(Math.max(0, 1 - hShare), Math.max(0, orig.y1 + dy / H));
      p.x1 = nx1; p.y1 = ny1; p.x2 = nx1 + wShare; p.y2 = ny1 + hShare;
    } else if (mode.startsWith('rot-')){
      const curAngle = Math.atan2(ev.clientY - (frame.top + cy0), ev.clientX - (frame.left + cx0)) * 180 / Math.PI;
      let a = (orig.angle || 0) + (curAngle - startPtrAngle);
      while (a <= -180) a += 360;
      while (a > 180) a -= 360;
      if (ev.shiftKey) a = Math.round(a / 15) * 15;
      else for (const snap of [0, 90, -90, 180, -180]) if (Math.abs(a - snap) <= 3){a = snap === -180 ? 180 : snap; break}
      p.angle = Math.round(a * 10) / 10;
      if (badge) badge.textContent = `${Math.round(p.angle)}°`;
    } else {
      const du = dx * ux + dy * uy, dv = dx * vx + dy * vy;
      let nBw = bw0, nBh = bh0, sU = 0, sV = 0;
      if (mode === 'e'){nBw = Math.min(W, Math.max(10, bw0 + du)); sU = (nBw - bw0) / 2}
      else if (mode === 'w'){nBw = Math.min(W, Math.max(10, bw0 - du)); sU = -(nBw - bw0) / 2}
      else if (mode === 's'){nBh = Math.min(H, Math.max(10, bh0 + dv)); sV = (nBh - bh0) / 2}
      else if (mode === 'n'){nBh = Math.min(H, Math.max(10, bh0 - dv)); sV = -(nBh - bh0) / 2}
      const ncx = cx0 + sU * ux + sV * vx, ncy = cy0 + sU * uy + sV * vy;
      let nx1 = (ncx - nBw / 2) / W, nx2 = (ncx + nBw / 2) / W;
      let ny1 = (ncy - nBh / 2) / H, ny2 = (ncy + nBh / 2) / H;
      if (!(orig.angle || 0)){
        nx1 = Math.max(0, Math.min(nx2 - 10 / W, nx1)); nx2 = Math.min(1, Math.max(nx1 + 10 / W, nx2));
        ny1 = Math.max(0, Math.min(ny2 - 10 / H, ny1)); ny2 = Math.min(1, Math.max(ny1 + 10 / H, ny2));
      }
      p.x1 = nx1; p.x2 = nx2; p.y1 = ny1; p.y2 = ny2;
    }
    placedRect(el, p);
  };
  const up = () => {
    removeEventListener('pointermove', move); removeEventListener('pointerup', up); removeEventListener('pointercancel', up);
    el.classList.remove('dragging');
    if (badge) badge.hidden = true;
    paintPicks();
  };
  addEventListener('pointermove', move); addEventListener('pointerup', up); addEventListener('pointercancel', up);
}
view.addEventListener('pointerdown', e => {
  if (e.button > 1 || !chapter) return;
  panned = false;
  const cross = e.target.closest('[data-pick]');
  if (cross){
    cancelShiftDraw(); e.preventDefault(); panned = true;
    const drop = +cross.dataset.pick;
    picks.splice(drop, 1);
    const nextSel = [...selectedPicks].filter(k => k !== drop).map(k => k > drop ? k - 1 : k);
    selectedPicks.clear(); nextSel.forEach(k => selectedPicks.add(k));
    return paintPicks();
  }
  if (e.button === 0 && (body.classList.contains('marking') || e.shiftKey) && !quiet()){cancelShiftDraw(); return markArea(e)}
  const pickEl = e.target.closest('.pick[data-pick-idx]');
  if (e.button === 0 && pickEl && !quiet()){
    cancelShiftDraw();
    const idx = +pickEl.dataset.pickIdx, h = e.target.closest('[data-handle]')?.dataset.handle;
    if (h) return editPick(e, idx, h, pickEl);
    if (e.ctrlKey || e.metaKey){
      e.preventDefault(); panned = true;
      selectedPicks.has(idx) ? selectedPicks.delete(idx) : selectedPicks.add(idx);
      return paintPicks();
    }
    if (!selectedPicks.has(idx) || selectedPicks.size > 1){
      selectedPicks.clear(); selectedPicks.add(idx); paintPicks();
      const freshEl = sheet.querySelector(`.pick[data-pick-idx="${idx}"]`) || pickEl;
      return editPick(e, idx, 'move', freshEl);
    }
    return editPick(e, idx, 'move', pickEl);
  }
  if (selectedPicks.size){selectedPicks.clear(); paintPicks()}
  e.preventDefault(); document.activeElement?.blur();
  const from = [e.clientX, e.clientY, view.scrollLeft, view.scrollTop];
  const move = ev => {
    const dx = ev.clientX - from[0], dy = ev.clientY - from[1];
    if (!panned && Math.hypot(dx, dy) < 5) return;
    if (!panned){panned = true; view.classList.add('panning')}
    view.scrollLeft = from[2] - dx; view.scrollTop = from[3] - dy;
  };
  const up = () => {removeEventListener('pointermove', move); removeEventListener('pointerup', up); view.classList.remove('panning')};
  addEventListener('pointermove', move); addEventListener('pointerup', up);
});
function markArea(e){
  e.preventDefault();
  // measured at each move: the page may be scrolled or zoomed while the button is held
  const share = ev => {const frame = sheet.getBoundingClientRect();
    return [Math.min(1, Math.max(0, (ev.clientX - frame.left) / frame.width)),
            Math.min(1, Math.max(0, (ev.clientY - frame.top) / frame.height))]};
  const from = share(e), mark = document.createElement('div'); mark.id = 'marquee'; sheet.append(mark);
  let area = null; panned = true;
  const move = ev => {
    const to = share(ev);
    area = [Math.min(from[0], to[0]), Math.min(from[1], to[1]), Math.max(from[0], to[0]), Math.max(from[1], to[1])];
    placedBox(mark, area);
  };
  const up = () => {
    removeEventListener('pointermove', move); removeEventListener('pointerup', up); mark.remove();
    const frame = sheet.getBoundingClientRect();
    if (area && (area[2]-area[0]) * frame.width > 8 && (area[3]-area[1]) * frame.height > 8){
      picks.push({x1: area[0], y1: area[1], x2: area[2], y2: area[3], angle: 0});
      selectedPicks.clear(); selectedPicks.add(picks.length - 1);
      if (body.classList.contains('marking')) marking(false);
      paintPicks();
    }
  };
  addEventListener('pointermove', move); addEventListener('pointerup', up);
}
// a click on a box selects its line; double-clicking opens it to edit; clicking the art lets go of the line
view.addEventListener('click', e => {
  if (panned || e.target.closest('.pick')) return;
  const b = e.target.closest('.box[data-i]');
  if (b){
    document.activeElement?.blur();
    const idx = +b.dataset.i;
    if (e.shiftKey) selectRange(idx, true);
    else if (e.ctrlKey || e.metaKey) togglePick(idx, true);
    else select(idx);
    if (editor.current >= 0) rowOf(editor.current)?.querySelector('.n')?.focus({preventScroll:true});
  }
  else {document.activeElement?.blur(); select(-1)}
});
view.addEventListener('dblclick', e => {
  if (quiet()) return;
  const b = e.target.closest('.box[data-i]');
  if (b) edit(+b.dataset.i);
});

