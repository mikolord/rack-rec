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
const CODEC_SUB = { h264: 'показывается в любом браузере', h265: 'вдвое меньше места, Chrome не показывает', mpeg4: 'устаревший', jpeg: 'много места, без сжатия между кадрами' };
const resName = (w, h) => h >= 2160 ? '4K' : h >= 1800 ? '6 Мп' : h >= 1520 ? '4 Мп' : h >= 1296 ? '3 Мп' : h >= 1080 ? 'Full HD' : h >= 720 ? 'HD' : h >= 480 ? 'SD' : 'маленькое';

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
        <Field group label="Кодек"><Select title="Кодек" value={d.codec} onChange={setCodec}
          options={(p.options.codecs || [p.codec]).map(c => ({ value: c, label: CODEC_NAME[c] || c, sub: CODEC_SUB[c] }))} /></Field>
        <Field group label="Разрешение"><Select title="Разрешение" value={d.res} onChange={v => setD({ ...d, res: v })} options={[
          ...(resList.some(r => resKey(r[0], r[1]) === d.res) ? [] : [{ value: d.res, label: d.res.replace('x', '×'), sub: 'сейчас в камере' }]),
          ...resList.map(r => ({ value: resKey(r[0], r[1]), label: r[0] + '×' + r[1], sub: resName(r[0], r[1]) }))]} /></Field>
        <Field group label="Кадров в секунду" hint={lim(opt.fps, '')}><Stepper label="Кадров в секунду" value={+d.fps || 0} min={(opt.fps || [])[0] || 1} max={(opt.fps || [])[1] || 60} onChange={v => setD({ ...d, fps: v })} /></Field>
        <Field group label="Битрейт" hint={lim(opt.bitrate, ' кбит/с')}><Stepper label="Битрейт" unit="кбит/с" step={64} value={+d.bitrate || 0} min={(opt.bitrate || [])[0] || 32} max={(opt.bitrate || [])[1] || 65536} onChange={v => setD({ ...d, bitrate: v })} /></Field>
        {p.gop > 0 && <Field group label="Ключевой кадр каждые" hint="Обычно равно частоте кадров × 2"><Stepper label="Ключевой кадр" unit="кадров" value={+d.gop || 0} min={1} max={600} onChange={v => setD({ ...d, gop: v })} /></Field>}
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
VideoSettings.section = 'video';
EXT.camera.push(VideoSettings);
