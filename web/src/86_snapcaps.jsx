// Still pictures (button in the live view + a gallery) and «Что умеет камера» in the camera window.
extCss('snapcaps', `
.snap-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; padding: 4px 0 12px; }
.snap-item { display: grid; gap: 6px; font-size: 12px; }
.snap-item img { width: 100%; aspect-ratio: 16 / 9; object-fit: cover; border-radius: 8px; background: var(--fill); display: block; }
.snap-item .row { gap: 6px; }
.caps-list { display: grid; gap: 2px; margin-top: 8px; }
.caps-row { display: flex; justify-content: space-between; gap: 10px; padding: 7px 0; border-bottom: 1px solid var(--line2); font-size: 13.5px; }
.caps-row small { color: var(--text2); display: block; font-size: 11.5px; }
.caps-yes { color: var(--ok, #3fb950); font-family: var(--mono); font-size: 12px; white-space: nowrap; }
.caps-no { color: var(--text2); font-family: var(--mono); font-size: 12px; white-space: nowrap; }
`);

const snapName = t => new Date(t * 1000).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });

// Take a full-size picture now: it is kept on the server and also handed to the browser as a download
function SnapTools({ cam }) {
  const [busy, setBusy] = useState(false);
  const [gallery, setGallery] = useState(false);
  const take = async () => {
    setBusy(true);
    try {
      const r = await api('POST', 'cameras/' + cam.id + '/snapshot');
      const a = document.createElement('a');
      a.href = r.url + '?dl=1'; a.download = ''; document.body.appendChild(a); a.click(); a.remove();
      toast('Снимок сохранён (' + Math.round(r.size / 1024) + ' КБ)');
    } catch (e) { toast(e.message, true); }
    setBusy(false);
  };
  return <>
    <button className="icon-btn" onClick={take} disabled={busy} aria-label="Сделать снимок" title="Сделать снимок"><Icon n="camera" /></button>
    <button className="icon-btn" onClick={() => setGallery(true)} aria-label="Снимки" title="Снимки"><Icon n="film" /></button>
    {gallery && <SnapGallery cam={cam} onClose={() => setGallery(false)} />}
  </>;
}

function SnapGallery({ cam, onClose, admin }) {
  const [list, setList] = useState(null);
  const load = () => api('GET', 'cameras/' + cam.id + '/snapshots').then(r => setList(r.snaps)).catch(() => setList([]));
  useEffect(() => { load(); }, []);
  const del = async n => { await api('DELETE', 'snapshots/' + cam.id + '/' + n).catch(e => toast(e.message, true)); load(); };
  return (
    <Sheet title={'Снимки · ' + cam.name} onClose={onClose}>
      {list && !list.length && <div className="hint-line">Снимков пока нет. Нажми значок фотоаппарата в просмотре камеры.</div>}
      <div className="snap-grid">
        {(list || []).map(s => (
          <div key={s.name} className="snap-item">
            <a href={s.url} target="_blank" rel="noopener"><img src={s.url} loading="lazy" alt="" /></a>
            <div className="mono">{snapName(s.t)} · {Math.round(s.size / 1024)} КБ</div>
            <div className="row"><a className="btn sm" href={s.url + '?dl=1'}>Скачать</a>{admin !== false && <button className="btn sm danger" onClick={() => del(s.name)}>Удалить</button>}</div>
          </div>))}
      </div>
    </Sheet>
  );
}

// What the camera itself says it can do (asked over ONVIF, nothing is changed)
function CapsPanel({ cam }) {
  const [d, setD] = useState(null);
  const [busy, setBusy] = useState(false);
  const ask = async refresh => {
    setBusy(true);
    const r = await api('GET', 'cameras/' + cam.id + '/caps' + (refresh ? '?refresh=1' : '')).catch(e => ({ ok: false, error: e.message }));
    setD(r); setBusy(false);
  };
  return (
    <div className="panel-in" style={{ marginTop: 14 }}>
      <div className="vs-head">
        <b>Что умеет камера</b>
        <button className="btn sm" disabled={busy} onClick={() => ask(!!d)}>{busy ? 'Спрашиваю…' : d ? 'Спросить заново' : 'Узнать'}</button>
      </div>
      {d && !d.ok && <div className="note" style={{ marginTop: 8 }}>{d.error}</div>}
      {d && d.ok && <>
        {d.device && d.device.model && <div className="mono" style={{ marginTop: 8 }}>{[d.device.manufacturer, d.device.model, d.device.firmware].filter(Boolean).join(' · ')}</div>}
        {d.codecs && d.codecs.length > 0 && <div className="mono">Кодеки: {d.codecs.map(c => (CODEC_NAME[c] || c)).join(', ')}</div>}
        <div className="caps-list">
          {d.features.map(f => <div key={f.id} className="caps-row"><span>{f.label}{f.detail && <small>{f.detail}</small>}</span><span className={f.ok ? 'caps-yes' : 'caps-no'}>{f.ok ? 'есть' : 'нет'}</span></div>)}
        </div>
        {d.features.some(f => /^ev_(human|vehicle|animal)/.test(f.id) && f.ok) && <div className="hint-line">Камера сама различает людей и машины. Позже Rack Rec сможет присылать такие события как «человек у калитки».</div>}
      </>}
    </div>
  );
}
EXT.camera.push(CapsPanel);
