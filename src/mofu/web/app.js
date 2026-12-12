// MoFu's page logic. The Python side is window.pywebview.api; it calls back through app.on(event, data).
'use strict';

const TEXT = {
  vi: {nav:'Ẩn / hiện cột trang', open:'Mở thư mục chương', save:'Lưu chữ ra file .txt',
    ocr:'Đọc các trang chưa đọc', ocrAgain:'Đọc lại cả chương', readPage:'Đọc trang này', reread:'Đọc lại trang này', region:'Khoanh vùng cần đọc (hoặc Shift + kéo)', readPicks: n => `Đọc các khung đã chọn (${n})`, dropPicks:'Bỏ hết', nothingNew:'Các chỗ đó đã có trong danh sách.', readingPick: (i, n) => `Đang đọc khung ${i} / ${n}…`, readingPickOne:'Đang đọc khung đã chọn…', readingPage:'Đang đọc…', readingAI:'Đang hỏi AI…', stopping:'Đang dừng…',
    prev:'Trang trước', next:'Trang sau', zoomout:'Thu nhỏ', fit:'Xem trọn trang', zoomin:'Phóng to',
    reset:'Trả trang về chữ máy đọc', settings:'Cài đặt', openImages:'Mở ảnh lẻ', saveAs:'Lưu thành…', pages:'Xem mọi trang',
    undo:'Hoàn tác', redo:'Làm lại', editLine:'Sửa câu đang chọn', up:'Đưa câu lên', down:'Đưa câu xuống', remove:'Xoá câu', add:'Thêm câu',
    general:'Chung', detect:'Dò khung', shortcuts:'Phím tắt', language:'Ngôn ngữ', themeName:'Giao diện', dark:'Tối', light:'Sáng',
    exportDefault:'Kiểu chữ khi lưu', furiRead:'Đọc furigana', furiNote:'Tắt đi thì đọc nhanh hơn và đỡ tốn khoảng 2,5 GB bộ nhớ.',
    oneClick:'Bấm một lần để sửa', oneClickNote:'Cho người soát chữ. Tắt thì bấm một lần chỉ chọn dòng, giữ nguyên tô màu của tiện ích; bấm đúp mới sửa.',
    sound:'Âm báo khi đọc xong mà app không ở trước', detector:'Model dò khung', conf:'Ngưỡng tin cậy',
    conf2:'Ngưỡng của model bổ sung', sfx_conf:'Ngưỡng tin cậy của SFX', iou:'Ngưỡng chồng nhau (iou)', imgsz:'Cỡ ảnh đưa vào model', pad_cap:'Nới mảnh ảnh khi đọc',
    tighten:'Co khung sát chữ', recommended:'Giá trị đề xuất', seeAll:'Hiện mọi khung kèm độ tin cậy', seeBoxes:'Xem mọi khung kèm độ tin cậy', askAI:'Debug: AI online đọc lại khung đang chọn (gửi mảnh ảnh đi)', pickLine:'Chọn một khung trước',
    seeNote:'Xanh lá: app giữ. Cam: bị lọc vì lồng nhau. Xám: dưới ngưỡng. Xanh dương: SFX (nét đứt: dưới ngưỡng). Tím nét đứt (M): khung khoanh tay.', keyHelp:'Bấm vào một phím tắt rồi nhấn phím mới. Esc để huỷ.',
    search:'Tìm phím tắt…', resetAll:'Đặt lại tất cả', none:'chưa đặt', press:'Nhấn phím…', apply:'OK',
    gFile:'Tệp', gPage:'Trang', gView:'Xem', gRead:'Đọc chữ', gEdit:'Sửa câu', noOriginal:'Trang này chưa được máy đọc.',
    textSize:'Cỡ chữ trong danh sách', textNote:'Hoặc giữ Ctrl rồi lăn chuột trên danh sách.', shiftMark:'Khoanh vùng bằng Shift', shiftDrag:'Giữ Shift + kéo chuột', shiftHover:'Giữ Shift và rê chuột (không cần ấn chuột)', shiftNote:'Đưa trỏ lên ảnh trước khi nhấn Shift nếu dùng chế độ rê chuột.', sfxRead:'Đọc SFX (thử nghiệm)', sfxNote:'Tiếng động vẽ trên tranh, liệt kê riêng ở cuối.', sfxExport:'Ghi SFX vào file khi lưu',
    notes:'Ô dịch / ghi chú cho mọi câu', notePh:'Bản dịch hoặc ghi chú…', noteExport:'Ghi phần ghi chú vào file khi lưu',
    boxes:'Ẩn / hiện khung chữ',furi:'Ẩn / hiện furigana', lang:'Switch to English', theme:'Đổi sáng / tối', full:'Toàn màn hình', webmode:'Mở trong trình duyệt (dùng được tiện ích như Yomitan)',
    split:'Kéo để đổi bề ngang, bấm đúp để về mặc định', row:'Kéo để đổi thứ tự, Del để xoá', home:'Về màn hình chính',
    pause:'Tạm dừng / chạy tiếp', stop:'Dừng',
    elapsed:'Đã chạy', remaining:'Còn lại (ước tính)', speed:'Tốc độ', perMin: n => `${n} trang/phút`, failedPages:'Trang lỗi',
    etaLine: m => `còn khoảng ${m < 60 ? m + ' phút' : Math.floor(m / 60) + ' giờ ' + (m % 60) + ' phút'}`, pauseBtn:'Tạm dừng', resumeBtn:'Tiếp tục', stopBtn:'Dừng',
    howto:'Hướng dẫn', howClose:'Đóng', howStart:'Bắt đầu nhanh', howEdit:'Chỉnh sửa', howKeys:'Phím tắt hay dùng',
    openFolder:'Mở thư mục chương', openImages:'Mở ảnh lẻ', keys:'Phím tắt', guide:'Hướng dẫn', recent:'Gần đây',
    dropBrowser:'Kéo thư mục chương hoặc ảnh vào đây, hoặc bấm để chọn', dropping: (n, total) => `Đang nhận ảnh ${n} / ${total}…`, copiedIn:'Ảnh được chép vào MoFu. Khi lưu, MoFu sẽ hỏi nơi lưu.',
    drop:'Kéo thư mục chương hoặc ảnh vào đây',count: n => n + ' câu',
    meta: (r, n, d) => `Đã đọc ${r} / ${n} trang · ${d}`, today:'hôm nay', yesterday:'hôm qua',
    loading:'Đang nạp model…', ready: d => 'Model sẵn sàng · ' + d, failed:'Không nạp được model (bấm để xem)',
    reading:'Đang đọc…', unread:'Trang này chưa đọc. Nhấn F6 để đọc trang, F5 để đọc cả chương.', nothing:'Không thấy chữ nào.',
    noImages:'Không tìm thấy ảnh nào ở đó.', progress: (p, i, n) => `Đang đọc trang ${p} (${i}/${n})`, paused:'Tạm dừng',
    done:'Đã đọc xong.', copied:'Đã copy câu.', stopped:'Đã dừng. Phần đã đọc được giữ lại.', pageFailed: p => `Không đọc được trang ${p}.`,
    allReadTitle:'Cả chương đã đọc rồi', allRead:'Đọc lại sẽ thay các chỗ bạn đã sửa.', again:'Đọc lại tất cả', cancel:'Huỷ', ok:'Đóng',
    saveTitle:'Lưu', saveBody:'File .txt để dịch, hoặc file dự án (.mofu) nằm cạnh ảnh: chuyển thư mục hay chép sang máy khác rồi mở lại vẫn còn chữ.', project:'Dự án (.mofu)',
    about:'Phiên bản', newest:'Đây là bản mới nhất.', unchecked:'Chưa kiểm tra bản mới.', checkFailed:'Không kiểm tra được.', checkUpdate:'Kiểm tra cập nhật', autoCheck:'Tự tìm bản mới khi mở app', autoCheckNote:'Chỉ hỏi GitHub danh sách bản phát hành; không gửi ảnh hay chữ nào.',
    checking:'Đang kiểm tra…', whatsNew: v => `Có gì mới trong ${v} ↗`,
    keepNote:'Model giữ nguyên. MoFu sẽ đóng rồi mở lại.', newPage:'Bản này cần tải từ trang phát hành.',
    leftOut: n => `Chương quá dài: ${n} trang cuối chưa được mở.`,
    updateNow:'Cập nhật', openPage:'Mở trang tải', later:'Để sau', downloading: p => `Đang tải bản mới… ${p}%`, withFuri:'Kèm furigana', plain:'Chữ thuần',
    existsTitle:'File đã có sẵn', exists: f => `${f} đã có trong thư mục chương.`, overwrite:'Ghi đè', saved: p => 'Đã lưu: ' + p,
    error:'Có lỗi', guideBody:'1. Mở thư mục một chương.\n2. Nhấn F5 để đọc cả chương.\n3. Soát từng trang: mỗi khung là một dòng. Cách đọc viết là 漢字《かんじ》.\n   Shift+Enter tách câu, Backspace ở đầu dòng gộp với câu trên, ↑ ↓ đổi dòng.\n4. Lăn chuột để phóng, kéo để di chuyển trang, Shift + kéo để khoanh vùng (khoanh nhiều chỗ được), rồi Space để đọc.\n5. Nhấn Ctrl+S để lưu.'},
  en: {nav:'Show or hide pages', open:'Open a chapter folder', save:'Save text as .txt',
    ocr:'Read the unread pages', ocrAgain:'Read the whole chapter again', readPage:'Read this page', reread:'Read this page again', region:'Mark areas to read (or Shift + drag)', readPicks: n => `Read marked areas (${n})`, dropPicks:'Clear all', nothingNew:'All of that is already listed.', readingPick: (i, n) => `Reading area ${i} / ${n}…`, readingPickOne:'Reading marked area…', readingPage:'Reading…', readingAI:'Asking AI…', stopping:'Stopping…',
    prev:'Previous page', next:'Next page', zoomout:'Zoom out', fit:'Fit page', zoomin:'Zoom in',
    reset:'Put the page back as it was read', settings:'Settings', openImages:'Open images', saveAs:'Save as…', pages:'All pages',
    undo:'Undo', redo:'Redo', editLine:'Edit selected line', up:'Move line up', down:'Move line down', remove:'Delete line', add:'Add line',
    general:'General', detect:'Detection', shortcuts:'Keyboard shortcuts', language:'Language', themeName:'Appearance', dark:'Dark', light:'Light',
    exportDefault:'Text style when saving', furiRead:'Read furigana', furiNote:'Off: faster, and about 2.5 GB less memory.',
    oneClick:'Edit with one click', oneClickNote:'For proofreading. When off, one click only selects a line and keeps extension colours; double-click to edit.',
    sound:'Sound when reading finishes in the background', detector:'Detection model', conf:'Confidence threshold',
    conf2:'Second model threshold', sfx_conf:'Sound effect threshold', iou:'Overlap threshold (iou)', imgsz:'Image size for the model', pad_cap:'Crop padding for reading',
    tighten:'Shrink boxes onto lettering', recommended:'Recommended values', seeAll:'Show every box with its confidence', seeBoxes:'Show every box with its confidence', askAI:'Debug: an online AI reads the selected box (sends that crop)', pickLine:'Select a box first',
    seeNote:'Green: kept. Orange: nested, filtered. Grey: below. Blue: sound effects (dashed: below). Purple dashed (M): hand-marked area.', keyHelp:'Click a shortcut, then press the new keys. Esc cancels.',
    search:'Search a shortcut…', resetAll:'Reset all', none:'not set', press:'Press keys…', apply:'OK',
    gFile:'File', gPage:'Pages', gView:'View', gRead:'Reading', gEdit:'Lines', noOriginal:'This page has not been read yet.',
    textSize:'Text size in the list', textNote:'Or hold Ctrl and scroll over the list.', shiftMark:'Shift area marking', shiftDrag:'Hold Shift + drag mouse', shiftHover:'Hold Shift and move cursor (no mouse button)', shiftNote:'Place the cursor over the page before pressing Shift in cursor-move mode.', sfxRead:'Read sound effects (experimental)', sfxNote:'Lettering drawn into the art, listed apart at the end.', sfxExport:'Write sound effects when saving',
    notes:'Translation / note field on every line', notePh:'Translation or note…', noteExport:'Write notes when saving',
    boxes:'Show or hide text boxes',furi:'Show or hide furigana', lang:'Chuyển sang tiếng Việt', theme:'Light or dark', full:'Full screen', webmode:'Open in your browser (extensions like Yomitan work there)',
    split:'Drag to resize, double-click to reset', row:'Drag to reorder, Del to delete', home:'Back to start',
    pause:'Pause or resume', stop:'Stop',
    elapsed:'Elapsed', remaining:'Remaining (estimate)', speed:'Speed', perMin: n => `${n} pages/min`, failedPages:'Failed pages',
    etaLine: m => `about ${m < 60 ? m + ' min' : Math.floor(m / 60) + ' h ' + (m % 60) + ' min'} left`, pauseBtn:'Pause', resumeBtn:'Resume', stopBtn:'Stop',
    howto:'How to use', howClose:'Close', howStart:'Quick start', howEdit:'Editing', howKeys:'Everyday keys',
    openFolder:'Open chapter folder', openImages:'Open images', keys:'Keyboard shortcuts', guide:'How to use', recent:'Recent',
    dropBrowser:'Drop a chapter folder or images here, or click to choose', dropping: (n, total) => `Receiving picture ${n} / ${total}…`, copiedIn:'The pictures were copied into MoFu. Saving will ask where to.',
    drop:'Drop a chapter folder or images here',count: n => n + (n === 1 ? ' line' : ' lines'),
    meta: (r, n, d) => `${r} / ${n} pages read · ${d}`, today:'today', yesterday:'yesterday',
    loading:'Loading models…', ready: d => 'Models ready · ' + d, failed:'Models failed to load (click for details)',
    reading:'Reading…', unread:'This page has not been read. Press F6 to read it, F5 for the whole chapter.', nothing:'No text found.',
    noImages:'No images found there.', progress: (p, i, n) => `Reading page ${p} (${i}/${n})`, paused:'Paused',
    done:'Done.', copied:'Line copied.', stopped:'Stopped. What was read is kept.', pageFailed: p => `Could not read page ${p}.`,
    allReadTitle:'The whole chapter has been read', allRead:'Reading again replaces your corrections.', again:'Read all again', cancel:'Cancel', ok:'Close',
    saveTitle:'Save', saveBody:'A .txt file for translating, or a project file (.mofu) kept beside the pages: move the folder or copy it to another computer and the text is still there.', project:'Project (.mofu)',
    about:'Version', newest:'This is the newest version.', unchecked:'Not checked yet.', checkFailed:'Could not check.', checkUpdate:'Check for updates', autoCheck:'Look for a new version at start', autoCheckNote:'Only asks GitHub for the list of releases; no picture or text is sent.',
    checking:'Checking…', whatsNew: v => `What is new in ${v} ↗`,
    keepNote:'The models stay. MoFu closes and opens again.', newPage:'This one has to be downloaded from the release page.',
    leftOut: n => `Too many pages: the last ${n} were not opened.`,
    updateNow:'Update', openPage:'Open the download page', later:'Later', downloading: p => `Downloading the new version… ${p}%`, withFuri:'With furigana', plain:'Plain text',
    existsTitle:'File already exists', exists: f => `${f} is already in the chapter folder.`, overwrite:'Overwrite', saved: p => 'Saved: ' + p,
    error:'Something went wrong', guideBody:'1. Open a chapter folder.\n2. Press F5 to read the whole chapter.\n3. Check each page: one line per box. Readings are written 漢字《かんじ》.\n   Shift+Enter splits a line, Backspace at its start joins it to the one above, ↑ ↓ move.\n4. Wheel zooms, drag moves the page, Shift + drag marks areas (as many as you like), Space reads them.\n5. Press Ctrl+S to save.'}};

