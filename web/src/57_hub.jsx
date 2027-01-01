// An object is a separately administered Viora, reachable only through its Hub.
// Keep all media URLs and per-device layout keys scoped to the selected object.
const HubNavigation = React.createContext(null);

function hubTime(t) {
  return t ? new Date(t * 1000).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '';
}

function hubCount(n) { return n + ' ' + camWord(n); }

function HubLocations({ onClose, index = false }) {
  const { sites, selected, localName, onSelect } = React.useContext(HubNavigation);
  const [query, setQuery] = useState('');
  const term = query.trim().toLowerCase();
  const showLocal = !index && (!term || localName.toLowerCase().includes(term));
  const matches = sites.filter(s => s.name.toLowerCase().includes(term));
  const choose = id => { if (onClose) onClose(); onSelect(id); };
  return <div className="vh-locations">
    <div className="pop-search vh-search"><Icon n="search" />
      <input type="search" aria-label="Поиск объектов" placeholder="Поиск объектов" value={query} onChange={e => setQuery(e.target.value)} />
    </div>
    <div className="vf-choices hub-menu">
      {showLocal && <button aria-current={!selected} onClick={() => choose('')}>
        <span className="vh-glyph"><Icon n="home" /></span>
        <span className="vf-choice-info"><b>{localName}</b><small>Этот сервер</small></span>
        {!selected && <Icon n="check" />}
      </button>}
      {matches.map(s => <button key={s.id} aria-current={s.id === selected} onClick={() => choose(s.id)}>
        {s.sample && s.cameras.length ? <span className="vf-choice-image"><VioraDemoPicture index={s.cameras[0].illustration} /></span> :
          <span className="vh-glyph"><Icon n="nvr" /></span>}
        <span className="vf-choice-info"><b>{s.name}</b>
          {s.sample ? <small>Демо · {hubCount(s.total)}</small> :
            <small><i className={'hub-dot' + (s.online ? ' on' : '')} />
              {s.online ? 'В сети' : 'Нет связи'} · {hubCount(s.total)}{s.recording ? ' · Запись ' + s.recording : ''}
            </small>}
        </span>
        {s.id === selected && <Icon n="check" />}
      </button>)}
      {!showLocal && !matches.length && <div className="vh-empty">Объекты не найдены</div>}
    </div>
  </div>;
}

// Remote objects are separate workspaces. Move the current surface only,
// then let the selected object start its own authenticated request.
function useHubSwipe(nav, ref, enabled) {
  const animation = useRef(null);
  React.useLayoutEffect(() => {
    const target = ref.current;
    return () => {
      animation.current?.cancel();
      if (target) target.style.transform = '';
    };
  }, [enabled, nav?.selected]);
  return useVioraFlick({
    enabled: !!(enabled && nav?.sites.length), distance: 52,
    before: () => animation.current?.cancel(),
    drag: dx => {
      if (ref.current) ref.current.style.transform = 'translateX(' + 48 * Math.tanh(dx / 110) + 'px)';
    },
    settle: dir => {
      const el = ref.current;
      if (el) {
        const last = el.style.transform;
        el.style.transform = '';
        if (!dir && last && el.animate && !vioraReduceMotion()) {
          animation.current = el.animate([{ transform: last }, { transform: 'none' }], {
            duration: 205, easing: 'cubic-bezier(.22,.82,.22,1)',
          });
        }
      }
      if (!dir || !nav) return;
      const ids = ['', ...nav.sites.map(s => s.id)];
      nav.onSelect(ids[(ids.indexOf(nav.selected) + dir + ids.length) % ids.length], dir);
    },
  });
}

function HubSwitch({ rail = false }) {
  const nav = React.useContext(HubNavigation);
  const [open, setOpen] = useState(false);
  const caption = useRef(null);
  const gesture = useHubSwipe(nav, caption, !open);
  if (!nav) return null;
  const site = nav.sites.find(s => s.id === nav.selected);
  return <div className={'hub-switch' + (rail ? ' vh-rail' : '')}>
    <button className="hub-switch-button" aria-expanded={open} aria-haspopup="dialog"
      {...gesture} onClick={() => setOpen(true)}>
      <Icon n={site ? 'nvr' : 'home'} />
      <span ref={caption}><b>{site ? site.name : nav.localName}</b>
        <small>{site?.sample ? 'Демо' : site ? (site.online ? hubCount(site.total) : 'Нет связи') : 'Этот сервер'} · Объекты</small>
      </span>
      <Icon n="down2" />
    </button>
    {open && <Sheet title="Объекты" onClose={() => setOpen(false)}><HubLocations onClose={() => setOpen(false)} /></Sheet>}
  </div>;
}

