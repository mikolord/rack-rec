// «Просмотр»: one card of this recorder (its name is set under system settings), like Tiandy's app.
// The cameras fill the card without empty windows (rows of 1–3, every window 16:9; the card height follows); more than 9 —
// pages swiped sideways. Tap selects a camera (outline in the system colour), double tap opens it alone inside the card
// (swipe = next camera), double tap again — back to all. Press and hold a camera, then drag it onto another to swap them.
// Under the card: Стоп / Превью, Архив, «Ещё» — the recorder page (the picture stays on top, the archive opens in it).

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

function LiveVideo({ video, cam, st, setSt, tick, setTick, quality, muted, liveLimit }) {
  React.useLayoutEffect(() => { setSt({ phase: 'starting', error: '' }); }, [cam.id, tick]);
  useHls(video, cam.id, quality || 'sub', tick, setSt, liveLimit);
  useEffect(() => {
    if (st.phase !== 'error') return;
    const t = setTimeout(() => setTick(x => x + 1), 3000);        // a hiccup: start again quickly, the snapshot covers the gap
    return () => clearTimeout(t);
  }, [st.phase]);
  useEffect(() => { const v = video.current; if (v) { v.muted = muted !== false; if (muted === false) v.play().catch(() => {}); } }, [muted]);
  useEffect(() => {
    if (st.phase === 'error') return;
    let last = -1, changed = Date.now();
    const t = setInterval(() => {
      const v = video.current;
      if (!v || document.hidden) { changed = Date.now(); last = -1; return; }
      if (Number.isFinite(v.currentTime) && Math.abs(v.currentTime - last) > .05) { last = v.currentTime; changed = Date.now(); return; }
      if (Date.now() - changed > (st.phase === 'playing' ? 20000 : 30000)) setSt({ phase: 'error', error: 'Поток остановился' });
    }, 5000);
    return () => clearInterval(t);
  }, [cam.id, tick, st.phase]);
  return <>
    {st.phase !== 'playing' && <><SnapImg cam={cam} /><div className="nvr-loading" role="status" aria-label="Загрузка видео"><Spinner /></div></>}
    <video ref={video} playsInline muted={muted !== false} autoPlay onError={e => { if (e.currentTarget.error) setSt({ phase: 'error', error: 'Поток прервался' }); }} onPlaying={() => setSt({ phase: 'playing', error: '' })} style={{ opacity: st.phase === 'playing' ? 1 : 0 }} />
  </>;
}

function SnapImg({ cam, refresh = true }) {
  const [t, setT] = useState(Date.now());
  const [bad, setBad] = useState(false);
  useEffect(() => { if (!refresh) return; const i = setInterval(() => { if (!document.hidden) { setBad(false); setT(Date.now()); } }, 20000); return () => clearInterval(i); }, [refresh]);
  if (bad || !cam.enabled) return <div className="lv-msg"><Icon n="camera" /></div>;
  return <img className="lv-snap" src={`/api/cameras/${cam.id}/snapshot.jpg?t=${t}`} alt="" onError={() => setBad(true)} onLoad={() => setBad(false)} />;
}

const NVR_PER = 25;
// the cameras split into windows by the owner's sizes ([3, 2, 1]); cameras beyond them — windows of up to 9
function nvrPages(cams, single, sizes) {
  if (single) return cams.length ? cams.map(c => [c]) : [[]];
  const out = []; let i = 0;
  for (const k of sizes || []) { if (i >= cams.length) break; const n = clampV(k | 0, 1, NVR_PER); out.push(cams.slice(i, i + n)); i += n; }
  for (; i < cams.length; i += 9) out.push(cams.slice(i, i + 9));
  return out.length ? out : [[]];
}
// The card is always 16:9; n cameras fill it without empty windows: rows of near-equal size, fewer on top
// (3 → 1+2, 5 → 2+3, 7 → 2+2+3). Row heights ∝ 1/k make every window the same shape; the number of rows is chosen
// so that shape is closest to 16:9 (a tie — wider windows, the picture loses a bit of top and bottom, not the sides).
function nvrRows(n, aspect = 16 / 9) {
  if (n <= 1) return [1];
  let best = null;
  for (let r = 1; r <= n; r++) {
    const base = Math.floor(n / r), extra = n % r;
    const rows = Array.from({ length: r }, (_, i) => base + (i >= r - extra ? 1 : 0));
    const S = rows.reduce((a, k) => a + 1 / k, 0), score = Math.abs(Math.log(S * aspect * 9 / 16)) - (S >= 1 ? 1e-6 : 0);
    if (!best || score < best.score) best = { rows, score };
  }
  return best.rows;
}
// -> {boxes: [{x, y, w, h}] in fractions of the page}
function nvrLayout(n, aspect) {
  const rows = nvrRows(n, aspect), hs = rows.map(k => 1 / k), H = hs.reduce((a, b) => a + b, 0);
  const boxes = []; let y = 0;
  rows.forEach((k, i) => { const h = hs[i] / H; for (let j = 0; j < k; j++) boxes.push({ x: j / k, y, w: 1 / k, h }); y += h; });
  return { boxes };
}
const pct = v => (v * 100).toFixed(4) + '%';

