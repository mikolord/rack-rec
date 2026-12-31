// «Архив» (and the archive inside a camera window): the player, the controls above the timeline (speed, −15, play, +15, ⋯),
// the day, a timeline you pan / pinch with «кадры» (frames of the recording along it) and a range you can select and download,
// the kind of records to show and the list of those events. Laid out like the Tiandy app, in our style.
const archiveIos = () => /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
const pad2 = n => String(n).padStart(2, '0');
const hms = t => { const d = new Date(t * 1000); return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`; };
const hm5 = t => hms(t).slice(0, 5);
const dayLabel = day => {
  const d = new Date(day + 'T00:00:00'), today = new Date(); today.setHours(0, 0, 0, 0);
  const diff = Math.round((today - d) / 86400000);
  const s = d.toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' });
  return diff === 0 ? 'Сегодня' : diff === 1 ? 'Вчера' : s;
};
function findSeg(segs, t) {
  for (const s of segs) {
    if (t >= s.start && t < s.end) return [s, t - s.start];
    if (s.start > t) return [s, 0];
  }
  return [null, 0];
}
const REC_TXT = { off: 'запись выключена', continuous: 'пишет постоянно', motion: 'пишет по движению', schedule: 'по расписанию' };
const clampN = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const spanTxt = s => s >= 86400 - 1 ? 'день' : s >= 3600 ? Math.round(s / 360) / 10 + ' ч' : s >= 60 ? Math.round(s / 60) + ' мин' : Math.round(s) + ' с';
const durTxt2 = s => { s = Math.max(0, Math.round(s)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return h ? `${h} ч ${m} мин` : m ? `${m} мин${x ? ' ' + x + ' с' : ''}` : `${x} с`; };
const KINDS_ARCH = [
  { value: 'all', label: 'Все записи', icon: 'film' },
  { value: 'motion', label: 'Движение', icon: 'spark' },
  { value: 'alarm', label: 'Тревоги', sub: 'движение в охраняемых зонах', icon: 'shield' },
  { value: 'obj', label: 'Люди, машины, животные', sub: 'если камера сама их различает', icon: 'user' },
  { value: 'bm', label: 'Закладки', icon: 'link' },
];
const evObjects = e => ((e.data && e.data.objects) || []);
const evLabel = e => e.data && e.data.alarm ? 'Тревога' : evObjects(e).length ? evObjects(e).map(o => ({ human: 'Человек', vehicle: 'Машина', animal: 'Животное' })[o]).filter(Boolean).join(', ') : 'Движение';

// ── the timeline: pan with a finger, pinch / wheel / − + to zoom, drag the round knob to scrub, «кадры» strip, range selection
function Timeline({ data, cur, onSeek, locks, marks, events, cid, sel, setSel, focus }) {
  const ref = useRef(null), miniRef = useRef(null);
  const ptrs = useRef(new Map());
  const g = useRef(null);
  const multi = useRef(false);
  const initialDay = useRef(null);
  const [view, setViewState] = useState([data.start, data.end]);
  const viewR = useRef(view); viewR.current = view;
  const [follow, setFollow] = useState(true);
  const [scrub, setScrub] = useState(null);
  const [pxw, setPxw] = useState(600);
  const MIN = 30;
  const lastRecorded = data.timeline[data.timeline.length - 1];
  const now = Date.now() / 1000;
  const todayEnd = data.day === dayOf(now) ? now : data.end;
  const recordedEnd = lastRecorded ? Math.max(data.start, Math.min(lastRecorded.end, todayEnd, data.end)) : data.start;
  const day = Math.max(Math.min(MIN, data.end - data.start), (lastRecorded ? recordedEnd : todayEnd) - data.start);
  const endLimit = data.start + day;
  const seekLimit = Math.max(data.start, recordedEnd - .1);
  const setView = (a, b) => {
    const span = clampN(b - a, Math.min(MIN, day), day);
    const margin = lastRecorded ? Math.min(span * .14, 300, Math.max(0, data.end - endLimit)) : 0;
    const s = clampN(a, data.start, Math.max(data.start, endLimit - span + margin));
    const v = [s, s + span]; viewR.current = v; setViewState(v);
  };
  useEffect(() => {
    const key = cid + ':' + data.day;
    if (initialDay.current === key) return;
    const last = data.timeline[data.timeline.length - 1];
    if (!last) { initialDay.current = null; setView(data.start, data.end); setFollow(true); return; }
    const span = Math.min(900, Math.max(MIN, recordedEnd - last.start));
    setView(recordedEnd - span * .86, recordedEnd + span * .14); setFollow(true); initialDay.current = key;
  }, [cid, data.day, data.timeline]);
  useEffect(() => { if (focus) { const pad = Math.max(30, (focus.b - focus.a) * .8); setView(focus.a - pad, focus.b + pad); setFollow(false); } }, [focus && focus.n]);   // a new selection: zoom to it
  useEffect(() => {
    if (!follow || !cur || g.current) return;
    const [a, b] = viewR.current, w = b - a;
    if (w >= day) return;
    if (cur < a + w * 0.08 || cur > b - w * 0.08) setView(cur - w * 0.35, cur + w * 0.65);
  }, [cur, follow]);
  useEffect(() => {
    const el = ref.current; if (!el) return;
    const ro = new ResizeObserver(() => setPxw(el.clientWidth || 600)); ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const [a, b] = view, w = b - a;
  const initialTime = lastRecorded ? Math.max(data.start, Math.min(seekLimit, Math.max(lastRecorded.start, recordedEnd - 60))) : null;
  const cursor = cur != null ? cur : initialTime;
  const pos = t => ((t - a) / w) * 100;
  const rect = () => ref.current.getBoundingClientRect();
  const timeAt = x => { const r = rect(); return clampN(a + clampN((x - r.left) / r.width, 0, 1) * w, data.start, seekLimit); };
  const zoomTo = (span, center) => {
    const c = center != null ? center : (cursor != null && cursor >= a && cursor <= b ? cursor : (a + b) / 2);
    const ns = clampN(span, Math.min(MIN, day), day), k = (c - a) / w;
    setView(c - k * ns, c - k * ns + ns);
  };
  useEffect(() => {
    const el = ref.current; if (!el) return;
    const fn = e => {
      e.preventDefault();
      const [va, vb] = viewR.current, vw = vb - va, r = el.getBoundingClientRect();
      if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) { const d = (e.deltaX || e.deltaY) / r.width * vw; setView(va + d, vb + d); setFollow(false); return; }
      const t = va + clampN((e.clientX - r.left) / r.width, 0, 1) * vw, k = (t - va) / vw, ns = clampN(vw * Math.exp(e.deltaY * 0.0016), Math.min(MIN, day), day);
      setView(t - k * ns, t - k * ns + ns); setFollow(false);
    };
    el.addEventListener('wheel', fn, { passive: false });
    return () => el.removeEventListener('wheel', fn);
  }, [data.day, day, recordedEnd]);

  const startGesture = () => {
    const pts = [...ptrs.current.values()], [va, vb] = viewR.current, r = rect();
    if (pts.length >= 2) {
      multi.current = true;
      setScrub(null);
      const [p, q] = pts, mid = (p.x + q.x) / 2;
      g.current = { mode: 'pinch', dist: Math.max(20, Math.abs(p.x - q.x)), va, vb, t0: va + clampN((mid - r.left) / r.width, 0, 1) * (vb - va), moved: true };
    } else if (pts.length === 1) {
      const x = pts[0].x, head = cursor != null && cursor >= va && cursor <= vb ? r.left + (cursor - va) / (vb - va) * r.width : -1e9;
      g.current = { mode: (vb - va >= day - 1 || Math.abs(x - head) < 30) ? 'scrub' : 'pan', x0: x, va, vb, moved: false };
    } else g.current = null;
  };
  const down = e => {
    if (e.button > 0) return;
    if (!ptrs.current.size) multi.current = false;
    ref.current.setPointerCapture(e.pointerId);
    ptrs.current.set(e.pointerId, { x: e.clientX });
    startGesture();
    if (!multi.current && g.current && g.current.mode === 'scrub') setScrub(timeAt(e.clientX));
  };
  const move = e => {
    const p = ptrs.current.get(e.pointerId); if (!p || !g.current) return;
    p.x = e.clientX;
    const G = g.current, r = rect();
    if (G.mode === 'pinch') {
      const [p1, p2] = [...ptrs.current.values()]; if (!p2) return;
      const ns = clampN((G.vb - G.va) * G.dist / Math.max(20, Math.abs(p1.x - p2.x)), Math.min(MIN, day), day), mid = (p1.x + p2.x) / 2;
      const k = clampN((mid - r.left) / r.width, 0, 1);
      setView(G.t0 - k * ns, G.t0 - k * ns + ns); setFollow(false);
    } else if (G.mode === 'scrub') { G.moved = true; setScrub(timeAt(e.clientX)); }
    else {
      const dx = e.clientX - G.x0;
      if (Math.abs(dx) > 5) G.moved = true;
      if (G.moved) { const d = -dx / r.width * (G.vb - G.va); setView(G.va + d, G.vb + d); const [va, vb] = viewR.current; setScrub(clampN((va + vb) / 2, data.start, seekLimit)); setFollow(false); }
    }
  };
  const up = e => {
    if (!ptrs.current.has(e.pointerId)) return;
    const G = g.current;
    ptrs.current.delete(e.pointerId);
    if (ptrs.current.size > 0) { startGesture(); return; }
    g.current = null;
    if (multi.current) { multi.current = false; setScrub(null); return; }
    if (!G) return;
    if (G.mode === 'scrub') { const t = timeAt(e.clientX); setScrub(null); setFollow(true); onSeek(t); }
    else if (G.mode === 'pan') { const [va, vb] = viewR.current; const t = G.moved ? clampN((va + vb) / 2, data.start, seekLimit) : timeAt(e.clientX); setScrub(null); setFollow(true); onSeek(t); }
  };
  const cancel = e => { ptrs.current.delete(e.pointerId); if (!ptrs.current.size) { g.current = null; setScrub(null); } };

  // the selected range: two handles you drag
  const handle = which => e => {
    e.stopPropagation(); e.preventDefault();
    const el = e.currentTarget; el.setPointerCapture(e.pointerId);
    const mv = ev => {
      const t = Math.round(timeAt(ev.clientX));
      setSel(s => which === 0 ? [Math.min(t, s[1] - 2), s[1]] : [s[0], Math.max(t, s[0] + 2)]);
    };
    const end = () => { el.removeEventListener('pointermove', mv); el.removeEventListener('pointerup', end); el.removeEventListener('pointercancel', end); };
    el.addEventListener('pointermove', mv); el.addEventListener('pointerup', end); el.addEventListener('pointercancel', end);
  };

  const miniAt = x => { const r = miniRef.current.getBoundingClientRect(); return data.start + clampN((x - r.left) / r.width, 0, 1) * day; };
  const miniMove = e => { if (e.buttons || e.pointerType === 'touch') { const c = miniAt(e.clientX); setView(c - w / 2, c + w / 2); setFollow(false); } };
  const miniDown = e => { miniRef.current.setPointerCapture(e.pointerId); const c = miniAt(e.clientX); setView(c - w / 2, c + w / 2); setFollow(false); };

  const steps = [10, 30, 60, 300, 600, 1800, 3600, 7200, 10800, 21600];
  const step = steps.find(s => w / s <= Math.max(4, pxw / 90)) || 21600;
  // деления от полуночи дня: всегда круглые минуты, а не «12:04:37»
  const ticks = [];
  for (let t = data.start + Math.ceil((a - data.start) / step) * step; t <= b; t += step) ticks.push(t);
  const shown = scrub != null ? scrub : cursor;
  const headIn = shown != null && shown >= a && shown <= b;
  const seg = (s, e, minW) => ({ left: pos(Math.max(s, a)) + '%', width: Math.max(minW, pos(Math.min(e, b)) - pos(Math.max(s, a))) + '%' });
  // запись: показываем отдельными файлами, когда их в кадре немного (в зуме), иначе — слитной лентой
  const vis = (data.segments || []).filter(s => s.end > a && s.start < b);
  const useFiles = vis.length > 0 && vis.length <= 120;
  const blocks = useFiles ? vis : data.timeline;
  const visibleEvents = (events || []).filter(e => e.t >= a && e.t < b).sort((x, y) => x.t - y.t);
  const eventBlocks = (events || []).filter(e => e.t < b && (e.end || e.t + 10) > a);
  return (
    <div className={'tl' + (sel ? ' selecting' : '')}>
      <div className="tl-strip tl-event-strip" aria-label="Движение на выбранном участке">
        {visibleEvents.length ? visibleEvents.slice(0, 40).map(e =>
          <button key={e.id} type="button" className={'tl-frame tl-event-frame ' + (e.cls || 'motion')} onClick={() => onSeek(e.t)} title={e.label + ' ' + hms(e.t)}>
            {(cid || e.snap) && <img loading="lazy" src={e.snap || `/api/archive/${cid}/thumb?t=${Math.floor(e.t)}`} alt="" onError={ev => { ev.currentTarget.style.visibility = 'hidden'; }} />}
            <span>{hms(e.t)}<small>{e.label}</small></span>
          </button>) : <div className="tl-no-events">На этом участке движения нет</div>}
      </div>
      <div className="tl-info">
        <span className="tl-clock">{shown != null ? hms(shown) : '—:—:—'}</span>
        <span className="tl-range">{hm5(a)} — {b >= data.start + 86400 ? '24:00' : hm5(b)}</span>
      </div>
      <div className="tl-bar" ref={ref} role="slider" tabIndex={0} aria-label="Время записи" aria-valuemin={Math.floor(data.start)} aria-valuemax={Math.floor(seekLimit)} aria-valuenow={Math.floor(shown != null ? shown : a)} aria-valuetext={shown != null ? hms(shown) : 'Время не выбрано'} onKeyDown={e => {
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
        e.preventDefault();
        const t = e.key === 'Home' ? data.start : e.key === 'End' ? seekLimit : clampN((shown != null ? shown : a) + (e.key === 'ArrowRight' ? 1 : -1) * Math.max(1, w / 100), data.start, seekLimit);
        setFollow(true); onSeek(t);
      }} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={cancel}>
        <div className="tl-grid">{ticks.map(t => <i key={t} style={{ left: pos(t) + '%' }} />)}</div>
        {blocks.filter(s => s.end > a && s.start < b).map((s, i) => <i key={i} className={'tl-rec' + (useFiles ? ' file' : '')} style={seg(s.start, s.end, 0.25)} />)}
        {(locks || []).filter(l => l.to > a && l.from < b).map(l => <i key={l.id} className="tl-lock" title="Закреплено" style={seg(l.from, l.to, 0.4)} />)}
        {(marks || []).filter(e => e.cls === 'bm' && e.t < b && (e.end || e.t + 10) > a).map(e =>
          <i key={e.id} className="tl-ev bm" title={e.label + ' ' + hms(e.t)} style={seg(e.t, e.end || e.t + 10, 0.35)} />)}
        <div className="tl-evs">{eventBlocks.map(e =>
          <i key={e.id} className={'tl-ev ' + (e.cls || 'motion')} title={e.label + ' ' + hms(e.t)} style={seg(e.t, e.end || e.t + 10, 0.35)} />)}</div>
        {sel && <div className="tl-sel" style={seg(sel[0], sel[1], 0.2)}>
          <span className="tl-h l" onPointerDown={handle(0)} /><span className="tl-h r" onPointerDown={handle(1)} />
        </div>}
        {shown != null && <i className={'tl-head' + (scrub != null ? ' drag' : '') + (headIn ? '' : ' offscreen')} style={{ left: clampN(pos(shown), 3.5, 96.5) + '%' }}><u className="tl-knob" /></i>}
        {scrub != null && headIn && <span className="tl-bubble" style={{ left: clampN(pos(shown), 8, 92) + '%' }}>{hms(scrub)}</span>}
      </div>
      <div className="tl-ticks">{ticks.map(t => {
        const p = pos(t);
        return <span key={t} className={(p < 3 ? 'tl-tick first' : p > 97 ? 'tl-tick last' : '')} style={{ left: p + '%' }}>{step < 60 ? hms(t) : hm5(t)}</span>;
      })}</div>
      <div className="tl-under">
        <div className="tl-mini" ref={miniRef} onPointerDown={miniDown} onPointerMove={miniMove}>
          {data.timeline.map((s, i) => <i key={i} className="tl-mrec" style={{ left: (s.start - data.start) / day * 100 + '%', width: Math.max(0.2, (s.end - s.start) / day * 100) + '%' }} />)}
          {cursor != null && <i className="tl-mhead" style={{ left: (cursor - data.start) / day * 100 + '%' }} />}
          <i className={'tl-win' + (w >= day - 1 ? ' all' : '')} style={{ left: clampN((a - data.start) / day * 100, 0, 100) + '%', width: Math.min(100, w / day * 100) + '%' }} />
        </div>
        <div className="tl-zoom">
          <button type="button" onClick={() => zoomTo(w * 2)} disabled={w >= day - 1} aria-label="Мельче">−</button>
          <button type="button" className="tl-span" onClick={() => { if (cur != null) { setFollow(true); setView(cur - w / 2, cur + w / 2); } }} title="К текущему моменту">{w >= day - 1 ? 'день' : spanTxt(w)}</button>
          <button type="button" onClick={() => zoomTo(w / 2)} disabled={w <= MIN + 1} aria-label="Крупнее">+</button>
        </div>
      </div>
    </div>
  );
}

// ── download a piece with progress and «Отменить»
function useClipDownload(cid) {
  const [dl, setDl] = useState(null);
  const start = async (a, b) => {
    const ctl = new AbortController();
    setDl({ phase: 'prep', pct: 0, got: 0, len: b - a, abort: () => ctl.abort() });
    try {
      const r = await fetch(`/api/archive/${cid}/clip?from=${Math.floor(a)}&to=${Math.ceil(b)}`, { signal: ctl.signal, credentials: 'same-origin' });
      if (!r.ok) { let m = ''; try { m = (await r.json()).error; } catch (e) {} throw new Error(m || 'Ошибка ' + r.status); }
      const total = +r.headers.get('Content-Length') || 0;
      const cd = r.headers.get('Content-Disposition') || '';
      const name = decodeURIComponent((cd.match(/filename\*=UTF-8''([^;]+)/i) || cd.match(/filename="?([^";]+)/i) || [])[1] || 'clip.mp4');
      const reader = r.body.getReader(), chunks = [];
      let got = 0;
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        chunks.push(value); got += value.length;
        setDl(d => d && { ...d, phase: 'load', got, pct: total ? got / total : 0 });
      }
      const url = URL.createObjectURL(new Blob(chunks, { type: 'video/mp4' }));
      const el = document.createElement('a'); el.href = url; el.download = name; document.body.appendChild(el); el.click(); el.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      setDl(null); toast('Видео скачано · ' + fmtBytes(got));
    } catch (e) {
      setDl(null);
      toast(e.name === 'AbortError' ? 'Загрузка отменена' : e.message, e.name !== 'AbortError');
    }
  };
  return [dl, start];
}

function DownloadCard({ dl }) {
  if (!dl) return null;
  return ReactDOM.createPortal(<div className="dl-card">
    <div className="dl-ring" style={{ '--p': dl.phase === 'load' ? dl.pct : 0 }}><Icon n="download" /></div>
    <div className="dl-txt"><b>{dl.phase === 'prep' ? 'Готовлю видео…' : 'Скачиваю · ' + Math.round(dl.pct * 100) + ' %'}</b>
      <small>{durTxt2(dl.len)}{dl.got ? ' · ' + fmtBytes(dl.got) : ''}</small></div>
    <button className="btn sm danger" onClick={dl.abort}>Отменить</button>
    {dl.phase === 'prep' && <i className="dl-bar indet" />}
    {dl.phase === 'load' && <i className="dl-bar" style={{ width: dl.pct * 100 + '%' }} />}
  </div>, document.body);
}

// ── the player with everything around it, for one camera
function ArchivePlayer({ cam, admin, seek, onEdit, embedded }) {
  const cid = cam.id;
  const [days, setDays] = useState(null);
  const [day, setDay] = useState('');
  const [data, setData] = useState(null);
  const [seg, setSeg] = useState(null);
  const [cur, setCur] = useState(null);
  const [playing, setPlaying] = useState(false);
  const [pictureZoom, setPictureZoom] = useState(1), [picturePan, setPicturePan] = useState({ x: 0, y: 0 });
  const [rate, setRate] = useState(1);
  const [err, setErr] = useState('');
  const [locks, setLocks] = useState([]);
  const [bms, setBms] = useState([]);
  const [kind, setKind] = useState(() => lsGet('rr_arch_kind', 'all'));
  const [sel, setSel] = useState(null);
  const [focus, setFocus] = useState(null);
  const [sheet, setSheet] = useState('');
  const [removing, setRemoving] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [dl, download] = useClipDownload(cid);
  const video = useRef(null), box = useRef(null);
  const pending = useRef(0);
  const waitTimer = useRef(null);
  const seekTo = useRef(null);
  const seekRange = useRef(false);
  const externalRangePending = useRef(false);
  const loadLocks = useCallback(() => { if (admin) api('GET', 'locks?cam=' + cid).then(r => setLocks(r.locks)).catch(() => {}); }, [cid]);
  const loadBms = useCallback(() => api('GET', 'bookmarks?cam=' + cid).then(r => setBms(r.bookmarks || [])).catch(() => {}), [cid]);
  useEffect(() => { loadLocks(); loadBms(); setSel(null); }, [cid]);

  useEffect(() => {
    if (!seek || seek.cid !== cid) return;
    if (!Number.isFinite(seek.t)) return;
    seekTo.current = seek.t;
    seekRange.current = seek.range === true;
    const dd = dayOf(seek.t);
    if (dd === day && data && data.day === dd) { seekTo.current = null; applyExternalSeek(seek.t, seekRange.current, data); seekRange.current = false; }
    else if (dd !== day) { setSeg(null); setDay(dd); }
  }, [seek && seek.n]);
  useEffect(() => { if (seekTo.current != null && data && data.day === dayOf(seekTo.current)) { const t = seekTo.current, range = seekRange.current; seekTo.current = null; seekRange.current = false; applyExternalSeek(t, range, data); } }, [data]);
  useEffect(() => {
    setDays(null); setData(null); setSeg(null); setCur(null); setErr(''); setRemoving(null);
    api('GET', `archive/${cid}/days`).then(r => {
      setDays(r.days);
      const t = todayIso();
      setDay(seekTo.current ? dayOf(seekTo.current) : r.days.includes(t) || !r.days.length ? t : r.days[r.days.length - 1]);
    }).catch(e => setErr(e.message));
  }, [cid]);
  const loadDay = useCallback(async () => {
    if (!day) return;
    try { setData(await api('GET', `archive/${cid}?day=${day}`)); } catch (e) { setErr(e.message); }
  }, [cid, day]);
  useEffect(() => { loadDay(); }, [loadDay]);
  useEffect(() => { const t = setInterval(() => { if (!document.hidden) loadDay(); }, 30000); return () => clearInterval(t); }, [loadDay]);

  // Prepare the first likely file, then the next file while this one plays. Range 0-0 warms the
  // server's in-memory index without downloading the video to the browser.
  let warm = null;
  if (archiveIos() && data && data.segments && data.segments.length) {
    if (seg && cur != null && seg.end - cur <= 60) {
      const index = data.segments.findIndex(x => x.file === seg.file);
      if (index >= 0) warm = data.segments[index + 1] || null;
    } else if (!seg && data.timeline.length) {
      const last = data.timeline[data.timeline.length - 1];
      warm = findSeg(data.segments, Math.max(last.start, last.end - 60))[0];
    }
  }
  const warmFile = warm && warm.file && warm.size <= 96 * 1024 * 1024 ? warm.file : '';
  useEffect(() => {
    if (!warmFile || document.hidden) return;
    const ctl = new AbortController();
    // Never prepare the next file ahead of the video that the user just selected.
    const timer = setTimeout(() => {
      if (seg && (!video.current || video.current.readyState < 3 || video.current.paused)) return;
      fetch('/rec/' + warmFile + '?fast=1', { credentials: 'same-origin', headers: { Range: 'bytes=0-0' }, signal: ctl.signal }).catch(() => {});
    }, seg ? 2000 : 0);
    return () => { clearTimeout(timer); ctl.abort(); };
  }, [warmFile]);

  const clearWait = () => { if (waitTimer.current) clearTimeout(waitTimer.current); waitTimer.current = null; };
  useEffect(() => () => clearWait(), []);
  const watchPlayback = () => {
    clearWait();
    waitTimer.current = setTimeout(() => {
      const v = video.current;
      if (v && v.readyState < 3) setErr('Запись не загрузилась (видео ' + v.readyState + ', сеть ' + v.networkState + '). Попробуй другой момент.');
    }, 12000);
  };
  const startPlayback = v => {
    watchPlayback();
    const promise = v.play();
    if (promise) promise.catch(e => {
      if (e.name === 'AbortError') return;
      clearWait();
      setErr(e.name === 'NotAllowedError' ? 'Нажми ▶ ещё раз, чтобы запустить видео.' : 'Не удалось запустить запись (' + (e.name || 'ошибка') + ').');
    });
  };
  const play = t => {
    if (!data) return;
    const last = data.timeline[data.timeline.length - 1];
    const now = Date.now() / 1000;
    const limit = last ? Math.min(last.end, data.day === dayOf(now) ? now : data.end, data.end) - .1 : data.start;
    t = clampN(t, data.start, Math.max(data.start, limit));
    const [sg, off] = findSeg(data.segments, t);
    if (!sg || sg.start > limit) { toast('Дальше записи нет'); return; }
    setErr('');
    pending.current = off;
    if (seg && seg.file === sg.file && video.current) { video.current.currentTime = off; if (externalRangePending.current) externalRangePending.current = false; startPlayback(video.current); }
    else setSeg(sg);
    setCur(sg.start + off);
  };
  useEffect(() => {
    const v = video.current; if (!v || !seg) return;
    v.src = '/rec/' + seg.file + (archiveIos() ? '?fast=1' : ''); v.playbackRate = rate; startPlayback(v);
  }, [seg && seg.file]);
  const onMeta = () => { const v = video.current; if (pending.current) { v.currentTime = Math.min(pending.current, (v.duration || 1e9) - 0.5); pending.current = 0; } externalRangePending.current = false; v.playbackRate = rate; };
  const onTime = () => { if (seg && (!externalRangePending.current || !pending.current)) setCur(seg.start + video.current.currentTime); };
  const onEnded = () => { if (seg) play(seg.end + 0.5); };
  const onErr = () => { clearWait(); const e = video.current && video.current.error; setErr(cam.codec === 'h265' ? 'Этот браузер не умеет показывать H.265. Открой в Safari или переключи камеру на H.264 в её настройках.' : 'Не удалось открыть запись' + (e ? ' (код ' + e.code + ')' : '')); };
  const jump = d => { if (cur) play(clampN(cur + d, data.start, data.end - 1)); };
  const setSpeed = r => { setRate(+r); if (video.current) video.current.playbackRate = +r; };
  const toggle = () => {
    const v = video.current;
    if (!seg) { const last = data && data.timeline[data.timeline.length - 1]; if (last) play(Math.max(last.start, last.end - 60)); return; }
    if (v.paused) { setErr(''); startPlayback(v); } else v.pause();
  };
  const pickDay = d => { if (!d || d === day) return; setDay(d); setSeg(null); setCur(null); setSel(null); };
  const sorted = (days || []).slice().sort();
  const prevDay = sorted.filter(d => d < day).pop(), nextDay = sorted.find(d => d > day);

  const applyExternalSeek = (t, range, loaded) => {
    externalRangePending.current = range === true;
    play(t);
    if (range) {
      const period = loaded.timeline.find(x => t >= x.start && t < x.end);
      if (period && period.end - period.start >= 2) {
        const b = Math.min(period.end, Math.max(period.start + 2, t + 30));
        const a = Math.max(period.start, b - 60);
        setSel([Math.floor(a), Math.ceil(b)]); setFocus({ a, b, n: Date.now() });
      }
    }
  };
  const startSel = () => {
    if (!data) return;
    const c = cur != null ? cur : (data.timeline.length ? data.timeline[data.timeline.length - 1].end - 60 : data.start + 43200);
    const s = [Math.floor(clampN(c - 30, data.start, data.end - 60)), Math.floor(clampN(c + 30, data.start + 60, data.end))];
    setSel(s); setFocus({ a: s[0], b: s[1], n: Date.now() });
  };
  const share = async () => {
    const r = await api('POST', 'shares', { cam: cid, from: sel[0], to: sel[1], hours: 72 }).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) { toast(r.error, true); return; }
    const url = (r.publicUrl || location.origin) + r.url;
    try { await navigator.clipboard.writeText(url); toast('Ссылка скопирована, действует 3 дня'); }
    catch (e) { askText('Ссылка на отрезок', url, { readOnly: true, hint: 'Кто откроет ссылку, увидит только этот отрезок, без пароля. Действует 3 дня.' }); }
  };
  const lock = async () => {
    const r = await api('POST', 'locks', { cam: cid, from: sel[0], to: sel[1], note: '' }).catch(e => ({ ok: false, error: e.message }));
    r.ok ? (toast('Отрезок закреплён: очистка его не удалит'), loadLocks()) : toast(r.error, true);
  };
  const grab = () => {
    const v = video.current;
    if (!v || !v.videoWidth) { toast('Сначала включи воспроизведение', true); return; }
    const c = document.createElement('canvas'); c.width = v.videoWidth; c.height = v.videoHeight;
    c.getContext('2d').drawImage(v, 0, 0);
    c.toBlob(bl => { const u = URL.createObjectURL(bl), el = document.createElement('a'); el.href = u; el.download = `${cam.name}_${day}_${hms(cur).replace(/:/g, '-')}.jpg`; el.click(); setTimeout(() => URL.revokeObjectURL(u), 30000); toast('Кадр сохранён'); }, 'image/jpeg', .92);
  };
  const addBm = async () => {
    if (cur == null) { toast('Сначала включи воспроизведение', true); return; }
    const text = await askText('Новая закладка', 'Закладка', { label: 'Подпись · ' + hms(cur), ok: 'Добавить' });
    if (text == null) return;
    const r = await api('POST', 'bookmarks', { cam: cid, t: cur, text }).catch(e => ({ ok: false, error: e.message }));
    r.ok ? (toast('Закладка добавлена'), loadBms()) : toast(r.error, true);
  };
  const full = () => { const el = box.current; if (!el) return; if (el.requestFullscreen) el.requestFullscreen().catch(() => {}); else if (video.current && video.current.webkitEnterFullscreen) video.current.webkitEnterFullscreen(); };

  // what the chosen «тип записи» shows on the timeline and in the list
  const d0 = data ? data.start : 0;
  const dayBms = bms.filter(x => x.t >= d0 && x.t < d0 + 86400);
  const evs = (data && data.events) || [];
  const timelineEvents = evs.map(e => ({ id: e.id, t: e.t, end: e.end, label: evLabel(e), cls: e.data && e.data.alarm ? 'alarm' : evObjects(e).length ? 'obj' : '', snap: e.snap ? `/api/events/${e.id}/snap.jpg` : '' }));
  const list = kind === 'bm' ? dayBms.map(x => ({ id: 'b' + x.id, t: x.t, label: x.text || 'Закладка', cls: 'bm', bm: x }))
    : evs.filter(e => kind === 'all' || kind === 'motion' || (kind === 'alarm' && e.data && e.data.alarm) || (kind === 'obj' && evObjects(e).length))
        .map(e => ({ id: e.id, t: e.t, end: e.end, label: evLabel(e), cls: e.data && e.data.alarm ? 'alarm' : evObjects(e).length ? 'obj' : '', snap: e.snap ? `/api/events/${e.id}/snap.jpg` : '' }));
  const total = data ? data.timeline.reduce((n, x) => n + x.end - x.start, 0) : 0;
  const currentFile = seg && data?.segments?.find(file => file.file === seg.file);
  const pinned = currentFile && locks.some(l => l.from <= currentFile.end && l.to >= currentFile.start);
  const fresh = currentFile && currentFile.end > Date.now() / 1000 - 30;
  const removeFile = async () => {
    if (!removing || deleting || !removing.file.startsWith(cid + '/')) return;
    setDeleting(true);
    try {
      const result = await apiConfirm('DELETE', 'archive/' + cid + '/segment', {
        file: removing.file, size: removing.size, end: removing.end, confirm: true
      }, 'Подтверди удаление файла паролем Viora');
      if (video.current) { video.current.pause(); video.current.removeAttribute('src'); video.current.load(); }
      setSeg(null); setCur(null); setPlaying(false); setSel(null); setRemoving(null); setErr('');
      toast(result.cleanupPending ? 'Файл удалён. Очистка событий в очереди' : 'Запись удалена');
      await loadDay();
      api('GET', 'archive/' + cid + '/days').then(r => setDays(r.days)).catch(() => {});
    } catch (e) { toast(e.message, true); }
    finally { setDeleting(false); }
  };
  const menu = [
    { icon: 'range', label: 'Выделить отрезок', sub: 'скачать, закрепить, поделиться', onClick: startSel, disabled: !data || !data.timeline.length },
    { icon: 'camera', label: 'Сохранить кадр', onClick: grab, disabled: !seg },
    { icon: 'plus', label: 'Закладка здесь', onClick: addBm, disabled: cur == null },
    { sep: true },
    { icon: 'search', label: 'Умный поиск', sub: 'движение в записи вокруг этого места', onClick: () => setSheet('search'), disabled: !data || !data.timeline.length },
    { icon: 'play', label: 'Таймлапс дня', sub: 'весь день коротким роликом', onClick: () => setSheet('tl'), disabled: !data || !data.timeline.length },
    admin && { icon: 'lock', label: 'Закреплённые отрезки' + (locks.length ? ' · ' + locks.length : ''), onClick: () => setSheet('locks') },
    admin && currentFile && { icon: 'trash', label: 'Удалить файл записи', danger: true, disabled: pinned || fresh,
      sub: pinned ? 'В файле есть закреплённый отрезок' : fresh ? 'Запись ещё не завершена' : hms(currentFile.start) + ' — ' + hms(currentFile.end),
      onClick: () => { video.current?.pause(); setRemoving({ ...currentFile }); } },
  ];

  return (
    <div className={'ap' + (embedded ? ' embedded' : '')}>
      <NvrArchiveAction cam={cam} onOpen={() => { if (video.current) video.current.pause(); }} />
      {cam.record === 'off' && <div className="note">Запись этой камеры выключена: архив пополняться не будет.{onEdit && <button className="btn sm" style={{ marginLeft: 8 }} onClick={() => onEdit(cam.id)}>Включить</button>}</div>}
      <div className="ap-grid"><div className="ap-main">
      <div className="player" ref={box}>
        <video ref={video} playsInline muted controls={false} style={{ transform: `translate(${picturePan.x}px, ${picturePan.y}px) scale(${pictureZoom})` }} onLoadedMetadata={onMeta} onTimeUpdate={onTime} onEnded={onEnded} onError={onErr}
          onPlaying={() => { clearWait(); setErr(''); }} onWaiting={watchPlayback}
          onPlay={() => setPlaying(true)} onPause={() => { clearWait(); setPlaying(false); }} onClick={toggle} />
        {seg && <CameraGesture key={cid} cam={cam} ptz={null} onZoom={setPictureZoom} onPan={setPicturePan} onTap={toggle} />}
        {!seg && !err && <div className="player-msg">{data && data.timeline.length ? 'Нажми ▶ или на шкалу' : days && !days.length ? (cam.record === 'off' ? 'У этой камеры запись выключена — архив пуст' : 'Записей пока нет') : data ? 'За этот день записей нет' : <Spinner />}</div>}
        {err && <div className="player-msg bad">{err}</div>}
        {cur != null && <span className="player-time">{hms(cur)}</span>}
        {rate !== 1 && <span className="player-rate">{rate}×</span>}
        <button className="player-full" onClick={full} aria-label="Во весь экран"><Icon n="full" /></button>
      </div>

      <div className="ap-ctl">
        <Select className="compact ap-speed" title="Скорость" value={rate} onChange={setSpeed} display={c => (c ? c.value : 1) + '×'}
          options={[.5, 1, 2, 4, 8, 16].map(r => ({ value: r, label: r + '×', sub: r === 1 ? 'как в жизни' : r < 1 ? 'медленнее' : 'быстрее' }))} />
        <div className="ap-mid">
          <button className="ap-skip" onClick={() => jump(-15)} disabled={!seg} aria-label="Назад 15 секунд"><Icon n="rew" /><i>15</i></button>
          <button className="ap-play" onClick={toggle} disabled={!data || !data.timeline.length} aria-label={playing ? 'Пауза' : 'Смотреть'}><Icon n={playing ? 'pause' : 'play'} /></button>
          <button className="ap-skip" onClick={() => jump(15)} disabled={!seg} aria-label="Вперёд 15 секунд"><Icon n="fwd" /><i>15</i></button>
        </div>
        <MenuButton className="icon-btn ap-more" title="Архив" items={menu} />
      </div>

      <div className="ap-day">
        <div className="day-nav">
          <button className="icon-btn" disabled={!days || !prevDay} onClick={() => pickDay(prevDay)} aria-label="Предыдущий день с записью"><Icon n="back" /></button>
          <DateField value={day} onChange={pickDay} marked={days || []} title="День записи" />
          <button className="icon-btn" disabled={!days || !nextDay} onClick={() => pickDay(nextDay)} aria-label="Следующий день с записью"><Icon n="chev" /></button>
        </div>
        <span className="ap-total">{total ? 'записано ' + durTxt2(total) : ''}</span>
      </div>

      {data && <Timeline data={data} cur={cur} onSeek={t => { play(t); }} locks={locks} cid={cid} events={timelineEvents}
        marks={kind === 'all' || kind === 'bm' ? list.concat(kind === 'all' ? dayBms.map(x => ({ id: 'b' + x.id, t: x.t, label: x.text, cls: 'bm' })) : []) : list}
        sel={sel} setSel={setSel} focus={focus} />}

      {sel && <div className="ap-sel">
        <div className="ap-sel-top">
          <b>Отрезок · {durTxt2(sel[1] - sel[0])}</b>
          <button className="icon-btn sm" onClick={() => setSel(null)} aria-label="Снять выделение"><Icon n="close" /></button>
        </div>
        <div className="ap-sel-times">
          <TimeField seconds title="Начало" value={hms(sel[0])} onChange={v => setSel([Math.min(toT(data.start, v), sel[1] - 2), sel[1]])} />
          <span>—</span>
          <TimeField seconds title="Конец" value={hms(sel[1])} onChange={v => setSel([sel[0], Math.max(toT(data.start, v), sel[0] + 2)])} />
        </div>
        {sel[1] - sel[0] > 3600 && <div className="hint-line">Скачать и поделиться можно до часа за раз.</div>}
        <div className="ap-sel-act">
          <button className="btn sm" onClick={share} disabled={sel[1] - sel[0] > 3600}><Icon n="link" /> Ссылка</button>
          {admin && <button className="btn sm" onClick={lock}><Icon n="lock" /> Закрепить</button>}
          <button className="btn sm primary" disabled={!!dl || sel[1] - sel[0] > 3600} onClick={() => download(sel[0], sel[1])}><Icon n="download" /> Скачать</button>
        </div>
      </div>}

      </div><div className="ap-side">
      <div className="ap-kind">
        <Select className="compact" title="Тип записи" value={kind} onChange={v => { setKind(v); lsSet('rr_arch_kind', v); }} options={KINDS_ARCH} />
        <span className="ap-count">{list.length ? list.length + ' ' + evWord(list.length) : ''}</span>
      </div>
      {data && <div className="ap-list">
        {!list.length && <div className="hint-line">{kind === 'bm' ? 'Закладок за этот день нет. Поставь через «⋯» → «Закладка здесь».' : 'Таких событий за этот день нет.'}</div>}
        {list.slice(0, 200).map(e => <button key={e.id} className={'ap-ev ' + e.cls} onClick={() => play(Math.max(data.start, e.t - 3))}>
          {e.snap ? <img src={e.snap} alt="" loading="lazy" /> : <span className="ap-ev-ic"><Icon n={e.cls === 'bm' ? 'link' : 'spark'} /></span>}
          <span className="ap-ev-txt"><b>{e.label}</b><small>{hms(e.t)}{e.end ? ' · ' + durTxt2(e.end - e.t) : ''}</small></span>
          <Icon n="play" />
        </button>)}
      </div>}
      </div></div>

      {sheet === 'search' && <ArchSearch cid={cid} day={day} cur={cur} play={play} onClose={() => setSheet('')} />}
      {sheet === 'tl' && <ArchTimelapse cid={cid} day={day} onClose={() => setSheet('')} />}
      {removing && admin && <Sheet title="Удалить файл записи?" onClose={() => !deleting && setRemoving(null)}>
        <div className="kv"><span>Камера</span><b>{cam.name}</b></div>
        <div className="kv"><span>Дата</span><b>{new Date(removing.start * 1000).toLocaleDateString('ru-RU')}</b></div>
        <div className="kv"><span>Весь файл</span><b>{hms(removing.start)} — {hms(removing.end)}</b></div>
        <div className="kv"><span>Размер</span><b>{fmtBytes(removing.size)}</b></div>
        <p className="note">Viora удалит этот файл целиком и связанные с ним события и снимки, если они не относятся к другим записям. Отменить удаление нельзя. На самом видеорегистраторе всё останется как было.</p>
        <div className="actions"><button type="button" className="btn" disabled={deleting} onClick={() => setRemoving(null)}>Отмена</button>
          <button type="button" className="btn danger" disabled={deleting} onClick={removeFile}>{deleting ? 'Удаляем…' : 'Удалить навсегда'}</button></div>
      </Sheet>}
      {sheet === 'locks' && <Sheet title="Закреплённые отрезки" onClose={() => setSheet('')}>
        {!locks.length && <div className="hint-line">Закреплённых нет. Выдели отрезок на шкале и нажми «Закрепить» — его не удалит очистка архива.</div>}
        {locks.slice().reverse().map(l => <div key={l.id} className="kv"><span>{new Date(l.from * 1000).toLocaleDateString('ru-RU')} {hms(l.from)} — {hms(l.to)}</span>
          <span className="row" style={{ flex: 'none', gap: 6 }}><button className="btn sm" onClick={() => { setSheet(''); pickDay(dayOf(l.from)); seekTo.current = l.from; if (dayOf(l.from) === day) play(l.from); }}>Смотреть</button>
            <button className="btn sm danger" onClick={async () => { await api('DELETE', 'locks/' + l.id).catch(() => {}); loadLocks(); }}>Открепить</button></span></div>)}
      </Sheet>}
      <DownloadCard dl={dl} />
      <ExtList list={EXT.archive} s={{}} cam={cam} cid={cid} day={day} data={data} cur={cur} clip={sel} play={play} />
    </div>
  );
}
function evWord(n) { n = n % 100; const k = n % 10; return n > 10 && n < 20 ? 'событий' : k === 1 ? 'событие' : k > 1 && k < 5 ? 'события' : 'событий'; }

// a camera picker with pictures (the archive tab)
function CamPicker({ cams, value, onChange }) {
  const [open, setOpen] = useState(false);
  const btn = useRef(null);
  const cur = cams.find(c => c.id === value) || cams[0];
  const dot = c => c.rec && c.rec.state === 'recording' ? 'rec' : c.online === false ? 'off' : c.enabled ? 'on' : 'idle';
  return <>
    <button ref={btn} type="button" className={'campick' + (open ? ' open' : '')} onClick={() => setOpen(!open)} aria-haspopup="listbox">
      <CamThumb id={cur.id} />
      <span className="campick-txt"><b>{cur.name}</b><small><i className={'sel-dot ' + dot(cur)} /> {cur.online === false ? 'нет связи' : cur.rec && cur.rec.state === 'recording' ? 'идёт запись' : 'на связи'} · {REC_TXT[cur.record || 'off']}</small></span>
      <Chevrons />
    </button>
    {open && <Pop anchor={btn} onClose={() => setOpen(false)} title="Камера" minWidth={320}>
      <div className="pop-list campick-list" role="listbox">{cams.map(c =>
        <button key={c.id} type="button" role="option" aria-selected={c.id === cur.id} className={'pop-item campick-item' + (c.id === cur.id ? ' sel-on' : '')} onClick={() => { setOpen(false); onChange(c.id); }}>
          <CamThumb id={c.id} />
          <span className="pop-txt">{c.name}<small><i className={'sel-dot ' + dot(c)} /> {REC_TXT[c.record || 'off']}{c.online === false ? ' · нет связи' : ''}</small></span>
          <span className="pop-mark">{c.id === cur.id && <Check />}</span>
        </button>)}</div>
    </Pop>}
  </>;
}

function ArchiveTab({ s, onEdit, seek, admin, onCameraChange }) {
  const cams = (s.cameras || []).filter(c => canRight(c, 'archive'));
  const [cid, setCid] = useState(() => { const v = (seek && seek.cid) || lsGet('rr_arch_cam', ''); return cams.some(c => c.id === v) ? v : (cams.find(c => c.record !== 'off') || cams[0] || {}).id || ''; });
  useEffect(() => { if (seek && seek.cid && seek.cid !== cid) setCid(seek.cid); }, [seek && seek.n]);
  useEffect(() => { if (cid) lsSet('rr_arch_cam', cid); }, [cid]);
  const cam = cams.find(c => c.id === cid) || cams[0];
  useEffect(() => { if (onCameraChange) onCameraChange(cam ? cam.id : ''); }, [cam && cam.id, onCameraChange]);
  const name = (s.settings && s.settings.name) || 'Viora';
  return <div className="archive">
    <div className="page-head"><h2>Архив</h2></div>
    <div className="ar-recorder-select"><span>Регистратор</span><b>{name}</b></div>
    {cam ? <><CamPicker cams={cams} value={cam.id} onChange={setCid} />
      <ArchivePlayer key={cam.id} cam={cam} admin={admin} onEdit={onEdit} seek={seek && seek.cid === cam.id ? seek : null} />
    </> : <div className="empty"><h2>Архив пуст</h2><p>{admin ? 'Сначала подключи камеры.' : 'Нет доступных записей. Уточни права у администратора.'}</p></div>}
  </div>;
}

function toT(dayStart, hhmmss) {
  const [h, m, s] = hhmmss.split(':').map(Number);
  return dayStart + (h || 0) * 3600 + (m || 0) * 60 + (s || 0);
}
function dayOf(t) { const d = new Date(t * 1000); return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`; }
