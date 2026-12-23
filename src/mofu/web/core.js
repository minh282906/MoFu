// The page's state and small helpers; the start screen; a chapter and its pages.
'use strict';
const body = document.body, list = $('#list'), sheet = $('#sheet'), view = $('main');
const esc = s => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;');
const rubied = (whole, base, reading) => FURIGANA.html(base, reading);
const ruby = s => esc(s).replace(/｜([^《｜\n]+)《([^》\n]*)》/g, rubied)
  .replace(/([一-鿿㐀-䶿々]+)《([^》\n]*)》/g, rubied);
const stripRuby = s => s.replace(/[｜|]([^《｜|\n]+)《[^》\n]*》/g, '$1')
  .replace(/([一-鿿㐀-䶿々〆ヵヶ]+)《[^》\n]*》/g, '$1');

let api, lang = 'vi', recent = [], chapter = null, index = 0, size = [1, 1], pageIds = [], nextPageId = 0;
let zoom = 0, seen = null, keymap = {}, prefs = {}, model = {state:'idle', detail:''}, modelPacks = {base:true, furi:true, missing:[]}, batch = null, singleRun = null, furiExport = true;
const editor = EDITOR.create();
const t = () => TEXT[lang];
// one cross-fade for the whole window; a hidden window cannot animate, it just changes
function fade(change){
  if (!document.startViewTransition || document.hidden) return change();
  const run = document.startViewTransition(change); run.ready.catch(() => {}); run.finished.catch(() => {});
}

// ------------------------------------------------------------ small pieces
// at: a mouse event, for a word about what was just clicked; it is shown beside the pointer and goes sooner
function toast(message, at){const el = $('#toast'); el.hidden = true; void el.offsetWidth; el.textContent = message; el.hidden = false;
  el.classList.toggle('at', !!at);
  el.style.left = at ? Math.max(8, Math.min(at.clientX + 14, innerWidth - el.offsetWidth - 8)) + 'px' : '';
  el.style.top = at ? Math.max(8, Math.min(at.clientY + 14, innerHeight - el.offsetHeight - 8)) + 'px' : '';
  clearTimeout(toast.timer); toast.timer = setTimeout(() => el.hidden = true, at ? 1400 : 3200)}
// a count that goes up: the words change in place, since showing the box again would make it blink
function progress(message){const el = $('#toast'); if (el.hidden || el.classList.contains('at')) toast(message);
  el.textContent = message; clearTimeout(toast.timer); toast.timer = setTimeout(() => el.hidden = true, 10000)}
function ask(title, message, buttons, checkLabel){
  const d = $('#ask'); d.querySelector('h3').textContent = title; d.querySelector('p').textContent = message;
  return new Promise(done => {
    let cb = null;
    const nodes = [];
    if (checkLabel){
      const wrap = document.createElement('label');
      wrap.className = 'ask-check';
      cb = document.createElement('input');
      cb.type = 'checkbox';
      const span = document.createElement('span');
      span.textContent = checkLabel;
      wrap.append(cb, span);
      nodes.push(wrap);
    }
    for (const [label, value, main] of buttons){
      const b = document.createElement('button'); b.textContent = label; if (main) b.className = 'main';
      b.onclick = () => {d.close(); done(cb ? {value, checked: cb.checked} : value)};
      nodes.push(b);
    }
    d.querySelector('.actions').replaceChildren(...nodes);
    d.oncancel = () => done(null);
    d.showModal(); d.querySelector('.main')?.focus();
  });
}
const tell = (title, message) => ask(title, message, [[t().ok, true, true]]);

