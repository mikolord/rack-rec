// A compact overview of the selected camera's actual local archive.
function DeskScrub({ cam, onSeek, live }) {
  const cid = cam && cam.id;
  const permitted = !!cam && canRight(cam, 'archive');
  const [day, setDay] = useState('');
  const [days, setDays] = useState(null);
  const [data, setData] = useState(null);
  const [status, setStatus] = useState('loading');
  const [nvr, setNvr] = useState(null);
  const [nvrOpen, setNvrOpen] = useState(false);
  const [hint, setHint] = useState('');
  const [cursor, setCursor] = useState(null);
  const [windowEnd, setWindowEnd] = useState(null);
  const [followToday, setFollowToday] = useState(false);
  const hidden = useHidden();
  useEffect(() => {
    let alive = true;
    setDay(''); setDays(null); setData(null); setNvr(null); setHint(''); setCursor(null); setWindowEnd(null); setFollowToday(false); setNvrOpen(false);
    if (!cid || !permitted) { setStatus('denied'); return () => { alive = false; }; }
    setStatus('loading');
    let started = false;
    const start = () => {
      if (started || document.hidden) return;
      started = true;
      api('GET', `archive/${cid}/days`).then(r => {
        if (!alive) return;
        const list = Array.isArray(r.days) ? r.days : [];
        const today = todayIso();
        setDays(list); setFollowToday(true); setDay(today);
      }).catch(e => { if (alive) { const denied = e.status === 403 || e.status === 404; if (!denied) started = false; setStatus(denied ? 'denied' : 'error'); } });
      api('GET', `archive/${cid}/nvr`).then(r => { if (alive && r.supported) setNvr(r); }).catch(() => {});
    };
    document.addEventListener('visibilitychange', start);
    window.addEventListener('online', start);
    const retry = setInterval(start, 60000);
    start();
    return () => { alive = false; clearInterval(retry); document.removeEventListener('visibilitychange', start); window.removeEventListener('online', start); };
  }, [cid, permitted]);
  useEffect(() => {
    if (!cid || !permitted || !day) return;
    let alive = true, sequence = 0;
    setData(null); setHint(''); setCursor(null); setWindowEnd(null); setStatus('loading');
    const load = () => {
      const current = ++sequence;
      return api('GET', `archive/${cid}?day=${encodeURIComponent(day)}`).then(r => {
        if (!alive || current !== sequence) return;
        setData(r); setStatus('ready');
      }).catch(e => { if (alive && current === sequence) { setData(null); setStatus(e.status === 403 || e.status === 404 ? 'denied' : 'error'); } });
    };
    const refresh = () => {
      if (document.hidden) return;
      const today = todayIso();
      if (followToday && today !== day) {
        api('GET', `archive/${cid}/days`).then(r => { if (alive) setDays(Array.isArray(r.days) ? r.days : []); }).catch(() => {});
        setDay(today); return;
      }
      load();
    };
    if (!document.hidden) load();
    const timer = setInterval(refresh, 60000);
    document.addEventListener('visibilitychange', refresh);
    return () => { alive = false; clearInterval(timer); document.removeEventListener('visibilitychange', refresh); };
  }, [cid, permitted, day, followToday]);
  const timeline = data && Array.isArray(data.segments) ? data.segments.filter(x => Number.isFinite(x.start) && Number.isFinite(x.end) && x.end > x.start) : [];
  const lastEnd = timeline.length ? Math.min(data.end, Math.max(...timeline.map(x => x.end))) : 0;
  const earliest = timeline.length ? Math.max(data.start, Math.min(...timeline.map(x => x.start))) : 0;
  const minEnd = timeline.length ? Math.min(lastEnd, earliest + 3600) : 0;
  const end = windowEnd == null ? lastEnd : Math.max(minEnd, Math.min(lastEnd, windowEnd));
  const begin = timeline.length ? Math.max(data.start, end - 3600) : 0;
  const span = Math.max(1, end - begin);
  const visible = timeline.filter(x => x.end > begin && x.start < end);
  const last = visible.length ? Math.max(begin, Math.max(...visible.map(x => Math.min(end, x.end))) - .5) : null;
  const at = cursor != null && cursor >= begin && cursor < end ? cursor : last;
  const now = Date.now() / 1000;
  const liveNow = !!live && !hidden && cam && cam.online === true && day === todayIso() && end >= now - 120 && end <= now + 30;
  const percent = t => Math.max(0, Math.min(100, (t - begin) / span * 100));
  const isRecorded = t => timeline.some(x => t >= x.start && t < x.end);
  const pick = t => {
    if (t == null) return;
    t = Math.min(end - .1, Math.max(begin, t));
    if (!isRecorded(t)) { setHint('В этом месте нет записи'); return; }
    setHint(''); onSeek(cid, t, false);
  };
  const eventMarks = data && Array.isArray(data.events) ? data.events.filter(e => Number.isFinite(e.t) && e.t < end && (e.end || e.t + 2) > begin) : [];
  return <section className="vd-scrub" aria-label="Шкала архива">
    <div className="vd-scrub-head"><strong>{cam ? cam.name : 'Архив'}</strong>
      {permitted && day && <div className="vd-scrub-date-wrap" data-today={day === todayIso() ? 'yes' : 'no'} role="group" aria-label="Дата архива"><DateField className="vd-scrub-date" value={day} marked={days || []} max={todayIso()} title="Дата архива" onChange={d => { setFollowToday(d === todayIso()); setDay(d); }} /></div>}
      {timeline.length > 0 && <div className="vd-scrub-nav"><button type="button" aria-label="Предыдущий час" disabled={end <= minEnd} onClick={() => { setWindowEnd(Math.max(minEnd, end - 3600)); setCursor(null); }}><Icon n="back" /></button><button type="button" aria-label="Следующий час" disabled={end >= lastEnd} onClick={() => { setWindowEnd(end + 3600 >= lastEnd ? null : end + 3600); setCursor(null); }}><Icon n="chev" /></button></div>}
      <span className="vd-scrub-spacer" />
      {status === 'ready' && timeline.length > 0 && <span className="vd-scrub-live">{liveNow && <i />}{liveNow ? 'Прямой эфир' : 'Записи'}</span>}
      {nvr && status !== 'denied' && <button className="vd-scrub-action" type="button" onClick={() => setNvrOpen(true)}>Архив регистратора</button>}
      <button className="vd-scrub-action" type="button" disabled={at == null || !timeline.some(x => at >= x.start && at < x.end && x.end - x.start >= 2)} onClick={() => onSeek(cid, at, true)}><Icon n="range" />Выбрать фрагмент</button>
    </div>
    {status === 'loading' ? <div className="vd-scrub-message" role="status">Загружаю архив…</div> : status === 'denied' ? <div className="vd-scrub-message">Нет доступа к архиву этой камеры</div> : status === 'error' ? <div className="vd-scrub-message">Не удалось загрузить архив</div> : !timeline.length ? <div className="vd-scrub-message">{nvr ? 'Локальных записей нет. Можно открыть архив регистратора.' : 'Записей за этот день нет'}</div> : <div className="vd-scrub-timeline">
      <div className="vd-scrub-labels">{Array.from({ length: 7 }, (_, i) => <span key={i}>{hms(begin + span * i / 6).slice(0, 5)}</span>)}</div>
      <div className="vd-scrub-ruler" />
      <div className="vd-scrub-track" role="slider" tabIndex={0} aria-label="Время записи" aria-valuemin={Math.floor(begin)} aria-valuemax={Math.floor(end)} aria-valuenow={Math.floor(at == null ? begin : at)} aria-valuetext={at == null ? 'Нет записи' : hms(at)}
        onClick={e => { const r = e.currentTarget.getBoundingClientRect(); pick(begin + span * (e.clientX - r.left) / r.width); }}
        onKeyDown={e => {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(at); }
          else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight' || e.key === 'Home' || e.key === 'End') {
            e.preventDefault();
            const next = e.key === 'Home' ? begin : e.key === 'End' ? end - .5 : (at == null ? begin : at) + (e.key === 'ArrowRight' ? 1 : -1) * (e.shiftKey ? 600 : 60);
            setWindowEnd(end); setCursor(Math.max(begin, Math.min(end - .5, next))); setHint('');
          }
        }}>
        {timeline.filter(x => x.end > begin && x.start < end).map((x, i) => <i className="vd-scrub-recorded" key={i} style={{ left: percent(x.start) + '%', width: Math.max(.15, percent(x.end) - percent(x.start)) + '%' }} />)}
        {eventMarks.map((e, i) => <i className="vd-scrub-mark" key={e.id || i} style={{ left: percent(e.t) + '%', width: Math.max(.3, percent(e.end || e.t + 2) - percent(e.t)) + '%' }} />)}
        {at != null && <i className="vd-scrub-cursor" style={{ left: percent(at) + '%' }}><b>{hms(at)}</b></i>}
      </div>
    </div>}
    {hint && <div className="vd-scrub-hint" role="status">{hint}</div>}
    {nvrOpen && nvr && <NvrArchiveSheet cam={cam} cap={nvr} onClose={() => setNvrOpen(false)} />}
  </section>;
}

