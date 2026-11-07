// Full-screen live view: asks the server to start ffmpeg -> HLS, then plays it (native HLS on Safari/iOS, hls.js elsewhere).
function Viewer({ cam, onClose, onSettings }) {
  const video = useRef(null);
  const [st, setSt] = useState({ phase: 'starting', error: '' });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let hls = null, dead = false;
    setSt({ phase: 'starting', error: '' });
    (async () => {
      try {
        const r = await api('POST', 'cameras/' + cam.id + '/live');
        if (dead) return;
        const v = video.current;
        // hls.js first (Chrome now claims native HLS but chokes on it); native HLS is for iPhone Safari
        if (window.Hls && Hls.isSupported()) {
          hls = new Hls({ lowLatencyMode: false, liveSyncDurationCount: 2, maxLiveSyncPlaybackRate: 1.5 });
          hls.on(Hls.Events.ERROR, (_, d) => {
            if (d.fatal && !dead) setSt({ phase: 'error', error: 'Поток прервался' });
          });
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
  }, [cam.id, tick]);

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
        <button className="icon-btn" onClick={full} aria-label="На весь экран"><Icon n="full" /></button>
        <button className="icon-btn" onClick={onSettings} aria-label="Настройки камеры"><Icon n="gear" /></button>
        <button className="icon-btn" onClick={onClose} aria-label="Закрыть"><Icon n="close" /></button>
      </div>
      <video ref={video} playsInline muted autoPlay controls={false}
        onPlaying={() => setSt({ phase: 'playing', error: '' })} />
      {st.phase === 'starting' && <div className="state"><Spinner /><div className="mono" style={{ color: '#9aa1aa' }}>Подключаюсь к камере…</div></div>}
      {st.phase === 'error' && <div className="state">
        <div><div style={{ fontSize: 17, marginBottom: 6 }}>Не удалось показать поток</div><div style={{ color: '#9aa1aa' }}>{st.error}</div></div>
        <button className="btn" style={{ color: '#fff', borderColor: 'rgba(255,255,255,.35)' }} onClick={() => setTick(t => t + 1)}>Повторить</button>
      </div>}
    </div>, document.body);
}