function NvrCell({ cam, box, sel, drag, live, previewOnly, onOpen, quality, muted, tick, liveLimit, cellRef, onDown, onUp, onHide, single, ptzInfo, interactive, onStreamState }) {
  const video = useRef(null);
  const [st, setSt] = useState({ phase: 'starting', error: '' });
  const [t2, setT2] = useState(0);
  const [gesturePtz, setGesturePtz] = useState(false), [gestureZoom, setGestureZoom] = useState(1), [gesturePan, setGesturePan] = useState({ x: 0, y: 0 });
  useEffect(() => { let alive = true; setGesturePtz(false); setGestureZoom(1); if (single && live && interactive && !cam.demo && canRight(cam, 'manage')) { if (ptzInfo !== undefined) setGesturePtz(ptzInfo); else api('GET', 'cameras/' + cam.id + '/ptz').then(r => { if (alive) setGesturePtz(r); }).catch(() => {}); } return () => { alive = false; }; }, [cam.id, single, live, interactive, ptzInfo]);
  const off = cam.online === false;
  useEffect(() => {
    if (!onStreamState || !interactive) return;
    onStreamState(cam.id, live ? st.phase : 'preview');
    return () => onStreamState(cam.id, null);
  }, [cam.id, live, st.phase, interactive, onStreamState]);
  return (
    <div ref={cellRef} className={'nvr-cell' + (sel ? ' picked' : '') + (off ? ' off' : '') + (drag ? ' drag' : '')}
      style={{ left: `calc(${pct(box.x)} + 1px)`, top: `calc(${pct(box.y)} + 1px)`, width: `calc(${pct(box.w)} - 2px)`, height: `calc(${pct(box.h)} - 2px)` }}
      onPointerDown={onDown} onPointerUp={onUp} onContextMenu={e => e.preventDefault()}>
      <div className="nvr-gesture-media" style={{ transform: `translate(${gesturePan.x}px, ${gesturePan.y}px) scale(${gestureZoom})` }}>{live ? <LiveVideo key={tick} video={video} cam={cam} st={st} setSt={setSt} tick={t2} setTick={setT2} quality={quality} muted={muted} liveLimit={liveLimit} /> : interactive ? <SnapImg cam={cam} refresh={!single} /> : <div className="lv-msg"><Icon n="camera" /></div>}</div>
      {previewOnly && <button className="nvr-preview-open" onPointerDown={e => e.stopPropagation()} onPointerUp={e => e.stopPropagation()} onClick={e => { e.stopPropagation(); onOpen(); }} aria-label={"Открыть видео: " + cam.name} title="Открыть видео">
        <Icon n="camera" /><span>Снимок</span>
      </button>}
      {single && live && interactive && <CameraGesture key={cam.id} cam={cam} ptz={gesturePtz} onZoom={setGestureZoom} onPan={setGesturePan} />}
      <span className="nvr-label">{cam.rec && cam.rec.state === 'recording' && <i className="nvr-rec" />}{cam.name}</span>
      {cam.motionState && cam.motionState.moving && <span className="nvr-motion">движение</span>}
      {off && <span className="nvr-offline">нет связи</span>}
      {onHide && <button className="nvr-hide" onPointerDown={e => e.stopPropagation()} onClick={e => { e.stopPropagation(); onHide(cam.id); }} aria-label="Скрыть камеру"><i /></button>}
    </div>
  );
}

