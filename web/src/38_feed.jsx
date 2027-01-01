// Mobile camera feeds. Real camera ids stay unchanged; demo ids never reach the API.
function vfDemoList() {
  try { return typeof vioraDemoRecorders === 'function' ? vioraDemoRecorders() || [] : []; }
  catch (e) { return []; }
}
function vfRecorderList(s, cams, fallback, demoEnabled) {
  const real = [], seen = new Set();
  const add = (id, name) => {
    id = String(id || 'local');
    if (seen.has(id)) return;
    seen.add(id);
    real.push({ id, key: id, name: String(name || (id === 'local' ? fallback : 'Регистратор')), demo: false });
  };
  if (cams.some(c => !c.recorderId || c.recorderId === 'local')) {
    add('local', s.recorders?.find(r => r.id === 'local')?.name || fallback);
  }
  (Array.isArray(s.recorders) ? s.recorders : []).forEach(r => { if (r && r.id != null) add(r.id, r.name); });
  cams.forEach(c => add(c.recorderId || 'local', (c.recorderId || 'local') === 'local' ? fallback : ''));
  real.forEach(r => { r.cameras = cams.filter(c => String(c.recorderId || 'local') === r.id); });
  if (!demoEnabled) return real;
  const demos = vfDemoList();
  (Array.isArray(demos) ? demos : []).forEach(r => {
    if (!r || r.id == null || !Array.isArray(r.cameras)) return;
    const id = String(r.id), key = 'demo:' + id;
    if (real.some(x => x.key === key)) return;
    const options = lsJson('rr_demo_settings_' + id, {});
    const cameras = r.cameras.filter(c => !options || options['camera-' + c.id] !== false);
    real.push({ id, key, name: String(r.name || 'Регистратор'), demo: true, cameras });
  });
  return real;
}

function vfUseVisible(root, key, cams, enabled) {
  const [visible, setVisible] = useState([]);
  const ids = cams.map(c => String(c.id)).join('\u001f');
  useEffect(() => {
    setVisible([]);
    const host = root.current;
    if (!enabled || !host) return;
    const nodes = [...host.querySelectorAll('[data-vf-id]')];
    const update = () => {
      const next = nodes.filter(el => { const r = el.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth; }).map(el => el.dataset.vfId);
      setVisible(old => old.length === next.length && old.every((v, i) => v === next[i]) ? old : next);
    };
    let observer = null;
    if (window.IntersectionObserver) {
      observer = new IntersectionObserver(update, { threshold: [0, .01, .5, 1] });
      nodes.forEach(el => observer.observe(el));
    }
    addEventListener('scroll', update, { passive: true });
    addEventListener('resize', update);
    update();
    return () => { if (observer) observer.disconnect(); removeEventListener('scroll', update); removeEventListener('resize', update); };
  }, [key, ids, enabled]);
  return visible;
}

function VfLiveMedia({ cam, limit }) {
  const video = useRef(null);
  const [state, setState] = useState({ phase: 'starting', error: '' });
  const [tick, setTick] = useState(0);
  return <LiveVideo video={video} cam={cam} st={state} setSt={setState} tick={tick} setTick={setTick} quality="sub" muted liveLimit={limit} />;
}

function VfDemoZoom({ cam, onClose, onMove, hasPrev, hasNext }) {
  usePageLock();
  useEffect(() => {
    const key = e => { if (e.key === 'Escape') onClose(); else if (e.key === 'ArrowLeft' && hasPrev) onMove(-1); else if (e.key === 'ArrowRight' && hasNext) onMove(1); };
    document.addEventListener('keydown', key); return () => document.removeEventListener('keydown', key);
  }, [cam, hasPrev, hasNext]);
  return ReactDOM.createPortal(<div className="vf-zoom" role="dialog" aria-label={'Демо: ' + cam.name}>
    <header><button onClick={onClose} aria-label="Закрыть"><Icon n="back" /></button><div><b>{cam.name}</b><small>Демо · пример изображения</small></div></header>
    <div className="vf-zoom-picture" key={cam.id}>{typeof VioraDemoPicture === 'function' && <VioraDemoPicture index={cam.illustration} />}</div>
    <nav><button disabled={!hasPrev} onClick={() => onMove(-1)}>‹ Предыдущая</button><button disabled={!hasNext} onClick={() => onMove(1)}>Следующая ›</button></nav>
  </div>, document.body);
}

