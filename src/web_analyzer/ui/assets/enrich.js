// AI補完の画面。1つの輪が1つの列で、輪の長さは全行に対する割合。common.js に続けて読み込む。
// 受け取るデータは enrich.py と main.py を参照。名前は description_enricher.py にそろえている。
const COLUMNS = [
  { name: '用途', col: 'K列', act: 'を補完する', opt: 'fill_purpose', rows: 'purpose_rows', target: 'target_rows', ok: 'summarized', force: true },
  { name: '構成', col: 'H列', act: 'を補完する', opt: 'fill_structure', rows: 'structure_rows', target: 'structure_target_rows', ok: 'structure_filled', force: true },
  { name: 'ページ数', col: 'I列', act: 'を再計測する', opt: 'recount_pages', rows: 'pages_rows', target: 'pages_target_rows', ok: 'pages_confirmed' },
  { name: '問合せ項目', col: 'L列', act: 'を補完する', opt: 'fill_contact', rows: 'contact_rows', target: 'contact_target_rows', ok: 'contact_filled' },
];
const WORDS = { nokey: 'キー未設定', failed: 'エラー', interrupted: '中断' };
const wanted = ({ counts, options }, c) => (options.force_all && c.force ? counts.eligible_rows : counts[c.rows]);

function createEnrich(root, onOption) {
  const $ = (s) => root.querySelector(s), $$ = (s) => [...root.querySelectorAll(s)];
  const R4 = (i) => 268 - i * 42, dash = (r, from, len) => `0 ${from.toFixed(1)} ${len.toFixed(1)} ${(r * SPAN + 9).toFixed(1)}`;
  let back = '<g>';
  for (let i = 0; i < COLUMNS.length; i++) back += `<circle class="blank" cx="${CX}" cy="${CY}" r="${R4(i) + 14}"/><circle class="blank" cx="${CX}" cy="${CY}" r="${R4(i) - 14}"/>`;
  for (let i = 0; i < 24; i++) back += `<path class="blank tick" d="M${at(OUTER - 8, i * Math.PI / 12)}L${at(OUTER + (i % 6 ? -2 : 4), i * Math.PI / 12)}"/>`;
  back += `</g><g class="meter"><path class="progtrack" d="${arc(OUTER)}"/><path class="prog" d="${arc(OUTER)}" stroke-dasharray="${dash(OUTER, 0, 0)}"/></g>`;
  $('.rings').innerHTML = back + COLUMNS.map((c, i) => {
    const r = R4(i), y = CY - r;
    return `<g class="col ring"><path class="track" d="${arc(r)}"/><path class="goal" d="${arc(r)}"/><path class="ok" d="${arc(r)}"/><path class="miss" d="${arc(r)}"/>`
      + `<g class="label"><text class="cnt n" x="${CX - 16}" y="${y + 9}" text-anchor="end"></text><text class="name" x="${CX - 92}" y="${y + 1}" text-anchor="end">${c.name}</text><text class="colm" x="${CX - 92}" y="${y + 17}" text-anchor="end">${c.col}</text></g></g>`;
  }).join('');
  $('.opts').innerHTML = COLUMNS.map((c) => `<label><input type="checkbox" name="${c.opt}" checked><span>${c.name}${c.act}<small>${c.col}</small></span><b></b></label>`).join('')
    + '<label class="all"><input type="checkbox" name="force_all"><span>用途と構成は、全行をやり直す</span></label>';
  $('.opts').addEventListener('change', (e) => onOption(e.target.name, e.target.checked));
  $('.table tbody').innerHTML = COLUMNS.map((c) => `<tr><th scope="row">${c.name}</th><td class="t"></td><td class="o"></td><td class="m"></td></tr>`).join('');
  const cols = $$('.col'), optEls = $$('.opts label'), trs = $$('.table tbody tr');

  return function render(data) {
    const { mode, counts, options, job, result } = data;
    root.dataset.mode = mode;
    $$('[data-for]').forEach((el) => { el.hidden = el.dataset.for !== mode; });
    const big = $('.hub b'), small = $('.hub span'), word = WORDS[mode];
    big.classList.toggle('word', Boolean(word));
    big.textContent = word || '';
    small.textContent = '';
    if (mode === 'failed') $('.e-error').textContent = job.error;
    if (word || mode === 'idle') { $('.rings').setAttribute('aria-label', '補完する列の輪。ファイルを入れる前なので空です'); return; }

    const total = counts.total_rows, finished = mode === 'done';
    COLUMNS.forEach((c, i) => {
      const r = R4(i), len = r * SPAN, on = options[c.opt];
      const goal = finished ? result[c.target] : wanted(data, c), ok = finished ? result[c.ok] : 0;
      const w = (n) => (n ? Math.max(3, len * share(n, total)) : 0);
      cols[i].classList.toggle('off', finished ? !goal : !on);
      cols[i].querySelector('.goal').setAttribute('stroke-dasharray', dash(r, 0, mode === 'ready' || on ? w(goal) : 0));
      cols[i].querySelector('.ok').setAttribute('stroke-dasharray', dash(r, 0, w(ok)));
      cols[i].querySelector('.miss').setAttribute('stroke-dasharray', dash(r, w(ok), w(goal - ok)));
      cols[i].querySelector('.cnt').textContent = fmt(goal);
      optEls[i].querySelector('input').checked = on;
      optEls[i].querySelector('b').innerHTML = `${fmt(wanted(data, c))}<i>件</i>`;
      if (finished) {
        trs[i].hidden = !goal;
        [goal, ok, goal - ok].forEach((n, k) => { trs[i].children[k + 1].textContent = fmt(n); });
      }
    });
    $('.opts [name="force_all"]').checked = options.force_all;
    $('.rings').setAttribute('aria-label', COLUMNS.map((c) => `${c.name} ${finished ? `対象${result[c.target]}件、補完${result[c.ok]}件` : `対象${wanted(data, c)}件`}`).join('、'));

    if (mode === 'ready') {
      big.textContent = fmt(total);
      small.textContent = '対象ドメイン';
      $('.picked .fname').textContent = data.file;
      const none = !COLUMNS.some((c) => options[c.opt]);
      $('.run').hidden = none;
      say($('[data-for="ready"] .note'), none ? '補完する列を1つ以上チェックしてください。' : data.note, none || data.bad);
    }
    if (mode === 'live') {
      big.textContent = `${Math.floor(share(job.done, job.total) * 100)}%`;
      small.textContent = '進捗率';
      $('.prog').setAttribute('stroke-dasharray', dash(OUTER, 0, OUTER * SPAN * share(job.done, job.total)));
      $('.e-done').textContent = fmt(job.done);
      $('.e-total').textContent = `/ ${fmt(job.total)}件`;
      $('.e-pct').textContent = `補完対象数 ${fmt(job.total)}件　補完完了 ${fmt(job.done)}件`;
    }
    if (finished) {
      big.textContent = fmt(result.total_rows);
      small.textContent = '全行数';
      const any = COLUMNS.some((c) => result[c.target]);
      const miss = COLUMNS.reduce((n, c) => n + result[c.target] - result[c.ok], 0);
      $('.e-all').textContent = result.pages_target_rows ? `ページ数の再計測で、判定を${fmt(result.judgement_updated)}件更新しました` : '';
      $('.table').hidden = !any;
      const warn = $('[data-for="done"] .warn');
      warn.hidden = !result.rate_limited;
      warn.textContent = `Geminiの利用上限に達したため、${fmt(result.rate_limited)}件は用途・構成・問合せ項目をAIで判定していません。時間をおいて（1日の上限の場合は翌日以降に）、もう一度かけてください。`;
      $('[data-for="done"] .hint').textContent = !any ? '補完対象はありませんでした。'
        : miss ? 'できなかったセルは、Excelで淡いピンクになっています。出力したファイルにもう一度かけると、残りの行だけが対象になります。'
          : 'すべて補完できました。補完したセルは、Excelで淡い黄色になっています。';
    }
  };
}

