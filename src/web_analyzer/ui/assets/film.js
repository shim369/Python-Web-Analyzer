// 透視画面。Streamlitの定期更新のたびに呼ばれるので、映すサイトが変わったときだけスキャンを始める。
const SCAN_MS = 3800;
const IDLE_MS = 7000;
const SVG = 'http://www.w3.org/2000/svg';
const views = new WeakMap();
const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};

function drawing(name) {
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('viewBox', '0 0 800 560');
  for (const id of ['page', name]) {
    const use = document.createElementNS(SVG, 'use');
    use.setAttribute('href', `#${id}`);
    svg.append(use);
  }
  return svg;
}

function outlines(boxes) {
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('viewBox', '0 0 100 100');
  svg.setAttribute('preserveAspectRatio', 'none');
  for (const b of boxes) {
    const rect = document.createElementNS(SVG, 'rect');
    rect.setAttribute('class', ['header', 'nav', 'main', 'form', 'footer'].includes(b.kind) ? 'frame' : 'shape');
    for (const [k, v] of [['x', b.x], ['y', b.y], ['width', b.w], ['height', b.h]]) rect.setAttribute(k, v);
    svg.append(rect);
  }
  return svg;
}

// 明るいサイトは白黒を反転し、もともと暗いサイトはそのまま白黒にする
function isBright(img) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 24;
  const g = canvas.getContext('2d');
  g.drawImage(img, 0, 0, 24, 24);
  const px = g.getImageData(0, 0, 24, 24).data;
  let sum = 0;
  for (let i = 0; i < px.length; i += 4) sum += px[i] * 0.3 + px[i + 1] * 0.59 + px[i + 2] * 0.11;
  return sum / (px.length / 4) > 115;
}

function createView(root) {
  const $ = (name) => root.querySelector(`.${name}`);
  const v = { root, $, frame: 0, sceneKey: '', shown: null, data: {}, pick: () => {} };
  $('again').addEventListener('click', () => play(v));
  $('auto').addEventListener('click', () => v.pick('auto'));
  $('list').addEventListener('click', (e) => {
    const item = e.target.closest('.item');
    if (item && !item.disabled) v.pick(item.dataset.id);
  });
  return v;
}

function reset(v) {
  cancelAnimationFrame(v.frame);
  v.$('clip').style.height = '0';
  v.$('beam').style.display = 'none';
  v.$('marks').replaceChildren();
  v.$('stamp').className = 'stamp';
  v.$('flash').className = 'flash';
  v.$('squares').replaceChildren();
  v.$('reasons').replaceChildren();
  v.$('again').classList.remove('on');
}

function setScan(v, p) {
  v.$('clip').style.height = `${p * 100}%`;
  v.$('beam').style.top = `${p * 100}%`;
  v.$('beam').style.display = p > 0 && p < 1 ? 'block' : 'none';
}

function step(v, p, done) {
  const { $, shown: s } = v;
  setScan(v, p);
  const pages = Math.round(s.pages * p);
  $('num').textContent = pages;
  $('num').classList.toggle('over', pages > 10);
  $('unit').textContent = s.pagesOver && p >= 1 ? 'ページ以上' : 'ページ';
  const squares = $('squares');
  while (squares.childElementCount < Math.min(40, pages)) squares.append(el('i', squares.childElementCount > 9 ? 'over' : ''));
  const fact = (name, at, value, over) => {
    const node = $(name);
    node.textContent = p >= at ? value : '―';
    node.className = `${name}${p >= at && over ? ' over' : ''}${value.length > 7 ? ' small' : ''}`;
  };
  fact('ssl', 0.1, s.ssl);
  fact('cms', 0.4, s.cms);
  fact('depth', 0.7, s.depth, s.deep);
  while (done.marks < v.timeline.length && v.timeline[done.marks].at <= p * 100) {
    const m = v.timeline[done.marks++];
    $('marks').append(m.node);
    if (m.reason) addReason(v, m.reason);
  }
}

function addReason(v, text, className) {
  if (v.told.has(text)) return;
  v.told.add(text);
  v.$('reasons').append(el('p', className, text));
  if (!className) v.$('found').textContent = `判定の理由 ${v.$('reasons').childElementCount}件`;
}

function finish(v) {
  const { $, shown: s } = v;
  s.reasons.forEach((r) => addReason(v, r));
  if (!s.reasons.length) $('found').textContent = '×の理由は見つかりませんでした';
  if (s.note) addReason(v, s.note, 'note');
  const stamp = $('stamp');
  stamp.textContent = s.result === '×' ? '' : s.result;
  stamp.setAttribute('role', 'img');
  stamp.setAttribute('aria-label', `判定 ${s.result}`);
  stamp.className = `stamp on${s.result === '×' ? ' ng' : ''}`;
  $('flash').className = 'flash on';
  $('status').textContent = s.state === 'failed' ? '画面を撮影できなかったため、イラストで表示しています' : '判定が出ました';
  $('again').classList.add('on');
}

