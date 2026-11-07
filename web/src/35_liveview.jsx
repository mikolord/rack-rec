// «Просмотр» as on an NVR monitor (Dahua / Tiandy style): layouts 1/4/9/16, pages, a carousel through the pages,
// live video in every cell from the camera's light stream (no re-encoding), tap = the camera full screen with the main stream.
const LAYOUTS = [['auto', 'Авто'], [1, '1'], [4, '4'], [9, '9'], [16, '16']];

function LiveCell({ cam, onOpen, live }) {
  const video = useRef(null);
  const [st, setSt] = useState({ phase: 'starting', error: '' });
  const [tick, setTick] = useState(0);
  return (
    <div className="lv-cell" onClick={() => onOpen(cam.id)} onKeyDown={e => { if (e.key === 'Enter') onOpen(cam.id); }} role="button" tabIndex={0}>
      {live ? <LiveVideo video={video} cam={cam} st={st} setSt={setSt} tick={tick} setTick={setTick} /> : <SnapImg cam={cam} />}
      <div className="lv-top">
        <span className={'dot ' + (cam.online === false ? 'off' : cam.online ? 'on' : '')} />
        <b>{cam.name}</b>
        {cam.rec && cam.rec.state === 'recording' && <span className="rec-chip static"><i />REC</span>}
      </div>
      {cam.motionState && cam.motionState.moving && <span className="motion-chip">ДВИЖЕНИЕ</span>}
    </div>
  );
}

function LiveVideo({ video, cam, st, setSt, tick, setTick }) {
  useHls(video, cam.id, 'sub', tick, setSt);
  useEffect(() => {                                   // a broken stream retries by itself
    if (st.phase !== 'error') return;
    const t = setTimeout(() => setTick(x => x + 1), 10000);
    return () => clearTimeout(t);
  }, [st.phase]);
  return <>
    {st.phase !== 'playing' && <SnapImg cam={cam} />}
    <video ref={video} playsInline muted autoPlay onPlaying={() => setSt({ phase: 'playing', error: '' })} style={{ opacity: st.phase === 'playing' ? 1 : 0 }} />
    {st.phase === 'error' && <div className="lv-msg">{cam.online === false ? 'Нет связи' : st.error}</div>}
  </>;
}

function SnapImg({ cam }) {
  const [t, setT] = useState(Date.now());
  const [bad, setBad] = useState(false);
  useEffect(() => { const i = setInterval(() => { if (!document.hidden) setT(Date.now()); }, 20000); return () => clearInterval(i); }, []);
  if (bad || !cam.enabled) return <div className="lv-msg"><Icon n="camera" /></div>;
  return <img className="lv-snap" src={`/api/cameras/${cam.id}/snapshot.jpg?t=${t}`} alt="" onError={() => setBad(true)} onLoad={() => setBad(false)} />;
}

function LiveView({ cams, onOpen }) {
  const [layout, setLayout] = useState(() => { const v = lsGet('rr_layout', 'auto'); return v === 'auto' ? v : +v; });
  const [live, setLive] = useState(lsGet('rr_live_grid', '1') === '1');
  const [tour, setTour] = useState(false);
  const [page, setPage] = useState(0);
  const [hidden, setHidden] = useState(document.hidden);
  const box = useRef(null);
  useEffect(() => { const h = () => setHidden(document.hidden); document.addEventListener('visibilitychange', h); return () => document.removeEventListener('visibilitychange', h); }, []);
  const per = layout === 'auto' ? Math.max(cams.length, 1) : layout;
  const pages = Math.max(1, Math.ceil(cams.length / per));
  useEffect(() => { if (page >= pages) setPage(0); }, [pages]);
  useEffect(() => {                                   // carousel: walk through the pages like an NVR «tour»
    if (!tour || pages < 2) return;
    const t = setInterval(() => setPage(p => (p + 1) % pages), 15000);
    return () => clearInterval(t);
  }, [tour, pages]);
  const shown = cams.slice(page * per, page * per + per);
  const cols = layout === 'auto' ? 0 : Math.sqrt(layout);
  const pick = v => { setLayout(v); lsSet('rr_layout', String(v)); setPage(0); };
  const full = () => { const el = box.current; if (el && el.requestFullscreen) el.requestFullscreen().catch(() => {}); };
  return (
    <div className="lv">
      <div className="lv-bar">
        <div className="seg">{LAYOUTS.map(([k, l]) => <button key={k} className={layout === k ? 'on' : ''} onClick={() => pick(k)} title={k === 'auto' ? 'По размеру экрана' : `Экран на ${k}`}>{l}</button>)}</div>
        <label className="check"><input type="checkbox" checked={live} onChange={e => { setLive(e.target.checked); lsSet('rr_live_grid', e.target.checked ? '1' : '0'); }} /> Живое видео</label>
        {pages > 1 && <label className="check"><input type="checkbox" checked={tour} onChange={e => setTour(e.target.checked)} /> Карусель</label>}
        <span style={{ flex: 1 }} />
        {pages > 1 && <div className="lv-pages">
          <button className="icon-btn" onClick={() => setPage((page - 1 + pages) % pages)} aria-label="Назад">‹</button>
          <span className="mono">{page + 1} / {pages}</span>
          <button className="icon-btn" onClick={() => setPage((page + 1) % pages)} aria-label="Дальше">›</button>
        </div>}
        <button className="icon-btn" onClick={full} title="Во весь экран"><Icon n="full" /></button>
      </div>
      <div ref={box} className={'lv-grid' + (cols ? ' fixed' : '')} style={cols ? { gridTemplateColumns: `repeat(${cols}, 1fr)` } : null}>
        {shown.map(c => <LiveCell key={c.id + (live && !hidden ? '-l' : '-s')} cam={c} onOpen={onOpen} live={live && !hidden} />)}
        {cols ? Array.from({ length: per - shown.length }).map((_, i) => <div key={'e' + i} className="lv-cell empty" />) : null}
      </div>
    </div>
  );
}