function HubIndex() {
  return <div className="vh-index">
    <div className="page-head"><h2>Объекты</h2></div>
    <HubLocations index />
  </div>;
}

function HubWorkspace({ site, wide, tab, setTab, admin, user, offline, theme, toggleTheme, onRecSettings }) {
  const nav = React.useContext(HubNavigation);
  const [data, setData] = useState(null), [error, setError] = useState('');
  const [selected, setSelected] = useState(''), [focus, setFocus] = useState(null);
  const [refresh, setRefresh] = useState(0), [editing, setEditing] = useState(false);
  const [playing, setPlaying] = useState(false), [hidden, setHidden] = useState(document.hidden);
  const prefix = 'hub/sites/' + site.id + '/';
  const baseKey = 'rr_hub_' + user + '_' + site.id;
  const [mode, setMode] = useState(() => lsGet(baseKey + '_layout', 'tiles'));
  const [orderTick, setOrderTick] = useState(0);
  const orderKey = baseKey + '_' + mode;
  const all = useMemo(() => {
    const rows = (data?.cameras || []).map(c => ({ ...c, enabled: true, rec: { state: c.recording ? 'recording' : 'idle' } }));
    const saved = lsJson(orderKey, []);
    if (!Array.isArray(saved)) return rows;
    const index = new Map(saved.map((id, i) => [id, i]));
    return rows.sort((a, b) => (index.get(a.id) ?? 10000) - (index.get(b.id) ?? 10000));
  }, [data, orderKey, orderTick]);
  const canArchive = all.some(c => c.rights.includes('archive'));
  const tabs = TABS.filter(t => t.id !== 'cameras' && (t.id !== 'archive' || canArchive || tab === 'archive'));
  const cams = tab === 'archive' ? all.filter(c => c.rights.includes('archive')) : all;
  const cam = cams.find(c => c.id === selected) || (tab !== 'live' ? cams[0] : null);
  const online = !offline && site.online && data?.online;
  const surface = useRef(null);
  const gesture = useHubSwipe(nav, surface, !wide && tab === 'live' && !cam && !editing);
  React.useLayoutEffect(() => {
    const el = surface.current;
    if (!el?.animate || !nav?.direction || vioraReduceMotion()) return;
    const dx = nav.direction === 'left' ? 42 : -42;
    const anim = el.animate([{ opacity: .48, transform: 'translateX(' + dx + 'px)' }, { opacity: 1, transform: 'none' }],
      { duration: 285, easing: 'cubic-bezier(.2,.72,.24,1)' });
    return () => anim.cancel();
  }, [site.id, tab]);
  const select = id => { setSelected(id); setFocus(null); setEditing(false); window.scrollTo(0, 0); };
  const navigate = (id, dir) => {
    setEditing(false); setFocus(null);
    if (id === 'settings') { if (admin) onRecSettings('hub:' + site.id, 'recorder'); else onRecSettings('privacy'); return; }
    if (id === 'live' && tab === 'live') select('');
    else if (cam) setSelected(cam.id);
    setTab(id, dir);
  };
  useEffect(() => {
    let active = true, timer;
    const ctl = new AbortController();
    const update = async () => {
      try {
        const next = await api('GET', prefix.slice(0, -1), null, { signal: ctl.signal });
        if (!active) return;
        setData(next); setError('');
        setSelected(old => next.cameras.some(c => c.id === old) ? old : '');
      } catch (e) {
        if (active) { setData(null); setSelected(''); setError(e.message); }
      } finally { if (active) timer = setTimeout(update, 9000); }
    };
    update();
    return () => { active = false; clearTimeout(timer); ctl.abort(); };
  }, [site.id, site.online, refresh]);
  useEffect(() => {
    const change = () => setHidden(document.hidden);
    document.addEventListener('visibilitychange', change);
    return () => document.removeEventListener('visibilitychange', change);
  }, []);
  const changeMode = value => { lsSet(baseKey + '_layout', value); setMode(value); };
  const menu = [
    { header: 'Вид камер' },
    ...[['tiles', 'Плитки', 'grid'], ['feed', 'Лента', 'feed'], ['compact', 'Компактно', 'list']].map(([value, name, icon]) =>
      ({ icon, label: name, on: mode === value, onClick: () => changeMode(value) })),
    { sep: true },
    { icon: 'grip', label: 'Настроить порядок', onClick: () => setEditing(true) },
    { icon: 'refresh', label: 'Обновить', onClick: () => setRefresh(n => n + 1) },
  ];
  const back = () => {
    if (cam) { select(''); if (tab !== 'live') setTab('live'); }
    else nav.onSelect('');
  };
  const title = tabs.find(t => t.id === tab)?.label;
  return <>
    {wide && <div className="vd-layout vd-navigation">
      <DeskSide all={all} cams={cams} sel={cam?.id} setSel={select} favs={[]} name={site.name} admin={admin}
        theme={theme} toggleTheme={toggleTheme} onRecSettings={onRecSettings} offline={!online} tab={tab}
        tabs={tabs} setTab={navigate} streams={{}} remotePrefix={prefix} siteId={site.id} tick={refresh} />
    </div>}
    <main className={'vh-main' + (wide ? ' vd-other' : '')}>
      <div className="page-head">
        <h2>{title}</h2>
        <div className="ph-tools">
          {tab === 'live' && online && !cam && !editing && <>
            <button type="button" className={'btn sm vh-run' + (playing ? ' primary' : '')} aria-pressed={playing} onClick={() => setPlaying(!playing)}>
              <Icon n={playing ? 'pause' : 'play'} />{playing ? 'Пауза' : 'Эфир'}
            </button>
            <MenuButton className="icon-btn ph-more" title="Вид камер" items={menu} />
          </>}
          {tab !== 'live' && <button type="button" className="icon-btn ph-more" aria-label="Обновить" onClick={() => setRefresh(n => n + 1)}><Icon n="refresh" /></button>}
        </div>
      </div>
      {!wide && <HubSwitch />}
      <section className="hub-site" ref={surface} {...gesture}>
        {error && <div className="note bad" role="alert">{error}</div>}
        {!data && !error && <Spinner />}
        {data && !online && <div className="vh-empty" role="status"><Icon n="off" /><h3>Нет связи с объектом</h3>
          <p>{site.lastSeen ? 'Последняя связь ' + hubTime(site.lastSeen) : 'Ждём подключения регистратора.'}</p>
          <button className="btn sm" onClick={() => setRefresh(n => n + 1)}>Обновить</button>
        </div>}
        {online && !cams.length && <div className="vh-empty"><Icon n="camera" />
          <p>{tab === 'archive' ? 'На объекте не открыт доступ к архиву.' : 'Нет доступных камер. Обратись к администратору объекта.'}</p>
        </div>}
        {online && cams.length > 0 && !cam && (editing ?
          <Reorder key={orderKey} cams={cams} prefix={prefix} onDone={() => setEditing(false)}
            onSave={order => { lsSet(orderKey, JSON.stringify(order)); setOrderTick(t => t + 1); }} /> :
          <HubGrid cams={cams} mode={mode} playing={playing && !hidden} prefix={prefix} select={select} tick={refresh} />)}
        {online && cam && <>
          <div className="vh-camera-head">
            <button className="btn sm nav-back" onClick={back} aria-label="Назад к камерам"><Icon n="back" />Камеры</button>
            <Select value={cam.id} options={cams.map(c => ({ value: c.id, label: c.name }))} onChange={select} title="Камера" />
          </div>
          {tab === 'live' && !hidden && <HubLive key={cam.id} cam={cam} prefix={prefix} />}
          {tab === 'archive' && <HubArchive key={cam.id + '-' + refresh} cam={cam} prefix={prefix} focus={focus} />}
          {tab === 'events' && <HubEvents key={cam.id + '-' + refresh} cam={cam} prefix={prefix} open={t => {
            setFocus(t); setSelected(cam.id); setTab('archive');
          }} />}
        </>}
      </section>
      {tab === 'live' && !cam && !editing && <button className="vh-home" onClick={back}><Icon n="back" />Этот сервер</button>}
    </main>
    {!wide && <AuDock tabs={tabs} tab={tab} setTab={navigate} />}
  </>;
}