function play(v) {
  reset(v);
  const { $, shown: s } = v;
  v.told = new Set();
  $('found').textContent = '判定の理由 0件';
  $('status').textContent = '透視しています';
  // 上から順に現れる名札と枠
  v.timeline = [];
  if (s.state === 'ready') {
    const named = new Set();
    for (const b of s.boxes) {
      if (!['header', 'nav', 'main', 'form', 'footer'].includes(b.kind) || named.has(b.kind)) continue;
      named.add(b.kind);
      const node = el('div', 'tag', `<${b.kind}>`);
      node.style.left = `${Math.min(90, b.x + 0.8)}%`;
      // 中の文字に重ならないよう、枠線の上に置く(ヘッダーとナビは下の線、それ以外は上の線)
      const y = b.kind === 'header' || b.kind === 'nav' ? b.y + b.h : b.y;
      node.style.top = `${Math.max(3, Math.min(97, b.kind === 'nav' ? y + 2 : y))}%`;
      v.timeline.push({ at: y, node });
    }
    for (const h of s.hits) {
      const node = el('div', `hit${h.h > 40 ? ' wide' : h.y + h.h > 88 ? ' low' : ''}${h.x < 12 && h.w < 20 ? ' left' : ''}`);
      node.style.cssText = `left:${h.x}%;top:${h.y}%;width:${h.w}%;height:${h.h}%`;
      node.append(el('span', '', h.label));
      v.timeline.push({ at: Math.min(98, h.y + h.h / 2), node, reason: s.reasons.find((r) => r.includes(h.reason)) });
    }
    v.timeline.sort((a, b) => a.at - b.at);
  }
  const done = { marks: 0 };
  if (still()) { step(v, 1, done); finish(v); return; }
  let start = 0;
  const tick = (now) => {
    start ||= now;
    const p = Math.min(1, (now - start) / SCAN_MS);
    step(v, p, done);
    v.frame = p < 1 ? requestAnimationFrame(tick) : 0;
    if (p >= 1) v.frame = requestAnimationFrame(() => finish(v));
  };
  v.frame = requestAnimationFrame(tick);
}

function idle(v) {
  if (v.sceneKey === 'idle') return;
  v.sceneKey = 'idle';
  reset(v);
  v.$('wait').classList.remove('on');
  v.$('surface').replaceChildren(drawing('cafe'));
  v.$('xray').replaceChildren(drawing('cafe'));
  if (still()) { setScan(v, 0.45); return; }
  let start = 0;
  const tick = (now) => {
    start ||= now;
    // 下まで下りて、また上へ戻る
    setScan(v, (1 - Math.cos(((now - start) / IDLE_MS) * Math.PI * 2)) / 2);
    v.frame = requestAnimationFrame(tick);
  };
  v.frame = requestAnimationFrame(tick);
}

async function showSite(v, s) {
  const key = s ? `${s.id}:${s.state}` : 'none';
  if (v.sceneKey === key) return;
  v.sceneKey = key;
  v.shown = s;
  reset(v);
  const { $ } = v;
  $('domain').textContent = s ? s.domain : '';
  $('num').textContent = '0';
  $('num').classList.remove('over');
  for (const name of ['ssl', 'cms', 'depth']) $(name).textContent = '―';
  $('found').textContent = '判定の理由 0件';
  const waiting = !s || s.state === 'capturing';
  $('wait').classList.toggle('on', waiting);
  if (waiting || s.state === 'failed') {
    $('surface').replaceChildren(drawing('office'));
    $('xray').replaceChildren(drawing('office'));
  }
  if (waiting) {
    $('status').textContent = s ? '撮影中' : '調査中';
    $('wait').textContent = s ? 'トップページを撮影しています' : '調査が終わったサイトから、ここに映します';
    return;
  }
  if (s.state === 'ready') {
    const img = new Image();
    img.alt = `${s.domain}のトップページ`;
    img.src = s.image;
    await img.decode().catch(() => {});
    if (v.sceneKey !== key) return;
    const xray = img.cloneNode();
    xray.alt = '';
    if (isBright(img)) xray.className = 'invert';
    $('surface').replaceChildren(img);
    $('xray').replaceChildren(xray, outlines(s.boxes));
  }
  play(v);
}

function showFilms(v, d) {
  const { $ } = v;
  $('done').textContent = `解析完了 ${d.done} / ${d.total}件`;
  $('pct').textContent = `進捗率 ${d.total ? Math.floor((d.done / d.total) * 100) : 0}%`;
  $('split').textContent = `× ${d.ng}件　要確認 ${d.done - d.ng}件`;
  const list = $('list');
  d.films.forEach((f, i) => {
    let item = list.children[i];
    const now = d.shown && d.shown.id === f.id;
    const key = [f.id, f.state, f.result, now, f.thumb.length].join('|');
    if (item && item.dataset.key === key) return;
    if (!item) { item = el('button'); item.type = 'button'; list.append(item); }
    item.dataset.key = key;
    item.dataset.id = f.id;
    item.disabled = f.state !== 'done';
    item.className = `item${f.state === 'wait' ? ' wait-item' : f.state === 'active' ? ' active' : ''}${now ? ' now' : ''}`;
    item.setAttribute('aria-label', `${f.domain} ${f.state === 'done' ? f.result : f.state === 'active' ? '調査中' : '待機'}`);
    const pic = el('span', 'pic');
    if (f.thumb) { const img = new Image(); img.alt = ''; img.src = f.thumb; pic.append(img); }
    if (f.state === 'done') pic.append(el('b', f.result === '×' ? 'ng' : '', f.result));
    item.replaceChildren(pic, el('span', 'name', f.domain));
  });
  while (list.childElementCount > d.films.length) list.lastElementChild.remove();
}

export default function ({ data, parentElement, setTriggerValue }) {
  const root = parentElement.querySelector('.film');
  let v = views.get(root);
  if (!v) { v = createView(root); views.set(root, v); }
  v.pick = (id) => setTriggerValue('pick', id);
  root.dataset.mode = data.mode;
  if (data.mode === 'idle') {
    idle(v);
  } else {
    v.$('auto').classList.toggle('on', Boolean(data.picked));
    showFilms(v, data);
    showSite(v, data.shown);
  }
  // この後始末は画面から外れるときだけでなく更新のたびにも呼ばれるため、
  // 実際に外れたことを確かめてから止める(更新のたびに止めるとスキャンが途中で固まる)
  return () => setTimeout(() => { if (!root.isConnected) cancelAnimationFrame(v.frame); }, 0);
}
