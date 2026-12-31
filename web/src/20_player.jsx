// Starts the camera's HLS session on the server and plays it in <video>. quality: 'main' | 'sub' (light stream for the grid).
// hls.js first (Chrome claims native HLS but chokes on it); native HLS is for iPhone Safari.
const rrLiveReleases = new Set();
let rrLiveSlots = 0;
const rrLiveWaiters = [];
function rrLiveWake() { rrLiveWaiters.splice(0).forEach(wake => wake()); }
async function rrLiveAcquire(limit, cancelled) {
  while (rrLiveSlots >= limit && !cancelled()) await new Promise(resolve => rrLiveWaiters.push(resolve));
  if (cancelled()) return false;
  rrLiveSlots++;
  return true;
}
function rrLiveRelease() { rrLiveSlots--; rrLiveWake(); }


function useHls(video, camId, quality, tick, setSt, maxStreams = 8, routePrefix = '') {
  useEffect(() => {
    if (!camId) return;                               // the window shows the archive: no live stream
    let hls = null, dead = false, started = false, slot = false;
    let pending = null, timeout = null;
    const controller = new AbortController();
    setSt({ phase: 'starting', error: '' });
    (async () => {
      try {
        await Promise.all(Array.from(rrLiveReleases));
        if (dead) return;
        slot = await rrLiveAcquire(maxStreams, () => dead);
        if (!slot) return;
        if (dead) { slot = false; rrLiveRelease(); return; }
        timeout = setTimeout(() => controller.abort(), 25000);
        pending = api('POST', routePrefix + 'cameras/' + camId + '/live', { quality }, { signal: controller.signal });
        const r = await pending;
        clearTimeout(timeout); timeout = null;
        started = true;
        if (dead) return;
        const v = video.current;
        if (window.Hls && Hls.isSupported()) {
          // smooth rather than the lowest delay: a little more buffer, no fast-forward jumps to catch up with live
          hls = new Hls({ lowLatencyMode: false, liveSyncDurationCount: 3, liveMaxLatencyDurationCount: 8, maxLiveSyncPlaybackRate: 1.05,
            maxBufferLength: 12, backBufferLength: 10, manifestLoadingMaxRetry: 6, levelLoadingMaxRetry: 6, fragLoadingMaxRetry: 6 });
          let fixes = 0;
          hls.on(Hls.Events.FRAG_BUFFERED, () => { fixes = 0; });
          hls.on(Hls.Events.ERROR, (_, d) => {
            if (!d.fatal || dead) return;
            // a dropped segment or a short hiccup of the camera: repair in place, the last frame stays on screen
            if (fixes++ < 4 && d.type === Hls.ErrorTypes.NETWORK_ERROR) { setTimeout(() => { if (!dead) hls.startLoad(); }, 1000); return; }
            if (fixes <= 4 && d.type === Hls.ErrorTypes.MEDIA_ERROR) { hls.recoverMediaError(); return; }
            setSt({ phase: 'error', error: 'Поток прервался' });
          });
          hls.loadSource(r.url); hls.attachMedia(v);
        } else if (v.canPlayType('application/vnd.apple.mpegurl')) {
          v.src = r.url;
        } else {
          setSt({ phase: 'error', error: 'Этот браузер не умеет воспроизводить поток' }); return;
        }
        v.play().catch(() => {});
      } catch (e) { clearTimeout(timeout); if (slot && !dead && !started) { slot = false; rrLiveRelease(); } if (!dead) setSt({ phase: 'error', error: e.message }); }
    })();
    return () => {
      dead = true;
      clearTimeout(timeout); controller.abort();
      if (hls) hls.destroy();
      const v = video.current;
      if (v) { v.removeAttribute('src'); v.load(); }
      if (pending || started) {
        const release = Promise.resolve(pending).catch(() => null).then(() => {
          const stop = new AbortController();
          const timer = setTimeout(() => stop.abort(), 5000);
          return api('POST', routePrefix + 'cameras/' + camId + '/live/stop', null, { signal: stop.signal }).catch(() => {}).finally(() => clearTimeout(timer));
        });
        rrLiveReleases.add(release);
        release.finally(() => { rrLiveReleases.delete(release); if (slot) { slot = false; rrLiveRelease(); } });
      } else if (slot) { slot = false; rrLiveRelease(); }
      rrLiveWake();
    };
  }, [camId, quality, tick, maxStreams, routePrefix]);
}
// Full-screen camera window: live (main stream) or this camera's archive, a «‹» to leave (also in the installed app),
// a glass dock at the bottom (Снимок, Архив, Поворот, Свет, Снимки, Весь экран), tap the picture to hide / show the controls.
function Viewer({ cam, onClose, onSettings, start, admin, offline }) {
  const video = useRef(null);
  const [st, setSt] = useState({ phase: 'starting', error: '' });
  const [tick, setTick] = useState(0);
  const [mode, setMode] = useState(start === 'archive' ? 'archive' : 'live');
  const [ui, setUi] = useState(true);
  const [sound, setSound] = useState(false);
  const [panel, setPanel] = useState('');
  const [ptzInfo, setPtzInfo] = useState(null);
  const [lightInfo, setLightInfo] = useState(null);
  const [gestureZoom, setGestureZoom] = useState(1), [gesturePan, setGesturePan] = useState({ x: 0, y: 0 });
  const [shot, setShot] = useState(null);
  const [flash, setFlash] = useState(0);
  const [gallery, setGallery] = useState(false);
  const live = mode === 'live';
  const hidden = useHidden();

  useHls(video, live && !hidden && !offline ? cam.id : '', 'main', tick, setSt);
  useEffect(() => { let alive = true; setPtzInfo(null); setLightInfo(null); setGestureZoom(1); if (canRight(cam, 'manage')) { if (!cam.demo) api('GET', 'cameras/' + cam.id + '/ptz').then(r => { if (alive) setPtzInfo(r); }).catch(() => {}); api('GET', 'cameras/' + cam.id + '/light').then(r => { if (alive) setLightInfo(r); }).catch(() => {}); } return () => { alive = false; }; }, [cam.id]);
  useEffect(() => {
    const k = e => { if (e.key === 'Escape' && !document.fullscreenElement) { if (panel) setPanel(''); else if (!live) setMode('live'); else onClose(); } };
    document.addEventListener('keydown', k); return () => document.removeEventListener('keydown', k);
  }, [panel, live]);
  useEffect(() => { document.documentElement.classList.add('viewer-open'); return () => document.documentElement.classList.remove('viewer-open'); }, []);

  const full = () => {
    const v = video.current; if (!v) return;
    if (v.requestFullscreen) v.requestFullscreen().catch(() => {});
    else if (v.webkitEnterFullscreen) v.webkitEnterFullscreen();
  };
  // a picture like the iPhone screenshot: a white flash, the picture flies into the corner; it is kept on the server
  const take = async () => {
    setFlash(Date.now());
    try {
      const r = await api('POST', 'cameras/' + cam.id + '/snapshot');
      setShot({ url: r.url, n: Date.now() });
    } catch (e) { toast(e.message, true); }
  };
  useEffect(() => { if (!shot) return; const t = setTimeout(() => setShot(null), 6000); return () => clearTimeout(t); }, [shot && shot.n]);

  const toggleSound = () => {
    const next = !sound;
    const v = video.current;
    if (v) {
      v.muted = !next;
      if (next) v.play().catch(() => {});
    }
    setSound(next);
  };
  const dock = [
    { id: 'sound', icon: sound ? 'vol' : 'mute', label: 'Звук', on: toggleSound, show: live, act: sound },
    { id: 'shot', icon: 'camera', label: 'Снимок', on: take, show: live && canRight(cam, 'manage') },
    { id: 'arch', icon: 'film', label: live ? 'Архив' : 'Эфир', on: () => { setPanel(''); setMode(live ? 'archive' : 'live'); }, show: live ? canRight(cam, 'archive') : true },
    { id: 'ptz', icon: 'joy', label: 'Поворот', on: () => setPanel(panel === 'ptz' ? '' : 'ptz'), show: !!(live && ptzInfo && ptzInfo.ptz && ptzInfo.pan_tilt !== false && canRight(cam, 'manage')), act: panel === 'ptz' },
    { id: 'light', icon: 'bulb', label: 'Свет', on: () => setPanel(panel === 'light' ? '' : 'light'), show: live && canRight(cam, 'manage') && hasCameraLight(cam, lightInfo), act: panel === 'light' },
    { id: 'gal', icon: 'photos', label: 'Снимки', on: () => setGallery(true) },
    { id: 'full', icon: 'full', label: 'Экран', on: full, show: live },
  ].filter(x => x.show !== false);

  return ReactDOM.createPortal(
    <div className={'viewer' + (ui ? '' : ' bare') + (live ? '' : ' arch')}>
      <div className="vbar">
        <button className="vback" onClick={() => live ? onClose() : setMode('live')} aria-label={live ? 'Закрыть' : 'К прямому эфиру'}><Icon n="back" /><span>{live ? 'Назад' : 'Эфир'}</span></button>
        <div className="vtitle"><b>{cam.name}</b><small>{live ? (st.phase === 'playing' ? <><i className="live-dot" />прямой эфир</> : st.phase === 'error' ? 'нет изображения' : 'подключаюсь…') : 'архив'}</small></div>
        {onSettings ? <button className="vround" onClick={onSettings} aria-label="Настройки камеры"><Icon n="gear" /></button> : <span className="vround ghost" />}
      </div>
      {live ? <>
        <div className="vstage" onClick={() => { if (panel) setPanel(''); else setUi(!ui); }}>
          <video ref={video} playsInline muted={!sound} autoPlay controls={false} style={{ transform: `translate(${gesturePan.x}px, ${gesturePan.y}px) scale(${gestureZoom})` }} onPlaying={() => setSt({ phase: 'playing', error: '' })} />
          {st.phase === 'playing' && <CameraGesture key={cam.id} cam={cam} ptz={ptzInfo} onZoom={setGestureZoom} onPan={setGesturePan} />}
          {offline && <div className="state" role="status">Нет связи с регистратором</div>}
          {!offline && st.phase === 'starting' && <div className="state"><Spinner /><div style={{ color: '#9aa1aa', fontSize: 14 }}>Подключаюсь к камере…</div></div>}
          {!offline && st.phase === 'error' && <div className="state" onClick={e => e.stopPropagation()}>
            <div><div style={{ fontSize: 17, marginBottom: 6 }}>Не удалось показать поток</div><div style={{ color: '#9aa1aa' }}>{st.error}</div></div>
            <button className="vpill" onClick={() => setTick(t => t + 1)}>Повторить</button>
          </div>}
        </div>
        <div className="viewer-ext"><ExtList list={EXT.viewer} cam={cam} /></div>
        {panel === 'ptz' && ptzInfo && <div className="vpanel" onClick={e => e.stopPropagation()}>
          <div className="vpanel-head"><b>Поворот</b><button className="vclose" onClick={() => setPanel('')} aria-label="Закрыть"><Icon n="close" /></button></div>
          <Ptz cam={cam} info={ptzInfo} setInfo={setPtzInfo} admin={admin} />
        </div>}
        {panel === 'light' && <LightPanel cam={cam} onClose={() => setPanel('')} />}
      </> : <div className="varch"><ArchivePlayer cam={cam} admin={admin} embedded /></div>}
      <nav className="vdock" style={{ '--n': dock.length }}>{dock.map((d, i) =>
        <button key={d.id} className={d.act ? 'on' : ''} style={{ '--k': i }} onClick={e => { e.stopPropagation(); d.on(); }}><Icon n={d.icon} /><span>{d.label}</span></button>)}</nav>
      {flash > 0 && <i key={flash} className="vflash" onAnimationEnd={() => setFlash(0)} />}
      {shot && <button key={shot.n} className="vshot" onClick={() => { setShot(null); setGallery(true); }} aria-label="Открыть снимки"><img src={shot.url} alt="" /></button>}
      {gallery && <SnapGallery cam={cam} admin={admin} onClose={() => setGallery(false)} />}
    </div>, document.body);
}

