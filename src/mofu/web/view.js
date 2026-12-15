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
// areas marked on this page and not read yet, as [x1, y1, x2, y2] shares of the page
let picks = [];
const placed = (el, a) => Object.assign(el.style, {left: a[0]*100+'%', top: a[1]*100+'%', width: (a[2]-a[0])*100+'%', height: (a[3]-a[1])*100+'%'});
function paintPicks(){
  $$('.pick').forEach(p => p.remove());
  picks.forEach((area, k) => {
    const el = document.createElement('div'); el.className = 'pick'; placed(el, area);
    el.innerHTML = `<button data-pick="${k}" aria-label="×">×</button>`; sheet.append(el);
  });
  $('#picks').hidden = !picks.length || !!singleRun;
  $('#picks .read').innerHTML = `${esc(t().readPicks(picks.length))} <kbd>Space</kbd>`;
  $('#picks .drop').innerHTML = `${esc(t().dropPicks)} <kbd>Esc</kbd>`;
}
const dropPicks = () => {cancelShiftDraw(); picks = []; marking(false); paintPicks()};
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
    picks.push(area); paintPicks();
  }
}
addEventListener('pointermove', e => {
  lastPointer = {x: e.clientX, y: e.clientY};
  if (!shiftDraw) return;
  const to = shareOf(lastPointer);
  shiftDraw.area = [Math.min(shiftDraw.from[0], to[0]), Math.min(shiftDraw.from[1], to[1]),
                    Math.max(shiftDraw.from[0], to[0]), Math.max(shiftDraw.from[1], to[1])];
  placed(shiftDraw.mark, shiftDraw.area);
});
view.addEventListener('pointerdown', e => {
  if (e.button > 1 || !chapter) return;
  panned = false;
  const cross = e.target.closest('[data-pick]');
  if (cross){cancelShiftDraw(); e.preventDefault(); panned = true; picks.splice(+cross.dataset.pick, 1); return paintPicks()}
  if (e.button === 0 && (body.classList.contains('marking') || e.shiftKey) && !quiet()){cancelShiftDraw(); return markArea(e)}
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
    placed(mark, area);
  };
  const up = () => {
    removeEventListener('pointermove', move); removeEventListener('pointerup', up); mark.remove();
    const frame = sheet.getBoundingClientRect();
    if (area && (area[2]-area[0]) * frame.width > 8 && (area[3]-area[1]) * frame.height > 8){picks.push(area); paintPicks()}
  };
  addEventListener('pointermove', move); addEventListener('pointerup', up);
}
// a click on a box selects its line; double-clicking opens it to edit; clicking the art lets go of the line
view.addEventListener('click', e => {
  if (panned) return;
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

