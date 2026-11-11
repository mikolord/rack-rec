// Starts the camera's HLS session on the server and plays it in <video>. quality: 'main' | 'sub' (light stream for the grid).
// hls.js first (Chrome claims native HLS but chokes on it); native HLS is for iPhone Safari.
function useHls(video, camId, quality, tick, setSt) {
  useEffect(() => {
    let hls = null, dead = false;
    setSt({ phase: 'starting', error: '' });
    (async () => {
      try {
        const r = await api('POST', 'cameras/' + camId + '/live', { quality });
        if (dead) return;
        const v = video.current;
        if (window.Hls && Hls.isSupported()) {
          hls = new Hls({ lowLatencyMode: false, liveSyncDurationCount: 2, maxLiveSyncPlaybackRate: 1.5, maxBufferLength: 8 });
          hls.on(Hls.Events.ERROR, (_, d) => { if (d.fatal && !dead) setSt({ phase: 'error', error: 'Поток прервался' }); });
          hls.loadSource(r.url); hls.attachMedia(v);
        } else if (v.canPlayType('application/vnd.apple.mpegurl')) {
          v.src = r.url;
        } else {
          setSt({ phase: 'error', error: 'Этот браузер не умеет воспроизводить поток' }); return;
        }
        v.play().catch(() => {});
      } catch (e) { if (!dead) setSt({ phase: 'error', error: e.message }); }
    })();
    return () => { dead = true; if (hls) hls.destroy(); const v = video.current; if (v) { v.removeAttribute('src'); v.load(); } };
  }, [camId, quality, tick]);
}
// Full-screen live view: asks the server to start ffmpeg -> HLS, then plays it (native HLS on Safari/iOS, hls.js elsewhere).
function Viewer({ cam, onClose, onSettings }) {
  const video = useRef(null);
  const [st, setSt] = useState({ phase: 'starting', error: '' });
  const [tick, setTick] = useState(0);

  useHls(video, cam.id, 'main', tick, setSt);

  useEffect(() => {
    const k = e => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', k); return () => document.removeEventListener('keydown', k);
  }, []);

  const full = () => {
    const v = video.current; if (!v) return;
    if (v.requestFullscreen) v.requestFullscreen().catch(() => {});
    else if (v.webkitEnterFullscreen) v.webkitEnterFullscreen();
  };

  return ReactDOM.createPortal(
    <div className="viewer">
      <div className="vbar">
        <b>{cam.name}</b>
        {st.phase === 'playing' && <span className="live-chip">LIVE</span>}
        <SnapTools cam={cam} />
        <button className="icon-btn" onClick={full} aria-label="На весь экран"><Icon n="full" /></button>
        {onSettings && <button className="icon-btn" onClick={onSettings} aria-label="Настройки камеры"><Icon n="gear" /></button>}
        <button className="icon-btn" onClick={onClose} aria-label="Закрыть"><Icon n="close" /></button>
      </div>
      {!cam.demo && <Ptz cam={cam} />}
      <div className="viewer-ext"><ExtList list={EXT.viewer} cam={cam} /></div>
      <video ref={video} playsInline muted autoPlay controls={false}
        onPlaying={() => setSt({ phase: 'playing', error: '' })} />
      {st.phase === 'starting' && <div className="state"><Spinner /><div className="mono" style={{ color: '#9aa1aa' }}>Подключаюсь к камере…</div></div>}
      {st.phase === 'error' && <div className="state">
        <div><div style={{ fontSize: 17, marginBottom: 6 }}>Не удалось показать поток</div><div style={{ color: '#9aa1aa' }}>{st.error}</div></div>
        <button className="btn" style={{ color: '#fff', borderColor: 'rgba(255,255,255,.35)' }} onClick={() => setTick(t => t + 1)}>Повторить</button>
      </div>}
    </div>, document.body);
}

// Pan/tilt/zoom for cameras that can turn (asked once per camera: GET .../ptz)
function Ptz({ cam }) {
  const [info, setInfo] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api('GET', 'cameras/' + cam.id + '/ptz').then(setInfo).catch(() => setInfo({ ptz: false })); }, [cam.id]);
  if (!info || !info.ptz) return null;
  const go = async body => {
    if (busy) return;
    setBusy(true);
    const r = await api('POST', 'cameras/' + cam.id + '/ptz', body).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) toast(r.error, true);
    setBusy(false);
  };
  const mv = (x, y, zoom = 0) => go({ op: 'move', x, y, zoom, seconds: 0.4 });
  const save = async () => { const n = await askText('Запомнить позицию', 'Позиция ' + ((info.presets || []).length + 1), { label: 'Название', ok: 'Запомнить' }); if (n) go({ op: 'save', name: n }).then(() => api('GET', 'cameras/' + cam.id + '/ptz').then(setInfo)); };
  return (
    <div className={'ptz' + (busy ? ' busy' : '')}>
      <div className="ptz-pad">
        <span />
        <button onClick={() => mv(0, 0.5)} aria-label="Вверх">▲</button>
        <span />
        <button onClick={() => mv(-0.5, 0)} aria-label="Влево">◀</button>
        <span className="ptz-c" />
        <button onClick={() => mv(0.5, 0)} aria-label="Вправо">▶</button>
        <span />
        <button onClick={() => mv(0, -0.5)} aria-label="Вниз">▼</button>
        <span />
      </div>
      <div className="ptz-zoom"><button onClick={() => mv(0, 0, 0.5)} aria-label="Приблизить">+</button><button onClick={() => mv(0, 0, -0.5)} aria-label="Отдалить">−</button></div>
      {(info.presets || []).length > 0 && <Select className="ptz-presets compact" title="Перейти к позиции" value="" placeholder="Позиции" onChange={v => go({ op: 'goto', preset: v })}
        options={info.presets.map(p => ({ value: p.token, label: p.name || p.token, icon: 'spark' }))} />}
      <button className="ptz-save" onClick={save}>Запомнить позицию</button>
    </div>
  );
}