// Pan/tilt/zoom for cameras that can turn (the window asks GET .../ptz once and passes it here)
function Ptz({ cam, info, setInfo, admin }) {
  const [busy, setBusy] = useState(false), [knob, setKnob] = useState({ x: 0, y: 0 }), [patrolOpen, setPatrolOpen] = useState(false);
  const active = useRef(false), inflight = useRef(false), timer = useRef(null), vec = useRef({ x: 0, y: 0 }), alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; active.current = false; clearTimeout(timer.current); }; }, [cam.id]);
  if (!info || !info.ptz) return null;
  const go = async body => {
    if (busy || inflight.current) return;
    setBusy(true);
    const r = await api('POST', 'cameras/' + cam.id + '/ptz', body).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) toast(r.error, true);
    if (alive.current) setBusy(false);
  };
  const pump = () => {
    if (!active.current || inflight.current || !alive.current) return;
    const v = vec.current; if (Math.hypot(v.x, v.y) < .15) return;
    inflight.current = true;
    api('POST', 'cameras/' + cam.id + '/ptz', { op: 'move', x: v.x * .65, y: -v.y * .65, zoom: 0, seconds: .35 })
      .then(r => { if (!r.ok) { active.current = false; if (alive.current) toast(r.error || 'Не удалось повернуть камеру', true); } })
      .catch(e => { active.current = false; if (alive.current) toast(e.message, true); })
      .finally(() => { inflight.current = false; if (active.current && alive.current) timer.current = setTimeout(pump, 30); });
  };
  const moveStick = e => {
    if (!active.current) return;
    e.preventDefault();
    const r = e.currentTarget.getBoundingClientRect(), dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2);
    const len = Math.hypot(dx, dy), mag = Math.min(1, len / (r.width * .36));
    vec.current = len ? { x: dx / len * mag, y: dy / len * mag } : { x: 0, y: 0 };
    setKnob({ x: vec.current.x * 35, y: vec.current.y * 35 }); pump();
  };
  const stopStick = e => { if (!active.current) return; e.preventDefault(); active.current = false; vec.current = { x: 0, y: 0 }; clearTimeout(timer.current); setKnob({ x: 0, y: 0 }); };
  const save = async () => { const n = await askText('Запомнить позицию', 'Позиция ' + ((info.presets || []).length + 1), { label: 'Название', ok: 'Запомнить' }); if (n) go({ op: 'save', name: n }).then(() => api('GET', 'cameras/' + cam.id + '/ptz').then(setInfo)); };
  return <div className={'ptz' + (busy ? ' busy' : '')}>
    <div className="ptz-stick" role="application" aria-label="Джойстик поворота камеры" tabIndex={0}
      onPointerDown={e => { if (e.button > 0 || busy) return; e.preventDefault(); active.current = true; try { e.currentTarget.setPointerCapture(e.pointerId); } catch (_) {} moveStick(e); }}
      onPointerMove={moveStick} onPointerUp={stopStick} onPointerCancel={stopStick} onLostPointerCapture={stopStick}
      onKeyDown={e => { const dirs = { ArrowLeft: [-.5, 0], ArrowRight: [.5, 0], ArrowUp: [0, .5], ArrowDown: [0, -.5] }; if (dirs[e.key] && !e.repeat) { e.preventDefault(); go({ op: 'move', x: dirs[e.key][0], y: dirs[e.key][1], zoom: 0, seconds: .35 }); } }}>
      <i className="ptz-stick-cross" /><i className="ptz-stick-knob" style={{ transform: `translate(${knob.x}px, ${knob.y}px)` }} />
    </div>
    <div className="ptz-side">
      {(info.presets || []).length > 0 && <Select className="ptz-presets compact" title="Перейти к позиции" value="" placeholder="Позиции" onChange={v => go({ op: 'goto', preset: v })} options={info.presets.map(p => ({ value: p.token, label: p.name || p.token, icon: 'spark' }))} />}
      <button className="vpill" onClick={save}>Запомнить</button>
      {admin && <button className="vpill" onClick={() => setPatrolOpen(true)}>Обход</button>}
    </div>
    {patrolOpen && <Sheet title="Обход · позиции камеры" onClose={() => setPatrolOpen(false)}><PatrolPanel camId={cam.id} s={{ user: { role: 'admin' } }} /></Sheet>}
  </div>;
}