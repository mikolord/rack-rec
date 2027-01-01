function AuthScreen({ setup, onDone }) {
  const options = useIdentityOptions();
  const [name, setName] = useState(() => lsGet('rr_last_name', ''));
  const [pw, setPw] = useState(''), [pw2, setPw2] = useState('');
  const [err, setErr] = useState(''), [busy, setBusy] = useState(false);
  const [needCode, setNeedCode] = useState(false), [help, setHelp] = useState(false), [code, setCode] = useState('');
  const site = options.server ? options.server.replace(/^https:\/\//, '') : '';
  const submit = async e => {
    e.preventDefault(); setErr('');
    if (busy) return;
    if (setup && pw !== pw2) { setErr('Пароли не совпадают'); return; }
    setBusy(true);
    try {
      const r = await api('POST', setup ? 'setup' : 'login', setup ? { password: pw } : { name: name.trim(), password: pw, code });
      if (r.needCode) { setNeedCode(true); setBusy(false); return; }
      lsSet('rr_last_name', setup ? 'admin' : name.includes('@') ? '' : name.trim());
      setPw(''); setPw2(''); setCode(''); onDone();
    } catch (x) { setErr(x.message); setBusy(false); setCode(''); }
  };
  const reset = () => { setPw(''); setNeedCode(false); setCode(''); setErr(''); };
  if (help) return <IdentityRecovery mail={options.mail} onClose={() => setHelp(false)} />;
  return (
    <form className="auth vi-auth" onSubmit={submit}>
      <img src="/icon.svg" alt="" />
      <h1>{setup ? 'Первый запуск' : needCode ? 'Подтверди вход' : 'Viora'}</h1>
      {setup ? <p>Придумай пароль для администратора. Логин для первого входа — <b>admin</b>.</p> :
        needCode ? <p>{name}{site && ' · ' + site}</p> :
        site ? <div className="vi-host">{site}</div> : <p>Вход на этот сервер</p>}
      {!needCode && <>
        {!setup && <Field label={options.emailLogin ? 'Логин или почта' : 'Имя пользователя'}>
          <input value={name} onChange={e => setName(e.target.value)} autoCapitalize="off" autoCorrect="off" spellCheck={false}
            autoComplete="username" placeholder={site ? '' : 'Например, admin'} maxLength={254} required />
        </Field>}
        <Field label="Пароль"><input type="password" value={pw} onChange={e => setPw(e.target.value)}
          autoFocus={setup} autoComplete={setup ? 'new-password' : 'current-password'} required /></Field>
        {setup && <Field label="Ещё раз" hint="Не короче 8 символов">
          <input type="password" value={pw2} onChange={e => setPw2(e.target.value)} autoComplete="new-password" />
        </Field>}
      </>}
      {needCode && <IdentityFactor code={code} setCode={setCode} />}
      {err && <div role="alert" className="note bad">{err}</div>}
      <button className="btn primary" disabled={busy || !pw || (setup ? !pw2 : !name.trim()) || (needCode && !code)}>
        {setup ? 'Создать' : needCode ? 'Подтвердить' : 'Войти'}
      </button>
      {!setup && !needCode && <IdentityButtons options={options} intent="login" disabled={busy} />}
      {needCode && <button type="button" className="vi-link" onClick={reset}>Другой способ входа</button>}
      {!setup && <button type="button" className="vi-link" onClick={() => { reset(); setHelp(true); }}>Не получается войти?</button>}
    </form>
  );
}

function Problems({ list, cams, onOpen }) {
  const bad = (list || []).filter(p => p.level === 'bad');
  if (!bad.length) return null;
  const name = id => (cams.find(c => c.id === id) || {}).name;
  return (
    <button className="problems" onClick={onOpen}>
      <b>Требует внимания: {bad.length}</b>
      {bad.slice(0, 3).map((p, i) => <span key={i}>{p.cam ? name(p.cam) + ': ' : ''}{p.text}</span>)}
    </button>
  );
}

const TABS = [
  { id: 'live', label: 'Просмотр', icon: 'grid' },
  { id: 'archive', label: 'Архив', icon: 'film' },
  { id: 'events', label: 'События', icon: 'bell' },
  { id: 'cameras', label: 'Камеры', icon: 'camera' },
  { id: 'settings', label: 'Настройки', icon: 'gear' },
];

// «Аврора» dock: a glass capsule, the highlight lens slides to the open tab; scrolling down shrinks it to the open tab only.
function AuDock({ tabs, tab, setTab }) {
  const [mini, setMini] = useState(false);
  const touch = useRef(null);
  useEffect(() => {
    let last = scrollY;
    const on = () => { const y = scrollY; if (Math.abs(y - last) > 12) { setMini(y > last && y > 80); last = y; } };
    addEventListener('scroll', on, { passive: true }); return () => removeEventListener('scroll', on);
  }, []);
  useEffect(() => { setMini(false); }, [tab]);
  const i = Math.max(0, tabs.findIndex(t => t.id === tab));
  const start = e => { if (e.touches.length === 1) touch.current = { x: e.touches[0].clientX, y: e.touches[0].clientY }; };
  const end = e => {
    const d = touch.current; touch.current = null;
    if (!d || !e.changedTouches.length) return;
    const dx = e.changedTouches[0].clientX - d.x, dy = e.changedTouches[0].clientY - d.y;
    if (Math.abs(dx) < 55 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
    e.preventDefault(); setMini(false);
    const next = Math.max(0, Math.min(tabs.length - 1, i + (dx < 0 ? 1 : -1)));
    if (next !== i) setTab(tabs[next].id, dx < 0 ? 'left' : 'right');
  };
  return <nav className={'dock' + (mini ? ' mini' : '')} style={{ '--i': i, '--n': tabs.length }} onTouchStart={start} onTouchEnd={end} onTouchCancel={() => { touch.current = null; }} onClick={() => mini && setMini(false)} aria-label="Вкладки приложения">

    <i className="dock-lens" />
    {tabs.map(t => <button key={t.id} className={tab === t.id ? 'on' : ''} onClick={e => { if (mini) { e.stopPropagation(); setMini(false); return; } setTab(t.id); }}><Icon n={t.icon} /><span>{t.label}</span></button>)}
  </nav>;
}

function demoFromLink() {
  const match = /^#live\?demo=(1|feed|tiles|mosaic)$/.exec(location.hash);
  return match ? match[1] === '1' ? 'feed' : match[1] : '';
}

function App() {
  useVioraPress();
  const [demoView, setDemoView] = useState(demoFromLink);
  const [demoId, setDemoId] = useState('');
  const [preview, setPreview] = useState(() => !!demoFromLink());
  const [, updateDemo] = useState(0);
  useEffect(() => { const changed = () => updateDemo(n => n + 1); window.addEventListener('rr-demo-change', changed); return () => window.removeEventListener('rr-demo-change', changed); }, []);
  const [s, setS] = useState(null);
  const [offline, setOffline] = useState(false);
  const [identityResult, setIdentityResult] = useState(() => /^#identity=([a-z]+)$/.exec(location.hash)?.[1] || '');
  const [invite, setInvite] = useState(() => { const m = /^#invite=([A-Za-z0-9_-]{32,80})$/.exec(location.hash); return m ? m[1] : ''; });
  const [theme, toggleTheme, mode, setMode] = useTheme();
  const wideLive = useWide('(min-width: 1000px) and (min-height: 580px)');

  const [dockDirection, setDockDirection] = useState('');
  const [requestedTab, setTabState] = useState(() => { const h = location.hash.slice(1); return [...TABS, ...EXT.tabs].some(t => t.id === h) ? h : 'live'; });
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(null);
  const [viewing, setViewing] = useState(null);
  const [seek, setSeek] = useState(null);
  const [archiveId, setArchiveId] = useState('');
  const [settingsVisit, setSettingsVisit] = useState(0);
  const [hubSite, setHubSite] = useState('');

  const setTab = (t, direction = '') => {
    if (t !== 'live') setPreview(false);
    if (t !== 'archive') setSeek(null);
    const order = [...TABS.slice(0, -1), ...EXT.tabs, TABS[TABS.length - 1]];
    const delta = order.findIndex(x => x.id === t) - order.findIndex(x => x.id === requestedTab);
    setDockDirection(direction || (delta > 0 ? 'left' : delta < 0 ? 'right' : ''));
    setTabState(t);
    try { history.replaceState(null, '', '#' + t); } catch (e) {}
    window.scrollTo(0, 0);
  };
  const load = useCallback(async () => {
    try {
      const state = await api('GET', 'state');
      syncBuildVersion(state.version);
      setOffline(false);
      if (!state.authed) {
        setAdding(false);
        setEditing(null);
        setViewing(null);
        setSeek(null);
        setHubSite('');
      }
      setS(state);
    } catch (e) { setOffline(true); }
  }, []);
  useEffect(() => {
    const h = () => {
      const mode = demoFromLink();
      if (mode) { setDemoView(mode); setPreview(true); setTabState('live'); setViewing(null); window.scrollTo(0, 0); return; }
      const t = location.hash.slice(1);
      if ([...TABS, ...EXT.tabs].some(x => x.id === t)) { setPreview(false); setTabState(t); }
    };
    addEventListener('hashchange', h); return () => removeEventListener('hashchange', h);
  }, []);
  useEffect(() => {
    let start = null, finishing = false, timer = null;
    const restore = d => {
      if (!d || !d.panel) return;
      d.panel.style.transform = d.transform;
      d.panel.style.transition = d.transition;
      d.panel.style.animation = d.animation;
      d.panel.style.willChange = d.willChange;
    };
    const down = e => {
      if (finishing || e.touches.length !== 1 || e.touches[0].clientX > 24 || document.querySelector('.overlay')) return;
      if (e.target.closest('input, textarea, select, video, .cg-layer, .ptz-stick, .timeline, [role="slider"]')) return;
      const buttons = [...document.querySelectorAll('.nav-back, .vback, .nvr-back')].filter(el => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden');
      if (!buttons.length) return;
      const button = buttons[buttons.length - 1], panel = button.closest('.set-pane, .viewer, .nvr-full');
      start = { x: e.touches[0].clientX, y: e.touches[0].clientY, button, panel, horizontal: false,
        transform: panel ? panel.style.transform : '', transition: panel ? panel.style.transition : '',
        animation: panel ? panel.style.animation : '', willChange: panel ? panel.style.willChange : '' };
    };
    const move = e => {
      if (!start || e.touches.length !== 1) { restore(start); start = null; return; }
      const dx = e.touches[0].clientX - start.x, dy = e.touches[0].clientY - start.y;
      if (!start.horizontal && Math.abs(dy) > 15 && Math.abs(dy) > Math.abs(dx)) { start = null; return; }
      if (dx > 12 && dx > Math.abs(dy) * 1.4) start.horizontal = true;
      if (start.horizontal) {
        const ios = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
        if (e.cancelable && !ios) e.preventDefault();
        if (start.panel && !vioraReduceMotion()) {
          start.panel.style.animation = 'none'; start.panel.style.transition = 'none'; start.panel.style.willChange = 'transform';
          start.panel.style.transform = `translate3d(${Math.max(0, Math.min(dx, innerWidth))}px, 0, 0)`;
        }
      }
    };
    const end = e => {
      const d = start; start = null;
      if (!d || !d.horizontal || !e.changedTouches.length) { restore(d); return; }
      const t = e.changedTouches[0], go = t.clientX - d.x > 75 && Math.abs(t.clientY - d.y) < 85 && d.button.isConnected;
      if (!d.panel || vioraReduceMotion()) { restore(d); if (go) d.button.click(); return; }
      const duration = vioraReduceMotion() ? 0 : 200;
      finishing = true;
      d.panel.style.transition = `transform ${duration}ms cubic-bezier(.2,.8,.2,1)`;
      d.panel.style.transform = go ? `translate3d(${innerWidth}px, 0, 0)` : 'translate3d(0, 0, 0)';
      timer = setTimeout(() => { restore(d); if (go && d.button.isConnected) d.button.click(); finishing = false; timer = null; }, duration);
    };
    const cancel = () => { const d = start; start = null; restore(d); };
    document.addEventListener('touchstart', down, { passive: true });
    document.addEventListener('touchmove', move, { passive: false });
    document.addEventListener('touchend', end, { passive: true });
    document.addEventListener('touchcancel', cancel, { passive: true });
    return () => { clearTimeout(timer); restore(start); document.removeEventListener('touchstart', down); document.removeEventListener('touchmove', move); document.removeEventListener('touchend', end); document.removeEventListener('touchcancel', cancel); };
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(() => { if (!document.hidden) load(); }, 10000);
    const lost = () => setOffline(true);
    const visible = () => { if (!document.hidden) load(); };
    window.addEventListener('online', load);
    window.addEventListener('offline', lost);
    document.addEventListener('visibilitychange', visible);
    return () => { clearInterval(t); window.removeEventListener('online', load); window.removeEventListener('offline', lost); document.removeEventListener('visibilitychange', visible); };
  }, [load]);

  useEffect(() => {
    if (!s?.authed || !(s.hub?.sites || []).some(site => site.id === hubSite)) setHubSite('');
  }, [s, hubSite]);

  useEffect(() => {
    if (!demoView || !s?.authed || requestedTab !== 'live') return;
    try { history.replaceState(null, '', '#live'); } catch (e) {}
    setDemoView('');
  }, [demoView, s?.authed, requestedTab]);

  useEffect(() => {
    if (!identityResult) return;
    history.replaceState(null, '', location.pathname);
    if (identityResult === 'success') setIdentityResult('');
  }, [identityResult]);
  if (identityResult && identityResult !== 'success') {
    return <><IdentityReturn result={identityResult} onClose={() => setIdentityResult('')}
      onAccount={linked => {
        lsSet('rr_set_sec', 'privacy'); lsSet('rr_set_open', '1');
        setSettingsVisit(v => v + 1); setTab('settings'); setIdentityResult(''); load();
        if (linked) toast('Способ входа привязан');
      }}
      onDone={() => { setIdentityResult(''); load(); }} /><Toasts /></>;
  }
  if (invite) return <><InvitationRegister token={invite} onClose={() => { history.replaceState(null, '', location.pathname); setInvite(''); }} /><Toasts /></>;
  if (!s && offline) return <div className="auth" role="status">
    <img src="/icon.svg" alt="" />
    <h1>Нет связи с Viora</h1>
    <p>Проверь подключение к сети и доступность регистратора.</p>
    <button className="btn primary" onClick={load}>Повторить</button>
  </div>;
  if (!s) return <><div className="auth"><Spinner /></div><Toasts /></>;
  if (!s.authed) return <><AuthScreen setup={s.setupNeeded} onDone={load} /><Toasts /></>;

  window.RR_TEMPLATES = s.templates || [];
  const admin = !s.user || s.user.role === 'admin';
  const tabs = admin ? [...TABS.slice(0, -1), ...EXT.tabs, TABS[TABS.length - 1]] : TABS.filter(t => t.id !== 'cameras');
  const tab = tabs.some(t => t.id === requestedTab) ? requestedTab : 'live';
  const cams = s.cameras || [];
  const shown = cams.filter(c => c.enabled);
  const showDemo = !!demoView || preview || demoRecordersEnabled(s);
  const hubSites = (s.hub && s.hub.sites) || [];
  const selectedHub = hubSites.find(site => site.id === hubSite);
  const wide = wideLive && shown.length > 0 && !preview;
  const desktop = wide && tab === 'live';
  const onArchive = (cid, t, range) => { setSeek({ cid, t, range, n: Date.now() }); setTab('archive'); };
  const onRecSettings = (sec, target) => {
    if (target === 'recorder') { lsSet('rr_set_recorder', sec); sec = 'recorders'; }
    else if (sec !== 'privacy' && sec !== 'device') lsSet('rr_set_recorder', 'local');
    lsSet('rr_set_sec', typeof sec === 'string' ? sec : 'about'); lsSet('rr_set_open', '1');
    setSettingsVisit(v => v + 1); setTab('settings');
  };
  const online = shown.filter(c => c.online).length;
  const viewCam = viewing && cams.find(c => c.id === viewing.id);
  const openCam = (id, mode) => setViewing({ id, mode: mode || 'live' });
  const editCam = editing && cams.find(c => c.id === editing);
  const logout = async () => {
    try {
      await api('POST', 'logout');
      setS({ authed: false });
      setTab('live');
      load();
    } catch (e) { toast('Не удалось выйти. Проверь соединение и повтори попытку.', true); }
  };

  const samples = wide && showDemo ? vioraDesktopSamples() : [];
  const selectedSample = samples.find(item => item.id === 'demo:' + demoId);
  const useSite = (id, dir) => {
    const ids = ['', ...hubSites.map(r => r.id), ...samples.map(r => r.id)];
    const previous = selectedHub?.id || selectedSample?.id || '';
    const delta = dir || ids.indexOf(id) - ids.indexOf(previous);
    const sample = id.startsWith('demo:');
    setHubSite(sample ? '' : id);
    setDemoId(sample ? id.slice(5) : ''); setDemoView('');
    if (!id) lsSet('rr_mobile_recorder', lsGet('rr_mobile_real_recorder', 'local'));
    setViewing(null); setEditing(null); setAdding(false); setSeek(null); setPreview(false);
    setTab('live', delta > 0 ? 'left' : delta < 0 ? 'right' : '');
  };
  const nav = hubSites.length || samples.length ? { sites: [...hubSites, ...samples], direction: dockDirection,
    selected: selectedHub?.id || (tab === 'live' && selectedSample?.id) || '',
    localName: s.recorders?.find(r => r.id === 'local')?.name || s.settings?.name || 'Viora', onSelect: useSite } : null;
  if (desktop && selectedSample && !selectedHub) {
    return <HubNavigation.Provider value={nav}>
      <DesktopDemoWall key={selectedSample.id} site={selectedSample} tabs={tabs} setTab={setTab} admin={admin}
        theme={theme} toggleTheme={toggleTheme} onRecSettings={onRecSettings} />
      <Toasts />
    </HubNavigation.Provider>;
  }
  if (selectedHub && ['live', 'events', 'archive'].includes(tab)) {
    return <HubNavigation.Provider value={nav}>
      <HubWorkspace key={selectedHub.id} site={selectedHub} wide={wideLive} tab={tab} setTab={setTab} admin={admin}
        user={s.user?.name} theme={theme} toggleTheme={toggleTheme} offline={offline} onRecSettings={onRecSettings} />
      <Toasts />
    </HubNavigation.Provider>;
  }
  return (
    <HubNavigation.Provider value={nav}>
      {wide && !desktop && <DesktopNavigation tab={tab} s={s} shown={shown} archiveId={archiveId} onArchive={onArchive} onRecSettings={onRecSettings}
        tabs={tabs} setTab={setTab} admin={admin} theme={theme} toggleTheme={toggleTheme} offline={offline} />}
      {!wide && <header className="top">
        <div className="brand">
          <img src="/icon.svg" alt="" />
          <div style={{ minWidth: 0 }}>
            <b>{(s.settings || {}).name || 'Viora'}</b>
            <div className="sub">{!shown.length ? 'нет активных камер' : shown.some(c => c.online == null) ? 'проверка камер…' : `${online} из ${shown.length} в сети`}</div>
          </div>
        </div>
        <nav className="tabs">{tabs.map(t => <button key={t.id} className={tab === t.id ? 'on' : ''} onClick={() => setTab(t.id)}><Icon n={t.icon} />{t.label}</button>)}</nav>
        <button className="icon-btn" onClick={toggleTheme} aria-label="Тема"><Icon n={theme === 'dark' ? 'sun' : 'moon'} /></button>
      </header>}
      {offline && <div className="rr-offline" role="status"><span>Нет связи с регистратором</span><button type="button" onClick={load}>Повторить</button></div>}
      <main key={tab} style={preview ? { maxWidth: 492, margin: '0 auto' } : undefined} className={(desktop ? 'vd-main' : wide ? 'vd-other' : '') + (dockDirection ? ' dock-slide-' + dockDirection : '')}>
        {tab === 'live' && wideLive && preview && <button className="btn sm" style={{ marginBottom: 16 }} onClick={() => { setPreview(false); if (!shown.length) lsSet('rr_demo_recorders','0'); }}>К обычному просмотру</button>}
        {tab === 'live' && shown.length === 0 && !showDemo && nav && <HubIndex />}
        {tab === 'live' && !(shown.length === 0 && !showDemo && nav) && (shown.length === 0 && !showDemo
          ? <div className="empty">
              <div className="lens"><i /></div>
              <h2>{cams.length ? 'Все камеры выключены' : 'Камер пока нет'}</h2>
              {admin ? <>
                <p>{cams.length ? 'Включи их во вкладке «Камеры».' : 'Открой вкладку «Камеры», чтобы найти и подключить устройства.'}</p>
                <button className="btn primary" onClick={() => setTab('cameras')}><Icon n="camera" /> К камерам</button>
              </> : <p>Обратись к администратору регистратора, чтобы получить доступ к камерам.</p>}
              <button className="btn ghost" style={{ marginTop: 10 }} onClick={() => { setDemoView('tiles'); setPreview(true); }}>Посмотреть демо</button>
            </div>
          : <LiveView s={s} demoId={demoId} demoView={demoView} preview={preview} onEmptyDemoClose={() => { setPreview(false); updateDemo(n => n + 1); }} cams={shown} desktop={desktop} tabs={tabs} setTab={setTab} theme={theme} toggleTheme={toggleTheme}
              onSeek={onArchive} onEdit={admin ? setEditing : null} arm={(s.settings || {}).arm || 'off'} reload={load} admin={admin}
              name={(s.settings || {}).name || 'Viora'} offline={offline} paused={!!viewCam || offline} onRecSettings={onRecSettings}><Problems list={s.problems} cams={cams} onOpen={() => setTab('settings')} /></LiveView>)}
        {tab === 'archive' && <ArchiveTab s={s} onEdit={admin ? setEditing : null} seek={seek} admin={admin} onCameraChange={setArchiveId} />}
        {tab === 'events' && <EventsTab s={s} onArchive={onArchive} />}
        {tab === 'cameras' && admin && <CamerasTab s={s} reload={load} onView={openCam} onEdit={setEditing} onAdd={() => setAdding(true)} />}
        {admin && EXT.tabs.filter(t => t.id === tab).map(t => <ExtGuard key={t.id}><t.Comp s={s} reload={load} /></ExtGuard>)}
        {tab === 'settings' && <SettingsTab key={settingsVisit} s={s} mode={mode} setMode={setMode} onLogout={logout} admin={admin} reload={load} onCamera={setEditing} onAdd={() => setAdding(true)} onWatch={id => {
          if (id.startsWith('hub:')) { useSite(id.slice(4)); return; }
          lsSet('rr_mobile_real_recorder', id); useSite('');
        }} onDemo={(v, id) => { setHubSite(''); setDemoId((id || '').replace(/^demo:/, '')); setDemoRecordersEnabled(s, true); setPreview(!id); setDemoView(v || 'tiles'); setTab('live'); }} />}
      </main>
      {!wide && <AuDock tabs={tabs} tab={tab} setTab={setTab} />}
      {admin && adding && <CameraForm onClose={() => setAdding(false)} onSaved={() => { setAdding(false); load(); }} />}
      {admin && editCam && <CameraForm cam={editCam} onClose={() => setEditing(null)} onSaved={c => { setEditing(null); if (!c) setViewing(null); load(); }} />}
      {viewCam && <Viewer key={viewCam.id} cam={viewCam} start={viewing.mode} admin={admin} offline={offline} onClose={() => setViewing(null)} onSettings={admin ? () => setEditing(viewCam.id) : null} />}
      <Toasts />
    </HubNavigation.Provider>
  );
}

ReactDOM.createRoot(document.getElementById('root')).render(<App />);