function HubGrid({ cams, mode, playing, prefix, select, tick }) {
  const grid = useRef(null);
  const visible = vfUseVisible(grid, mode + tick, cams, playing);
  return <div className={'hub-grid vh-' + mode} data-columns={cams.length <= 4 ? 2 : cams.length <= 9 ? 3 : 4} ref={grid}>
    {cams.map(c => <button key={c.id} data-vf-id={c.id} className="hub-camera" onClick={() => select(c.id)}>
      <span className="vh-picture">
        {playing && visible.slice(0, 4).includes(c.id) ?
          <HubLive key={tick} cam={c} prefix={prefix} tile /> : <CamThumb key={tick} id={c.id} prefix={prefix} />}
      </span>
      <span className="hub-meta"><b>{c.name}</b>
        <small><i className={'hub-dot' + (c.online ? ' on' : '')} />
          {c.recording ? 'Идёт запись' : c.online ? 'В сети' : c.online === false ? 'Нет связи' : 'Проверка…'}
        </small>
      </span>
    </button>)}
  </div>;
}

function HubLive({ cam, prefix, tile = false }) {
  const video = useRef(null), [st, setSt] = useState({ phase: 'starting' });
  const [tick, setTick] = useState(0), [quality, setQuality] = useState(tile ? 'sub' : 'main');
  useHls(video, cam.id, quality, tick, setSt, 4, prefix);
  const retry = () => setTick(t => t + 1);
  return <span className={tile ? 'vh-stream' : 'vh-stream vh-large'}>
    <video ref={video} className="hub-video" playsInline autoPlay muted controls={!tile}
      onPlaying={() => setSt({ phase: 'playing' })} />
    {st.phase === 'starting' && <Spinner />}
    {st.phase === 'error' && <span className="vh-stream-error">
      {tile ? 'Нет потока' : <>{st.error || 'Нет потока'}<button className="btn sm" onClick={retry}>Повторить</button></>}
    </span>}
    {!tile && cam.hasSub && <button className="btn sm vh-quality" onClick={() => setQuality(quality === 'main' ? 'sub' : 'main')}>
      {quality === 'main' ? 'Основной' : 'Дополнительный'}
    </button>}
  </span>;
}

