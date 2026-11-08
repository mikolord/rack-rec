// Camera window → «Видео в самой камере»: the real encoder settings of every stream profile (codec, resolution, frame rate, bitrate,
// key-frame interval), read from the camera over ONVIF and written back to it. Only values the camera itself offers can be chosen.
extCss('video', `
.vs-card { border: 1px solid var(--line2); border-radius: 12px; padding: 12px; margin-top: 10px; display: grid; gap: 10px; }
.vs-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
.vs-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.vs-grid .field input, .vs-grid .field select { width: 100%; }
.vs-tag { font-family: var(--mono); font-size: 11px; padding: 2px 8px; border-radius: 99px; background: var(--fill); color: var(--text2); }
.vs-est { font-family: var(--mono); font-size: 12px; color: var(--text2); }
`);

const CODEC_NAME = { h264: 'H.264', h265: 'H.265 (HEVC)', mpeg4: 'MPEG-4', jpeg: 'MJPEG' };
const resKey = (w, h) => w + 'x' + h;

function VideoProfile({ camId, p, onDone }) {
  const [d, setD] = useState({ codec: p.codec, res: resKey(p.width, p.height), fps: p.fps, bitrate: p.bitrate, gop: p.gop });
  const [busy, setBusy] = useState(false);
  const all = p.options.all || {};
  const opt = all[d.codec] || p.options;
  const resList = (opt.resolutions || []).slice().sort((a, b) => b[0] * b[1] - a[0] * a[1]);
  const changed = d.codec !== p.codec || d.res !== resKey(p.width, p.height) || +d.fps !== p.fps || +d.bitrate !== p.bitrate || (p.gop && +d.gop !== p.gop);
  const setCodec = codec => {                                   // a new codec has its own list of resolutions
    const list = (all[codec] || {}).resolutions || [];
    const keep = list.some(r => resKey(r[0], r[1]) === d.res);
    const o = all[codec] || {};
    const clamp = (v, lim) => lim && lim[0] != null ? Math.min(Math.max(v, lim[0]), lim[1]) : v;
    setD({ ...d, codec, res: keep || !list.length ? d.res : resKey(list[0][0], list[0][1]), fps: clamp(+d.fps, o.fps), bitrate: clamp(+d.bitrate, o.bitrate) });
  };
  const apply = async () => {
    const [w, h] = d.res.split('x').map(Number);
    const body = { token: p.token, width: w, height: h, fps: +d.fps, bitrate: +d.bitrate };
    if (d.codec !== p.codec) body.codec = d.codec;
    if (p.gop && +d.gop !== p.gop) body.gop = +d.gop;
    setBusy(true);
    const r = await api('PUT', `cameras/${camId}/video`, body).catch(e => ({ ok: false, error: e.message }));
    setBusy(false);
    if (r.ok) { toast('Камера приняла настройки и переподключает поток'); onDone(); } else toast(r.error || 'Камера не приняла', true);
  };
  const lim = (l, unit) => l && l[0] != null ? `${l[0]}–${l[1]}${unit}` : '';
  const gb = +d.bitrate > 0 ? (+d.bitrate * 86400 / 8 / 1e6).toFixed(1) : null;
  return (
    <div className="vs-card">
      <div className="vs-head">
        <b>{p.role === 'main' ? 'Основной поток' : p.role === 'sub' ? 'Лёгкий поток' : 'Профиль'} <span className="vs-tag">{p.name || p.token}</span></b>
        <span className="mono">{CODEC_NAME[p.codec] || p.codec} · {p.width}×{p.height} · {p.fps} к/с · {p.bitrate} кбит/с</span>
      </div>
      <div className="vs-grid">
        <Field label="Кодек"><select value={d.codec} onChange={e => setCodec(e.target.value)}>
          {(p.options.codecs || [p.codec]).map(c => <option key={c} value={c}>{CODEC_NAME[c] || c}</option>)}</select></Field>
        <Field label="Разрешение"><select value={d.res} onChange={e => setD({ ...d, res: e.target.value })}>
          {!resList.some(r => resKey(r[0], r[1]) === d.res) && <option value={d.res}>{d.res.replace('x', '×')}</option>}
          {resList.map(r => <option key={resKey(r[0], r[1])} value={resKey(r[0], r[1])}>{r[0]}×{r[1]}</option>)}</select></Field>
        <Field label="Кадров в секунду" hint={lim(opt.fps, '')}><input type="number" inputMode="numeric" value={d.fps} min={(opt.fps || [])[0]} max={(opt.fps || [])[1]} onChange={e => setD({ ...d, fps: e.target.value })} /></Field>
        <Field label="Битрейт, кбит/с" hint={lim(opt.bitrate, '')}><input type="number" inputMode="numeric" value={d.bitrate} min={(opt.bitrate || [])[0]} max={(opt.bitrate || [])[1]} onChange={e => setD({ ...d, bitrate: e.target.value })} /></Field>
        {p.gop > 0 && <Field label="Ключевой кадр каждые, кадров" hint="Обычно равно частоте кадров × 2"><input type="number" inputMode="numeric" value={d.gop} onChange={e => setD({ ...d, gop: e.target.value })} /></Field>}
      </div>
      <div className="vs-head">
        <span className="vs-est">{gb ? `≈ ${gb} ГБ в сутки при записи этого потока` : ''}</span>
        <button className="btn sm primary" disabled={!changed || busy} onClick={apply}>{busy ? 'Применяю…' : 'Применить в камере'}</button>
      </div>
      {d.codec === 'h265' && <div className="hint-line">H.265 занимает вдвое меньше места, но Chrome и Firefox его не показывают (Safari — да). Для просмотра Rack Rec будет перекодировать поток.</div>}
    </div>
  );
}

function VideoSettings({ cam }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const load = useCallback(async () => {
    setLoading(true);
    const r = await api('GET', `cameras/${cam.id}/video`).catch(e => ({ ok: false, error: e.message }));
    setData(r); setLoading(false);
  }, [cam.id]);
  useEffect(() => { if (open && !data) load(); }, [open]);
  if (cam.url && cam.url.startsWith('demo://')) return null;
  return (
    <Field group label="Видео в самой камере" hint="Настоящие настройки кодирования камеры: что она отдаёт и в каком виде. Меняются в камере, поэтому подходят и для просмотра, и для записи.">
      {!open ? <button type="button" className="btn sm" onClick={() => setOpen(true)}>Показать настройки камеры</button> : <>
        {loading && <div className="hint-line">Спрашиваю камеру…</div>}
        {data && data.ok === false && <div className="note bad">{data.error}</div>}
        {data && data.ok && !data.profiles.length && <div className="hint-line">Камера не отдала профили видео.</div>}
        {data && data.ok && data.profiles.map(p => <VideoProfile key={p.token} camId={cam.id} p={p} onDone={() => setTimeout(load, 5000)} />)}
        <button type="button" className="btn sm" style={{ marginTop: 8 }} onClick={load}>Обновить</button>
      </>}
    </Field>
  );
}
EXT.camera.push(VideoSettings);