extCss('desk-scrub', `
.vd-scrub { position:relative; height:clamp(100px,12.25vh,138px); min-height:100px; padding:13px 22px 12px; display:flex; flex-direction:column; justify-content:space-between; gap:7px; border:1px solid var(--line); border-radius:24px; background:var(--card); color:var(--text); overflow:visible; }
.vd-scrub-head { display:flex; align-items:center; gap:16px; min-width:0; height:26px; }
.vd-scrub-head strong { flex:0 1 auto; min-width:0; max-width:32%; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:16px; }
html[data-look][data-theme] .vd-scrub .vd-scrub-date { display:flex; align-items:center; gap:5px; height:30px; min-height:30px; width:auto; padding:0; border:0; background:transparent; color:var(--text2); font-size:13px; white-space:nowrap; cursor:pointer; }
.vd-scrub-date svg { width:16px; height:16px; }
.vd-scrub-date-wrap[data-today="yes"] .vd-scrub-date .sel-v { font-size:0; }
.vd-scrub-date-wrap[data-today="yes"] .vd-scrub-date .sel-v::after { content:"Сегодня"; font-size:13px; }
.vd-scrub-nav { display:flex; gap:2px; }
.vd-scrub-nav button { display:grid; place-items:center; width:28px; height:30px; border:0; border-radius:6px; background:transparent; color:var(--text2); cursor:pointer; }
.vd-scrub-nav button:disabled { opacity:.3; cursor:default; }
.vd-scrub-nav svg { width:16px; height:16px; }
.vd-scrub-spacer { flex:1; }
.vd-scrub-live { color:var(--text2); font-size:13px; white-space:nowrap; }
.vd-scrub-live i { display:inline-block; width:7px; height:7px; margin-right:6px; border-radius:50%; background:#ff453a; }
.vd-scrub-action { display:inline-flex; align-items:center; gap:5px; min-height:34px; padding:0 4px; border:0; background:transparent; color:var(--accent); font:inherit; font-size:13px; white-space:nowrap; cursor:pointer; }
.vd-scrub-action:disabled { opacity:.45; cursor:default; }
.vd-scrub-action svg { width:16px; height:16px; }
.vd-scrub-timeline { display:grid; grid-template-rows:17px 7px 12px; align-content:center; gap:5px; min-width:0; padding-bottom:1px; }
.vd-scrub-labels { display:flex; justify-content:space-between; color:var(--text2); font-size:12px; font-variant-numeric:tabular-nums; }
.vd-scrub-ruler { background:repeating-linear-gradient(90deg, #8e8e9880 0 1px, transparent 1px calc(100% / 120)) bottom left / 100% 4px no-repeat, repeating-linear-gradient(90deg,#8e8e98aa 0 1px,transparent 1px calc(100% / 24)); border-right:1px solid #8e8e9880; }
.vd-scrub-track { position:relative; border-radius:5px; background:#7775; cursor:pointer; }
.vd-scrub-recorded, .vd-scrub-mark { position:absolute; display:block; pointer-events:none; }
.vd-scrub-recorded { top:0; bottom:0; background:#3879d8; border-radius:4px; }
.vd-scrub-mark { bottom:0; height:55%; background:#ff9f0a; border-radius:2px; }
.vd-scrub-cursor { position:absolute; bottom:0; height:33px; border-left:2px solid #ff9f0a; pointer-events:none; }
.vd-scrub-cursor b { position:absolute; top:-16px; right:-8px; padding:0 6px; border-radius:6px; background:#ff9f0a; color:#181106; font-size:12px; font-style:normal; line-height:20px; font-variant-numeric:tabular-nums; }
.vd-scrub-message { padding:12px 0; color:var(--text2); font-size:13px; }
.vd-scrub-hint { position:absolute; right:22px; bottom:12px; padding:4px 8px; border-radius:6px; background:var(--card); color:var(--text); font-size:12px; }
.vd-scrub button:focus-visible, .vd-scrub input:focus-visible, .vd-scrub-track:focus-visible { outline:2px solid var(--accent); outline-offset:3px; }
@media (max-height:840px) { .vd-scrub { padding-top:9px; padding-bottom:15px; gap:4px; } .vd-scrub-head { height:24px; flex:none; } .vd-scrub-timeline { grid-template-rows:15px 6px 10px; gap:4px; padding-bottom:0; } }
@media (min-width:761px) and (max-width:1100px) { .vd-scrub-head { gap:8px; } .vd-scrub-head strong { max-width:20%; } }
@media (max-width:760px) { .vd-scrub { display:none; } }
`);