// The wall of one recorder: pages scroll sideways (scroll-snap), only the visible page plays live.
// editing (after a long press): the windows jiggle, a camera follows the finger at once, «−» hides it; the bar under the card
// sets how many cameras each window holds. Without setEditing (the «Ещё» page) a long press only swaps two cameras.
function NvrWall({ cams, sel, setSel, single, setSingle, live, quality, sound, tick, wallRef, onSwap, sizes, editing, setEditing, onHide, onPage, ptzInfo, liveLimit = 8, onStreamState, desktop = false }) {
  const box = useRef(null);
  const pageEls = useRef({});
  const cellEls = useRef({});
  const pages = nvrPages(cams, single, sizes);
  const sizesKey = pages.map(p => p.length).join(',');
  const [aspect, setAspect] = useState(16 / 9);
  const lays = pages.map(pg => single ? { boxes: [{ x: 0, y: 0, w: 1, h: 1 }] } : nvrLayout(pg.length, aspect));
  const at = Math.max(0, cams.findIndex(c => c.id === sel));
  const want = single ? at : Math.max(0, pages.findIndex(pg => pg.some(c => c.id === sel)));
  const [cur, setCur] = useState(want);
  // The selected camera gets a slot even on grids larger than the server limit.
  const activePage = pages[cur] || [];
  const limit = Number.isFinite(Number(liveLimit)) && Number(liveLimit) > 0 ? clampV(Math.floor(Number(liveLimit)), 1, 25) : 8;
  const eligible = activePage.filter(c => c.enabled !== false && c.online !== false);
  const priority = eligible.find(c => c.id === sel);
  const liveIds = new Set([...(priority ? [priority] : []), ...eligible.filter(c => c !== priority)].slice(0, limit).map(c => c.id));
  // Prepare adjacent small pages only while every stream fits the configured budget.
  for (const i of [cur + 1, cur - 1]) {
    const adjacent = (pages[i] || []).filter(c => c.enabled !== false && c.online !== false);
    if (liveIds.size + adjacent.length <= Math.min(limit, 4)) adjacent.forEach(c => liveIds.add(c.id));
  }
  const curRef = useRef(want);
  const [dragId, setDragId] = useState(null);
  const drag = useRef(null);
  const go = (i, smooth) => {
    const el = box.current; if (!el) return;
    i = clampV(i, 0, pages.length - 1);
    if (smooth) el.scrollTo({ left: i * el.clientWidth, behavior: 'smooth' }); else el.scrollLeft = i * el.clientWidth;
    curRef.current = i; setCur(i); if (onPage) onPage(i);
    if (smooth && pages[i] && pages[i][0]) setSel(pages[i][0].id);
  };
  React.useLayoutEffect(() => { if (want !== curRef.current || box.current && Math.abs(box.current.scrollLeft - want * box.current.clientWidth) > 2) go(want, false); }, [single, cams.length, sizesKey, want]);
  useEffect(() => {
    const el = box.current; if (!el || !window.ResizeObserver) return;
    const ro = new ResizeObserver(() => {
      el.scrollLeft = curRef.current * el.clientWidth;
      if (desktop && el.clientHeight && el.clientWidth) setAspect(el.clientWidth / el.clientHeight);
    });
    ro.observe(el);
    const tm = e => { if (drag.current) e.preventDefault(); };          // while dragging a camera the page must not scroll
    el.addEventListener('touchmove', tm, { passive: false });
    return () => { ro.disconnect(); el.removeEventListener('touchmove', tm); };
  }, []);
  const onScroll = () => {
    const el = box.current; const i = Math.round(el.scrollLeft / Math.max(1, el.clientWidth));
    if (i === curRef.current) return;
    curRef.current = i; setCur(i); if (onPage) onPage(i);
    if (pages[i] && pages[i][0] && !pages[i].some(c => c.id === sel)) setSel(pages[i][0].id);
  };

  // where a camera sits (layout, without the finger's offset) on its page, in screen pixels
  const where = useRef({});
  where.current = {};
  pages.forEach((pg, i) => pg.forEach((c, k) => { where.current[c.id] = { page: i, box: lays[i].boxes[k] }; }));
  const slot = id => {
    const w = where.current[id], pe = w && pageEls.current[w.page]; if (!pe) return null;
    const r = pe.getBoundingClientRect();
    return { left: r.left + w.box.x * r.width, top: r.top + w.box.y * r.height, width: w.box.w * r.width, height: w.box.h * r.height, page: r, pageNo: w.page };
  };
  const follow = () => {
    const d = drag.current; if (!d) return;
    const s = slot(d.id), el = cellEls.current[d.id]; if (!s || !el) return;
    el.style.transform = `translate(${d.px - d.ox - s.left}px, ${d.py - d.oy - s.top}px) scale(1.06)`;
  };
  React.useLayoutEffect(follow);                                          // after a swap the camera stays under the finger

  // tap = select, double tap = this camera alone / back to all; press and hold = drag to swap
  const tap = useRef({ at: 0 });
  const down = id => e => {
    const t = tap.current;
    t.x = e.clientX; t.y = e.clientY; t.dragged = false; clearTimeout(t.timer);
    if (single) return;
    if (!onSwap && !setEditing) return;
    const pid = e.pointerId, target = e.currentTarget;
    const start = () => {
      if (!editing && setEditing) { setEditing(true); if (single) setSingle(false); }
      if (!onSwap || single) { t.dragged = true; if (navigator.vibrate) navigator.vibrate(12); return; }
      const el = cellEls.current[id]; if (!el) return;
      const r = el.getBoundingClientRect();
      drag.current = { id, ox: t.x - r.left, oy: t.y - r.top, px: t.x, py: t.y, last: null };
      t.dragged = true;
      try { target.setPointerCapture(pid); } catch (x) { }
      if (navigator.vibrate) navigator.vibrate(12);
      setSel(id); setDragId(id);
      const mv = ev => {
        const d = drag.current; d.px = ev.clientX; d.py = ev.clientY; follow();
        const s = slot(id); if (!s) return;
        const fx = (ev.clientX - s.page.left) / s.page.width, fy = (ev.clientY - s.page.top) / s.page.height;
        const hit = Object.keys(where.current).find(k => { const w = where.current[k]; return k !== id && w.page === s.pageNo && fx >= w.box.x && fx < w.box.x + w.box.w && fy >= w.box.y && fy < w.box.y + w.box.h; });
        if (!hit) { d.last = null; return; }
        if (hit !== d.last) { d.last = hit; onSwap(id, hit); if (navigator.vibrate) navigator.vibrate(6); }
      };
      const end = () => {
        removeEventListener('pointermove', mv); removeEventListener('pointerup', end); removeEventListener('pointercancel', end);
        const el2 = cellEls.current[id];
        drag.current = null; setDragId(null);
        if (el2) { el2.classList.add('drop'); el2.style.transform = ''; setTimeout(() => el2.classList.remove('drop'), 320); }
      };
      addEventListener('pointermove', mv); addEventListener('pointerup', end); addEventListener('pointercancel', end);
    };
    if (editing) { if (e.pointerType === 'mouse' && e.button) return; start(); } else t.timer = setTimeout(start, 420);
  };
  const move = e => { const t = tap.current; if (!drag.current && Math.hypot(e.clientX - t.x, e.clientY - t.y) > 10) clearTimeout(t.timer); };
  const cancel = () => clearTimeout(tap.current.timer);
  const up = id => e => {
    const t = tap.current; clearTimeout(t.timer);
    if (t.dragged || Math.hypot(e.clientX - t.x, e.clientY - t.y) > 12) return;     // a drag or a swipe
    const now = Date.now();
    if (t.last === id && now - t.at < 330) { t.at = 0; setSel(id); setSingle(!single); return; }
    t.last = id; t.at = now; setSel(id);
  };
  return (
    <div className={'nvr-wall' + (single ? ' one' : '') + (dragId ? ' dragging' : '') + (editing ? ' editing' : '')} ref={wallRef}>
      <div className="nvr-pages" ref={box} onScroll={onScroll} onPointerMove={move} onPointerCancel={cancel}>
        {pages.map((pg, i) => <div key={single ? pg[0].id : 'p' + i} className="nvr-page" ref={el => { pageEls.current[i] = el; }}>
          {pg.map((c, k) => <NvrCell key={c.id} cam={c} box={lays[i].boxes[k]} sel={!single && c.id === sel} drag={dragId === c.id}
            live={live && liveIds.has(c.id)} previewOnly={live && i === cur && !liveIds.has(c.id) && c.online !== false} onOpen={() => { setSel(c.id); setSingle(true); }} quality={sound && c.id === sel ? 'main' : single || (desktop && c.id === sel) ? quality : 'sub'} muted={!(sound && c.id === sel)} tick={tick}
            liveLimit={limit} onStreamState={onStreamState} single={single} interactive={i === cur} ptzInfo={c.id === sel ? ptzInfo : undefined} cellRef={el => { cellEls.current[c.id] = el; }} onDown={down(c.id)} onUp={up(c.id)} onHide={editing && onHide ? onHide : null} />)}
        </div>)}
      </div>
      {pages.length > 1 && <>
        <button className="nvr-arrow l" disabled={cur === 0} onClick={() => go(cur - 1, true)} aria-label="Назад"><Icon n="back" /></button>
        <button className="nvr-arrow r" disabled={cur >= pages.length - 1} onClick={() => go(cur + 1, true)} aria-label="Дальше"><Icon n="chev" /></button>
        <div className="nvr-dots">{pages.length <= 12 ? pages.map((_, i) => <i key={i} className={i === cur ? 'on' : ''} onClick={() => go(i, true)} />) : <span>{cur + 1} / {pages.length}</span>}</div>
      </>}
    </div>
  );
}

