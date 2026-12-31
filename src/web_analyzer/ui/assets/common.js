// サイト調査とAI補完の画面で共通の部品。円は270度ぶんが100%。
const CX = 330, CY = 322, OUTER = 300, SPAN = Math.PI * 1.5;  // 270度ぶんが100%
const at = (r, a) => `${(CX + r * Math.sin(a)).toFixed(1)} ${(CY - r * Math.cos(a)).toFixed(1)}`;
const arc = (r) => `M${at(r, 0)}A${r} ${r} 0 1 1 ${at(r, SPAN)}`;
const fmt = (n) => n.toLocaleString('ja-JP');
const share = (n, total) => (total ? n / total : 0);
const say = (el, text, bad) => { el.textContent = text || ''; el.classList.toggle('bad', Boolean(bad)); };

function readBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(',') + 1));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

function save({ name, body }) {
  const bytes = Uint8Array.from(atob(body), (ch) => ch.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

// ファイル選択とドラッグ＆ドロップの両方でExcelを受け取る。戻り値は後始末。
function acceptExcel({ root, disc, input, isOpen, say, send }) {
  const listeners = new AbortController();
  async function take(f) {
    if (!f) return;
    if (!/\.xlsx$/i.test(f.name)) { say('.xlsx形式のExcelを選んでください。', true); return; }
    say('読み込んでいます');
    try {
      send({ name: f.name, body: await readBase64(f) });
    } catch {
      say('ファイルを読み取れませんでした。もう一度選んでください。', true);
    }
  }
  input.addEventListener('change', () => { take(input.files[0]); input.value = ''; });
  // 円の外に落としてもブラウザがファイルを開いてしまわないよう、受け取れる間はページ全体で受け取る
  for (const type of ['dragenter', 'dragover', 'dragleave', 'drop']) document.addEventListener(type, (e) => {
    if (!root.isConnected || !isOpen() || !e.dataTransfer?.types.includes('Files')) return;
    e.preventDefault();
    disc.classList.toggle('over', type === 'dragenter' || type === 'dragover');
    if (type === 'drop') take(e.dataTransfer.files[0]);
  }, { signal: listeners.signal });
  return () => listeners.abort();
}

// Streamlitの定期更新のたびに呼ばれるので、部品は最初の1回だけ作り、以後は数字だけを差し替える
const views = new WeakMap();
function mount({ data, parentElement, setTriggerValue, setStateValue }, createView) {
  const root = parentElement.querySelector('.survey');
  let v = views.get(root);
  if (!v) { v = createView(root, data); views.set(root, v); }
  v.send = setTriggerValue;
  v.state = setStateValue;
  v.update(data);
  // この後始末は更新のたびにも呼ばれるため、画面から実際に外れたときだけ止める
  return () => setTimeout(() => { if (!root.isConnected) { v.stop(); views.delete(root); } }, 0);
}