function HubEvents({ cam, prefix, open }) {
  const [events, setEvents] = useState(null), [error, setError] = useState('');
  const [count, setCount] = useState(30);
  const archive = cam.rights.includes('archive');
  useEffect(() => {
    const ctl = new AbortController();
    api('GET', prefix + 'events/' + cam.id, null, { signal: ctl.signal }).then(r => {
      if (!ctl.signal.aborted) setEvents(r.events.sort((a, b) => b.t - a.t));
    }).catch(e => { if (!ctl.signal.aborted) setError(e.message); });
    return () => ctl.abort();
  }, [cam.id, prefix]);
  if (error) return <div className="note bad">{error}</div>;
  if (!events) return <Spinner />;
  if (!events.length) return <div className="vh-empty"><Icon n="bell" /><p>У этой камеры пока нет событий.</p></div>;
  return <section className="panel">
    <h3 className="sec">Последние события</h3>
    <div className="vf-choices vh-rows">
      {events.slice(0, count).map((ev, i) => <button key={i} disabled={!archive} onClick={() => open(ev.t)}>
        <span className="vh-glyph"><Icon n={ev.kind === 'human' ? 'user' : 'bell'} /></span>
        <span className="vf-choice-info"><b>{ev.label}</b><small>{hubTime(ev.t)}</small></span>
        {archive && <Icon n="play" />}
      </button>)}
    </div>
    {events.length > count && <button className="btn sm vh-more" onClick={() => setCount(n => n + 30)}>Показать ещё</button>}
  </section>;
}