function words(){
  const w = t(); document.documentElement.lang = lang;
  $$('button[data-tip], #split, #navsplit').forEach(b => b.setAttribute('aria-label', helpFor(b.dataset.tip)));
  $$('[data-t]').forEach(e => e.textContent = w[e.dataset.t]);
  if (inBrowser()) $('#drop').textContent = w.dropBrowser;      // the box is a button there
  $('#lang').textContent = lang.toUpperCase();
  paintRecent(); paintStatus(); paintNotes(); buildRun(); paintVersion();
}
// furigana: shown or hidden is the reader's choice, and it can only be made on a page that has some
let furiShown = true;
function paintFuri(){
  const has = editor.lines.some(l => ruby(l.s).includes('<ruby')), button = $('#furi');
  button.disabled = !has; button.setAttribute('aria-pressed', has && furiShown);
  $('aside').classList.toggle('nofuri', !furiShown);
}
function paintStatus(){
  paintFuri();
  const w = t(), m = $('#model');
  const used = model.state === 'ready' ? model.devices : null;
  m.textContent = model.state === 'loading' ? w.loading : model.state === 'missing' ? w.modelsMissing : model.state === 'error' ? w.failed : used ? deviceLine(used) : '';
  if (used) m.dataset.tipText = deviceDetail(used); else delete m.dataset.tipText;
  m.classList.toggle('error', model.state === 'error');
  m.classList.toggle('missing', model.state === 'missing');
  const effects = editor.lines.filter(l => l.sfx).length;
  $('#count').textContent = chapter ? w.count(editor.lines.length - effects) + (effects ? ` · ${effects} SFX` : '') : '';
  $('#dims').textContent = chapter ? `${size[0]} × ${size[1]}` : '';
  const name = chapter ? (chapter.labels[index] || '') : '';
  const fn = $('#filename');
  fn.textContent = name;
  fn.removeAttribute('title');
  fn.classList.toggle('clickable', !!(chapter && chapter.can_reveal && name));
}
// what each part runs on, short in the corner; the card's name and why the processor is used on hover
function deviceLine({detector, furigana}){
  const w = t().device, where = gpu => gpu ? 'GPU' : 'CPU';
  return [`${w.detect}: ${where(detector.gpu)}`, `${w.read}: CPU`,
    ...(furigana ? [`Furigana: ${furigana.state === 'idle' ? w.idle : where(furigana.state === 'gpu')}`] : [])].join(' · ');
}
function deviceDetail({detector, furigana}){
  const w = t().device;
  const lines = [detector.gpu ? `${w.detect}: GPU (${detector.card})` : (w.why[detector.why] || `${w.detect}: CPU`)];
  if (furigana){
    if (furigana.state === 'gpu') lines.push(`${w.furi}: GPU (${furigana.card})`);
    else if (furigana.state === 'cpu') lines.push((w.furiWhy && w.furiWhy[furigana.why]) || `${w.furi}: CPU`);
    else lines.push(`${w.furi}: ${w.idle}`);
  }
  return lines.filter(Boolean).join('\n');
}
let unreadHintShown = false, unreadHintTimer = 0, unreadHintHide = 0;
function hideUnreadHint(){
  clearTimeout(unreadHintTimer); clearTimeout(unreadHintHide);
  const empty = $('#empty'); empty.hidden = true; empty.classList.remove('fading');
}
function paintNotes(){
  const empty = $('#empty');
  if (chapter && editor.unread && !quiet()){
    if (!unreadHintShown){
      unreadHintShown = true;
      empty.textContent = t().unread;
      empty.classList.remove('fading');
      empty.hidden = false;
      clearTimeout(unreadHintTimer); clearTimeout(unreadHintHide);
      unreadHintTimer = setTimeout(() => {
        empty.classList.add('fading');
        unreadHintHide = setTimeout(() => {empty.hidden = true; empty.classList.remove('fading')}, 460);
      }, 3200);
    }
  } else if (quiet() || !chapter){
    hideUnreadHint();
  }
  $('#busy').textContent = t().reading;
}

// ------------------------------------------------------------ start screen
function ago(when){
  const day = d => new Date(d).setHours(0,0,0,0), days = Math.round((day(Date.now()) - day(when * 1000)) / 864e5);
  return days <= 0 ? t().today : days === 1 ? t().yesterday : new Date(when * 1000).toLocaleDateString(lang);
}
function paintRecent(){
  $('#recentTitle').hidden = !recent.length;
  $('#recent').innerHTML = recent.map(r => `<button data-key="${esc(r.key)}"><span class="cover"><img src="${r.cover}" alt=""></span>
    <b>${esc(r.name)}</b><small>${esc(t().meta(r.read, r.total, ago(r.when)))}</small></button>`).join('');
}
async function goHome(){await flush(); editor.clearHistory(); pageIds = []; recent = await api.recent(); fade(() => {body.classList.add('home'); paintRecent()})}