// «Изменить порядок»: drag by the handle or use the arrows
function Reorder({ cams, onSave, onDone, prefix = '' }) {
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
      <CamThumb id={id} prefix={prefix} />
      <b>{name(id)}</b>
      <button className="ro-arrow" disabled={i === 0} onClick={() => moveTo(id, i - 1)} aria-label="Выше"><Icon n="up2" /></button>
      <button className="ro-arrow" disabled={i === list.length - 1} onClick={() => moveTo(id, i + 1)} aria-label="Ниже"><Icon n="down2" /></button>
      <span className="ro-grip" onPointerDown={grip(id)} aria-label="Перетащить"><Icon n="grip" /></span>
    </div>)}</div>
  </div>;
}

function nvrStatus(cams) {
  const on = cams.filter(c => c.online).length;
  if (cams.some(c => c.online == null)) return 'проверяю камеры…';
  return on + ' из ' + cams.length + ' ' + (cams.length % 10 === 1 && cams.length % 100 !== 11 ? 'камеры' : 'камер');
}

// leaves with an animation: state goes true → 'out' → false
function useLeave(ms) {
  const [v, setV] = useState(false);
  const open = x => setV(x === undefined ? true : x);
  const close = () => { setV(o => o ? 'out' : o); setTimeout(() => setV(false), ms); };
  return [v, open, close];
}

// The recorder page («Ещё»): the picture, the dark toolbar and the actions stay on top, only the channel list scrolls.
// «Архив» opens right here: the archive of the selected camera slides in, a strip of cameras switches between them.
function NvrPage({ name, cams, favs, toggleFav, sel, setSel, single, setSingle, onClose, onEdit, onRecSettings, onSwap, admin, paused, live, start, sizes, liveLimit }) {
  const [quality, setQuality] = useState(lsGet('rr_q', 'sub'));
  const [sound, setSound] = useState(false);
  const [panel, setPanel] = useState('');
  const [gallery, setGallery] = useState(false);
  const [flash, setFlash] = useState(0);
  const [shot, setShot] = useState(null);
  const [ptz, setPtz] = useState(null);
  const [lightInfo, setLightInfo] = useState(null);
  const [arch, openArch, closeArch] = useLeave(260);
  const [leaving, setLeaving] = useState(false);
  const hidden = useHidden();
  const wall = useRef(null);
  const cam = cams.find(c => c.id === sel) || cams[0];
  useEffect(() => { if (start === 'archive') openArch(); }, []);
  useEffect(() => { document.documentElement.classList.add('viewer-open'); return () => document.documentElement.classList.remove('viewer-open'); }, []);
  useEffect(() => { let alive = true; setPtz(null); setLightInfo(null); setPanel(''); if (cam && canRight(cam, 'manage')) { if (!cam.demo) api('GET', 'cameras/' + cam.id + '/ptz').then(r => { if (alive) setPtz(r); }).catch(() => {}); api('GET', 'cameras/' + cam.id + '/light').then(r => { if (alive) setLightInfo(r); }).catch(() => {}); } return () => { alive = false; }; }, [cam && cam.id]);
  // the archive and the live picture don't need both: when the archive opens we stop the live streams,
  // otherwise the NAS keeps transcoding for nobody and the archive crawls
  const leave = () => { setLeaving(true); setTimeout(onClose, 240); };
  const back = () => { if (panel) setPanel(''); else if (arch === true) closeArch(); else leave(); };
  useEffect(() => {
    const k = e => { if (e.key === 'Escape' && !document.fullscreenElement) back(); };
    document.addEventListener('keydown', k); return () => document.removeEventListener('keydown', k);
  }, [panel, arch]);
  useEffect(() => { if (!shot) return; const t = setTimeout(() => setShot(null), 6000); return () => clearTimeout(t); }, [shot && shot.n]);
  const take = async () => {
    if (!cam) return; setFlash(Date.now());
    try { const r = await api('POST', 'cameras/' + cam.id + '/snapshot'); setShot({ url: r.url, n: Date.now() }); } catch (e) { toast(e.message, true); }
  };
  const full = () => {
    const el = wall.current; if (!el) return;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    else if (el.requestFullscreen) el.requestFullscreen().catch(() => {});
    else { const v = el.querySelector('.nvr-cell.picked video, .nvr-wall.one video'); if (v && v.webkitEnterFullscreen) v.webkitEnterFullscreen(); }
  };
  const toggleSound = () => {
    const next = !sound;
    const v = wall.current && wall.current.querySelector('.nvr-cell.picked video, .nvr-wall.one video');
    if (v) {
      v.muted = !next;
      if (next) v.play().catch(() => {});
    }
    setSound(next);
  };
  const acts = [
    { id: 'arch', icon: 'film', label: 'Архив', on: () => { setPanel(''); openArch(); }, show: canRight(cam, 'archive') },
    { id: 'shot', icon: 'camera', label: 'Снимок', on: take, show: canRight(cam, 'manage') },
    { id: 'ptz', icon: 'joy', label: 'Поворот', on: () => setPanel(panel === 'ptz' ? '' : 'ptz'), show: !!(ptz && ptz.ptz && ptz.pan_tilt !== false && canRight(cam, 'manage')), act: panel === 'ptz' },
    { id: 'light', icon: 'bulb', label: 'Свет', on: () => setPanel(panel === 'light' ? '' : 'light'), show: canRight(cam, 'manage') && hasCameraLight(cam, lightInfo), act: panel === 'light' },
    { id: 'gal', icon: 'photos', label: 'Снимки', on: () => setGallery(true) },
  ].filter(a => a.show !== false);
  const inArch = !!arch;
  return ReactDOM.createPortal(
    <div className={'nvr-full' + (leaving ? ' out' : '')}>
      <div className="nvr-bar">
        <button className="nvr-back" onClick={back} aria-label="Назад"><Icon n="back" /></button>
        <b key={inArch ? 'a' : 'l'} className="nvr-btitle">{inArch ? <>Архив<small>{name}{cam ? ' · ' + cam.name : ''}</small></> : name}</b>
        {!inArch && admin && <button className="nvr-hbtn nvr-bset" onClick={onRecSettings} aria-label="Настройки регистратора"><Icon n="gear" /><span>Настройки</span></button>}
      </div>
      <div className="nvr-body">
        <div className={'nvr-live' + (inArch ? ' away' : '')}>
          <div className="nvr-top">
            <div className="nvr-stage">
              <NvrWall cams={cams} sel={cam && cam.id} setSel={setSel} single={single} setSingle={setSingle} live={live && !hidden && !paused && !inArch}
                quality={quality} sound={sound} tick={0} wallRef={wall} onSwap={onSwap} sizes={sizes} ptzInfo={ptz} liveLimit={liveLimit} />
              {flash > 0 && <i key={flash} className="feed-flash" onAnimationEnd={() => setFlash(0)} />}
              {shot && <button key={shot.n} className="vshot" onClick={() => { setShot(null); setGallery(true); }} aria-label="Открыть снимки"><img src={shot.url} alt="" /></button>}
            </div>
            <div className="nvr-tools">
              <button onClick={toggleSound} aria-label={sound ? "Выключить звук" : "Включить звук"} aria-pressed={sound} className={sound ? 'on' : ''}><Icon n={sound ? 'vol' : 'mute'} /></button>
              <button onClick={() => setSingle(!single)} aria-label={single ? 'Все камеры' : 'Одна камера'}><Icon n={single ? 'grid' : 'one'} /></button>
              <button disabled={!single || sound} onClick={() => { const q = quality === 'sub' ? 'main' : 'sub'; setQuality(q); lsSet('rr_q', q); }} className="nvr-q">{sound || quality === 'main' ? 'HD' : 'SD'}</button>
              <button onClick={full} aria-label="Во весь экран"><Icon n="full" /></button>
            </div>
            <div className="nvr-acts" style={{ '--n': acts.length }}>{acts.map(a =>
              <button key={a.id} className={a.act ? 'on' : ''} onClick={a.on}><Icon n={a.icon} /><span>{a.label}</span></button>)}</div>
          </div>
          <div className="nvr-list">{cams.map((c, i) => {
            const fav = favs.includes(c.id), on = c.id === (cam && cam.id);
            return <div key={c.id} className={'nvr-row' + (on ? ' on' : '') + (c.online === false ? ' off' : '')} style={{ '--k': i }}
              onClick={() => { setSel(c.id); if (!single) setSingle(true); }}>
              <span className="nvr-thumb"><CamThumb id={c.id} />{on && <em><Icon n="play" />Просмотр</em>}</span>
              <span className="nvr-rname"><b>{c.name}</b><small>{c.online === false ? 'нет связи' : c.rec && c.rec.state === 'recording' ? 'идёт запись' : c.online ? 'на связи' : ''}{c.height ? ' · ' + c.height + 'p' : ''}</small></span>
              <span className="nvr-rbtns">
                <button className={'nvr-chip' + (fav ? ' on' : '')} aria-label={fav ? 'Убрать из избранного' : 'В избранное'} aria-pressed={fav} onClick={e => { e.stopPropagation(); toggleFav(c.id); }}><Icon n="star" /></button>
                {admin && onEdit && <button className="nvr-chip" aria-label="Настройки камеры" onClick={e => { e.stopPropagation(); onEdit(c.id); }}><Icon n="gear" /></button>}
              </span>
            </div>;
          })}</div>
        </div>
        {arch && cam && <div className={'nvr-arch' + (arch === 'out' ? ' out' : '')}>
          {cams.length > 1 && <div className="nvr-strip">{cams.map(c =>
            <button key={c.id} className={c.id === cam.id ? 'on' : ''} onClick={() => setSel(c.id)}>
              {c.id === cam.id ? <CamThumb id={c.id} /> : <span className="cthumb"><Icon n="camera" /></span>}
              <span>{c.name}</span></button>)}</div>}
          <div className="nvr-arch-in" key={cam.id}><ArchivePlayer cam={cam} admin={admin} embedded /></div>
        </div>}
      </div>
      {panel === 'ptz' && ptz && <div className="vpanel nvr-panel">
        <div className="vpanel-head"><b>Поворот · {cam.name}</b><button className="vclose" onClick={() => setPanel('')} aria-label="Закрыть"><Icon n="close" /></button></div>
        <Ptz cam={cam} info={ptz} setInfo={setPtz} admin={admin} />
      </div>}
      {panel === 'light' && cam && <LightPanel cam={cam} onClose={() => setPanel('')} />}
      {gallery && cam && <SnapGallery cam={cam} admin={admin} onClose={() => setGallery(false)} />}
    </div>, document.body);
}