function MobileCameraFeed({ arrange, closeArrange, onSampleChange, s, all, favs, toggleFav, hiddenIds, only, pickOnly, live, toggleLive, paused, offline, name, admin, onEdit, onRecSettings, mode, pickRecorder, setPickRecorder, demoEnabled, demoRequest, onDisableDemo, requestedDemoId }) {
  const [recKey, setRecKeyState] = useState(() => demoRequest && requestedDemoId ? 'demo:' + requestedDemoId : lsGet('rr_mobile_recorder', 'local'));
  const [layoutTick, updateLayouts] = useState(0);
  const [demoFavs, setDemoFavs] = useState(() => { const saved = lsJson('rr_demo_fav', []); return Array.isArray(saved) ? saved : []; });
  const [demoOnly, setDemoOnly] = useState(false);
  const [view, setView] = useState(null);
  const [viewSel, setViewSel] = useState('');
  const [single, setSingle] = useState(true);
  const [demoFocus, setDemoFocus] = useState(null);
  const root = useRef(null);
  const hidden = useHidden();
  const recorders = vfRecorderList(s, all, name, demoEnabled);
  const active = recorders.find(r => r.key === recKey) || recorders.find(r => !r.demo && r.id === lsGet('rr_mobile_real_recorder', 'local')) || recorders[0];
  const activeKey = active && active.key;
  useEffect(() => { if (onSampleChange) onSampleChange(!!active?.demo); }, [activeKey, onSampleChange]);
  const setRecKey = key => { const selected = recorders.find(r => r.key === key); if (selected && !selected.demo) lsSet('rr_mobile_real_recorder', selected.id); setRecKeyState(key); lsSet('rr_mobile_recorder', key); setView(null); setDemoFocus(null); };
  useEffect(() => {
    if (!active && demoEnabled) return;
    if (active && recKey !== active.key) setRecKey(active.key);
  }, [activeKey, recKey, demoEnabled]);
  useEffect(() => {
    if (!demoEnabled || !demoRequest) return;
    const first = recorders.find(r => r.demo && r.id === requestedDemoId) || recorders.find(r => r.demo);
    if (first) setRecKey(first.key);
  }, [demoRequest, demoEnabled]);
  const demoKey = (c, rec = active) => 'demo:' + rec.id + ':' + String(c.id);
  const isFav = (c, rec = active) => rec?.demo ? demoFavs.includes(demoKey(c, rec)) : favs.includes(c.id);
  const toggle = c => {
    if (!active.demo) { toggleFav(c.id); return; }
    const id = demoKey(c);
    setDemoFavs(old => { const next = old.includes(id) ? old.filter(x => x !== id) : [...old, id]; lsSet('rr_demo_fav', JSON.stringify(next)); return next; });
  };
  const pager = useRecorderPager(recorders, activeKey, !!(arrange || pickRecorder || view || demoFocus || hidden), setRecKey);
  const { index, next } = pager;
  const plan = rec => {
    const layoutKey = vfLayoutKey(s, rec?.key, mode);
    const entries = (rec?.cameras || []).filter(c => c && c.id != null && c.enabled !== false);
    const layout = vfLayout(layoutKey, entries, rec?.demo ? [] : hiddenIds);
    const byId = new Map(entries.map(c => [c.id, c]));
    const available = layout.order.filter(id => !layout.hidden.includes(id)).map(id => byId.get(id));
    const activeOnly = rec?.demo ? demoOnly : only;
    const cams = activeOnly ? available.filter(c => isFav(c, rec)) : available;
    const grid = 'vf-cameras vf-' + mode + (mode === 'tiles' && layout.columns === 3 ? ' vf-dense' : '');
    const subtitle = rec?.demo ? available.length + ' ' + camWord(available.length) : rec ? nvrStatus(available) : 'Добавь камеры или включи демо';
    const empty = activeOnly ? 'Здесь появятся избранные камеры' : rec?.demo ? 'В этом примере пока нет камер' : 'В этом регистраторе нет видимых камер';
    return { layoutKey, layout, available, activeOnly, cams, grid, subtitle, empty };
  };
  const { layoutKey, layout, available, activeOnly, cams, grid, subtitle, empty } = plan(active);
  const adjacent = next && plan(next);
  const setActiveOnly = v => { if (active?.demo) setDemoOnly(v); else pickOnly(v); };
  const observerKey = (activeKey || '') + ':' + mode + ':' + activeOnly + ':' + layoutTick;
  const previousLayout = useRef({ mode, activeOnly, layoutTick });
  React.useLayoutEffect(() => {
    const prev = previousLayout.current;
    previousLayout.current = { mode, activeOnly, layoutTick };
    if (prev.mode === mode && prev.activeOnly === activeOnly && prev.layoutTick === layoutTick) return;
    if (!root.current?.animate || vioraReduceMotion()) return;
    const animation = root.current.animate([{ opacity: .45, transform: 'translateY(7px)' }, { opacity: 1, transform: 'none' }],
      { duration: 230, easing: 'cubic-bezier(.2,.72,.24,1)' });
    return () => animation.cancel();
  }, [mode, activeOnly, layoutTick]);
  const canPlay = !!active && !active.demo && live && !paused && !offline && !hidden && !view && !demoFocus && !arrange;
  const visible = vfUseVisible(root, observerKey, cams, !!active && !hidden && !view && !demoFocus);
  const rawLimit = Number(s.liveLimit);
  const limit = Number.isFinite(rawLimit) && rawLimit >= 1 ? Math.min(25, Math.floor(rawLimit)) : 8;
  const playing = new Set(cams.filter(c => visible.includes(String(c.id)) && c.online !== false).slice(0, limit).map(c => String(c.id)));
  const open = (cam, mode0) => {
    if (active.demo) { setDemoFocus(cam); return; }
    setViewSel(cam.id); setSingle(true); setView(mode0 || 'live');
  };
  const demoIndex = demoFocus ? available.findIndex(c => c.id === demoFocus.id) : -1;
  return <div className="vf" data-turn={next ? "moving" : undefined} {...pager.handlers} style={{ '--vf-side': pager.direction }}>
    {arrange && active && <VfLayoutSheet key={layoutKey} recorder={active} mode={mode} start={layout} onClose={closeArrange}
      onSave={next => { lsSet(layoutKey, JSON.stringify(next)); updateLayouts(n => n + 1); closeArrange(); }} />}
    {arrange && !active && <Sheet title="Настроить окна" onClose={closeArrange}><p>Добавь камеру или выбери регистратор.</p></Sheet>}
    {pickRecorder && <Sheet title="Выбрать регистратор" onClose={() => setPickRecorder(false)}>
      <div className="vf-choices">{recorders.map(r => {
        const perView = vfLayout(vfLayoutKey(s, r.key, mode), r.cameras, r.demo ? [] : hiddenIds);
        const count = r.cameras.filter(c => c.enabled !== false && !perView.hidden.includes(c.id)).length;
        return <button type="button" key={r.key} aria-pressed={r.key === activeKey} onClick={() => {
          setPickRecorder(false); pager.go(recorders.indexOf(r));
        }}>
          <span className="vf-choice-image">{r.demo && r.cameras.length
            ? <VioraDemoPicture index={r.cameras[0].illustration} /> : <Icon n="nvr" />}</span>
          <span className="vf-choice-info"><b>{r.name}</b><small>{count} {camWord(count)}{r.demo ? ' · Демо' : ''}</small></span>
          {r.key === activeKey && <Icon n="check" />}
        </button>;
      })}</div>
    </Sheet>}
    <section className="vf-recorder" aria-label="Регистраторы">
      <div className="vf-rec-top"><span>{active?.demo ? <span className="vf-demo-badge">ДЕМО</span> : 'РЕГИСТРАТОР'}</span><span>{recorders.length > 7 ? `${index + 1} / ${recorders.length}` : recorders.length > 1 ? 'Свайп для смены' : ''}</span></div>
      <div className="vf-rec-main"><button className="vf-rec-arrow" aria-label="Предыдущий регистратор" disabled={index === 0} onClick={() => pager.go(index - 1)}><Icon n="back" /></button>
        <button type="button" className="vf-rec-name" disabled={recorders.length <= 1} aria-label={active ? 'Регистратор · ' + active.name : 'Нет регистраторов'}
          onClick={() => setPickRecorder(true)}>
          <span className="vf-caption" ref={pager.caption}>
            <b aria-live="polite">{active ? active.name : 'Нет регистраторов'}</b><small>{subtitle}</small>
            {next && <span className="vf-caption-next" aria-hidden="true"><strong>{next.name}</strong><small>{adjacent.subtitle}</small></span>}
          </span>
        </button>
        {active && admin && onRecSettings && <button className="vf-rec-settings" aria-label="Настройки регистратора" onClick={() => onRecSettings(active.demo ? active.key : active.id, 'recorder')}><Icon n="gear" /></button>}
        <button className="vf-rec-arrow" aria-label="Следующий регистратор" disabled={index >= recorders.length - 1} onClick={() => pager.go(index + 1)}><Icon n="chev" /></button>
      </div>
      {recorders.length > 1 && recorders.length <= 7 && <div className="vf-dots" aria-label="Выбрать регистратор">
        {recorders.map((r, i) => <button key={r.key} className={r.key === activeKey ? 'on' : ''} aria-label={'Регистратор ' + (i + 1) + ': ' + r.name + (r.demo ? ' · демо' : '')}
          aria-current={r.key === activeKey ? 'true' : undefined} onClick={() => pager.go(i)} />)}
        <i aria-hidden="true" ref={pager.bead} style={{ marginLeft: (index - (recorders.length - 1) / 2) * 30 - 4 }} />
      </div>}
    </section>
    {demoEnabled && !recorders.some(r => r.demo) && <div className="vf-notice">Демо-регистраторы пока недоступны. <button onClick={onDisableDemo}>Выключить демо</button></div>}
    <div className="vf-toolbar"><div className="vf-segment" aria-label="Камеры"><button aria-pressed={!activeOnly} className={!activeOnly ? 'on' : ''} onClick={() => setActiveOnly(false)}>Все</button><button aria-pressed={!!activeOnly} className={activeOnly ? 'on' : ''} onClick={() => setActiveOnly(true)}>Избранное</button></div>
      {active && !active.demo && <button className="vf-live-toggle" onClick={toggleLive}><Icon n={live ? 'stopv' : 'prev'} />{live ? 'Стоп' : 'Превью'}</button>}
      {active && active.demo && <button className="vf-live-toggle" onClick={onDisableDemo}>Выключить демо</button>}
    </div>
    <div className="vf-window"><div className="vf-track" ref={pager.board}>
      {!cams.length ? <div className="vf-empty">{empty}</div> :
      <div className={grid} ref={root}>{cams.map((cam, i) => {
        const id = String(cam.id), inView = visible.includes(id), isLive = canPlay && playing.has(id);
        const fav = isFav(cam), online = cam.online === false ? 'Нет связи' : cam.online === true ? 'В сети' : 'Проверка';
        return <article className={'vf-card' + (active.demo ? ' vf-demo-card' : '')} key={id}>
          <button type="button" className="vf-media" data-vf-id={id} aria-label={(active.demo ? 'Открыть демо: ' : 'Открыть камеру: ') + cam.name} onClick={() => open(cam)}>
            {active.demo ? (typeof VioraDemoPicture === 'function' ? <VioraDemoPicture index={cam.illustration} /> : <div className="vf-placeholder">Демо</div>) : isLive ? <VfLiveMedia cam={cam} limit={limit} /> : inView ? <SnapImg cam={cam} /> : <div className="vf-placeholder"><Icon n="camera" /></div>}
            {!active.demo && inView && !isLive && <span className="vf-snapshot-label">Снимок</span>}
            {!active.demo && cam.online === false && <span className="vf-offline">Нет связи</span>}
          </button>
          <div className="vf-card-foot"><div className="vf-card-title"><b>{cam.name}</b>{!active.demo && <small>{cam.rec && cam.rec.state === 'recording' ? '● Запись' : online}</small>}</div>
            {!active.demo && canRight(cam, 'archive') && <button type="button" className="vf-card-action" aria-label={'Архив: ' + cam.name} onClick={() => open(cam, 'archive')}><Icon n="film" /></button>}
            <button type="button" className={'vf-card-action vf-star' + (fav ? ' on' : '')} aria-label={(fav ? 'Убрать из избранного: ' : 'В избранное: ') + cam.name} aria-pressed={fav} onClick={() => toggle(cam)}><Icon n="star" /></button>
          </div>
        </article>;
      })}</div>}
      {next && <div aria-hidden="true" className="vf-adjacent">
        {!adjacent.cams.length ? <div className="vf-empty">{adjacent.empty}</div> :
          <div className={adjacent.grid}>{adjacent.cams.slice(0, 24).map(cam =>
            <div className={'vf-glance' + (next.demo ? ' vf-demo-card' : '')} key={cam.id}>
              <span className="vf-media">{next.demo ? <VioraDemoPicture index={cam.illustration} /> : <span className="vf-placeholder"><Icon n="camera" /></span>}</span>
              <div className="vf-card-foot">
                <div className="vf-card-title"><b>{cam.name}</b></div>
                <span className={'vf-card-action vf-star' + (isFav(cam, next) ? ' on' : '')}><Icon n="star" /></span>
              </div>
            </div>)}</div>}
      </div>}
    </div></div>
    {view && active && !active.demo && <NvrPage name={active.name} cams={available} favs={favs} toggleFav={toggleFav} sel={viewSel} setSel={setViewSel} single={single} setSingle={setSingle}
      start={view} sizes={[]} onClose={() => setView(null)} onEdit={onEdit} onRecSettings={() => { setView(null); if (onRecSettings) onRecSettings(active.id, 'recorder'); }}
      admin={admin} paused={paused || offline} live={live} liveLimit={limit} />}
    {demoFocus && active && active.demo && <VfDemoZoom cam={demoFocus} onClose={() => setDemoFocus(null)} hasPrev={demoIndex > 0} hasNext={demoIndex >= 0 && demoIndex < available.length - 1} onMove={n => setDemoFocus(available[demoIndex + n])} />}
  </div>;
}

