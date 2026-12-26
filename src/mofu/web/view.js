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

const QUAD_EDGES = {n: [0, 1, 2, 3], e: [1, 2, 3, 0], s: [2, 3, 0, 1], w: [3, 0, 1, 2]};
const marking = on => {body.classList.toggle('marking', on); $('[data-tip="region"]').setAttribute('aria-pressed', on)};
// areas marked on this page and not read yet, as {x1, y1, x2, y2, angle} shares of the page
let picks = [];
let editingBox = null;
const selectedPicks = new Set();
function edgeCursor(nx, ny){
  let a = Math.atan2(ny, nx) * 180 / Math.PI;
  a = ((a % 180) + 180) % 180;
  if (a < 22.5 || a >= 157.5) return 'ew-resize';
  if (a < 67.5) return 'nwse-resize';
  if (a < 112.5) return 'ns-resize';
  return 'nesw-resize';
}
function syncRectEdgeCursors(el, angle){
  const rad = (angle || 0) * Math.PI / 180, c = Math.cos(rad), s = Math.sin(rad);
  const ns = edgeCursor(s, -c), ew = edgeCursor(c, s);
  for (const h of el.querySelectorAll('.pick-h')){
    const side = h.dataset.handle;
    h.style.cursor = (side === 'n' || side === 's') ? ns : ew;
  }
}
const placedRect = (el, a) => {
  Object.assign(el.style, {
    left: a.x1 * 100 + '%', top: a.y1 * 100 + '%',
    width: (a.x2 - a.x1) * 100 + '%', height: (a.y2 - a.y1) * 100 + '%',
    transform: a.angle ? `rotate(${a.angle}deg)` : '',
  });
  syncRectEdgeCursors(el, a.angle || 0);
};
const placedBox = (el, a) => Object.assign(el.style, {
  left: a[0] * 100 + '%', top: a[1] * 100 + '%',
  width: (a[2] - a[0]) * 100 + '%', height: (a[3] - a[1]) * 100 + '%',
});
function rectToPts(a, W, H){
  const cx = (a.x1 + a.x2) / 2 * W, cy = (a.y1 + a.y2) / 2 * H;
  const hw = (a.x2 - a.x1) / 2 * W, hh = (a.y2 - a.y1) / 2 * H;
  const rad = (a.angle || 0) * Math.PI / 180, c = Math.cos(rad), s = Math.sin(rad);
  return [[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]].map(([dx, dy]) => [
    (cx + dx * c - dy * s) / W,
    (cy + dx * s + dy * c) / H,
  ]);
}
function quadBounds(pts){
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  return {x1: Math.min(...xs), y1: Math.min(...ys), x2: Math.max(...xs), y2: Math.max(...ys)};
}
function isConvexQuad(pts, W, H){
  const p = pts.map(([x, y]) => [x * W, y * H]);
  let sign = 0, area2 = 0;
  for (let i = 0; i < 4; i++){
    const a = p[i], b = p[(i + 1) % 4], c = p[(i + 2) % 4];
    const cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]);
    if (Math.abs(cross) < 20) return false;
    const s = cross > 0 ? 1 : -1;
    if (!sign) sign = s;
    else if (s !== sign) return false;
    area2 += a[0] * b[1] - b[0] * a[1];
  }
  return Math.abs(area2) > 40;
}
function placedQuad(el, pts, W, H){
  const poly = el.querySelector('.pick-poly');
  if (poly) poly.setAttribute('points', pts.map(q => `${(q[0] * 1000).toFixed(2)},${(q[1] * 1000).toFixed(2)}`).join(' '));
  const cx = pts.reduce((s, q) => s + q[0], 0) / 4, cy = pts.reduce((s, q) => s + q[1], 0) / 4;
  const crossBtn = el.querySelector('button[data-pick]');
  if (crossBtn){
    crossBtn.style.left = pts[1][0] * 100 + '%';
    crossBtn.style.top = pts[1][1] * 100 + '%';
  }
  for (let i = 0; i < 4; i++){
    const c = el.querySelector(`[data-handle="c-${i}"]`);
    if (c){c.style.left = pts[i][0] * 100 + '%'; c.style.top = pts[i][1] * 100 + '%'}
    const r = el.querySelector(`[data-handle="rot-${i}"]`);
    if (r){
      const dx = (pts[i][0] - cx) * W, dy = (pts[i][1] - cy) * H;
      const len = Math.hypot(dx, dy) || 1;
      r.style.left = `calc(${pts[i][0] * 100}% + ${(dx / len * 18).toFixed(1)}px)`;
      r.style.top = `calc(${pts[i][1] * 100}% + ${(dy / len * 18).toFixed(1)}px)`;
    }
  }
  for (const [name, [i, j, oi, oj]] of Object.entries(QUAD_EDGES)){
    const h = el.querySelector(`[data-handle="${name}"]`);
    if (h){
      const mx = (pts[i][0] + pts[j][0]) / 2, my = (pts[i][1] + pts[j][1]) / 2;
      const ox = (pts[oi][0] + pts[oj][0]) / 2, oy = (pts[oi][1] + pts[oj][1]) / 2;
      h.style.left = mx * 100 + '%';
      h.style.top = my * 100 + '%';
      h.style.cursor = edgeCursor((mx - ox) * W, (my - oy) * H);
    }
  }
  const badge = el.querySelector('.pick-angle');
  if (badge){
    badge.style.left = cx * 100 + '%';
    badge.style.top = Math.min(...pts.map(q => q[1])) * 100 + '%';
  }
}
function pickToGeometry(p, W, H){
  const clamp = v => Math.round(Math.min(1, Math.max(0, v)) * 1000);
  if ((p.pts && p.pts.length === 4) || Math.abs(p.angle || 0) >= 0.5){
    const pts = (p.pts && p.pts.length === 4) ? p.pts : rectToPts(p, W, H);
    const quad = pts.map(([x, y]) => [clamp(x), clamp(y)]);
    const xs = quad.map(q => q[0]), ys = quad.map(q => q[1]);
    return {box: [Math.min(...ys), Math.min(...xs), Math.max(...ys), Math.max(...xs)], quad};
  }
  return {box: [clamp(p.y1), clamp(p.x1), clamp(p.y2), clamp(p.x2)], quad: null};
}
function lineToPick(line){
  if (line.quad && line.quad.length === 4){
    const pts = line.quad.map(([x, y]) => [x / 1000, y / 1000]);
    return {...quadBounds(pts), angle: 0, pts};
  }
  const [y1, x1, y2, x2] = line.box;
  return {x1: x1 / 1000, y1: y1 / 1000, x2: x2 / 1000, y2: y2 / 1000, angle: 0};
}
function syncBoxEditPill(){
  const bar = $('#boxedit');
  if (!bar) return;
  const line = editor.current >= 0 ? editor.lines[editor.current] : null;
  const free = !!(chapter && !editingBox && !picks.length && !quiet() && !singleRun);
  const shown = {editbox: free && prefs.dev && editor.isOneItem() && !!line?.box, group: free && !!editor.groupAction()};
  const put = (name, text, action) => {
    const button = bar.querySelector('.' + name), key = keyOf(action);
    button.hidden = !shown[name];
    button.innerHTML = esc(text) + (key ? ` <kbd>${esc(pretty(key))}</kbd>` : '');
  };
  put('editbox', t().editBox, 'editBox');
  put('group', editor.groupAction() === 'ungroup' ? t().ungroupLines : t().groupLines, 'toggleGroup');
  bar.hidden = !shown.editbox && !shown.group;
}
function toggleSelectedSfx(){
  if (editingBox || quiet() || editor.current < 0) return;
  toggleSfxLines(editor.selectedIndices(editor.current));
}
function keepPicks(){
  if (!picks.length || editingBox || quiet()) return;
  const frame = sheet.getBoundingClientRect(), W = frame.width || 1, H = frame.height || 1;
  const items = picks.map(p => {
    const {box, quad} = pickToGeometry(p, W, H);
    return {s: '', box, ...(quad ? {quad} : {}), sfx: false, manual: true, hand: true};
  });
  picks = []; selectedPicks.clear(); marking(false);
  editor.appendReadLines(items); changed(); paint();
  if (editor.current >= 0) edit(editor.current);
}
function startBoxEdit(i){
  const line = editor.lines[i];
  if (!prefs.dev || !chapter || quiet() || !line?.box) return;
  if (seen || prefs.seeAll) toggleSeen();
  cancelShiftDraw(); marking(false);
  editingBox = {idx: i};
  picks = [lineToPick(line)];
  selectedPicks.clear(); selectedPicks.add(0);
  paintBoxes();
}
function commitBoxEdit(){
  if (!editingBox || !picks[0]) return;
  const frame = sheet.getBoundingClientRect(), W = frame.width || 1, H = frame.height || 1;
  const {box, quad} = pickToGeometry(picks[0], W, H);
  const idx = editingBox.idx;
  editingBox = null; picks = []; selectedPicks.clear();
  editor.replaceLine(idx, {box, quad: quad || undefined, hand: true});
  changed(); paint();
}
function cancelBoxEdit(){
  if (!editingBox) return;
  editingBox = null; picks = []; selectedPicks.clear();
  paintBoxes();
}
function paintPicks(){
  $$('.pick').forEach(p => p.remove());
  const singleSel = selectedPicks.size === 1;
  const frame = sheet.getBoundingClientRect(), W = frame.width || 1, H = frame.height || 1;
  picks.forEach((p, k) => {
    const el = document.createElement('div');
    const sel = selectedPicks.has(k), showEdit = sel && singleSel;
    const isQuad = !!(p.pts && p.pts.length === 4);
    el.className = 'pick' + (isQuad ? ' pick-quad' : '') + (sel ? ' selected' : '') + (showEdit ? ' single-sel' : '');
    el.dataset.pickIdx = String(k);
    const handles = showEdit
      ? ['n', 's', 'e', 'w'].map(h => `<span class="pick-h" data-handle="${h}"></span>`).join('') +
        [0, 1, 2, 3].map(i => `<span class="pick-c" data-handle="c-${i}"></span>`).join('') +
        (isQuad ? [0, 1, 2, 3].map(i => `<span class="pick-rot" data-handle="rot-${i}"></span>`).join('')
                : ['rot-nw', 'rot-ne', 'rot-se', 'rot-sw'].map(h => `<span class="pick-rot" data-handle="${h}"></span>`).join('')) +
        `<span class="pick-angle" hidden></span>`
      : '';
    if (isQuad){
      el.innerHTML = `<svg class="pick-svg" viewBox="0 0 1000 1000" preserveAspectRatio="none"><polygon class="pick-poly"/></svg>` +
        `<button data-pick="${k}" aria-label="×">×</button>` + handles;
      sheet.append(el);
      placedQuad(el, p.pts, W, H);
    } else {
      placedRect(el, p);
      el.innerHTML = `<button data-pick="${k}" aria-label="×">×</button>` + handles;
      sheet.append(el);
      syncRectEdgeCursors(el, p.angle || 0);
    }
  });
  $('#picks').hidden = !picks.length || !!singleRun;
  if (editingBox){
    $('#picks .read').innerHTML = `${esc(t().saveBox)} <kbd>Enter</kbd>`;
    $('#picks .keep').hidden = true;
    $('#picks .drop').innerHTML = `${esc(t().cancel)} <kbd>Esc</kbd>`;
  } else {
    $('#picks .read').innerHTML = `${esc(t().readPicks(picks.length))} <kbd>Space</kbd>`;
    const keepBtn = $('#picks .keep');
    keepBtn.hidden = !prefs.dev;
    keepBtn.textContent = t().keepPicks;
    $('#picks .drop').innerHTML = `${esc(t().dropPicks)} <kbd>Esc</kbd>`;
  }
  syncBoxEditPill();
}
function deleteSelectedPicks(){
  if (!selectedPicks.size || editingBox) return;
  picks = picks.filter((_, k) => !selectedPicks.has(k));
  selectedPicks.clear();
  paintPicks();
}
const dropPicks = () => {if (editingBox) return cancelBoxEdit(); cancelShiftDraw(); picks = []; selectedPicks.clear(); marking(false); paintPicks()};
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
  if (shiftDraw || editingBox || prefs.shift_mark !== 'hover' || !chapter || quiet() || !onSheet(lastPointer)) return;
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
const clampShift = (lo, hi, d) => (hi - lo >= 1 ? 0 : Math.min(1 - hi, Math.max(-lo, d)));
function editPick(e, idx, mode, el){
  e.preventDefault();
  panned = true;
  const frame = sheet.getBoundingClientRect(), W = frame.width, H = frame.height;
  const p = picks[idx];
  if (mode.startsWith('c-') && !p.pts){
    p.pts = rectToPts(p, W, H);
    Object.assign(p, quadBounds(p.pts));
    p.angle = 0;
    paintPicks();
    el = sheet.querySelector(`.pick[data-pick-idx="${idx}"]`) || el;
  }
  const orig = {...p, pts: p.pts ? p.pts.map(q => [...q]) : null};
  const sx = e.clientX, sy = e.clientY;
  const isQuad = !!orig.pts;
  const cx0 = isQuad ? orig.pts.reduce((s, q) => s + q[0], 0) / 4 * W : (orig.x1 + orig.x2) / 2 * W;
  const cy0 = isQuad ? orig.pts.reduce((s, q) => s + q[1], 0) / 4 * H : (orig.y1 + orig.y2) / 2 * H;
  const bw0 = (orig.x2 - orig.x1) * W, bh0 = (orig.y2 - orig.y1) * H;
  const rad = (orig.angle || 0) * Math.PI / 180;
  const ux = Math.cos(rad), uy = Math.sin(rad), vx = -Math.sin(rad), vy = Math.cos(rad);
  const startPtrAngle = Math.atan2(sy - (frame.top + cy0), sx - (frame.left + cx0)) * 180 / Math.PI;
  const badge = el.querySelector('.pick-angle');
  el.classList.add('dragging');
  if (mode.startsWith('rot-') && badge){badge.hidden = false; badge.textContent = `${Math.round(orig.angle || 0)}°`}
  const move = ev => {
    const dx = ev.clientX - sx, dy = ev.clientY - sy;
    if (isQuad){
      if (mode === 'move'){
        const xs = orig.pts.map(q => q[0]), ys = orig.pts.map(q => q[1]);
        const dxS = clampShift(Math.min(...xs), Math.max(...xs), dx / W);
        const dyS = clampShift(Math.min(...ys), Math.max(...ys), dy / H);
        p.pts = orig.pts.map(([x, y]) => [x + dxS, y + dyS]);
      } else if (mode.startsWith('rot-')){
        const curAngle = Math.atan2(ev.clientY - (frame.top + cy0), ev.clientX - (frame.left + cx0)) * 180 / Math.PI;
        let da = curAngle - startPtrAngle;
        while (da <= -180) da += 360;
        while (da > 180) da -= 360;
        if (ev.shiftKey) da = Math.round(da / 15) * 15;
        const r = da * Math.PI / 180, cs = Math.cos(r), sn = Math.sin(r);
        p.pts = orig.pts.map(([x, y]) => {
          const px = x * W - cx0, py = y * H - cy0;
          return [(cx0 + px * cs - py * sn) / W, (cy0 + px * sn + py * cs) / H];
        });
        if (badge) badge.textContent = `${Math.round(da)}°`;
      } else if (mode.startsWith('c-')){
        const ci = +mode.slice(2);
        const cand = [Math.min(1, Math.max(0, (ev.clientX - frame.left) / W)),
                      Math.min(1, Math.max(0, (ev.clientY - frame.top) / H))];
        const nextPts = orig.pts.map((q, i) => i === ci ? cand : q);
        if (isConvexQuad(nextPts, W, H)) p.pts = nextPts;
      } else {
        const [i, j, oi, oj] = QUAD_EDGES[mode];
        const mx = (orig.pts[i][0] + orig.pts[j][0]) / 2 * W, my = (orig.pts[i][1] + orig.pts[j][1]) / 2 * H;
        const ox = (orig.pts[oi][0] + orig.pts[oj][0]) / 2 * W, oy = (orig.pts[oi][1] + orig.pts[oj][1]) / 2 * H;
        const len = Math.hypot(mx - ox, my - oy) || 1;
        const nx = (mx - ox) / len, ny = (my - oy) / len;
        const proj = dx * nx + dy * ny;
        const sxN = proj * nx / W, syN = proj * ny / H;
        const nextPts = orig.pts.map((q, k) => (k === i || k === j)
          ? [Math.min(1, Math.max(0, q[0] + sxN)), Math.min(1, Math.max(0, q[1] + syN))] : q);
        if (isConvexQuad(nextPts, W, H)) p.pts = nextPts;
      }
      Object.assign(p, quadBounds(p.pts));
      placedQuad(el, p.pts, W, H);
      return;
    }
    if (mode === 'move'){
      const pts = rectToPts(orig, W, H);
      const xs = pts.map(q => q[0]), ys = pts.map(q => q[1]);
      const dxS = clampShift(Math.min(...xs), Math.max(...xs), dx / W);
      const dyS = clampShift(Math.min(...ys), Math.max(...ys), dy / H);
      p.x1 = orig.x1 + dxS; p.x2 = orig.x2 + dxS; p.y1 = orig.y1 + dyS; p.y2 = orig.y2 + dyS;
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
      const maxDim = (orig.angle || 0) ? Math.hypot(W, H) : null;
      if (mode === 'e'){nBw = Math.min(maxDim || W, Math.max(10, bw0 + du)); sU = (nBw - bw0) / 2}
      else if (mode === 'w'){nBw = Math.min(maxDim || W, Math.max(10, bw0 - du)); sU = -(nBw - bw0) / 2}
      else if (mode === 's'){nBh = Math.min(maxDim || H, Math.max(10, bh0 + dv)); sV = (nBh - bh0) / 2}
      else if (mode === 'n'){nBh = Math.min(maxDim || H, Math.max(10, bh0 - dv)); sV = -(nBh - bh0) / 2}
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
    if (editingBox) return cancelBoxEdit();
    const drop = +cross.dataset.pick;
    picks.splice(drop, 1);
    const nextSel = [...selectedPicks].filter(k => k !== drop).map(k => k > drop ? k - 1 : k);
    selectedPicks.clear(); nextSel.forEach(k => selectedPicks.add(k));
    return paintPicks();
  }
  if (!editingBox && e.button === 0 && (body.classList.contains('marking') || e.shiftKey) && !quiet()){cancelShiftDraw(); return markArea(e)}
  const pickEl = e.target.closest('.pick[data-pick-idx]');
  if (e.button === 0 && pickEl && !quiet()){
    cancelShiftDraw();
    const idx = +pickEl.dataset.pickIdx, h = e.target.closest('[data-handle]')?.dataset.handle;
    if (h) return editPick(e, idx, h, pickEl);
    if (!editingBox && (e.ctrlKey || e.metaKey)){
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
  if (!editingBox && selectedPicks.size){selectedPicks.clear(); paintPicks()}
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
  if (panned || editingBox || e.target.closest('.pick')) return;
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
  if (quiet() || editingBox) return;
  const b = e.target.closest('.box[data-i]');
  if (b) edit(+b.dataset.i);
});