function HubArchive({ cam, prefix, focus }) {
  const video = useRef(null);
  const [days, setDays] = useState(null), [day, setDay] = useState('');
  const [data, setData] = useState(null), [pos, setPos] = useState(null), [current, setCurrent] = useState(null);
  const [error, setError] = useState(''), [miss, setMiss] = useState(''), [time, setTime] = useState('');
  const [count, setCount] = useState(24);
  const path = prefix + 'archive/' + cam.id;
  const choose = (seg, t, shouldPlay = true) => {
    if (!seg) return;
    const target = Math.max(0, Math.min(t - seg.start, seg.end - seg.start - .05));
    setMiss(''); setCurrent(seg.start + target);
    if (pos && pos.seg.url === seg.url && video.current?.readyState > 0) {
      video.current.currentTime = target;
      if (shouldPlay) video.current.play().catch(() => {});
    } else setPos({ seg, target, shouldPlay });
  };
  useEffect(() => {
    const ctl = new AbortController();
    api('GET', path + '/days', null, { signal: ctl.signal }).then(r => {
      if (ctl.signal.aborted) return;
      const available = [...r.days].sort().reverse();
      setDays(available);
      setDay(focus && available.includes(dayOf(focus)) ? dayOf(focus) : available[0] || '');
    }).catch(e => { if (!ctl.signal.aborted) setError(e.message); });
    return () => ctl.abort();
  }, [path, focus]);
  useEffect(() => {
    if (!day) return;
    const ctl = new AbortController();
    setData(null); setPos(null); setCurrent(null); setError(''); setMiss(''); setTime(''); setCount(24);
    api('GET', path + '?day=' + encodeURIComponent(day), null, { signal: ctl.signal }).then(r => {
      if (ctl.signal.aborted) return;
      const timeline = [];
      r.segments.forEach(seg => {
        const last = timeline[timeline.length - 1];
        if (last && last.end + 1 >= seg.start) last.end = Math.max(last.end, seg.end);
        else timeline.push({ start: seg.start, end: seg.end });
      });
      setData({ ...r, timeline, events: r.events.map((ev, i) => ({ ...ev, id: i + 1 })) });
      const hit = focus && r.segments.find(seg => seg.start <= focus && focus < seg.end);
      if (hit) choose(hit, focus);
      else {
        const first = r.segments[0];
        if (first) choose(first, first.start, false);
        if (focus && day === dayOf(focus)) setMiss('Для этого события нет записи. Выбери другое время.');
      }
    }).catch(e => { if (!ctl.signal.aborted) setError(e.message); });
    return () => ctl.abort();
  }, [day, path, focus]);
  const seek = t => {
    const seg = data?.segments.find(s => s.start <= t && t < s.end);
    if (!seg) { setMiss('В это время записи нет. Выбери отмеченный участок на шкале.'); return; }
    choose(seg, t);
  };
  const submit = e => {
    e.preventDefault();
    if (!time || !data) return;
    const [hour, min, sec] = time.split(':').map(Number);
    const date = new Date(data.start * 1000);
    date.setHours(hour, min, sec || 0, 0);
    if (date.getTime() < data.start * 1000) date.setDate(date.getDate() + 1);
    seek(date.getTime() / 1000);
  };
  const nvr = <NvrArchiveAction cam={cam} prefix={prefix} onOpen={() => video.current?.pause()} />;
  if (error) return <><div className="note bad">{error}</div>{nvr}</>;
  if (!days) return <Spinner />;
  if (!days.length) return <div className="vh-empty"><Icon n="film" /><p>В архиве Viora пока нет записей.</p>{nvr}</div>;
  return <div className="vh-archive">
    <article className="panel vh-archive-card">
      <form className="vh-when" onSubmit={submit}>
        <label className="vh-input"><Icon n="cal" />
          <select aria-label="День архива" value={day} onChange={e => setDay(e.target.value)}>
            {days.map(d => <option key={d} value={d}>{d.split('-').reverse().join('.')}</option>)}
          </select>
        </label>
        <label className="vh-input"><input aria-label="Время архива" type="time" step="1" value={time} onChange={e => setTime(e.target.value)} /></label>
        <button className="btn sm" disabled={!data || !time} aria-label="Перейти ко времени"><Icon n="play" /></button>
      </form>
      {!data && <Spinner />}
      {data && !data.segments.length && <div className="vh-empty">В этот день нет завершённых записей.</div>}
      {pos && data && <>
        <video key={pos.seg.url} ref={video} className="hub-video" playsInline muted controls preload="metadata"
          src={pos.seg.url} onLoadedMetadata={e => {
            e.currentTarget.currentTime = pos.target;
            if (pos.shouldPlay) e.currentTarget.play().catch(() => {});
          }}
          onTimeUpdate={e => setCurrent(pos.seg.start + e.currentTarget.currentTime)}
          onError={() => setMiss('Запись недоступна. Возможно, на объекте её уже заменили. Обнови архив.')}
          onEnded={() => {
            const next = data.segments[data.segments.indexOf(pos.seg) + 1];
            if (next && next.start - pos.seg.end <= 2) choose(next, next.start);
          }} />
        <Timeline data={data} cur={current} events={data.events} onSeek={seek} cid={null} />
      </>}
      {miss && <div className="note" role="status">{miss}</div>}
      <div className="vh-nvr">{nvr}</div>
    </article>
    {data?.segments.length > 0 && <section className="panel vh-fragments">
      <h3 className="sec">Фрагменты</h3>
      <div className="vf-choices vh-rows">
        {data.segments.slice(0, count).map(seg => <button key={seg.url} onClick={() => choose(seg, seg.start)}
          aria-pressed={seg.url === pos?.seg.url}>
          <Icon n="play" /><span>{hms(seg.start)} — {hms(seg.end)}</span><small>{spanTxt(seg.end - seg.start)}</small>
        </button>)}
      </div>
      {data.segments.length > count && <button className="btn sm vh-more" onClick={() => setCount(n => n + 24)}>Показать ещё</button>}
    </section>}
  </div>;
}
extCss('hub', `
.hub-switch { min-width:0; margin:0 0 15px; }
.hub-switch-button, .vd-layout .vd-side .hub-switch-button { display:flex; align-items:center; gap:11px; width:100%; min-width:0; padding:11px 14px; border:0; color:var(--text); background:var(--card); border-radius:17px; text-align:left; }
.hub-switch-button:active, .hub-camera:active { background:var(--fill); }
.hub-switch-button>span, .vh-title>span:nth-child(2) { flex:1; min-width:0; display:grid; gap:3px; }
.hub-switch-button b, .hub-switch-button small, .hub-meta b, .vh-title b { text-overflow:ellipsis; overflow:hidden; white-space:nowrap; }
.hub-switch-button small,.hub-meta small,.vh-title small,.vh-rows small,.vh-checkbox small,.vh-muted,.vh-empty { color:var(--text2); }
.hub-switch-button small,.hub-meta small,.vh-title small { font-size:12px; }
.hub-switch-button svg.ic:first-child,.vh-glyph .ic,.vh-home .ic { color:var(--accent); }
.hub-switch-button svg.ic:last-child { color:var(--text2); width:17px; height:17px; }
.vd-layout .vd-side .hub-switch-button { padding:9px 11px; border-radius:14px; background:var(--fill); gap:8px; }
.vd-side .vh-rail { flex:none; margin:-6px 0 14px; }
.vh-rail b { font-size:14px; }
.vh-index { max-width:790px; margin:auto; }
.vh-index .hub-menu button { min-height:66px; }
.vh-search { height:43px; margin:2px 0 14px; }
.vh-search input { font-size:16px; }
.vh-glyph { width:38px; height:38px; border-radius:12px; background:var(--fill); display:grid; place-items:center; flex:none; }
.hub-dot { display:inline-block; width:7px; height:7px; background:var(--text3); border-radius:50%; vertical-align:1px; margin-right:6px; }
.hub-dot.on { background:var(--green); }
.hub-menu button[aria-current=true], .vh-rows button[aria-pressed=true] { background:color-mix(in srgb,var(--accent) 11%,var(--card)); }
.vh-main>.page-head { align-items:center; }
.vh-main.vd-other>.page-head { min-height:48px; margin:0 0 14px; }
.vh-main .vh-run svg.ic { height:17px; width:17px; }
.vh-camera-head { display:flex; align-items:center; gap:11px; margin:0 0 12px; }
.vh-camera-head .sel { flex:1; min-width:0; max-width:490px; height:42px; }
.vh-camera-head .nav-back { margin:0; }
.vh-camera-head .sel-v { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.hub-site { min-width:0; }
.vh-home { display:inline-flex; align-items:center; gap:3px; padding:14px 0; border:0; color:var(--accent); background:none; }
.vh-empty { text-align:center; padding:38px 16px; border-radius:20px; background:var(--card); }
.vh-empty svg.ic { width:34px; height:34px; }
.vh-empty h3 { margin:10px auto 0; }
.vh-empty p { margin:9px auto; }
.hub-grid { display:grid; gap:11px; grid-template-columns:repeat(2,minmax(0,1fr)); }
.hub-grid.vh-compact { grid-template-columns:repeat(3,minmax(0,1fr)); gap:6px; }
.hub-grid.vh-feed { display:grid; grid-template-columns:1fr; gap:16px; }
.hub-camera { display:block; min-width:0; color:var(--text); padding:0; text-align:left; overflow:hidden; border:0; border-radius:17px; background:var(--card); box-shadow:inset 0 0 0 1px var(--line); }
.hub-camera:focus-visible { outline:2px solid var(--accent); outline-offset:3px; }
.vh-compact .hub-camera { border-radius:12px; }
.vh-picture,.vh-stream,.hub-video { position:relative; display:block; width:100%; aspect-ratio:16/9; overflow:hidden; background:#090a0d; color:#fff; }
.vh-picture .cthumb,.vh-picture .cthumb img { display:grid; place-items:center; width:100%; height:100%; border-radius:0; object-fit:cover; background:#141519; }
.vh-picture .cthumb img { position:absolute; inset:0; }
.vh-picture .cthumb>svg { color:#676970; width:25px; height:25px; }
.vh-picture video { object-fit:contain; pointer-events:none; }
.hub-meta { padding:10px 12px 12px; display:grid; gap:4px; min-width:0; }
.hub-meta b { font-size:15px; font-weight:550; }
.vh-feed .hub-meta { padding:13px 15px; }
.vh-feed .hub-meta b { font-size:17px; }
.vh-compact .hub-meta { padding:7px; }
.vh-compact .hub-meta b { font-size:12px; }
.vh-compact .hub-meta small { display:none; }
.vh-large,.vh-archive .hub-video { border-radius:17px; }
.vh-stream>.spinner,.vh-stream-error { position:absolute; inset:0; margin:auto; }
.vh-stream-error { display:flex; flex-direction:column; gap:14px; align-items:center; justify-content:center; padding:10px; text-align:center; color:#e4e6ed; font-size:14px; background:#191a1e; }
.vh-archive .hub-video { object-fit:contain; max-height:56vh; }
.vh-quality { position:absolute; top:12px; right:12px; }
.vh-archive .panel { margin-bottom:13px; }
.vh-archive .vh-when { display:flex; align-items:center; gap:8px; margin-bottom:14px; }
.vh-when .vh-input { min-width:0; background:var(--fill); display:flex; flex:1; align-items:center; height:40px; border-radius:12px; padding:0 9px; gap:4px; }
.vh-input .ic { flex:none; width:17px; height:17px; color:var(--accent); }
.vh-when .vh-input:first-child { flex:1.13; }
.vh-when input,.vh-when select { box-sizing:border-box; width:100%; height:100%; min-width:0; background:transparent; color:var(--text); border:0; padding:0; margin:0; font-size:14px; }
[data-theme=dark] .vh-when :is(input,select) { color-scheme:dark; }
.vh-when .btn { flex:none; padding:0; min-width:40px; min-height:40px; }
.vh-nvr:not(:empty) { margin-top:14px; }
.hub-switch-button { touch-action:pan-y; }
.vh-archive .tl { margin-top:12px; }
.vh-rows { margin:0; background:none; }
.vh-rows button { padding:13px 3px; }
.vh-rows button:disabled { opacity:1; }
.vh-fragments button span { font-variant-numeric:tabular-nums; flex:1; }
.vh-fragments .vh-rows button { padding:12px 9px; border-radius:10px; }
.vh-more { margin-top:13px; }
.vh-tabs { display:flex; gap:3px; margin:0 0 18px; padding:4px; border-radius:14px; background:var(--fill); }
.vh-tabs button { flex:1; min-height:38px; padding:6px; background:transparent; color:var(--text2); border:0; font-size:14px; font-weight:550; border-radius:11px; }
.vh-tabs button:last-child { flex:1.7; }
.vh-tabs button[aria-pressed=true] { color:var(--text); background:var(--elev); box-shadow:0 1px 5px #0001; }
.vh-title { display:flex; align-items:center; gap:11px; margin:0 0 12px; }
.vh-title b { font-size:18px; }
.vh-address,.vh-issued { margin:12px 0; padding:12px; border-radius:14px; overflow-wrap:anywhere; background:var(--fill); }
.vh-address { color:var(--text); font-size:14px; }
.vh-muted,.vh-issued p,.vh-checkbox small { font-size:14px; line-height:1.45; }
.vh-settings p { margin:8px 0 14px; }
.vh-settings p:last-child { margin-bottom:0; }
.vh-settings .vh-issued button:not(.btn) { border:0; padding:11px; text-align:left; width:100%; display:flex; align-items:center; justify-content:space-between; gap:8px; border-radius:12px; background:var(--card); margin-bottom:9px; overflow-wrap:anywhere; }
.vh-issued button .ic { color:var(--accent); flex:none; }
.vh-issued code { font-size:16px; letter-spacing:.03em; word-break:break-word; }
.vh-confirm { padding:0 0 5px; }
.vh-confirm p { overflow-wrap:anywhere; }
.vh-confirm .btn.primary { width:100%; margin-top:8px; }
.vh-person { border-top:1px solid var(--line); }
.vh-rights { border-radius:15px; padding:0 12px; background:var(--fill); margin:7px 0 14px; }
.vh-checkbox { display:flex; align-items:center; justify-content:space-between; min-height:46px; gap:12px; padding:9px 0; }
.vh-checkbox>span { display:block; min-width:0; overflow-wrap:anywhere; }
.vh-checkbox small { display:block; font-size:12px; margin-top:2px; }
.vh-checkbox>span>.ic { margin-right:10px; color:var(--accent); vertical-align:middle; }
.vh-checkbox input { flex:none; width:21px; height:21px; accent-color:var(--accent); }
.vh-rights>.vh-checkbox:last-child,.vh-camera-list .vh-checkbox { border-top:1px solid var(--line2); }
.vh-camera-list { max-height:250px; overflow-y:auto; }
@media(min-width:700px) {
  .hub-grid { grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr)); gap:16px; }
  .hub-grid.vh-feed { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .hub-grid.vh-tiles[data-columns="2"] { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .hub-grid.vh-compact { grid-template-columns:repeat(auto-fill,minmax(202px,1fr)); gap:10px; }
  .vh-stream.vh-large { max-height:calc(100dvh - 163px); background:#060709; }
  .vh-large .hub-video { width:100%; height:100%; object-fit:contain; }
  .vh-when .vh-input { max-width:206px; }
}
@media(min-width:1120px) {
  .hub-grid.vh-tiles[data-columns="3"] { grid-template-columns:repeat(3,minmax(0,1fr)); }
  .hub-grid.vh-tiles[data-columns="4"] { grid-template-columns:repeat(4,minmax(0,1fr)); }
  .vh-archive { display:grid; grid-template-columns:minmax(0,1fr) clamp(250px,23vw,330px); gap:16px; align-items:start; }
  .vh-fragments { max-height:calc(100dvh - 165px); overflow:auto; }
}
@media(max-width:420px) {
  .vh-archive .vh-archive-card { padding:12px; }
  .vh-when .vh-input { padding:0 7px; }
  .vh-when input,.vh-when select { font-size:13px; }
  .vh-input svg.ic { display:none; }
  .vh-archive .hub-video { border-radius:11px; }
  .vh-fragments .vh-rows button { padding:12px 6px; gap:8px; }
}
`);
