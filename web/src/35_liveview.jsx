// «Просмотр»: one card of this recorder (its name is set in Настройки → О программе), like Tiandy's app:
// up to 9 cameras on a page, swipe left/right for the next nine; tap selects a camera (outline in the system colour),
// double tap opens it alone inside the card (swipe = next camera), double tap again — back to all cameras.
// Under the card: Стоп / Превью, Архив of the selected camera, «Ещё» — the recorder page with the full toolbar and the channel list.

function useCamOrder(cams) {
  const [order, setOrder] = useState(() => { try { return JSON.parse(lsGet('rr_cam_order', '[]')) || []; } catch (e) { return []; } });
  const save = ids => { setOrder(ids); lsSet('rr_cam_order', JSON.stringify(ids)); };
  const idx = id => { const i = order.indexOf(id); return i < 0 ? 1e6 : i; };
  const sorted = cams.slice().sort((a, b) => idx(a.id) - idx(b.id) || cams.indexOf(a) - cams.indexOf(b));
  return [sorted, save];
}

function useFavs() {
  const [favs, setFavs] = useState(() => { try { return JSON.parse(lsGet('rr_fav', '[]')) || []; } catch (e) { return []; } });
  const toggle = id => setFavs(f => { const n = f.includes(id) ? f.filter(x => x !== id) : [...f, id]; lsSet('rr_fav', JSON.stringify(n)); return n; });
  return [favs, toggle];
}

function useHidden() {
  const [hidden, setHidden] = useState(document.hidden);
  useEffect(() => { const h = () => setHidden(document.hidden); document.addEventListener('visibilitychange', h); return () => document.removeEventListener('visibilitychange', h); }, []);
  return hidden;
}