extCss('mobile-camera-feed', `
.vf { --vf-surface:var(--card); --vf-muted:var(--text2); padding-bottom:12px; }
.vf-recorder { border:1px solid var(--line); border-radius:20px; padding:10px 10px 5px; background:var(--vf-surface); box-shadow:var(--au-card,none); }
.vf-rec-top { display:flex; align-items:center; min-height:18px; justify-content:space-between; padding:0 10px; color:var(--vf-muted); font-size:10px; font-weight:700; letter-spacing:.11em; }
.vf-rec-main { display:flex; align-items:center; gap:5px; min-height:46px; }
.vf-rec-arrow,.vf-rec-settings { flex:none; width:44px; height:44px; display:grid; place-items:center; border:0; border-radius:12px; background:transparent; color:var(--accent); }
.vf-rec-arrow:disabled { opacity:.25; }
.vf-rec-arrow svg,.vf-rec-settings svg { width:20px; height:20px; }
.vf-rec-name { display:grid; gap:3px; flex:1; min-width:0; text-align:left; border:0; background:none; color:inherit; font:inherit; padding:0; min-height:44px; align-content:center; }
.vf-rec-name:disabled { opacity:1; }
.vf-choices { display:grid; border-radius:16px; background:var(--card); overflow:hidden; }
.vf-choices button { display:flex; align-items:center; gap:12px; padding:13px 14px; border:0; text-align:left; color:inherit; font:inherit; background:transparent; min-width:0; }
.vf-choices button+button { border-top:1px solid var(--line); }
.vf-choices button:active { background:var(--field); }
.vf-choices svg { color:var(--accent); height:21px; width:21px; }
.vf-choice-info { display:grid; min-width:0; gap:4px; flex:1; overflow-wrap:anywhere; }
.vf-choice-info b { font-size:16px; font-weight:550; }
.vf-choice-info small { color:var(--text2); font-size:13px; }
.vf-choice-image>span {display:block;width:100%;height:100%}
.vf-choice-image { flex:none; position:relative; display:grid; place-items:center; width:62px; height:40px; border-radius:9px; overflow:hidden; background:var(--field); }
.vf-rec-name b { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:18px; }
.vf-rec-name small { color:var(--vf-muted); font-size:12px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.vf-rec-top .vf-demo-badge {display:inline-flex;padding:2px 6px;border-radius:5px}
.vf-demo-badge,.vf-media-demo { padding:4px 7px; border-radius:7px; background:#296acb; color:#fff; font-size:10px; font-weight:700; letter-spacing:.04em; }
.vf-dots { position:relative; display:flex; flex-wrap:wrap; justify-content:center; gap:0; min-height:22px; }
.vf-dots button { display:block; width:30px; height:24px; padding:8px 11px; border:0; background:none; }
.vf-dots button::after { content:''; display:block; width:7px; height:7px; border-radius:50%; background:var(--text3); opacity:.5; }
.vf-dots i { position:absolute; left:50%; top:8px; width:8px; height:8px; border-radius:50%; background:var(--accent); pointer-events:none; }
.vf-window { margin-inline:-16px; padding-inline:16px; overflow-x:hidden; overflow-x:clip; }
.vf-recorder,.vf-window,.vf-toolbar { touch-action:pan-y pinch-zoom; }
.vf-track { position:relative; }
.vf-adjacent { position:absolute; top:0; left:0; width:100%; pointer-events:none; transform:translateX(calc(var(--vf-side) * (100% + 24px))); }
.vf .vf-rec-name { display:block; overflow:hidden; }
.vf[data-turn] .vf-rec-name { -webkit-mask-image:linear-gradient(90deg,transparent,#000 6%,#000 94%,transparent); mask-image:linear-gradient(90deg,transparent,#000 6%,#000 94%,transparent); }
.vf-caption,.vf-caption-next { display:grid; gap:3px; min-width:0; position:relative; }
.vf-caption-next { position:absolute; left:0; top:0; width:100%; transform:translateX(calc(var(--vf-side) * 100%)); }
.vf-caption-next strong { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:clamp(16px,4.6vw,18px); }
.vf-track .vf-glance { pointer-events:none; }
.vf-adjacent .vf-placeholder { background:linear-gradient(115deg,#16191f,#252b33); }
.vf-toolbar { display:flex; align-items:center; justify-content:space-between; gap:8px; margin:14px 0 11px; }
.vf-segment { display:inline-flex; gap:2px; padding:3px; border-radius:13px; background:var(--fill); }
.vf-segment button { min-height:40px; padding:0 13px; border:0; border-radius:10px; background:transparent; color:var(--text2); font:inherit; font-size:13px; font-weight:600; }
.vf-segment button.on { background:var(--card); color:var(--text); box-shadow:0 1px 5px #0002; }
.vf-live-toggle { display:inline-flex; align-items:center; gap:5px; min-height:40px; padding:0 9px; border:0; border-radius:10px; background:transparent; color:var(--accent); font:inherit; font-size:12px; font-weight:600; }
.vf-live-toggle svg { width:17px; height:17px; }
.vf-cameras { display:grid; gap:10px; }
.vf-tiles,.vf-mosaic { grid-template-columns:repeat(2,minmax(0,1fr)); }
.vf-mosaic :is(.vf-card,.vf-glance):first-child,.vf-mosaic :is(.vf-card,.vf-glance):last-child:nth-child(even) { grid-column:1 / -1; }
.vf-feed { grid-template-columns:minmax(0,1fr); gap:14px; }
.vf-card,.vf-glance { min-width:0; overflow:hidden; border:1px solid var(--line); border-radius:16px; background:var(--vf-surface); box-shadow:var(--au-card,none); }
.vf-media { position:relative; display:block; width:100%; aspect-ratio:16/9; overflow:hidden; padding:0; border:0; background:#0a0b0d; color:#fff; }
.vf-media video,.vf-media .lv-snap,.vf-media .lv-msg,.vf-media .vf-placeholder { position:absolute; inset:0; width:100%; height:100%; object-fit:contain; }
.vf-media .lv-msg,.vf-placeholder { display:grid; place-items:center; color:#9199a3; }
.vf-placeholder svg { width:25px; height:25px; }
.vf-media-demo,.vf-snapshot-label,.vf-offline { position:absolute; z-index:3; left:7px; top:7px; font-size:10px; }
.vf-snapshot-label,.vf-offline { padding:4px 6px; border-radius:6px; background:#131820bb; color:#fff; }
.vf-offline { top:auto; bottom:7px; background:#8b3434dd; }
.vf-card-foot { display:flex; align-items:center; min-height:55px; gap:2px; padding:5px 5px 5px 10px; }
.vf-demo-card .vf-card-foot { min-height:46px; }
.vf-card-title { display:grid; gap:2px; flex:1; min-width:0; }
.vf-card-title b { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:13px; }
.vf-card-title small { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:var(--vf-muted); font-size:11px; }
.vf-card-action { flex:none; width:44px; height:44px; display:grid; place-items:center; padding:0; border:0; border-radius:10px; background:transparent; color:var(--text2); }
.vf-card-action svg { width:18px; height:18px; }
.vf-star.on { color:var(--accent); } .vf-star.on svg { fill:currentColor; }
.vf-feed .vf-card-title b,.vf-mosaic :is(.vf-card,.vf-glance):first-child .vf-card-title b { font-size:15px; }
.vf-empty,.vf-notice { padding:20px 14px; border:1px solid var(--line); border-radius:16px; background:var(--vf-surface); color:var(--vf-muted); text-align:center; font-size:13px; }
.vf-notice { margin-top:10px; } .vf-notice button { border:0; background:none; color:var(--accent); font:inherit; }
.vf-zoom { position:fixed; inset:0; z-index:60; display:flex; flex-direction:column; background:#090a0d; color:#fff; padding-top:env(safe-area-inset-top,0px); padding-bottom:env(safe-area-inset-bottom,0px); }
.vf-zoom header { display:flex; align-items:center; gap:8px; min-height:60px; padding:0 14px; }
.vf-zoom header button { width:44px; height:44px; display:grid; place-items:center; border:0; border-radius:50%; background:#ffffff19; color:#fff; }
.vf-zoom header div { display:grid; gap:3px; } .vf-zoom header small { color:#b5bac2; font-size:12px; }
.vf-zoom-picture { position:relative; width:100%; aspect-ratio:16/9; margin:auto 0; overflow:hidden; background:#000; }
.vf-zoom nav { display:flex; justify-content:space-between; gap:10px; padding:14px 18px; }
.vf-zoom nav button { min-height:44px; padding:0 12px; border:0; border-radius:12px; background:#ffffff19; color:#fff; font:inherit; }
.vf-zoom nav button:disabled { opacity:.3; }
.vf button:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
@media (max-width:380px) { .vf-card-foot { padding-left:8px; } .vf-rec-name b { font-size:16px; } }
`);
