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
const ZOOMS = [[86400, '24 ч'], [21600, '6 ч'], [3600, '1 ч'], [900, '15 мин']];

function findSeg(segs, t) {
  for (const s of segs) {
    if (t >= s.start && t < s.end) return [s, t - s.start];
    if (s.start > t) return [s, 0];
  }
  return [null, 0];
}

function Timeline({ data, cur, zoom, onSeek, locks }) {
  const ref = useRef(null);
  const [view, setView] = useState([data.start, data.end]);
  useEffect(() => {                                    // keep the playhead in view when zoomed in
    const span = zoom;
    if (span >= 86400) { setView([data.start, data.end]); return; }
    const c = cur || data.start + 43200;
    let a = Math.max(data.start, c - span / 2);
    a = Math.min(a, data.end - span);
    setView([a, a + span]);
  }, [zoom, data.start, Math.floor((cur || 0) / (zoom / 4))]);
  const [a, b] = view, w = b - a;
  const pos = t => ((t - a) / w) * 100;
  const step = w > 43200 ? 10800 : w > 10800 ? 3600 : w > 1800 ? 600 : 120;
  const ticks = [];
  for (let t = Math.ceil(a / step) * step; t <= b; t += step) ticks.push(t);
  const click = e => {
    const r = ref.current.getBoundingClientRect();
    const x = (e.touches ? e.touches[0].clientX : e.clientX) - r.left;
    onSeek(a + Math.max(0, Math.min(1, x / r.width)) * w);
  };
  return (
    <div className="tl">
      <div className="tl-bar" ref={ref} onClick={click}>
        {data.timeline.filter(s => s.end > a && s.start < b).map((s, i) =>
          <i key={i} className="tl-rec" style={{ left: pos(Math.max(s.start, a)) + '%', width: Math.max(0.3, pos(Math.min(s.end, b)) - pos(Math.max(s.start, a))) + '%' }} />)}
        {(locks || []).filter(l => l.to > a && l.from < b).map(l =>
          <i key={l.id} className="tl-lock" title={'Закреплено' + (l.note ? ': ' + l.note : '')} style={{ left: pos(Math.max(l.from, a)) + '%', width: Math.max(0.4, pos(Math.min(l.to, b)) - pos(Math.max(l.from, a))) + '%' }} />)}
        {(data.events || []).filter(e => e.t < b && (e.end || e.t + 10) > a).map(e =>
          <i key={e.id} className="tl-ev" title={'Движение ' + hms(e.t)} style={{ left: pos(Math.max(e.t, a)) + '%', width: Math.max(0.25, pos(Math.min(e.end || e.t + 10, b)) - pos(Math.max(e.t, a))) + '%' }} />)}
        {cur && cur >= a && cur <= b && <i className="tl-head" style={{ left: pos(cur) + '%' }} />}
      </div>
      <div className="tl-ticks">{ticks.map(t => <span key={t} style={{ left: pos(t) + '%' }}>{hms(t).slice(0, 5)}</span>)}</div>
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
  const [zoom, setZoom] = useState(86400);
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
  return (
    <div className="archive">
      <div className="page-head"><h2>Архив</h2></div>
      <div className="chips">{cams.map(c => <button key={c.id} className={'chip' + (c.id === cid ? ' on' : '')} onClick={() => setCid(c.id)}>
        {c.rec && c.rec.state === 'recording' && <span className="rec-dot" />}{c.name}</button>)}</div>
      {cam && cam.record === 'off' && <div className="note">Запись этой камеры выключена: архив пополняться не будет.{onEdit && <button className="btn sm" style={{ marginLeft: 8 }} onClick={() => onEdit(cam.id)}>Включить</button>}</div>}
      {days && days.length > 0 && <div className="chips days">{days.slice(-14).reverse().map(d => <button key={d} className={'chip' + (d === day ? ' on' : '')} onClick={() => { setDay(d); setSeg(null); setCur(null); }}>{dayLabel(d)}</button>)}</div>}
      <div className="player">
        <video ref={video} playsInline muted controls={false} onLoadedMetadata={onMeta} onTimeUpdate={onTime} onEnded={onEnded} onError={onErr}
          onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onClick={toggle} />
        {!seg && <div className="player-msg">{data && data.timeline.length ? 'Нажми на шкалу, чтобы смотреть' : days && !days.length ? 'Записей пока нет' : data ? 'За этот день записей нет' : ''}</div>}
        {err && <div className="player-msg bad">{err}</div>}
        {cur && <span className="player-time">{hms(cur)}</span>}
      </div>
      {data && <>
        <Timeline data={data} cur={cur} zoom={zoom} onSeek={play} locks={locks} />
        <div className="arch-ctl">
          <button className="icon-btn" onClick={() => jump(-30)} title="Назад 30 с">−30</button>
          <button className="icon-btn big" onClick={toggle} title={playing ? 'Пауза' : 'Смотреть'}><Icon n={playing ? 'pause' : 'play'} /></button>
          <button className="icon-btn" onClick={() => jump(30)} title="Вперёд 30 с">+30</button>
          <div className="seg">{[1, 2, 4, 8].map(r => <button key={r} className={rate === r ? 'on' : ''} onClick={() => setSpeed(r)}>{r}×</button>)}</div>
          <div className="seg">{ZOOMS.map(([z, l]) => <button key={z} className={zoom === z ? 'on' : ''} onClick={() => setZoom(z)}>{l}</button>)}</div>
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
          <Field label="С"><input type="time" step="1" value={hms(clip[0])} onChange={e => setClip([toT(data.start, e.target.value), clip[1]])} /></Field>
          <Field label="По"><input type="time" step="1" value={hms(clip[1])} onChange={e => setClip([clip[0], toT(data.start, e.target.value)])} /></Field>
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