function LiveVideo({ video, cam, st, setSt, tick, setTick, quality, muted }) {
  useHls(video, cam.id, quality || 'sub', tick, setSt);
  useEffect(() => {
    if (st.phase !== 'error') return;
    const t = setTimeout(() => setTick(x => x + 1), 10000);
    return () => clearTimeout(t);
  }, [st.phase]);
  useEffect(() => { const v = video.current; if (v) { v.muted = muted !== false; if (muted === false) v.play().catch(() => {}); } }, [muted]);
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

function NvrCell({ cam, sel, live, quality, muted, tick, onDown, onUp }) {
  const video = useRef(null);
  const [st, setSt] = useState({ phase: 'starting', error: '' });
  const [t2, setT2] = useState(0);
  const off = cam.online === false;
  return (
    <div className={'nvr-cell' + (sel ? ' picked' : '') + (off ? ' off' : '')} onPointerDown={onDown} onPointerUp={onUp}>
      {live ? <LiveVideo key={tick}video={video} cam={cam} st={st} setSt={setSt} tick={t2} setTick={setT2} quality={quality} muted={muted} /> : <SnapImg cam={cam} />}
      <span className="nvr-label">{cam.rec && cam.rec.state === 'recording' && <i className="nvr-rec" />}{cam.name}</span>
      {cam.motionState && cam.motionState.moving && <span className="nvr-motion">движение</span>}
      {off && <span className="nvr-offline">нет связи</span>}
    </div>
  );
}

const NVR_PER = 9;
function nvrPages(cams, single) {
  if (single) return cams.map(c => [c]);
  const out = [];
  for (let i = 0; i < cams.length; i += NVR_PER) out.push(cams.slice(i, i + NVR_PER));
  return out.length ? out : [[]];
}

// The wall of one recorder: pages scroll sideways (scroll-snap), only the visible page plays live.
function NvrWall({ cams, sel, setSel, single, setSingle, live, quality, sound, tick, wallRef }) {
  const box = useRef(null);
  const pages = nvrPages(cams, single);
  const cols = single ? 1 : cams.length <= 1 ? 1 : cams.length <= 4 ? 2 : 3;
  const per = cols * cols;
  const at = Math.max(0, cams.findIndex(c => c.id === sel));
  const want = single ? at : Math.floor(at / NVR_PER);
  const [cur, setCur] = useState(want);
  const curRef = useRef(want);
  const go = (i, smooth) => {
    const el = box.current; if (!el) return;
    i = clampV(i, 0, pages.length - 1);
    if (smooth) el.scrollTo({ left: i * el.clientWidth, behavior: 'smooth' }); else el.scrollLeft = i * el.clientWidth;
    curRef.current = i; setCur(i);
  };
  // switching grid ↔ one camera (or a new camera list): show the page with the selected camera
  React.useLayoutEffect(() => { go(want, false); }, [single, cams.length]);
  useEffect(() => {
    const el = box.current; if (!el || !window.ResizeObserver) return;
    const ro = new ResizeObserver(() => { el.scrollLeft = curRef.current * el.clientWidth; });
    ro.observe(el); return () => ro.disconnect();
  }, []);
  const onScroll = () => {
    const el = box.current; const i = Math.round(el.scrollLeft / Math.max(1, el.clientWidth));
    if (i === curRef.current) return;
    curRef.current = i; setCur(i);
    if (single && pages[i] && pages[i][0]) setSel(pages[i][0].id);
  };
  // tap = select, double tap = this camera alone / back to all (own detection: dblclick is unreliable on phones)
  const tap = useRef({ at: 0 });
  const down = e => { tap.current.x = e.clientX; tap.current.y = e.clientY; };
  const up = id => e => {
    const t = tap.current;
    if (Math.hypot(e.clientX - t.x, e.clientY - t.y) > 12) return;           // it was a swipe
    const now = Date.now();
    if (t.last === id && now - t.at < 330) { t.at = 0; setSel(id); setSingle(!single); return; }
    t.last = id; t.at = now; setSel(id);
  };
  return (
    <div className={'nvr-wall' + (single ? ' one' : '')} ref={wallRef}>
      <div className="nvr-pages" ref={box} onScroll={onScroll}>
        {pages.map((pg, i) => <div key={single ? pg[0].id : 'p' + i} className="nvr-page" style={{ gridTemplateColumns: `repeat(${cols}, 1fr)`, gridTemplateRows: `repeat(${cols}, 1fr)` }}>
          {pg.map(c => <NvrCell key={c.id} cam={c} sel={!single && c.id === sel} live={live && i === cur} quality={single ? quality : 'sub'}
            muted={!(sound && c.id === sel)} tick={tick} onDown={down} onUp={up(c.id)} />)}
          {!single && Array.from({ length: per - pg.length }).map((_, k) => <div key={'e' + k} className="nvr-cell empty" />)}
        </div>)}
      </div>
      {pages.length > 1 && <>
        <button className="nvr-arrow l" disabled={cur === 0} onClick={() => go(cur - 1, true)} aria-label="Назад"><Icon n="back" /></button>
        <button className="nvr-arrow r" disabled={cur >= pages.length - 1} onClick={() => go(cur + 1, true)} aria-label="Дальше"><Icon n="chev" /></button>
        <div className="nvr-dots">{pages.length <= 12 ? pages.map((_, i) => <i key={i} className={i === cur ? 'on' : ''} />) : <span>{cur + 1} / {pages.length}</span>}</div>
      </>}
    </div>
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

function nvrStatus(cams) {
  const on = cams.filter(c => c.online).length;
  return on + ' из ' + cams.length + ' ' + (cams.length % 10 === 1 && cams.length % 100 !== 11 ? 'камеры' : 'камер');
}

// The recorder page («Ещё»): the same wall, a dark toolbar (звук, сетка / одна, SD / HD, весь экран),
// the actions of the selected camera and the list of channels (избранное, настройки камеры).
function NvrPage({ name, cams, favs, toggleFav, sel, setSel, single, setSingle, onClose, onOpen, onEdit, onRecSettings, admin, paused, live }) {
  const [quality, setQuality] = useState(lsGet('rr_q', 'sub'));
  const [sound, setSound] = useState(false);
  const [tick, setTick] = useState(0);
  const [panel, setPanel] = useState('');
  const [gallery, setGallery] = useState(false);
  const [flash, setFlash] = useState(0);
  const [shot, setShot] = useState(null);
  const [ptz, setPtz] = useState(null);
  const hidden = useHidden();
  const wall = useRef(null);
  const cam = cams.find(c => c.id === sel) || cams[0];
  useEffect(() => { document.documentElement.classList.add('viewer-open'); return () => document.documentElement.classList.remove('viewer-open'); }, []);
  useEffect(() => { setPtz(null); setPanel(''); if (cam && !cam.demo) api('GET', 'cameras/' + cam.id + '/ptz').then(setPtz).catch(() => setPtz({ ptz: false })); }, [cam && cam.id]);
  useEffect(() => {
    const k = e => { if (e.key === 'Escape') { if (panel) setPanel(''); else onClose(); } };
    document.addEventListener('keydown', k); return () => document.removeEventListener('keydown', k);
  }, [panel]);
  useEffect(() => { if (!shot) return; const t = setTimeout(() => setShot(null), 6000); return () => clearTimeout(t); }, [shot && shot.n]);
  const take = async () => {
    if (!cam) return; setFlash(Date.now());
    try { const r = await api('POST', 'cameras/' + cam.id + '/snapshot'); setShot({ url: r.url, n: Date.now() }); } catch (e) { toast(e.message, true); }
  };
  const full = () => {
    const el = wall.current; if (!el) return;
    if (el.requestFullscreen) el.requestFullscreen().catch(() => {});
    else { const v = el.querySelector('.nvr-cell.picked video, .nvr-wall.one video'); if (v && v.webkitEnterFullscreen) v.webkitEnterFullscreen(); }
  };
  const acts = [
    { id: 'arch', icon: 'film', label: 'Архив', on: () => onOpen(cam.id, 'archive') },
    { id: 'shot', icon: 'camera', label: 'Снимок', on: take },
    { id: 'ptz', icon: 'joy', label: 'Поворот', on: () => setPanel(panel === 'ptz' ? '' : 'ptz'), show: !!(ptz && ptz.ptz), act: panel === 'ptz' },
    { id: 'light', icon: 'bulb', label: 'Свет', on: () => setPanel(panel === 'light' ? '' : 'light'), act: panel === 'light' },
    { id: 'gal', icon: 'photos', label: 'Снимки', on: () => setGallery(true) },
  ].filter(a => a.show !== false);
  return ReactDOM.createPortal(
    <div className="nvr-full">
      <div className="nvr-bar">
        <button className="nvr-back" onClick={onClose} aria-label="Назад"><Icon n="back" /></button>
        <b>{name}</b>
        {admin && <button className="nvr-hbtn nvr-bset" onClick={onRecSettings} aria-label="Настройки регистратора"><Icon n="gear" /><span>Настройки</span></button>}
      </div>
      <div className="nvr-scroll">
        <div className="nvr-stage">
          <NvrWall cams={cams} sel={cam && cam.id} setSel={setSel} single={single} setSingle={setSingle} live={live && !hidden && !paused} quality={quality} sound={sound} tick={tick} wallRef={wall} />
          {flash > 0 && <i key={flash} className="feed-flash" onAnimationEnd={() => setFlash(0)} />}
          {shot && <button key={shot.n} className="vshot" onClick={() => { setShot(null); setGallery(true); }} aria-label="Открыть снимки"><img src={shot.url} alt="" /></button>}
        </div>
        <div className="nvr-tools">
          <button onClick={() => setSound(!sound)} aria-label="Звук" className={sound ? 'on' : ''}><Icon n={sound ? 'vol' : 'mute'} /></button>
          <button onClick={() => setSingle(!single)} aria-label={single ? 'Все камеры' : 'Одна камера'}><Icon n={single ? 'grid' : 'one'} /></button>
          <button disabled={!single} onClick={() => { const q = quality === 'sub' ? 'main' : 'sub'; setQuality(q); lsSet('rr_q', q); }} className="nvr-q">{quality === 'main' ? 'HD' : 'SD'}</button>
          <button onClick={full} aria-label="Во весь экран"><Icon n="full" /></button>
        </div>
        <div className="nvr-acts" style={{ '--n': acts.length }}>{acts.map(a =>
          <button key={a.id} className={a.act ? 'on' : ''} onClick={a.on}><Icon n={a.icon} /><span>{a.label}</span></button>)}</div>
        <div className="nvr-list">{cams.map(c => {
          const fav = favs.includes(c.id);
          return <div key={c.id} className={'nvr-row' + (c.id === (cam && cam.id) ? ' on' : '') + (c.online === false ? ' off' : '')}
            onClick={() => { setSel(c.id); if (!single) setSingle(true); }}>
            <span className="nvr-thumb"><CamThumb id={c.id} />{c.id === (cam && cam.id) && <em><Icon n="play" />Просмотр</em>}</span>
            <span className="nvr-rname"><b>{c.name}</b><small>{c.online === false ? 'нет связи' : c.rec && c.rec.state === 'recording' ? 'идёт запись' : c.online ? 'на связи' : ''}{c.height ? ' · ' + c.height + 'p' : ''}</small></span>
            <span className="nvr-rbtns">
              <button className={'nvr-chip' + (fav ? ' on' : '')} onClick={e => { e.stopPropagation(); toggleFav(c.id); }}><Icon n="star" /><span>Избранное</span></button>
              {admin && onEdit && <button className="nvr-chip" onClick={e => { e.stopPropagation(); onEdit(c.id); }}><Icon n="gear" /><span>Настройки</span></button>}
            </span>
          </div>;
        })}</div>
      </div>
      {panel === 'ptz' && ptz && <div className="vpanel nvr-panel">
        <div className="vpanel-head"><b>Поворот · {cam.name}</b><button className="vclose" onClick={() => setPanel('')} aria-label="Закрыть"><Icon n="close" /></button></div>
        <Ptz cam={cam} info={ptz} setInfo={setPtz} />
      </div>}
      {panel === 'light' && cam && <div className="nvr-panel-wrap"><LightPanel cam={cam} onClose={() => setPanel('')} /></div>}
      {gallery && cam && <SnapGallery cam={cam} admin={admin} onClose={() => setGallery(false)} />}
    </div>, document.body);
}

function LiveView({ cams: all, onOpen, onEdit, arm, reload, name, admin, paused, onRecSettings, children }) {
  const [ordered, saveOrder] = useCamOrder(all);
  const [favs, toggleFav] = useFavs();
  const [only, setOnly] = useState(lsGet('rr_only_fav', '') === '1');
  const favCams = ordered.filter(c => favs.includes(c.id));
  const cams = only && favCams.length ? favCams : ordered;
  const [live, setLive] = useState(lsGet('rr_live_grid', '1') === '1');
  const [sel0, setSel0] = useState(lsGet('rr_sel', ''));
  const sel = cams.some(c => c.id === sel0) ? sel0 : (cams[0] || {}).id;
  const setSel = id => { setSel0(id); lsSet('rr_sel', id); };
  const [single, setSingle] = useState(false);
  const [ordering, setOrdering] = useState(false);
  const [more, setMore] = useState(false);
  const [tick, setTick] = useState(0);
  const hidden = useHidden();
  const wall = useRef(null);
  const playing = live && !hidden && !paused && !more;
  const full = () => { const el = wall.current; if (el && el.requestFullscreen) el.requestFullscreen().catch(() => {}); };
  const pickOnly = v => { setOnly(v); lsSet('rr_only_fav', v ? '1' : ''); };
  const menu = [
    { icon: 'grip', label: 'Изменить порядок камер', onClick: () => setOrdering(true) },
    { icon: 'full', label: 'Во весь экран', onClick: full },
  ];
  return (
    <div className="lv">
      <div className="page-head">
        <div><h2>Просмотр</h2></div>
        <div className="ph-tools">
          <GuardButton mode={arm} onChanged={reload} />
          <MenuButton className="icon-btn ph-more" title="Просмотр" items={menu} />
        </div>
      </div>
      {favCams.length > 0 && <div className="nvr-seg">
        <button className={!only ? 'on' : ''} onClick={() => pickOnly(false)}>Все камеры</button>
        <button className={only ? 'on' : ''} onClick={() => pickOnly(true)}>Избранное</button>
      </div>}
      {children}
      {ordering ? <Reorder cams={ordered} onSave={saveOrder} onDone={() => setOrdering(false)} /> :
      <article className="nvr-card">
        <header className="nvr-head">
          <span className="nvr-ico"><Icon n="nvr" /></span>
          <span className="nvr-title"><b>{name}</b><small><i className="dot on" />В сети · {nvrStatus(cams)}</small></span>
          <span className="nvr-hacts">
            <button className="nvr-hbtn" onClick={() => { reload(); setTick(t => t + 1); }}><Icon n="refresh" /><span>Обновить</span></button>
            {admin && <button className="nvr-hbtn" onClick={onRecSettings}><Icon n="gear" /><span>Настройки</span></button>}
          </span>
        </header>
        {more ? <div className="nvr-wall nvr-wait" /> :
          <NvrWall cams={cams} sel={sel} setSel={setSel} single={single} setSingle={setSingle} live={playing} quality="sub" sound={false} tick={tick} wallRef={wall} />}
        <footer className="nvr-foot">
          <button onClick={() => { setLive(!live); lsSet('rr_live_grid', live ? '0' : '1'); }}><Icon n={live ? 'stopv' : 'prev'} /><span>{live ? 'Стоп' : 'Превью'}</span></button>
          <button disabled={!sel} onClick={() => onOpen(sel, 'archive')}><Icon n="film" /><span>Архив</span></button>
          <button onClick={() => setMore(true)}><Icon n="more" /><span>Ещё</span></button>
        </footer>
      </article>}
      {!ordering && <p className="nvr-tip">Нажми — выбрать камеру, нажми дважды — открыть её крупно. Листай вбок, чтобы увидеть другие камеры.</p>}
      {more && <NvrPage name={name} cams={cams} favs={favs} toggleFav={toggleFav} sel={sel} setSel={setSel} single={single} setSingle={setSingle}
        onClose={() => setMore(false)} onOpen={onOpen} onEdit={onEdit} onRecSettings={() => { setMore(false); onRecSettings(); }} admin={admin} paused={paused} live={live} />}
    </div>
  );
}