const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const body = document.body, list = $('#list'), sheet = $('#sheet'), view = $('main');
const esc = s => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;');
const rubied = (whole, base, reading) => FURIGANA.html(base, reading);
const ruby = s => esc(s).replace(/｜([^《｜]+)《([^》]*)》/g, rubied)
  .replace(/([一-鿿㐀-䶿々]+)《([^》]*)》/g, rubied);

let api, lang = 'vi', recent = [], chapter = null, index = 0, lines = [], unread = false, size = [1, 1];
let current = -1, anchor = -1, pickedRows = new Set(), zoom = 0, undos = [], redos = [], typed = false, editOrigin = null, seen = null, keymap = {}, prefs = {}, model = {state:'idle', detail:''}, batch = null, singleRun = null, furiExport = true;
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
function ask(title, message, buttons){
  const d = $('#ask'); d.querySelector('h3').textContent = title; d.querySelector('p').textContent = message;
  return new Promise(done => {
    d.querySelector('.actions').replaceChildren(...buttons.map(([label, value, main]) => {
      const b = document.createElement('button'); b.textContent = label; if (main) b.className = 'main';
      b.onclick = () => {d.close(); done(value)}; return b}));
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
  const has = lines.some(l => ruby(l.s).includes('<ruby')), button = $('#furi');
  button.disabled = !has; button.setAttribute('aria-pressed', has && furiShown);
  $('aside').classList.toggle('nofuri', !furiShown);
}
function paintStatus(){
  paintFuri();
  const w = t(), m = $('#model');
  m.textContent = model.state === 'loading' ? w.loading : model.state === 'error' ? w.failed : '';
  m.classList.toggle('error', model.state === 'error');
  const effects = lines.filter(l => l.sfx).length;
  $('#count').textContent = chapter ? w.count(lines.length - effects) + (effects ? ` · ${effects} SFX` : '') : '';
  $('#dims').textContent = chapter ? `${size[0]} × ${size[1]}` : '';
}
let unreadHintShown = false, unreadHintTimer = 0, unreadHintHide = 0;
function hideUnreadHint(){
  clearTimeout(unreadHintTimer); clearTimeout(unreadHintHide);
  const empty = $('#empty'); empty.hidden = true; empty.classList.remove('fading');
}
function paintNotes(){
  const empty = $('#empty');
  if (chapter && unread && !quiet()){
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
async function goHome(){await flush(); recent = await api.recent(); fade(() => {body.classList.add('home'); paintRecent()})}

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
  chapter = opened; batch = null; $('#progress').hidden = true; lock();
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
  chapter.labels = res.labels; chapter.counts = res.counts; chapter.page = res.page;
  oldSrcs.splice(i, 1);
  $('#pages').innerHTML = chapter.labels.map((name, k) =>
    `<figure data-i="${k}" tabindex="0" title="${esc(name)}"><img data-i="${k}"${oldSrcs[k] ? ` src="${oldSrcs[k]}"` : ''} alt=""><figcaption>${k+1}</figcaption></figure>`).join('');
  thumbs.disconnect();
  $$('#pages img').forEach(img => {if (!img.getAttribute('src')) thumbs.observe(img)});
  await showPage(res.page);
  $(`#pages figure[data-i="${index}"]`)?.focus({preventScroll: true});
}
let showing = 0;
async function showPage(i, byBatch){
  if (!chapter || (quiet() && !byBatch)) return;   // the view follows reading while it runs
  i = Math.max(0, Math.min(chapter.labels.length - 1, i));
  await flush();
  const turn = ++showing, data = await api.page(i);
  if (turn !== showing) return;                       // a later page was asked for meanwhile
  index = i; size = data.size; unread = data.lines === null; lines = data.lines || []; undos = []; redos = []; seen = null; current = -1; anchor = -1; pickedRows = new Set(); picks = []; cancelShiftDraw();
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
    if (current >= 0) rowOf(current)?.querySelector('.n')?.focus({preventScroll:true});
  }
  else {document.activeElement?.blur(); select(-1)}
});
view.addEventListener('dblclick', e => {
  if (quiet()) return;
  const b = e.target.closest('.box[data-i]');
  if (b) edit(+b.dataset.i);
});

// ------------------------------------------------------------ reading
function startSingle(kind, title, stoppable = false){
  endSingle();
  singleRun = {kind, title, sec: 0, timer: 0, stoppable, stopped: false};
  singleRun.timer = setInterval(() => {if (!singleRun) return; singleRun.sec++; paintSingle()}, 1000);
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
const samePlace = (a, b) => {
  const high = Math.min(a[2], b[2]) - Math.max(a[0], b[0]), wide = Math.min(a[3], b[3]) - Math.max(a[1], b[1]);
  const area = x => Math.max(1, (x[2] - x[0]) * (x[3] - x[1]));
  return high > 0 && wide > 0 && high * wide >= 0.6 * area(a) && high * wide >= 0.5 * area(b);
};
let readingPicks = false;
async function readPicks(){
  if (!picks.length || readingPicks || quiet()) return;
  const page = index, key = chapter, areas = picks.slice(), added = [];
  let found = 0, stopped = false;
  readingPicks = true; marking(false);
  startSingle('picks', areas.length === 1 ? t().readingPickOne : t().readingPick(1, areas.length), true);
  try {
    for (const [k, area] of areas.entries()){
      if (singleRun?.stopped){stopped = true; break}
      updateSingle(areas.length === 1 ? t().readingPickOne : t().readingPick(k + 1, areas.length));
      const result = await api.read_region(page, area);
      if (key !== chapter || page !== index) return;
      if (result.error){await tell(t().error, result.error); break}
      // Lines already there are never touched. A wide area adds only what is missing; an area holding nothing
      // new was drawn to have it read again, which is worth a line only where the reading now differs.
      const have = [...lines, ...added].filter(l => l.box);
      const fresh = result.lines.filter(n => !have.some(l => samePlace(n.box, l.box)));
      added.push(...(fresh.length ? fresh : result.lines.filter(n => !have.some(l => l.s === n.s && samePlace(n.box, l.box)))));
      found += result.lines.length;
      if (singleRun?.stopped){stopped = true; break}
    }
  } finally {readingPicks = false; endSingle()}
  if (key !== chapter || page !== index) return;
  picks = [];
  if (!added.length){paintPicks(); return toast(stopped ? t().stopped : found ? t().nothingNew : t().nothing)}
  rearrange(() => {lines.push(...added); current = lines.indexOf(added[0])});     // at the end; effects stay last
  if (stopped) toast(t().stopped);
}
async function reread(){
  if (!chapter || quiet()) return;
  await flush();
  const page = index, key = chapter, before = JSON.stringify(lines);
  startSingle('page', t().readingPage);
  let result;
  try {result = await api.read_page(page)} finally {endSingle()}
  if (key !== chapter) return;
  if (result.error) return tell(t().error, result.error);
  chapter.counts[page] = result.lines.length;
  if (page !== index) return;
  undos.push(before); redos = []; lines = result.lines; unread = false; current = -1; paint(); paintDone();
}
// developer aid: one box, read online, to compare with the models here
async function askAI(){
  if (!prefs.dev || !chapter || quiet()) return;
  const line = lines[current], page = index, key = chapter;
  if (!line?.box) return toast(t().pickLine);
  await flush();
  startSingle('picks', t().readingAI);
  let result;
  try {result = await api.ask_ai(page, line.box)} finally {endSingle()}
  if (result.error) return tell(t().error, result.error);
  const at = lines.indexOf(line);
  if (key !== chapter || page !== index || at < 0 || !result.text) return;
  rearrange(() => {lines[at] = {...line, s: result.text}; current = at});
}
async function resetPage(){
  if (!chapter) return;
  await flush();                                        // the notes come back with the machine's lines
  const page = index, original = await api.original(page);
  if (page !== index) return;
  if (!original) return toast(t().noOriginal);
  rearrange(() => {lines = original; current = -1});
}
async function readChapter(){
  if (!chapter || batch || singleRun || chapter.labels.length <= 1) return;
  await flush();
  batch = newBatch(index);
  let redo = false, total = await api.start_batch(false);
  if (!total){
    if (await ask(t().allReadTitle, t().allRead, [[t().cancel, false], [t().again, true]])){redo = true; total = await api.start_batch(true)}
  }
  if (!total){batch = null; return}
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

// ------------------------------------------------------------ saving
async function save(saveAs){
  if (!chapter) return;
  document.activeElement?.blur(); await flush();
  const furigana = await ask(t().saveTitle, t().saveBody,
    [[t().cancel, null], [t().project, 'project'], [t().plain, false, !furiExport], [t().withFuri, true, furiExport]]);
  if (furigana === null) return;
  if (furigana === 'project'){
    const kept = await api.save_project(saveAs === true);
    if (kept.error) return tell(t().error, kept.error);
    if (kept.saved) toast(t().saved(kept.saved));
    return;
  }
  furiExport = furigana;
  let result = await api.save_text(furigana, false, saveAs === true);
  if (result.exists){
    if (!await ask(t().existsTitle, t().exists(result.exists), [[t().cancel, false], [t().overwrite, true]])) return;
    result = await api.save_text(furigana, true);
  }
  if (result.error) return tell(t().error, result.error);
  if (result.saved) toast(t().saved(result.saved));
}

// ------------------------------------------------------------ reading a whole chapter: the page is scanned, the mark is the progress
const quiet = () => (!!batch && !batch.paused) || !!singleRun;
const newBatch = from => ({paused:false, redo:false, from, total:0, finished:0, sec:0, done:new Set(), failed:[], latest:null, timer:0});
const clock = s => {s = Math.max(0, Math.round(s)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), r = s % 60, two = n => String(n).padStart(2, '0');
  return h ? `${h}:${two(m)}:${two(r)}` : `${m}:${two(r)}`};
function startTimer(){if (batch && !batch.timer) batch.timer = setInterval(() => {if (!batch) return; if (!batch.paused) batch.sec++; paintRun()}, 1000)}
const RING = 2 * Math.PI * 122;
// the Home screen's mark, copied: with an arc on top of its ring when it shows progress
function markSvg(progress){
  const svg = $('#mark svg').cloneNode(true); svg.setAttribute('class', 'mk' + (progress ? ' ring' : ''));
  if (progress){
    const arc = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    arc.setAttribute('class', 'arc'); arc.setAttribute('cx', 128); arc.setAttribute('cy', 128); arc.setAttribute('r', 122);
    arc.style.strokeDasharray = `0 ${RING}`; svg.insertBefore(arc, svg.children[1]);
  }
  return svg.outerHTML;
}
function buildRun(){
  const w = t();
  $('#runcard').innerHTML = `
    <div class="count batch-only"><b id="rNow">0</b> / <span id="rTotal">0</span></div>
    <dl class="batch-only"><div><dt>${w.elapsed}</dt><dd id="rElapsed">0:00</dd></div><div><dt>${w.remaining}</dt><dd id="rRemain">–</dd></div><div><dt>${w.speed}</dt><dd id="rSpeed">–</dd></div></dl>
    <p id="rFailed" class="batch-only" hidden></p>
    <div class="runbtns batch-only"><button data-run="pause"><span class="i">&#xE769;</span>${w.pauseBtn}</button><button data-run="stop"><span class="i">&#xE71A;</span>${w.stopBtn}</button></div>
    <div class="single-only"><div class="single-title" id="rSingleTitle"></div><div class="single-sub" id="rSingleSub">0:00</div><div class="runbtns" id="rSingleStop" hidden><button data-run="stop-single"><span class="i">&#xE71A;</span>${w.stopBtn}</button></div></div>`;
  $('#sleeper').innerHTML = markSvg(true);
  paintRun(); paintSingle();
}
function paintRun(){
  const b = batch, w = t(); if (!b || !$('#rNow')) return;
  const frac = b.total ? Math.min(1, b.finished / b.total) : 0, per = b.finished && b.sec ? b.sec / b.finished : 0;
  $('#sleeper .arc').style.strokeDasharray = `${RING * frac} ${RING}`;
  $('#rNow').textContent = b.total ? Math.min(b.finished + 1, b.total) : 0; $('#rTotal').textContent = b.total;
  $('#rElapsed').textContent = clock(b.sec);
  $('#rRemain').textContent = per ? '≈ ' + clock((b.total - b.finished) * per) : '–';
  $('#rSpeed').textContent = per ? w.perMin(String(Math.round(600 / per) / 10).replace('.', lang === 'vi' ? ',' : '.')) : '–';
  const f = $('#rFailed'); f.hidden = !b.failed.length; f.textContent = b.failed.length ? `${w.failedPages}: ${b.failed.map(i => i + 1).join(', ')}` : '';
}
const ICON_PLAY = '<svg class="ic" viewBox="0 0 20 20"><path d="M6.5 4.2L15.8 10L6.5 15.8Z"/></svg>';
const ICON_RELOAD = '<svg class="ic" viewBox="0 0 20 20"><path d="M15.8 10.3a5.8 5.8 0 1 1-1.5-4"/><path d="M15.2 3.8v3.1h-3.1"/></svg>';
const ICON_PLAY_ALL = '<svg class="ic" viewBox="0 0 20 20"><path d="M7.0 2.0L14.5 6.8L7.0 11.6Z"/><text class="all" x="10" y="18.6" text-anchor="middle">ALL</text></svg>';
const ICON_RELOAD_ALL = '<svg class="ic" viewBox="0 0 20 20"><path d="M14.0 7.2a4.2 4.2 0 1 1-1.1-2.9"/><path d="M13.6 2.2v2.3h-2.3"/><text class="all" x="10" y="18.6" text-anchor="middle">ALL</text></svg>';
function paintReadButtons(){
  const ocrBtn = $('header [data-tip="ocr"]'), pageBtn = $('header [data-tip="reread"]');
  if (!ocrBtn || !pageBtn) return;
  const multi = !!chapter && chapter.labels.length > 1;
  const allDone = multi && chapter.counts.every(c => c != null);
  const pageDone = !!chapter && chapter.counts[index] != null;
  ocrBtn.innerHTML = allDone ? ICON_RELOAD_ALL : ICON_PLAY_ALL;
  ocrBtn.disabled = quiet() || !multi;
  pageBtn.innerHTML = pageDone ? ICON_RELOAD : ICON_PLAY;
  pageBtn.disabled = quiet();
}
const paintDone = () => {
  $$('#pages figure').forEach(f => {
    const i = +f.dataset.i;
    f.classList.toggle('read', batch?.redo ? batch.done.has(i) : chapter?.counts[i] != null);
  });
  paintReadButtons();
};
// a new page: the scan starts again from its top
function restartScan(){const s = $('#scan'); s.style.animation = 'none'; void s.offsetWidth; s.style.animation = ''}
function togglePause(){
  if (!batch) return;
  batch.paused = !batch.paused;
  api.pause_batch(batch.paused); lock();
  $('#pause .i').textContent = batch.paused ? '' : '';
  if (batch.paused) $('#ptext').textContent = t().paused;
  else if (batch.latest !== null) showPage(batch.latest, true);
}
$('#runcard').addEventListener('click', e => {const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.run === 'pause') togglePause();
  else if (b.dataset.run === 'stop') api.stop_batch();
  else if (b.dataset.run === 'stop-single' && singleRun){singleRun.stopped = true; paintSingle()}});

// ------------------------------------------------------------ messages from Python
const app = {busy: () => !!(batch || singleRun), on(event, data){
  if (event === 'dropping') return progress(t().dropping(data.done, data.total));
  if (event === 'drop-failed') return tell(t().error, data);
  if (event === 'model'){model = data; paintStatus()}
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
    if (batch){batch.finished++; batch.done.add(data.index); batch.latest = data.index; paintRun(); paintDone()}
    // the view stays on the page just read until the next one is ready; never pull text from under typing
    if (list.contains(document.activeElement)) return;
    if (data.index === index){lines = data.lines; unread = false; current = -1; paint()}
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
const LOCKED = ['open', 'openImages', 'prev', 'next', 'pages', 'ocr', 'reread', 'reset', 'region', 'askAI', 'undo', 'redo', 'editLine', 'up', 'down', 'remove', 'add'];
function lock(){
  const on = quiet(), single = !!singleRun, picksMode = singleRun?.kind === 'picks';
  body.classList.toggle('locked', on);
  body.classList.toggle('reading', on);
  body.classList.toggle('reading-single', single);
  body.classList.toggle('reading-picks', picksMode);
  $('#sleeper').classList.toggle('spinning', single);
  LOCKED.forEach(name => $$(`header [data-tip="${name}"]`).forEach(b => b.disabled = on));
  $('#pager').classList.toggle('off', on);
  if (on) marking(false);
  $('#picks').hidden = !picks.length || single;
  $('#progress').hidden = !batch || on;
  paintRun(); paintSingle(); paintDone();
  if (!on){const arc = $('#sleeper .arc'); if (arc) arc.style.strokeDasharray = `0 ${RING}`}
}
const opener = method => async () => {const opened = await api[method](); if (opened) openChapter(opened)};
const flip = (button, fn) => {const on = button.getAttribute('aria-pressed') !== 'true'; button.setAttribute('aria-pressed', on); fn(on)};
const setTheme = name => {document.documentElement.dataset.theme = name; api.set_setting('theme', name)};
const setLang = name => {lang = name; words(); api.set_setting('lang', name)};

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
  ['gFile', 'save', 'Ctrl+S', () => save()],
  ['gFile', 'saveAs', 'Ctrl+Shift+S', () => save(true)],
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
  ['gRead', 'ocr', 'F5', readChapter],
  ['gRead', 'reread', 'F6', reread],
  ['gRead', 'region', 'M', () => marking(!body.classList.contains('marking'))],
  ['gRead', 'askAI', 'F7', askAI],
  ['gEdit', 'undo', 'Ctrl+Z', undo],
  ['gEdit', 'redo', 'Ctrl+Y', redo],
  ['gEdit', 'editLine', 'Enter', () => {if (current >= 0 && lines[current]) edit(current)}],
  ['gEdit', 'up', 'Ctrl+ArrowUp', () => moveLine(-1)],
  ['gEdit', 'down', 'Ctrl+ArrowDown', () => moveLine(1)],
  ['gEdit', 'remove', 'Ctrl+Delete', () => removeLine()],
  ['gEdit', 'add', 'Ctrl+Enter', addLine],
  ['gEdit', 'reset', '', resetPage],
];
// developer view: every box the detector proposes, with its confidence
function toggleSeen(){
  if (!prefs.dev || !chapter) return;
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
  if ($('#ask').open || $('#settings').open || $('#grid').open || $('#about').open || e.isComposing) return;
  const combo = comboOf(e); if (!combo) return;
  if (combo === 'Escape'){
    if (e.target.isContentEditable){e.preventDefault(); return discardEdit(e.target)}
    select(-1); return dropPicks();
  }
  const typing = e.target.isContentEditable || !!e.target.closest?.('input, textarea, select'), home = body.classList.contains('home');
  if (combo === 'Space' && picks.length && !typing){e.preventDefault(); return readPicks()}
  if (typing && !e.ctrlKey && !e.altKey && !/^F\d+$/.test(combo)) return;           // that is text being typed
  if (!typing && !home && !quiet()){
    if (!$('#pages').contains(e.target) && (combo === 'ArrowUp' || combo === 'ArrowDown' || combo === 'Shift+ArrowUp' || combo === 'Shift+ArrowDown') && lines.length){
      e.preventDefault(); return stepSelect(e.key === 'ArrowUp' ? -1 : 1, e.shiftKey);
    }
  }
  if (combo === 'Ctrl+Shift+Z'){e.preventDefault(); return redo()}
  const action = ACTIONS.find(a => keyOf(a[1]) === combo);
  if (!action || (home && !action[4])) return;
  e.preventDefault();
  if (!(quiet() && LOCKED.includes(action[1]))) action[3]();
});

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
      howStep(2, 'Đọc', `${kbd('ocr')} đọc cả chương, ${kbd('reread')} đọc lại trang đang xem.`, 'Lần đầu mở, app mất vài giây để nạp model.') +
      howStep(3, 'Soát từng trang', `Mỗi khung chữ trên trang là một dòng, đúng thứ tự đọc. Bấm vào khung để chọn, bấm đúp (hoặc nhấn ${kbd('editLine')}) để sửa; ${caps('Enter')} lưu và quay lại chế độ chọn, ${caps('Esc')} huỷ thay đổi đang gõ.`, 'Cách đọc furigana viết là <code>漢字《かんじ》</code>.') +
      howStep(4, 'Lưu', `${kbd('save')} ghi file <code>tên-thư-mục.txt</code> vào thư mục chương (chữ thuần hoặc kèm furigana).`),
    edit: () => `<h2>Chỉnh sửa</h2><p class="lead">Mỗi dòng ứng với một khung chữ; sửa trực tiếp trong danh sách bên phải.</p>` +
      howStep(1, 'Tách và gộp câu', `${caps('Shift', 'Enter')} tách câu tại con trỏ. ${caps('Backspace')} ở đầu dòng gộp dòng đó với dòng trên.`) +
      howStep(2, 'Đổi thứ tự và xoá', `${caps('↑')} ${caps('↓')} chuyển giữa các dòng (${caps('Shift')}+bấm hoặc ${caps('Shift')}+${caps('↑')} ${caps('↓')} để chọn nhiều dòng), ${kbd('editLine')} để sửa, ${kbd('up')} ${kbd('down')} dời dòng; kéo cột số cũng được. ${kbd('remove')} xoá, ${kbd('undo')} / ${kbd('redo')} hoàn tác.`) +
      howStep(3, 'Furigana', `${kbd('furi')} bật hoặc tắt hiển thị. Khi một cách đọc ứng với nhiều chữ liền nhau, dùng <code>｜今世《こんせ》</code> để đánh dấu chỗ bắt đầu.`) +
      howStep(4, 'Đọc thêm chỗ bị sót', `Giữ ${caps('Shift')} và kéo chuột quanh chữ (khoanh nhiều chỗ được), rồi ${caps('Space')} để đọc. ${caps('Esc')} bỏ các khung đang chờ.`),
    keys: () => `<h2>Phím tắt hay dùng</h2><p class="lead">Đây là phím hiện tại của bạn; đổi trong Cài đặt, mục Phím tắt.</p><div class="keys2">` +
      [['Phóng to / thu nhỏ', 'lăn chuột'], ['Di chuyển trang', 'kéo chuột'], ['Vừa khung', kbd('fit')], ['Hiện / ẩn khung', kbd('boxes')],
       ['Lưới trang', kbd('pages')], ['Trang trước / sau', kbd('prev') + ' ' + kbd('next')], ['Đổi sáng / tối', kbd('theme')], ['Toàn màn hình', kbd('full')],
       ['Lưu', kbd('save')], ['Lưu thành…', kbd('saveAs')], ['Cài đặt', kbd('settings')], ['Cỡ chữ (trên danh sách)', caps('Ctrl', 'lăn chuột')]]
      .map(([l, k]) => `<div><span>${l}</span><b>${k}</b></div>`).join('') + '</div>',
  },
  en: {
    start: () => `<h2>Quick start</h2><p class="lead">Read a chapter of Japanese manga, furigana included, on your own computer.</p>` +
      howStep(1, 'Open a chapter', `Press ${kbd('open')} or drag a folder (or images) into the window.`) +
      howStep(2, 'Read', `${kbd('ocr')} reads the whole chapter, ${kbd('reread')} reads the page you are viewing again.`, 'On first launch the app needs a few seconds to load its models.') +
      howStep(3, 'Check each page', `Each text box on the page is one row, in reading order. Click a box to select it, double-click (or press ${kbd('editLine')}) to edit; ${caps('Enter')} saves and returns to selection, ${caps('Esc')} discards unsaved typing.`, 'Furigana is written <code>漢字《かんじ》</code>.') +
      howStep(4, 'Save', `${kbd('save')} writes <code>folder-name.txt</code> into the chapter folder (plain text or with furigana).`),
    edit: () => `<h2>Editing</h2><p class="lead">One row per text box; edit directly in the list on the right.</p>` +
      howStep(1, 'Split and join', `${caps('Shift', 'Enter')} splits at the cursor. ${caps('Backspace')} at the start of a row joins it to the row above.`) +
      howStep(2, 'Reorder and delete', `${caps('↑')} ${caps('↓')} move between rows (${caps('Shift')}+click or ${caps('Shift')}+${caps('↑')} ${caps('↓')} selects a range), ${kbd('editLine')} edits, ${kbd('up')} ${kbd('down')} move rows; dragging the number column works too. ${kbd('remove')} deletes, ${kbd('undo')} / ${kbd('redo')} undo and redo.`) +
      howStep(3, 'Furigana', `${kbd('furi')} shows or hides it. When one reading belongs to several consecutive characters, use <code>｜今世《こんせ》</code> to mark where the base text starts.`) +
      howStep(4, 'Read what was missed', `Hold ${caps('Shift')} and drag around the text (as many areas as you like), then press ${caps('Space')} to read. ${caps('Esc')} clears the pending boxes.`),
    keys: () => `<h2>Everyday keys</h2><p class="lead">These are your current keys; change them in Settings, under Keyboard shortcuts.</p><div class="keys2">` +
      [['Zoom', 'mouse wheel'], ['Move the page', 'drag'], ['Fit to window', kbd('fit')], ['Show / hide boxes', kbd('boxes')],
       ['Page grid', kbd('pages')], ['Previous / next page', kbd('prev') + ' ' + kbd('next')], ['Light / dark', kbd('theme')], ['Full screen', kbd('full')],
       ['Save', kbd('save')], ['Save as…', kbd('saveAs')], ['Settings', kbd('settings')], ['Text size (over the list)', caps('Ctrl', 'wheel')]]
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
           sound: prefs.sound, one_click_edit: prefs.one_click_edit, shift_mark: prefs.shift_mark, sfx_read: prefs.sfx_read, sfx_export: prefs.sfx_export, note_export: prefs.note_export, keys: {...keymap}, detect: found, seeAll: !!prefs.seeAll, textsize: prefs.textsize, touched: false};
  category = first || 'general'; paintSettings(); $('#settings').showModal();
  $('#settings .cats [aria-selected=true]').focus();     // not the first button, which would look picked too
}
const option = (label, control, note) => `<div class="opt"><span>${label}${note ? `<small>${note}</small>` : ''}</span>${control}<span></span></div>`;
const dropdown = (name, value, choices) => `<select data-set="${name}">${choices.map(([v, label]) => `<option value="${v}" ${String(value) === String(v) ? 'selected' : ''}>${label}</option>`).join('')}</select>`;
const check = (name, value) => `<input type="checkbox" data-set="${name}" ${value ? 'checked' : ''}>`;
const number = (name, value) => `<input type="number" step="any" data-det="${name}" value="${value}">`;
function paintSettings(){
  const w = t(), d = draft.detect;
  $('#settings .cats').innerHTML = `<h3>${w.settings}</h3>` + ['general', 'detect', 'shortcuts'].filter(c => c !== 'detect' || prefs.dev)
    .map(c => `<button data-cat="${c}" aria-selected="${c === category}">${w[c]}</button>`).join('');
  $('#settings [data-act=cancel]').textContent = w.cancel; $('#settings [data-act=ok]').textContent = w.apply;
  const pane = $('#settings .pane');
  if (category === 'general') pane.innerHTML =
    option(w.language, dropdown('lang', draft.lang, [['vi', 'Tiếng Việt'], ['en', 'English']])) +
    option(w.themeName, dropdown('theme', draft.theme, [['dark', w.dark], ['light', w.light]])) +
    option(w.textSize, dropdown('textsize', draft.textsize, SIZES.map(s => [s, s + ' px'])), w.textNote) +
    option(w.shiftMark, dropdown('shift_mark', draft.shift_mark, [['drag', w.shiftDrag], ['hover', w.shiftHover]]), w.shiftNote) +
    option(w.exportDefault, dropdown('furigana_export', draft.furigana_export, [[true, w.withFuri], [false, w.plain]])) +
    option(w.furiRead, check('furigana_read', draft.furigana_read), w.furiNote) +
    option(w.sfxRead, check('sfx_read', draft.sfx_read), w.sfxNote) +
    option(w.sfxExport, check('sfx_export', draft.sfx_export)) +
    option(w.noteExport, check('note_export', draft.note_export)) +
    option(w.sound, check('sound', draft.sound)) +
    // the app window always edits on one click: the choice only means something in the browser
    (inBrowser() ? option(w.oneClick, check('one_click_edit', draft.one_click_edit), w.oneClickNote) : '');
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
    if ((name === 'seeBoxes' || name === 'askAI') && !prefs.dev) continue;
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
  else if (b.dataset.act === 'cancel') $('#settings').close();
  else if (b.dataset.act === 'ok') applySettings();
});
$('#settings').addEventListener('change', async e => {
  const el = e.target;
  if (el.dataset.set){
    const name = el.dataset.set, value = el.type === 'checkbox' ? el.checked : el.value;
    draft[name] = name === 'furigana_export' ? value === 'true' : value;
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
  prefs.furigana_read = draft.furigana_read; api.set_setting('furigana_read', draft.furigana_read);
  prefs.sound = draft.sound; api.set_setting('sound', draft.sound);
  if (prefs.one_click_edit !== draft.one_click_edit){prefs.one_click_edit = draft.one_click_edit; api.set_setting('one_click_edit', draft.one_click_edit); if (chapter) paint()}
  prefs.shift_mark = draft.shift_mark === 'hover' ? 'hover' : 'drag'; api.set_setting('shift_mark', prefs.shift_mark);
  setTextSize(draft.textsize); api.set_setting('textsize', prefs.textsize);
  for (const name of ['sfx_read', 'sfx_export', 'note_export']){prefs[name] = draft[name]; api.set_setting(name, draft[name])}
  furiExport = draft.furigana_export; api.set_setting('furigana_export', furiExport);
  const d = draft.detect;
  if (draft.touched && d.conf >= 0 && d.conf < 1 && d.iou > 0 && d.iou <= 1 && d.imgsz >= 320 && d.imgsz <= 2560 && d.imgsz % 32 === 0)
    api.set_setting('detect', d);
  prefs.seeAll = draft.seeAll; seen = null;
  $('[data-tip="seeBoxes"]').setAttribute('aria-pressed', !!prefs.seeAll);
  if (chapter){paintBoxes(); if (prefs.seeAll) lookAtAll()}
  fade(() => {setTheme(draft.theme); setLang(draft.lang)});
}

press('#gohome', goHome);
press('#webmode', () => api.open_in_browser());
press('#picks .read', readPicks);
press('#picks .drop', dropPicks);
press('#openFolder', opener('open_folder'));
press('#drop', () => {if (inBrowser()) opener('open_folder')()});
press('#openImages', opener('open_images'));
press('#navbtn', turnNav);
for (const name of ['open', 'save', 'ocr', 'reread', 'reset', 'region', 'prev', 'next', 'settings', 'seeBoxes', 'askAI'])
  press(`[data-tip="${name}"]`, () => ACTIONS.find(a => a[1] === name)[3]());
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
press('#pause', togglePause);
press('#stop', () => api.stop_batch());
press('#keys', () => openSettings());
press('#guide', openGuide);
press('#model', () => {if (model.state === 'error') tell(t().error, model.detail).then(() => api.load_models())});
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
  tip.textContent = helpFor(el.dataset.tip); const r = el.getBoundingClientRect();
  tip.style.left = Math.max(4, Math.min(innerWidth - tip.offsetWidth - 4, r.left + r.width/2 - tip.offsetWidth/2)) + 'px';
  const below = r.bottom + 6;
  tip.style.top = (below + 30 > innerHeight || r.height > 200 ? Math.min(r.top + 40, r.bottom - 36) : below) + 'px';
  tip.classList.add('on');
}
function offer(el){
  if (el === over) return;
  const warm = tip.classList.contains('on') || Date.now() - shownAt < 300; hide(); over = el;
  if (el) wait = setTimeout(() => show(el), warm ? 0 : 500);
}
addEventListener('pointerover', e => offer(e.target.closest('[data-tip]')));
addEventListener('pointerdown', hide);
document.documentElement.onpointerleave = hide;

// ------------------------------------------------------------ start
async function start(){
  api = window.pywebview.api;
  const boot = await api.boot(), s = boot.settings;
  lang = s.lang === 'en' ? 'en' : 'vi'; furiExport = s.furigana_export; recent = boot.recent; model = boot.model;
  document.documentElement.dataset.theme = s.theme === 'light' ? 'light' : 'dark';
  body.style.setProperty('--navw', s.navw + 'px'); body.style.setProperty('--right', s.right + 'px');
  body.classList.toggle('nonav', s.nonav);
  keymap = s.keys || {}; prefs = {furigana_read: s.furigana_read, sound: s.sound, one_click_edit: s.one_click_edit, update_check: s.update_check, update_skipped: s.update_skipped, shift_mark: s.shift_mark === 'hover' ? 'hover' : 'drag', sfx_read: s.sfx_read, sfx_export: s.sfx_export, note_export: s.note_export, notes_all: s.notes_all, sfx_open: s.sfx_open, dev: !!boot.dev, seeAll: false};
  setTextSize(s.textsize);
  showNotes(!!s.notes_all);
  $('[data-tip="seeBoxes"]').hidden = $('[data-tip="askAI"]').hidden = !prefs.dev;
  words();
  if (model.state !== 'ready') api.load_models();
  api.app_info().then(info => {appVersion = info.version; paintVersion(); if (prefs.update_check) lookForUpdate(false)});
}
window.addEventListener('pywebviewready', start);