const lsJson = (k, d) => { try { const v = JSON.parse(lsGet(k, '')); return v == null ? d : v; } catch (e) { return d; } };

function LiveView({ s, cams: all, onEdit, arm, reload, name, admin, paused, offline, onRecSettings, children, desktop, tabs, setTab, theme, toggleTheme, onSeek, demoView, onEmptyDemoClose, preview, demoId }) {
  const [ordered, saveOrder] = useCamOrder(all);
  const [favs, toggleFav] = useFavs();
  const [only, setOnly] = useState(lsGet('rr_only_fav', '') === '1');
  const [hiddenIds, setHiddenIds] = useState(() => lsJson('rr_hidden', []));
  const favCams = ordered.filter(c => favs.includes(c.id));
  const fav = only && favCams.length > 0;
  const key = fav ? 'fav' : 'all';
  const cams = (fav ? favCams : ordered).filter(c => !hiddenIds.includes(c.id));
  const hiddenCams = ordered.filter(c => hiddenIds.includes(c.id) && (!fav || favs.includes(c.id)));
  const [live, setLive] = useState(lsGet('rr_live_grid', '1') === '1');
  // «Все камеры» and «Избранное» keep their own selection, «one camera» state and window sizes
  const [sels, setSels] = useState(() => ({ all: lsGet('rr_sel', ''), fav: lsGet('rr_sel_fav', '') }));
  const [singles, setSingles] = useState({ all: false, fav: false });
  const [sizesMap, setSizesMap] = useState(() => ({ all: lsJson('rr_pages_all', []), fav: lsJson('rr_pages_fav', []) }));
  const [gridMap, setGridMap] = useState(() => ({ all: lsGet('rr_grid_all', '') || (lsJson('rr_pages_all', []).length ? 'custom' : 'auto'), fav: lsGet('rr_grid_fav', '') || (lsJson('rr_pages_fav', []).length ? 'custom' : 'auto') }));
  const sel = cams.some(c => c.id === sels[key]) ? sels[key] : (cams[0] || {}).id;
  const setSel = id => { setSels(o => ({ ...o, [key]: id })); lsSet(fav ? 'rr_sel_fav' : 'rr_sel', id); };
  const single = singles[key];
  const setSingle = v => setSingles(o => ({ ...o, [key]: v }));
  const setGridChoice = v => { setGridMap(o => ({ ...o, [key]: v })); lsSet('rr_grid_' + key, v); };
  const setSizes = v => { setSizesMap(o => ({ ...o, [key]: v })); lsSet('rr_pages_' + key, JSON.stringify(v)); setGridChoice('custom'); };
  const [editing, setEditing] = useState(false);
  const [page, setPage] = useState(0);
  const [quick, setQuick] = useState(false);
  const phoneFeed = useWide('(max-width: 760px)') || !!preview;
  const validFeed = v => ['classic', 'tiles', 'feed', 'mosaic'].includes(v) ? v : 'classic';
  const [mobileView, setMobileViewState] = useState(() => validFeed(demoView || lsGet('rr_mobile_view', 'classic')));
  const [demoEnabled, setDemoEnabledState] = useState(() => !!demoView || demoRecordersEnabled(s));
  const [pickRecorder, setPickRecorder] = useState(false);
  const [arrangeFeed, setArrangeFeed] = useState(false);
  const [sampleActive, setSampleActive] = useState(() => !!demoView || (demoEnabled && lsGet('rr_mobile_recorder', '').startsWith('demo:')));
  const viewingSample = phoneFeed && mobileView !== 'classic' && demoEnabled && sampleActive;
  const [demoRequest, setDemoRequest] = useState(() => demoView ? 1 : 0);
  const seenDemoIntent = useRef(demoView || '');
  const setMobileView = v => { setMobileViewState(v); lsSet('rr_mobile_view', v); };
  const setDemoEnabled = value => {
    setDemoEnabledState(value); setDemoRecordersEnabled(s, value);
    if (value) { if (mobileView === 'classic') setMobileView('tiles'); setDemoRequest(x => x + 1); }
    else if (onEmptyDemoClose) onEmptyDemoClose();
  };
  useEffect(() => {
    if (!demoView) { seenDemoIntent.current = ''; return; }
    if (seenDemoIntent.current !== demoView) {
      seenDemoIntent.current = demoView;
      setMobileView(validFeed(demoView)); setDemoEnabledState(true); setDemoRecordersEnabled(s, true); setDemoRequest(x => x + 1);
    } else { lsSet('rr_mobile_view', validFeed(demoView)); setDemoRecordersEnabled(s, true); }
  }, [demoView]);
  useEffect(() => { const changed = () => setDemoEnabledState(demoRecordersEnabled(s)); changed(); window.addEventListener('rr-demo-change', changed); return () => window.removeEventListener('rr-demo-change', changed); }, [s]);
  const [fit, setFit] = useState(() => lsGet('rr_desk_fit', 'auto'));
  const [streams, setStreams] = useState({});
  const streamState = useCallback((id, phase) => setStreams(prev => { if ((prev[id] || null) === phase) return prev; const next = { ...prev }; if (phase) next[id] = phase; else delete next[id]; return next; }), []);
  const [more, setMore] = useState(null);           // null | 'live' | 'archive'
  const [tick, setTick] = useState(0);
  const hidden = useHidden();
  const wall = useRef(null);
  const playing = live && !hidden && !paused && !more;
  const pickOnly = v => { setOnly(v); lsSet('rr_only_fav', v ? '1' : ''); setEditing(false); };

  // the order is one list for all views: the cameras of this view take their new places among the slots they occupy
  const putOrder = visIds => {
    const set = new Set(visIds); let k = 0;
    saveOrder(ordered.map(c => set.has(c.id) ? visIds[k++] : c.id));
  };
  const swap = (a, b) => {
    const ids = ordered.map(c => c.id), i = ids.indexOf(a), j = ids.indexOf(b);
    if (i < 0 || j < 0) return;
    ids[i] = b; ids[j] = a; saveOrder(ids);
  };
  // A preset follows added and removed cameras. A custom arrangement retains each window's size.
  const grid = Number(gridMap[key]);
  const sizes = [4, 9, 16, 25].includes(grid) ? Array(Math.ceil(cams.length / grid)).fill(grid) : sizesMap[key];
  const pages = nvrPages(cams, false, sizes);
  const sz = pages.map(p => p.length).filter(Boolean);
  const pg = clampV(page, 0, Math.max(0, sz.length - 1));
  const startOf = (arr, k) => arr.slice(0, k).reduce((a, b) => a + b, 0);
  const pageOf = id => pages.findIndex(p => p.some(c => c.id === id));
  const keepPage = () => { if (pages[pg] && pages[pg][0]) setSel(pages[pg][0].id); };   // the view stays on this window
  const more1 = () => { keepPage(); const n = sz.slice(); if (n[pg] >= NVR_PER || pg + 1 >= n.length) return; n[pg]++; n[pg + 1]--; setSizes(n.filter(Boolean)); };
  const less1 = () => {
    keepPage(); const n = sz.slice(); if (n[pg] <= 1) return; n[pg]--;
    if (pg + 1 < n.length && n[pg + 1] < NVR_PER) n[pg + 1]++; else n.splice(pg + 1, 0, 1);
    setSizes(n);
  };
  const moveTo = dir => {                            // the selected camera to the end of the previous / next (or a new) window
    const i = pageOf(sel), j = i + dir; if (i < 0 || j < 0) return;
    const n = sz.slice(), ids = cams.map(c => c.id);
    if (j < n.length && n[j] >= NVR_PER) { toast('В том окне уже ' + NVR_PER + ' камер', true); return; }
    ids.splice(ids.indexOf(sel), 1); n[i]--;
    if (j >= n.length) n.push(0);
    ids.splice(startOf(n, j) + n[j], 0, sel); n[j]++;
    putOrder(ids); setSizes(n.filter(Boolean));
  };
  const hide = id => {
    const i = pageOf(id), n = sz.slice(); if (i >= 0) n[i]--;
    const h = [...hiddenIds, id]; setHiddenIds(h); lsSet('rr_hidden', JSON.stringify(h)); setSizes(n.filter(Boolean));
  };
  const unhide = id => {
    const n = sz.length ? sz.slice() : [0], ids = cams.map(c => c.id);
    ids.splice(startOf(n, pg) + n[pg], 0, id);
    if (n[pg] < NVR_PER) n[pg]++; else n.splice(pg + 1, 0, 1);
    const h = hiddenIds.filter(x => x !== id); setHiddenIds(h); lsSet('rr_hidden', JSON.stringify(h));
    putOrder(ids); setSizes(n); setSel(id);
  };
  const done = () => { setEditing(false); if (gridMap[key] === 'custom') setSizes(sz); };
  const menu = desktop && !preview ? [
    { header: 'Изображение в сетке' },
    ...[['auto', 'Автоматически'], ['contain', 'Кадр целиком'], ['cover', 'Заполнить окно']].map(([value, label]) => ({
      label, on: fit === value, onClick: () => { setFit(value); lsSet('rr_desk_fit', value); },
    })),
    { sep: true },
    { icon: 'grid', label: 'Настроить окна', sub: 'Размер сетки, порядок и скрытые камеры', onClick: () => { setSingle(false); setEditing(true); } },
  ] : [
    ...(phoneFeed ? [
      { header: 'Вид камер' },
      ...[['classic', 'Обычный'], ['tiles', 'Плитки'], ['feed', 'Лента'], ['mosaic', 'Мозаика']].map(([value, label]) => ({ label, on: mobileView === value, onClick: () => { setEditing(false); setMobileView(value); } })),
      { sep: true },
      vfRecorderList(s, ordered, name, demoEnabled).length > 1 && { icon: 'nvr', label: 'Выбрать регистратор', onClick: () => {
        setEditing(false); if (mobileView === 'classic') setMobileView('tiles'); setPickRecorder(true);
      } },
      { icon: 'camera', label: 'Демо-регистраторы', sub: demoEnabled ? 'Включены · нажми, чтобы выключить' : 'Пример без подключения камер', on: demoEnabled, onClick: () => setDemoEnabled(!demoEnabled) },
      { sep: true },
    ] : [{ header: 'Сортировка' }, { icon: 'nvr', label: 'По регистраторам', sub: 'каждый регистратор своей карточкой', on: true, onClick: () => {} }, { sep: true }]),
    phoneFeed && mobileView !== 'classic' ?
      { icon: 'grid', label: 'Настроить окна', sub: 'Порядок и видимость камер в этом виде', onClick: () => setArrangeFeed(true) } :
      { icon: 'grid', label: 'Настроить окна', sub: 'Сетка, порядок и скрытые камеры', onClick: () => { setSingle(false); setEditing(true); } },
  ];
  const setGrid = count => {
    setSingle(false);
    setSizes(count ? Array.from({ length: Math.ceil(cams.length / count) }, (_, i) => Math.min(count, cams.length - i * count)) : []);
    setGridChoice(count ? String(count) : 'auto');
    const index = Math.max(0, cams.findIndex(c => c.id === sel));
    setPage(Math.floor(index / (count || 9)));
  };
  const fullWall = () => {
    const el = wall.current;
    if (!el) return;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    else if (el.requestFullscreen) el.requestFullscreen().catch(() => {});
    else { const v = el.querySelector('.nvr-cell.picked video, .nvr-wall.one video'); if (v && v.webkitEnterFullscreen) v.webkitEnterFullscreen(); }
  };
  useEffect(() => {
    const onKey = e => {
      if (preview || more || quick || editing || paused || e.defaultPrevented || document.querySelector('.pop, .sheet, .vpanel, [role="dialog"]') || e.altKey || e.ctrlKey || e.metaKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable) return;
      if (e.target.closest('button') && e.key !== 'Escape' && !(desktop && (e.key === 'f' || e.key === 'F' || (e.target.closest('.vd-open-channel') && e.key.startsWith('Arrow'))))) return;
      if (e.key === 'f' || e.key === 'F') { e.preventDefault(); fullWall(); }
      else if (e.key === 'Enter' && sel) { e.preventDefault(); setSingle(!single); }
      else if (e.key === 'Escape' && single && !document.fullscreenElement) setSingle(false);
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        const i = cams.findIndex(c => c.id === sel), next = clampV(i + (e.key === 'ArrowRight' ? 1 : -1), 0, cams.length - 1);
        if (cams[next]) { e.preventDefault(); setSel(cams[next].id); }
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [more, quick, paused, editing, sel, single, cams, key, desktop, preview]);
  const selCam = cams.find(c => c.id === sel);
  const selPage = pageOf(sel);
  const quickPanel = quick && <QuickSettings s={s} name={name} onClose={() => setQuick(false)} onMore={sec => { setQuick(false); onRecSettings(sec); }} reload={reload} />;
  const pageHeader = <div className="page-head">
        <div><h2>Просмотр</h2></div>
        <div className="ph-tools">
          {!viewingSample && <GuardButton mode={arm} onChanged={reload} />}
          <MenuButton className="icon-btn ph-more" title="Просмотр" items={menu} />
        </div>
      </div>;
  const editBar = editing && <div className="nvr-edit">
          <div className="ne-presets" aria-label="Камер в окне">
            {[[0, 'Авто'], [4, '2 × 2'], [9, '3 × 3'], [16, '4 × 4'], [25, '5 × 5']].map(([n, l]) =>
              <button key={n} aria-pressed={gridMap[key] === (n ? String(n) : 'auto')} onClick={() => setGrid(n)}>{l}</button>)}
          </div>
          <div className="ne-row">
            <span className="ne-lbl">Окно {pg + 1} из {Math.max(1, sz.length)}</span>
            <span className="ne-step">
              <button onClick={less1} disabled={!sz[pg] || sz[pg] <= 1} aria-label="Меньше камер"><Icon n="minus" /></button>
              <b key={sz[pg]}>{sz[pg] || 0}</b>
              <button onClick={more1} disabled={!sz[pg] || sz[pg] >= NVR_PER || pg + 1 >= sz.length} aria-label="Больше камер"><Icon n="plus" /></button>
            </span>
            <span className="ne-lbl r">{camWord(sz[pg] || 0)} в окне</span>
          </div>
          {selCam && <div className="ne-row ne-move">
            <span className="ne-cam"><CamThumb id={selCam.id} /><b>{selCam.name}</b></span>
            {selPage > 0 && <button className="ne-mv" onClick={() => moveTo(-1)}><Icon n="back" />Окно {selPage}</button>}
            <button className="ne-mv" disabled={sz[selPage] <= 1 && selPage === sz.length - 1} onClick={() => moveTo(1)}>{selPage + 1 < sz.length ? 'Окно ' + (selPage + 2) : 'Новое окно'}<Icon n="chev" /></button>
          </div>}
          {hiddenCams.length > 0 && <div className="ne-hidden">
            <span className="ne-lbl">Скрытые</span>
            {hiddenCams.map(c => <button key={c.id} onClick={() => unhide(c.id)}><CamThumb id={c.id} /><i><Icon n="plus" /></i><span>{c.name}</span></button>)}
          </div>}
          <p className="ne-tip">Тащи камеру, чтобы поменять местами, «−» на камере — скрыть. Число задаёт, сколько камер в этом окне, остальные переходят в следующее.</p>
        </div>;
  const toggleLive = () => { setLive(!live); lsSet('rr_live_grid', live ? '0' : '1'); };
  const refresh = () => { reload(); setTick(t => t + 1); };
  const wallProps = { cams, sel, setSel, single: single && !editing, setSingle, live: playing, tick, wallRef: wall,
    onSwap: swap, sizes, editing, setEditing, onHide: hide, onPage: setPage, liveLimit: s.liveLimit };
  if (desktop && !preview) return <>
    <DesktopLive fit={fit} name={name} admin={admin} all={ordered} favs={favs} toggleFav={toggleFav} fav={fav} pickOnly={pickOnly}
      tabs={tabs} setTab={setTab} theme={theme} toggleTheme={toggleTheme} onSeek={onSeek} onRecSettings={onRecSettings}
      header={pageHeader} editBar={editBar} done={done} streams={streams} offline={offline} live={live} toggleLive={toggleLive}
      cam={selCam} grid={grid || sz[clampV(selPage, 0, sz.length - 1)] || 0} setGrid={setGrid} fullWall={fullWall}
      wallProps={wallProps} wallKey={key} streamState={streamState} refresh={refresh} openQuick={() => setQuick(true)}>
      {children}
    </DesktopLive>
    {quickPanel}
  </>;
  if (phoneFeed && mobileView !== 'classic' && !editing) return <div className="lv vf-page">
    {pageHeader}
    <HubSwitch />
    {!viewingSample && children}
    <MobileCameraFeed arrange={arrangeFeed} closeArrange={() => setArrangeFeed(false)} onSampleChange={setSampleActive} s={s} all={ordered} favs={favs} toggleFav={toggleFav} hiddenIds={hiddenIds} only={only} pickOnly={pickOnly}
      live={live} toggleLive={toggleLive} paused={paused} offline={offline} name={name} admin={admin} onEdit={onEdit} onRecSettings={onRecSettings}
      mode={mobileView} pickRecorder={pickRecorder} setPickRecorder={setPickRecorder} demoEnabled={demoEnabled} demoRequest={demoRequest} requestedDemoId={demoId} onDisableDemo={() => setDemoEnabled(false)} />
  </div>;
  return (
    <div className={'lv' + (favCams.length ? ' has-favs' : '')}>
      {pageHeader}
      <HubSwitch />
      {favCams.length > 0 && <div className="nvr-seg">
        <button className={!only ? 'on' : ''} onClick={() => pickOnly(false)}>Все камеры</button>
        <button className={only ? 'on' : ''} onClick={() => pickOnly(true)}>Избранное</button>
      </div>}
      {children}
      <article className={'nvr-card' + (editing ? ' editing' : '')}>
        <header className="nvr-head">
          <span className="nvr-ico"><Icon n="nvr" /></span>
          <span className="nvr-title"><b>{name}</b><small><i className="dot on" />В сети · {nvrStatus(ordered)}</small></span>
          <span className="nvr-hacts">
            {editing ? <button className="nvr-donebtn" onClick={done}><Icon n="check" /><span>Готово</span></button> : <>
              <button className="nvr-hbtn" onClick={refresh}><Icon n="refresh" /><span>Обновить</span></button>
              {admin && <button className="nvr-hbtn" onClick={() => setQuick(true)}><Icon n="gear" /><span>Настройки</span></button>}
            </>}
          </span>
        </header>
        {more ? <div className="nvr-wall nvr-wait" /> : cams.length === 0
          ? <div className="nvr-wall nvr-wait"><div className="nvr-empty">Все камеры скрыты — верни их кнопкой «+» ниже</div></div>
          : <NvrWall key={key} {...wallProps} quality="sub" sound={false} />}
        {editing ? editBar : <footer className="nvr-foot">
          <button onClick={toggleLive}><Icon n={live ? 'stopv' : 'prev'} /><span>{live ? 'Стоп' : 'Превью'}</span></button>
          <button disabled={!sel || !canRight(selCam, 'archive')} onClick={() => setMore('archive')}><Icon n="film" /><span>Архив</span></button>
          <button onClick={() => setMore('live')}><Icon n="more" /><span>Ещё</span></button>
        </footer>}
      </article>
      {playing && cams.length > (Number(s.liveLimit) > 0 ? Math.min(25, Number(s.liveLimit)) : 8) && !single && <p className="nvr-limit-note">На экране одновременно до {Number(s.liveLimit) > 0 ? Math.min(25, Math.floor(Number(s.liveLimit))) : 8} живых потоков. На остальных камерах нажми значок снимка, чтобы открыть видео.</p>}
      {!editing && <p className="nvr-tip">Нажми — выбрать камеру, дважды — открыть крупно, удерживай — настроить окна и порядок.<span className="nvr-key-tip"> На клавиатуре: стрелки, Enter, F.</span></p>}
      {quickPanel}
      {more && <NvrPage name={name} cams={cams} favs={favs} toggleFav={toggleFav} sel={sel} setSel={setSel} single={single} setSingle={setSingle} start={more} sizes={sizes}
        onClose={() => setMore(null)} onEdit={onEdit} onSwap={swap} onRecSettings={() => { setMore(null); setQuick(true); }} admin={admin} paused={paused} live={live} liveLimit={s.liveLimit} />}
    </div>
  );
}

