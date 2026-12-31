// サイト調査の画面。common.js に続けて読み込む。
// 受け取るデータは disc.py の summarize() と main.py を参照。
const PITCH = 10.6, GAP = 5;
const rowY = (i) => CY - OUTER + 5 + i * 16.9;
const STATUS = { live: '調査中', stopped: '中断' };
const percent = (n, total) => { const p = share(n, total) * 100; return p > 0 && p < 1 ? '1%未満' : `${Math.round(p)}%`; };

function createDisc(root, criteria) {
  const ITEMS = criteria.flatMap(({ items }, g) => items.map(({ name }) => ({ name, g })));
  const radius = (i) => OUTER - 4 - i * PITCH - ITEMS[i].g * GAP;
  const $ = (s) => root.querySelector(s);
  const svg = $('.rings');
  let back = '';
  for (let i = 0; i < ITEMS.length; i++) back += `<circle class="blank" cx="${CX}" cy="${CY}" r="${radius(i)}"/>`;
  for (let i = 0; i < 24; i++) back += `<path class="blank tick" d="M${at(OUTER + 5, i * Math.PI / 12)}L${at(OUTER + (i % 6 ? 11 : 17), i * Math.PI / 12)}"/>`;
  back += '<g class="meter">';
  for (const q of [0, .25, .5, .75, 1]) back += `<path class="axis" d="M${at(100, q * SPAN)}L${at(OUTER + 8, q * SPAN)}"/>`;
  back += `<text class="scale" x="${CX + 293}" y="${CY - 124}">25%</text><text class="scale" x="${CX + 222}" y="${CY + 238}">50%</text><text class="scale" x="${CX - 150}" y="${CY + 296}">75%</text><text class="scale" x="4" y="${CY - 6}">100%</text></g>`;
  const rings = ITEMS.map(({ name, g }, i) => {
    const r = radius(i), y = rowY(i), edge = CX - 116;
    return `<g class="ring g${g}" data-i="${i}"><path class="track" d="${arc(r)}"/><path class="fill" d="${arc(r)}" stroke-dasharray="0 ${(r * SPAN + 9).toFixed(1)}"/>`
      + `<path class="hitarea" d="${arc(r)}"/><path class="lead" d="M${edge + 6} ${y}H${edge + 14}L${CX - 12} ${(CY - r).toFixed(1)}H${CX - 3}"/>`
      + `<g class="label"><rect class="labelarea" x="${edge - 156}" y="${y - 8.4}" width="164" height="16.8"/><text class="name" x="${edge - 46}" y="${y + 5}" text-anchor="end">${name}</text><text class="cnt n" x="${edge}" y="${y + 5.2}" text-anchor="end">0</text></g></g>`;
  }).join('');
  svg.innerHTML = back + rings;
  $('.groups').innerHTML = criteria.map(({ name }, g) => `<li class="g${g}"><span>${name}</span><small></small><b></b></li>`).join('');
  $('.items').innerHTML = ITEMS.map(({ name, g }) => `<li class="g${g}"><span>${name}</span><i></i><b></b></li>`).join('');

  const fills = [...svg.querySelectorAll('.fill')], cnts = [...svg.querySelectorAll('.cnt')], ringEls = [...svg.querySelectorAll('.ring')];
  const groupEls = [...root.querySelectorAll('.groups li')], itemEls = [...root.querySelectorAll('.items li')];
  let data = null, focus = -1;

  function hub() {
    const [big, small] = [$('.hub b'), $('.hub span')];
    if (focus >= 0) { big.textContent = fmt(data.counts[focus]); small.textContent = `${ITEMS[focus].name} ${percent(data.counts[focus], data.done)}`; }
    else if (data.mode !== 'done') { big.textContent = `${Math.floor(share(data.done, data.total) * 100)}%`; small.textContent = STATUS[data.mode]; }
    else { big.textContent = fmt(data.total); small.textContent = 'サイト'; }
  }
  function setFocus(i) {
    if (i === focus || !data || data.mode === 'idle') return;
    focus = i;
    svg.classList.toggle('focus', i >= 0);
    ringEls.forEach((el, k) => el.classList.toggle('on', k === i));
    hub();
  }
  const pick = (e) => { const el = e.target.closest('.ring'); setFocus(el ? Number(el.dataset.i) : -1); };
  svg.addEventListener('pointerover', pick);
  svg.addEventListener('click', pick);
  svg.addEventListener('pointerleave', () => setFocus(-1));

  return function render(next) {
    if (focus >= 0 && next.mode !== data.mode) setFocus(-1);
    data = next;
    root.dataset.mode = data.mode;
    $('.when-idle').hidden = data.mode !== 'idle';
    $('.when-run').hidden = data.mode === 'idle';
    $('.when-end').hidden = data.mode === 'live';
    $('.download').hidden = data.mode !== 'done';
    $('.clear').textContent = data.mode === 'done' ? '結果表示をクリア' : '画面をクリア';
    if (data.mode === 'idle') { svg.setAttribute('aria-label', '判定項目の輪。調査前なので空です'); return; }
    // 割合の分母は、調査中は全件(輪が伸びていく)、完了後も全件で同じ
    data.counts.forEach((n, i) => {
      const len = radius(i) * SPAN, w = share(n, data.total);
      fills[i].setAttribute('stroke-dasharray', `${(n ? Math.max(3, len * w) : 0).toFixed(1)} ${(len + 9).toFixed(1)}`);
      cnts[i].textContent = fmt(n);
      itemEls[i].querySelector('b').textContent = fmt(n);
      itemEls[i].querySelector('i').style.setProperty('--w', `${(w * 100).toFixed(1)}%`);
    });
    data.groups.forEach((n, g) => {
      groupEls[g].querySelector('small').textContent = `${fmt(n)}件`;
      groupEls[g].querySelector('b').textContent = percent(n, data.done);
    });
    $('.status').textContent = data.mode === 'done' ? 'すべてのドメインの解析が完了しました' : STATUS[data.mode];
    $('.done').textContent = `解析完了 ${fmt(data.done)} / ${fmt(data.total)}件`;
    $('.pct').textContent = `進捗率 ${data.total ? Math.floor(data.done / data.total * 100) : 0}%`;
    $('.ng-n').textContent = fmt(data.ng);
    $('.ng').classList.toggle('long', data.ng >= 1000);
    $('.ng').setAttribute('aria-label', `× ${fmt(data.ng)}件`);
    $('.chk b').textContent = fmt(data.done - data.ng);
    svg.setAttribute('aria-label', `${fmt(data.total)}サイト中、項目ごとの該当数。${ITEMS.map((it, i) => `${it.name} ${data.counts[i]}件`).join('、')}`);
    hub();
  };
}

