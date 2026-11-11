// «Просмотр»: a feed like Instagram (one camera per card, live while it is on the screen), or an NVR-style grid 4 / 9 / 16;
// the view options live in the «⋯» menu, the guard button next to it; the order of the cameras can be changed (kept on this device).
const VIEWS = [
  { value: 'feed', label: 'Лента', sub: 'по одной камере, листать вниз', icon: 'feed' },
  { value: 4, label: 'Сетка 2 × 2', icon: 'grid' },
  { value: 9, label: 'Сетка 3 × 3', icon: 'grid' },
  { value: 16, label: 'Сетка 4 × 4', icon: 'grid' },
];

function useCamOrder(cams) {
  const [order, setOrder] = useState(() => { try { return JSON.parse(lsGet('rr_cam_order', '[]')) || []; } catch (e) { return []; } });
  const save = ids => { setOrder(ids); lsSet('rr_cam_order', JSON.stringify(ids)); };
  const idx = id => { const i = order.indexOf(id); return i < 0 ? 1e6 : i; };
  const sorted = cams.slice().sort((a, b) => idx(a.id) - idx(b.id) || cams.indexOf(a) - cams.indexOf(b));
  return [sorted, save];
}

// plays the light stream while the card is on the screen
function useOnScreen(ref) {
  const [on, setOn] = useState(false);
  useEffect(() => {
    const el = ref.current; if (!el || !window.IntersectionObserver) { setOn(true); return; }
    const io = new IntersectionObserver(([e]) => setOn(e.isIntersecting && e.intersectionRatio > .35), { threshold: [0, .35, .7] });
    io.observe(el); return () => io.disconnect();
  }, []);
  return on;
}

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
  useEffect(() => {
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

// one card of the feed
function FeedCard({ cam, onOpen, live, index }) {
  const box = useRef(null);
  const seen = useOnScreen(box);
  const video = useRef(null);
  const [st, setSt] = useState({ phase: 'starting', error: '' });
  const [tick, setTick] = useState(0);
  const [flash, setFlash] = useState(0);
  const on = live && seen;
  const state = cam.online === false ? 'нет связи' : cam.rec && cam.rec.state === 'recording' ? 'идёт запись' : cam.online ? 'на связи' : '';
  const take = async e => {
    e.stopPropagation(); setFlash(Date.now());
    try { await api('POST', 'cameras/' + cam.id + '/snapshot'); toast('Снимок сохранён · ' + cam.name); } catch (x) { toast(x.message, true); }
  };
  return (
    <article className="feed-card" ref={box} style={{ '--k': index }}>
      <header className="feed-head">
        <span className={'feed-ava' + (cam.online === false ? ' off' : cam.rec && cam.rec.state === 'recording' ? ' rec' : '')}><Icon n="camera" /></span>
        <span className="feed-name"><b>{cam.name}</b><small>{[state, cam.height ? cam.height + 'p' : ''].filter(Boolean).join(' · ')}</small></span>
        {cam.motionState && cam.motionState.moving && <span className="feed-motion">движение</span>}
        <MenuButton className="feed-more" title={cam.name} items={[
          { icon: 'play', label: 'Смотреть', onClick: () => onOpen(cam.id) },
          { icon: 'film', label: 'Архив этой камеры', onClick: () => onOpen(cam.id, 'archive') },
          { icon: 'camera', label: 'Сделать снимок', onClick: () => take({ stopPropagation() {} }) },
        ]} />
      </header>
      <div className="feed-media" onClick={() => onOpen(cam.id)} role="button" tabIndex={0} onKeyDown={e => { if (e.key === 'Enter') onOpen(cam.id); }}>
        {on ? <LiveVideo video={video} cam={cam} st={st} setSt={setSt} tick={tick} setTick={setTick} /> : <SnapImg cam={cam} />}
        {on && st.phase === 'playing' && <span className="feed-live"><i />LIVE</span>}
        {flash > 0 && <i key={flash} className="feed-flash" onAnimationEnd={() => setFlash(0)} />}
      </div>
      <footer className="feed-act">
        <button onClick={() => onOpen(cam.id)}><Icon n="play" /><span>Смотреть</span></button>
        <button onClick={() => onOpen(cam.id, 'archive')}><Icon n="film" /><span>Архив</span></button>
        <button onClick={take}><Icon n="camera" /><span>Снимок</span></button>
      </footer>
    </article>
  );
}

// «Изменить порядок»: drag by the handle or use the arrows
function Reorder({ cams, onSave, onDone }) {
  const [list, setList] = useState(cams.map(c => c.id));
  const [drag, setDrag] = useState(null);
  const rows = useRef({});
  const moveTo = (id, to) => setList(l => { const a = l.filter(x => x !== id); a.splice(clampV(to, 0, a.length), 0, id); return a; });
  const grip = id => e => {
    e.preventDefault(); const el = e.currentTarget; el.setPointerCapture(e.pointerId); setDrag(id);
    const mv = ev => {
      const ids = Object.keys(rows.current).filter(k => rows.current[k]);
      let to = 0;
      for (const k of ids) { if (k === id) continue; const r = rows.current[k].getBoundingClientRect(); if (ev.clientY > r.top + r.height / 2) to++; }
      moveTo(id, to);
    };
    const up = () => { setDrag(null); el.removeEventListener('pointermove', mv); el.removeEventListener('pointerup', up); el.removeEventListener('pointercancel', up); };
    el.addEventListener('pointermove', mv); el.addEventListener('pointerup', up); el.addEventListener('pointercancel', up);
  };
  const name = id => (cams.find(c => c.id === id) || {}).name;
  return <div className="reorder">
    <div className="reorder-head"><span className="hint-line" style={{ padding: 0 }}>Перетащи камеры за «≡» в нужном порядке. Порядок запомнится на этом устройстве.</span>
      <button className="btn sm primary" onClick={() => { onSave(list); onDone(); }}>Готово</button></div>
    <div className="reorder-list">{list.map((id, i) => <div key={id} ref={el => { rows.current[id] = el; }} className={'ro-row' + (drag === id ? ' drag' : '')}>
      <CamThumb id={id} />
      <b>{name(id)}</b>
      <button className="ro-arrow" disabled={i === 0} onClick={() => moveTo(id, i - 1)} aria-label="Выше"><Icon n="up2" /></button>
      <button className="ro-arrow" disabled={i === list.length - 1} onClick={() => moveTo(id, i + 1)} aria-label="Ниже"><Icon n="down2" /></button>
      <span className="ro-grip" onPointerDown={grip(id)} aria-label="Перетащить"><Icon n="grip" /></span>
    </div>)}</div>
  </div>;
}

function LiveView({ cams: all, onOpen, arm, reload, sub, children }) {
  const [cams, saveOrder] = useCamOrder(all);
  const [view, setView] = useState(() => { const v = lsGet('rr_view', 'feed'); return v === 'feed' ? v : +v || 'feed'; });
  const [live, setLive] = useState(lsGet('rr_live_grid', '1') === '1');
  const [tour, setTour] = useState(false);
  const [page, setPage] = useState(0);
  const [ordering, setOrdering] = useState(false);
  const [hidden, setHidden] = useState(document.hidden);
  const box = useRef(null);
  useEffect(() => { const h = () => setHidden(document.hidden); document.addEventListener('visibilitychange', h); return () => document.removeEventListener('visibilitychange', h); }, []);
  const grid = view !== 'feed';
  const per = grid ? view : cams.length || 1;
  const pages = Math.max(1, Math.ceil(cams.length / per));
  useEffect(() => { if (page >= pages) setPage(0); }, [pages]);
  useEffect(() => {
    if (!tour || pages < 2) return;
    const t = setInterval(() => setPage(p => (p + 1) % pages), 15000);
    return () => clearInterval(t);
  }, [tour, pages]);
  const shown = grid ? cams.slice(page * per, page * per + per) : cams;
  const cols = grid ? Math.sqrt(view) : 0;
  const pick = v => { setView(v); lsSet('rr_view', String(v)); setPage(0); };
  const full = () => { const el = box.current; if (el && el.requestFullscreen) el.requestFullscreen().catch(() => {}); };
  const playing = live && !hidden;
  const menu = [
    { header: 'Вид' },
    ...VIEWS.map(v => ({ icon: v.icon, label: v.label, sub: v.sub, on: view === v.value, onClick: () => pick(v.value) })),
    { sep: true },
    { icon: 'play', label: 'Живое видео', sub: live ? 'кадры движутся' : 'только снимки раз в 20 с — меньше нагрузка', on: live, onClick: () => { setLive(!live); lsSet('rr_live_grid', live ? '0' : '1'); } },
    grid && pages > 1 && { icon: 'refresh', label: 'Карусель', sub: 'листать страницы сетки каждые 15 с', on: tour, onClick: () => setTour(!tour) },
    { icon: 'grip', label: 'Изменить порядок камер', onClick: () => setOrdering(true) },
    grid && { icon: 'full', label: 'Во весь экран', onClick: full },
  ];
  return (
    <div className="lv">
      <div className="page-head">
        <div><h2>Просмотр</h2><span className="ph-sub">{sub}</span></div>
        <div className="ph-tools">
          <GuardButton mode={arm} onChanged={reload} />
          <MenuButton className="icon-btn ph-more" title="Просмотр" items={menu} />
        </div>
      </div>
      {children}
      {ordering ? <Reorder cams={cams} onSave={saveOrder} onDone={() => setOrdering(false)} /> : grid ? <>
        {pages > 1 && <div className="lv-pages">
          <button className="icon-btn" onClick={() => setPage((page - 1 + pages) % pages)} aria-label="Назад"><Icon n="back" /></button>
          <span>{page + 1} из {pages}</span>
          <button className="icon-btn" onClick={() => setPage((page + 1) % pages)} aria-label="Дальше"><Icon n="chev" /></button>
        </div>}
        <div ref={box} className="lv-grid fixed" style={{ gridTemplateColumns: `repeat(${cols}, 1fr)` }}>
          {shown.map(c => <LiveCell key={c.id + (playing ? '-l' : '-s')} cam={c} onOpen={onOpen} live={playing} />)}
          {Array.from({ length: per - shown.length }).map((_, i) => <div key={'e' + i} className="lv-cell empty" />)}
        </div>
      </> : <div className="feed">{shown.map((c, i) => <FeedCard key={c.id} cam={c} onOpen={onOpen} live={playing} index={i} />)}</div>}
    </div>
  );
}