function createView(root, first) {
  const $ = (s) => root.querySelector(s);
  const disc = $('.disc'), v = { data: {}, options: null, fileId: null };
  const paint = () => render({ ...v.data, options: v.data.mode === 'ready' ? v.options : v.data.options });
  const render = createEnrich(disc, (name, on) => {
    v.options = { ...v.options, [name]: on };
    paint();
    v.state('options', v.options);  // 機能を切り替えて戻っても、選択が残るようにする
  });
  $('.conds').innerHTML = first.conditions.map(([name, text]) => `<dt>${name}</dt><dd>${text}</dd>`).join('');
  const note = () => $(`[data-for="${v.data.mode}"] .note`);
  v.stop = acceptExcel({ root, disc, input: $('.file'), isOpen: () => ['idle', 'ready'].includes(v.data.mode), say: (text, bad) => say(note(), text, bad), send: (file) => v.send('file', file) });
  $('.run').addEventListener('click', () => v.send('start', v.options));
  $('.e-download').addEventListener('click', () => save(v.data.download));
  root.querySelectorAll('.e-clear').forEach((b) => b.addEventListener('click', () => v.send('reset', true)));
  v.update = (data) => {
    // 選択はこの画面が持ち、別のファイルに変わったときだけ受け取った値に戻す
    if (data.mode === 'ready' && data.fileId !== v.fileId) { v.options = data.options; v.fileId = data.fileId; }
    v.data = data;
    if (data.mode === 'idle') say(note(), data.note, data.bad);
    paint();
  };
  return v;
}

export default (component) => mount(component, createView);