// ------------------------------------------------------------ a chapter and its pages
const thumbs = new IntersectionObserver(seen => seen.forEach(async entry => {
  if (!entry.isIntersecting) return;
  const img = entry.target; thumbs.unobserve(img); const key = chapter;
  const url = await api.thumb(+img.dataset.i); if (key === chapter) img.src = url;
}), {root: $('#pages'), rootMargin: '300px'});

async function openChapter(opened){
  if (!opened){toast(t().noImages); return}
  await flush();
  endSingle();
  editor.clearHistory();
  chapter = opened; pageIds = chapter.labels.map(() => ++nextPageId); batch = null; $('#progress').hidden = true; lock();
  if (opened.left_out) toast(t().leftOut(opened.left_out));
  else if (opened.copied) toast(t().copiedIn);
  $('#pages').innerHTML = chapter.labels.map((name, i) =>
    `<figure data-i="${i}" tabindex="0" title="${esc(name)}"><img data-i="${i}" alt=""><figcaption>${i+1}</figcaption></figure>`).join('');
  body.classList.remove('home');
  thumbs.disconnect(); $$('#pages img').forEach(img => thumbs.observe(img));
  await showPage(chapter.page);
}

async function removePage(i){
  if (!chapter || quiet() || batch || singleRun) return;
  await flush();
  const oldSrcs = $$('#pages img').map(img => img.getAttribute('src') || '');
  const res = await api.remove_page(i);
  if (!res || res.error){if (res?.error) toast(res.error); return}
  if (res.closed){chapter = null; return goHome()}
  const [gone] = pageIds.splice(i, 1);
  editor.dropHistory(gone);
  chapter.labels = res.labels; chapter.counts = res.counts; chapter.page = res.page;
  oldSrcs.splice(i, 1);
  $('#pages').innerHTML = chapter.labels.map((name, k) =>
    `<figure data-i="${k}" tabindex="0" title="${esc(name)}"><img data-i="${k}"${oldSrcs[k] ? ` src="${oldSrcs[k]}"` : ''} alt=""><figcaption>${k+1}</figcaption></figure>`).join('');
  thumbs.disconnect();
  $$('#pages img').forEach(img => {if (!img.getAttribute('src')) thumbs.observe(img)});
  await showPage(res.page);
  toast(t().pageRemoved);
  $(`#pages figure[data-i="${index}"]`)?.focus({preventScroll: true});
}
let showing = 0;
async function showPage(i, byBatch){
  if (!chapter || (quiet() && !byBatch)) return;   // the view follows reading while it runs
  i = Math.max(0, Math.min(chapter.labels.length - 1, i));
  await flush();
  const turn = ++showing, data = await api.page(i);
  if (turn !== showing) return;                       // a later page was asked for meanwhile
  index = i; size = data.size; editor.loadPage(data.lines, pageIds[i]); seen = null; editingBox = null; picks = []; selectedPicks.clear(); cancelShiftDraw();
  $('#page').src = data.image;
  $('#pager').textContent = `${i+1} / ${chapter.labels.length}`;
  $$('#pages figure').forEach(f => f.toggleAttribute('aria-current', +f.dataset.i === i));
  paintDone(); if (!byBatch) $(`#pages figure[data-i="${i}"]`)?.scrollIntoView({block:'nearest'});
  view.scrollTo(0, 0); draw(); paint(); if (byBatch) restartScan();
  if (prefs.seeAll) lookAtAll();
}
async function lookAtAll(){
  const page = index, result = await api.inspect(page);
  if (page !== index || !prefs.seeAll) return;
  if (result.error) return toast(result.error);
  seen = result.boxes; paintBoxes();
}

