// Tab «Архив»: a camera, a day, the 24-hour bar with what was recorded, a player that walks from one 5-minute file to the next,
// seek by tapping the bar, speed, and «download this piece» (the server glues the files without re-encoding).
const pad2 = n => String(n).padStart(2, '0');
const hms = t => { const d = new Date(t * 1000); return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`; };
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
const ZOOMS =[[86400, 'День'], [21600, '6 ч'], [3600, '1 ч'], [900, '15 мин'], [300, '5 мин']];
const clampN = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const hmsFull = t => hms(t);

// The timeline: a bar you pan with one finger, pinch with two (or mouse wheel / + −), a round knob on the playhead you drag to scrub,
// and a small overview of the whole day under it (drag it to jump the window).
function Timeline({ data, cur, onSeek, locks }) {
  const ref = useRef(null), miniRef = useRef(null);
  const ptrs = useRef(new Map());
  const g = useRef(null);
  const [view, setViewState] = useState([data.start, data.end]);
  const viewR = useRef(view); viewR.current = view;
  const [follow, setFollow] = useState(true);
  const [scrub, setScrub] = useState(null);
  const day = data.end - data.start;
  const MIN = 30;
  const setView = (a, b) => {
    const span = clampN(b - a, Math.min(MIN, day), day);
    const s = clampN(a, data.start, data.end - span);
    const v = [s, s + span]; viewR.current = v; setViewState(v);
  };
  useEffect(() => { setView(data.start, data.end); setFollow(true); }, [data.day]);     // a new day: show all of it
  useEffect(() => {                                                                         // while playing, the window follows the playhead
    if (!follow || !cur || g.current) return;
    const [a, b] = viewR.current, w = b - a;
    if (w >= day) return;
    if (cur < a + w * 0.08 || cur > b - w * 0.08) setView(cur - w * 0.35, cur + w * 0.65);
  }, [cur, follow]);
  const [a, b] = view, w = b - a;
  const pos = t => ((t - a) / w) * 100;
  const rect = () => ref.current.getBoundingClientRect();
  const timeAt = x => { const r = rect(); return a + clampN((x - r.left) / r.width, 0, 1) * w; };
  const zoomTo = (span, center) => {
    const c = center != null ? center : (cur && cur >= a && cur <= b ? cur : (a + b) / 2);
    const ns = clampN(span, Math.min(MIN, day), day), k = (c - a) / w;
    setView(c - k * ns, c - k * ns + ns);
  };
  useEffect(() => {                                                // mouse wheel: zoom around the pointer, shift/side wheel pans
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
  }, [data.day]);

  const startGesture = () => {
    const pts = [...ptrs.current.values()], [va, vb] = viewR.current, r = rect();
    if (pts.length >= 2) {
      const [p, q] = pts, mid = (p.x + q.x) / 2;
      g.current = { mode: 'pinch', dist: Math.max(20, Math.abs(p.x - q.x)), va, vb, t0: va + clampN((mid - r.left) / r.width, 0, 1) * (vb - va), moved: true };
    } else if (pts.length === 1) {
      const x = pts[0].x, head = cur != null && cur >= va && cur <= vb ? r.left + (cur - va) / (vb - va) * r.width : -1e9;
      g.current = { mode: Math.abs(x - head) < 24 ? 'scrub' : 'pan', x0: x, va, vb, moved: false };
    } else g.current = null;
  };
  const down = e => {
    if (e.button > 0) return;
    ref.current.setPointerCapture(e.pointerId);
    ptrs.current.set(e.pointerId, { x: e.clientX });
    startGesture();
    if (g.current && g.current.mode === 'scrub') setScrub(timeAt(e.clientX));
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
      if (G.moved) { const d = -dx / r.width * (G.vb - G.va); setView(G.va + d, G.vb + d); setFollow(false); }
    }
  };
  const up = e => {
    if (!ptrs.current.has(e.pointerId)) return;
    const G = g.current;
    ptrs.current.delete(e.pointerId);
    if (ptrs.current.size > 0) { startGesture(); return; }                 // one finger of a pinch was lifted: carry on as a pan
    g.current = null;
    if (!G) return;
    if (G.mode === 'scrub') { const t = timeAt(e.clientX); setScrub(null); setFollow(true); onSeek(t); }
    else if (G.mode === 'pan' && !G.moved) { setFollow(true); onSeek(timeAt(e.clientX)); }
  };
  const cancel = e => { ptrs.current.delete(e.pointerId); if (!ptrs.current.size) { g.current = null; setScrub(null); } };

  // overview of the whole day: tap or drag to move the window
  const miniAt = x => { const r = miniRef.current.getBoundingClientRect(); return data.start + clampN((x - r.left) / r.width, 0, 1) * day; };
  const miniMove = e => { if (e.buttons || e.pointerType === 'touch') { const c = miniAt(e.clientX); setView(c - w / 2, c + w / 2); setFollow(false); } };
  const miniDown = e => { miniRef.current.setPointerCapture(e.pointerId); const c = miniAt(e.clientX); setView(c - w / 2, c + w / 2); setFollow(false); };

  const steps = [10, 30, 60, 300, 600, 1800, 3600, 7200, 10800, 21600];
  const step = steps.find(s => w / s <= 7) || 21600;
  const ticks = [];
  for (let t = Math.ceil(a / step) * step; t <= b; t += step) ticks.push(t);
  const shown = scrub != null ? scrub : cur;
  const headIn = shown != null && shown >= a && shown <= b;
  const seg = (s, e, minW) => ({ left: pos(Math.max(s, a)) + '%', width: Math.max(minW, pos(Math.min(e, b)) - pos(Math.max(s, a))) + '%' });
  return (
    <div className="tl">
      <div className="tl-tools">
        <button className="icon-btn sm" onClick={() => zoomTo(w / 2)} disabled={w <= MIN + 1} title="Крупнее">+</button>
        <button className="icon-btn sm" onClick={() => zoomTo(w * 2)} disabled={w >= day - 1} title="Мельче">−</button>
        <div className="seg">{ZOOMS.map(([z, l]) => <button key={z} className={Math.abs(w - Math.min(z, day)) < Math.max(2, z * 0.02) ? 'on' : ''} onClick={() => { zoomTo(z); setFollow(true); }}>{l}</button>)}</div>
        <span style={{ flex: 1 }} />
        <button className="btn sm" disabled={cur == null} onClick={() => { if (cur != null) { setFollow(true); setView(cur - w / 2, cur + w / 2); } }}>К курсору</button>
      </div>
      <div className="tl-bar" ref={ref} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={cancel}>
        {data.timeline.filter(s => s.end > a && s.start < b).map((s, i) => <i key={i} className="tl-rec" style={seg(s.start, s.end, 0.3)} />)}
        {(locks || []).filter(l => l.to > a && l.from < b).map(l => <i key={l.id} className="tl-lock" title={'Закреплено' + (l.note ? ': ' + l.note : '')} style={seg(l.from, l.to, 0.4)} />)}
        {(data.events || []).filter(e => e.t < b && (e.end || e.t + 10) > a).map(e => <i key={e.id} className="tl-ev" title={'Движение ' + hms(e.t)} style={seg(e.t, e.end || e.t + 10, 0.25)} />)}
        {headIn && <i className={'tl-head' + (scrub != null ? ' drag' : '')} style={{ left: pos(shown) + '%' }}><u className="tl-knob" /></i>}
        {scrub != null && headIn && <span className="tl-bubble" style={{ left: clampN(pos(shown), 8, 92) + '%' }}>{hmsFull(scrub)}</span>}
      </div>
      <div className="tl-ticks">{ticks.map(t => <span key={t} style={{ left: pos(t) + '%' }}>{step < 60 ? hms(t) : hms(t).slice(0, 5)}</span>)}</div>
      <div className="tl-mini" ref={miniRef} onPointerDown={miniDown} onPointerMove={miniMove}>
        {data.timeline.map((s, i) => <i key={i} className="tl-mrec" style={{ left: (s.start - data.start) / day * 100 + '%', width: Math.max(0.2, (s.end - s.start) / day * 100) + '%' }} />)}
        {cur != null && <i className="tl-mhead" style={{ left: (cur - data.start) / day * 100 + '%' }} />}
        <i className="tl-win" style={{ left: (a - data.start) / day * 100 + '%', width: w / day * 100 + '%' }} />
      </div>
      <div className="tl-help">Тяни шкалу пальцем, щипком меняй масштаб, красный кружок тяни, чтобы перемотать.</div>
    </div>
  );
}

function ArchiveTab({ s, onEdit, seek, admin }) {
  const cams = s.cameras || [];
  const [cid, setCid] = useState(() => lsGet('rr_arch_cam', '') || (cams.find(c => c.record !== 'off') || cams[0] || {}).id || '');
  const [days, setDays] = useState(null);
  const [day, setDay] = useState('');
  const [data, setData] = useState(null);
  const [seg, setSeg] = useState(null);
  const [cur, setCur] = useState(null);
  const [playing, setPlaying] = useState(false);
  const [rate, setRate] = useState(1);
  const [err, setErr] = useState('');
  const [clip, setClip] = useState(null);
  const [locks, setLocks] = useState([]);
  const [link, setLink] = useState('');
  const loadLocks = useCallback(() => { if (cid && admin) api('GET', 'locks?cam=' + cid).then(r => setLocks(r.locks)).catch(() => {}); }, [cid]);
  useEffect(() => { loadLocks(); setLink(''); }, [loadLocks]);
  const video = useRef(null);
  const pending = useRef(0);
  const seekTo = useRef(null);       // from the Events tab: open this camera at this moment
  const cam = cams.find(c => c.id === cid);

  useEffect(() => {
    if (!seek) return;
    seekTo.current = seek.t;
    if (seek.cid !== cid) setCid(seek.cid);
    else { const dd = dayOf(seek.t); if (dd === day) { if (data) { seekTo.current = null; play(seek.t); } } else { setSeg(null); setDay(dd); } }
  }, [seek && seek.n]);
  useEffect(() => {
    if (seekTo.current && data && data.day === dayOf(seekTo.current)) { const t = seekTo.current; seekTo.current = null; play(t); }
  }, [data]);
  useEffect(() => {
    if (!cid) return;
    lsSet('rr_arch_cam', cid);
    setDays(null); setData(null); setSeg(null); setCur(null);
    api('GET', `archive/${cid}/days`).then(r => {
      setDays(r.days);
      const today = new Date(); const t = `${today.getFullYear()}-${pad2(today.getMonth() + 1)}-${pad2(today.getDate())}`;
      setDay(seekTo.current ? dayOf(seekTo.current) : r.days.includes(t) || !r.days.length ? t : r.days[r.days.length - 1]);
    }).catch(e => setErr(e.message));
  }, [cid]);
  const loadDay = useCallback(async () => {
    if (!cid || !day) return;
    try { setData(await api('GET', `archive/${cid}?day=${day}`)); } catch (e) { setErr(e.message); }
  }, [cid, day]);
  useEffect(() => { loadDay(); }, [loadDay]);
  useEffect(() => { const t = setInterval(() => { if (!document.hidden) loadDay(); }, 30000); return () => clearInterval(t); }, [loadDay]);

  const play = t => {
    if (!data) return;
    const [sg, off] = findSeg(data.segments, t);
    if (!sg) { toast('Дальше записи нет'); return; }
    setErr('');
    pending.current = off;
    if (seg && seg.file === sg.file && video.current) { video.current.currentTime = off; video.current.play().catch(() => {}); }
    else setSeg(sg);
    setCur(sg.start + off);
  };
  useEffect(() => {
    const v = video.current; if (!v || !seg) return;
    v.src = '/rec/' + seg.file;
    v.playbackRate = rate;
    v.play().catch(() => {});
  }, [seg && seg.file]);
  const onMeta = () => { const v = video.current; if (pending.current) { v.currentTime = Math.min(pending.current, (v.duration || 1e9) - 0.5); pending.current = 0; } v.playbackRate = rate; };
  const onTime = () => { if (seg) setCur(seg.start + video.current.currentTime); };
  const onEnded = () => { if (seg) play(seg.end + 0.5); };
  const onErr = () => setErr(cam && cam.codec === 'h265'
    ? 'Этот браузер не умеет показывать H.265. Открой в Safari или переключи камеру на H.264 в её настройках.'
    : 'Не удалось открыть запись');
  const jump = d => { if (cur) play(Math.max(data.start, cur + d)); };
  const setSpeed = r => { setRate(r); if (video.current) video.current.playbackRate = r; };
  const toggle = () => { const v = video.current; if (!seg) { const last = data.timeline[data.timeline.length - 1]; if (last) play(Math.max(last.start, last.end - 60)); return; } v.paused ? v.play() : v.pause(); };

  if (!cams.length) return <div className="empty"><h2>Архив пуст</h2><p>Сначала подключи камеры.</p></div>;
  const total = data ? data.timeline.reduce((n, x) => n + x.end - x.start, 0) : 0;
  const clipUrl = clip && `/api/archive/${cid}/clip?from=${clip[0]}&to=${clip[1]}`;
  const sorted = (days || []).slice().sort();
  const prevDay = sorted.filter(d => d < day).pop();
  const nextDay = sorted.find(d => d > day);
  const pickDay = d => { if (!d || d === day) return; setDay(d); setSeg(null); setCur(null); setClip(null); };
  return (
    <div className="archive">
      <div className="page-head"><h2>Архив</h2></div>
      <div className="arch-head">
        <Select className="title" title="Камера" value={cid} onChange={setCid} options={cams.map(c => ({
          value: c.id, label: c.name,
          dot: c.rec && c.rec.state === 'recording' ? 'rec' : c.online === false ? 'off' : c.enabled ? 'on' : 'idle',
          sub: REC_TXT[c.record || 'off'] + (c.online === false ? ' · нет связи' : ''),
        }))} />
        <div className="day-nav">
          <button className="icon-btn" disabled={!days || !prevDay} onClick={() => pickDay(prevDay)} aria-label="Предыдущий день с записью" title="Предыдущий день с записью"><Icon n="back" /></button>
          <DateField value={day} onChange={pickDay} marked={days || []} title="День записи" />
          <button className="icon-btn" disabled={!days || !nextDay} onClick={() => pickDay(nextDay)} aria-label="Следующий день с записью" title="Следующий день с записью"><Icon n="chev" /></button>
        </div>
      </div>
      {cam && cam.record === 'off' && <div className="note">Запись этой камеры выключена: архив пополняться не будет.{onEdit && <button className="btn sm" style={{ marginLeft: 8 }} onClick={() => onEdit(cam.id)}>Включить</button>}</div>}
      <div className="player">
        <video ref={video} playsInline muted controls={false} onLoadedMetadata={onMeta} onTimeUpdate={onTime} onEnded={onEnded} onError={onErr}
          onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onClick={toggle} />
        {!seg && <div className="player-msg">{data && data.timeline.length ? 'Нажми на шкалу, чтобы смотреть' : days && !days.length ? 'Записей пока нет' : data ? 'За этот день записей нет' : ''}</div>}
        {err && <div className="player-msg bad">{err}</div>}
        {cur && <span className="player-time">{hms(cur)}</span>}
      </div>
      {data && <>
        <Timeline data={data} cur={cur} onSeek={play} locks={locks} />
        <div className="arch-ctl">
          <button className="icon-btn" onClick={() => jump(-30)} title="Назад 30 с">−30</button>
          <button className="icon-btn big" onClick={toggle} title={playing ? 'Пауза' : 'Смотреть'}><Icon n={playing ? 'pause' : 'play'} /></button>
          <button className="icon-btn" onClick={() => jump(30)} title="Вперёд 30 с">+30</button>
          <div className="seg">{[1, 2, 4, 8].map(r => <button key={r} className={rate === r ? 'on' : ''} onClick={() => setSpeed(r)}>{r}×</button>)}</div>
          <span style={{ flex: 1 }} />
          <span className="mono">записано {Math.floor(total / 3600)} ч {Math.round(total % 3600 / 60)} мин</span>
          <button className="btn sm" disabled={!cur} onClick={() => setClip(clip ? null : [Math.floor(cur - 60), Math.floor(cur + 60)])}><Icon n="download" /> Скачать отрезок</button>
        </div>
        {data.events && data.events.length > 0 && <div className="ev-strip">{data.events.slice(0, 60).map(e =>
          <button key={e.id} className="ev-mini" onClick={() => play(Math.max(data.start, e.t - 3))} title={'Движение ' + hms(e.t)}>
            {e.snap ? <img src={`/api/events/${e.id}/snap.jpg`} alt="" loading="lazy" /> : <span className="thumb none"><Icon n="bell" /></span>}
            <span className="mono">{hms(e.t)}</span>
          </button>)}</div>}
        {clip && <div className="clip">
          <Field group label="С"><TimeField seconds title="Начало отрезка" value={hms(clip[0])} onChange={v => setClip([toT(data.start, v), clip[1]])} /></Field>
          <Field group label="По"><TimeField seconds title="Конец отрезка" value={hms(clip[1])} onChange={v => setClip([clip[0], toT(data.start, v)])} /></Field>
          <div className="clip-act">
            <span className="mono">{clip[1] > clip[0] ? Math.round((clip[1] - clip[0]) / 60 * 10) / 10 + ' мин' : 'неверный отрезок'}</span>
            {admin && <button className="btn sm" disabled={!(clip[1] > clip[0])} onClick={async () => {
              const note = '';
              const r = await api('POST', 'locks', { cam: cid, from: clip[0], to: clip[1], note }).catch(e => ({ ok: false, error: e.message }));
              r.ok ? (toast('Отрезок закреплён: очистка его не удалит'), loadLocks()) : toast(r.error, true);
            }}>Закрепить</button>}
            <button className="btn sm" disabled={!(clip[1] > clip[0] && clip[1] - clip[0] <= 3600)} onClick={async () => {
              const r = await api('POST', 'shares', { cam: cid, from: clip[0], to: clip[1], hours: 72 }).catch(e => ({ ok: false, error: e.message }));
              if (!r.ok) { toast(r.error, true); return; }
              const url = location.origin + r.url; setLink(url);
              try { await navigator.clipboard.writeText(url); toast('Ссылка скопирована, действует 3 дня'); } catch (e) { toast('Ссылка готова, действует 3 дня'); }
            }}>Ссылка</button>
            <a className={'btn sm primary' + (clip[1] > clip[0] && clip[1] - clip[0] <= 3600 ? '' : ' off')} href={clipUrl} download>Скачать MP4</a>
          </div>
          {link && <div className="share-link"><input className="plain" readOnly value={link} onFocus={e => e.target.select()} /><span className="hint-line">Кто откроет ссылку, увидит только этот отрезок, без пароля. Действует 3 дня.</span></div>}
        </div>}
        <ExtList list={EXT.archive} s={s} cam={cam} cid={cid} day={day} data={data} cur={cur} clip={clip} play={play} />
        {locks.length > 0 && <div className="locks">
          <div className="mono">Закреплённые отрезки этой камеры</div>
          {locks.slice().reverse().map(l => <div key={l.id} className="kv"><span>{new Date(l.from * 1000).toLocaleDateString('ru-RU')} {hms(l.from)} — {hms(l.to)}{l.note ? ' · ' + l.note : ''}</span>
            <span className="row" style={{ flex: 'none', gap: 6 }}><button className="btn sm" onClick={() => play(l.from)}>Смотреть</button>
              <button className="btn sm" onClick={async () => { await api('DELETE', 'locks/' + l.id).catch(() => {}); loadLocks(); }}>Открепить</button></span></div>)}
        </div>}
      </>}
    </div>
  );
}

function toT(dayStart, hhmmss) {
  const [h, m, s] = hhmmss.split(':').map(Number);
  return dayStart + (h || 0) * 3600 + (m || 0) * 60 + (s || 0);
}

function dayOf(t) { const d = new Date(t * 1000); return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`; }