function createView(root, { criteria }) {
  const $ = (s) => root.querySelector(s);
  const disc = $('.disc'), render = createDisc(disc, criteria), startNote = $('.when-idle .note');
  const v = { data: {}, asked: 0 };
  $('.criteria b').textContent = `判定基準（${criteria.reduce((n, g) => n + g.items.length, 0)}項目）`;
  $('.criteria div').innerHTML = criteria.map(({ name, items }, i) => `<section class="g${i}"><h3>${name}</h3><ul>${items.map(({ full }) => `<li>${full}</li>`).join('')}</ul></section>`).join('');
  v.stop = acceptExcel({ root, disc, input: $('.file'), isOpen: () => v.data.mode === 'idle', say: (text, bad) => say(startNote, text, bad), send: (file) => { $('.fname').textContent = file.name; v.send('file', file); } });
  $('.start').addEventListener('click', () => v.send('start', true));
  $('.clear').addEventListener('click', () => v.send('reset', true));
  $('.download').addEventListener('click', () => save(v.data.file));
  v.update = (data) => {
    v.data = data;
    render(data);
    $('.fname').textContent = data.fileName || 'ファイルを選択';
    say(startNote, data.note, data.bad);
    say($('.when-end .note'), data.note, data.bad);
    // 担当者名が空のまま開始されたら、入力欄(Streamlit側の部品)へ移す
    if (data.asked && data.asked !== v.asked) document.querySelector('.st-key-operator_name input')?.focus();
    v.asked = data.asked;
  };
  return v;
}

export default (component) => mount(component, createView);
