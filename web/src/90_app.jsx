function AuthScreen({ setup, onDone }) {
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async e => {
    e.preventDefault(); setErr('');
    if (setup && pw !== pw2) { setErr('Пароли не совпадают'); return; }
    setBusy(true);
    try { await api('POST', setup ? 'setup' : 'login', { password: pw }); onDone(); }
    catch (x) { setErr(x.message); setBusy(false); }
  };
  return (
    <form className="auth" onSubmit={submit}>
      <img src="/icon.svg" alt="" />
      <h1>{setup ? 'Первый запуск' : 'Rack Rec'}</h1>
      <p>{setup ? 'Придумай пароль администратора. Он нужен, чтобы никто чужой не смотрел камеры.' : 'Введи пароль, чтобы смотреть камеры.'}</p>
      <Field label="Пароль"><input type="password" value={pw} onChange={e => setPw(e.target.value)} autoFocus autoComplete={setup ? 'new-password' : 'current-password'} /></Field>
      {setup && <Field label="Ещё раз" hint="Не короче 8 знаков"><input type="password" value={pw2} onChange={e => setPw2(e.target.value)} autoComplete="new-password" /></Field>}
      {err && <div className="note bad">{err}</div>}
      <button className="btn primary" disabled={busy || !pw}>{setup ? 'Создать' : 'Войти'}</button>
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

function App() {
  const [s, setS] = useState(null);
  const [theme, toggleTheme, mode, setMode] = useTheme();
  const [tab, setTabState] = useState(() => { const h = location.hash.slice(1); return TABS.some(t => t.id === h) ? h : 'live'; });
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(null);
  const [viewing, setViewing] = useState(null);
  const [seek, setSeek] = useState(null);

  const setTab = t => { setTabState(t); try { history.replaceState(null, '', '#' + t); } catch (e) {} window.scrollTo(0, 0); };
  const load = useCallback(async () => {
    try { setS(await api('GET', 'state')); } catch (e) { /* offline: keep the last state */ }
  }, []);
  useEffect(() => {
    const h = () => { const t = location.hash.slice(1); if (TABS.some(x => x.id === t)) setTabState(t); };
    addEventListener('hashchange', h); return () => removeEventListener('hashchange', h);
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(() => { if (!document.hidden) load(); }, 10000);
    return () => clearInterval(t);
  }, [load]);

  if (!s) return <><div className="auth"><Spinner /></div><Toasts /></>;
  if (!s.authed) return <><AuthScreen setup={s.setupNeeded} onDone={load} /><Toasts /></>;

  window.RR_TEMPLATES = s.templates || [];
  const cams = s.cameras || [];
  const shown = cams.filter(c => c.enabled);
  const online = shown.filter(c => c.online).length;
  const viewCam = viewing && cams.find(c => c.id === viewing);
  const editCam = editing && cams.find(c => c.id === editing);
  const logout = async () => { await api('POST', 'logout').catch(() => {}); load(); };

  return (
    <>
      <header className="top">
        <div className="brand">
          <img src="/icon.svg" alt="" />
          <div style={{ minWidth: 0 }}>
            <b>Rack Rec</b>
            <div className="sub">{cams.length ? `${online} из ${shown.length} в сети` : 'нет камер'}</div>
          </div>
        </div>
        <nav className="tabs">{TABS.map(t => <button key={t.id} className={tab === t.id ? 'on' : ''} onClick={() => setTab(t.id)}><Icon n={t.icon} />{t.label}</button>)}</nav>
        <button className="icon-btn" onClick={toggleTheme} aria-label="Тема"><Icon n={theme === 'dark' ? 'sun' : 'moon'} /></button>
      </header>
      <main>
        {tab === 'live' && <Problems list={s.problems} cams={cams} onOpen={() => setTab('settings')} />}
        {tab === 'live' && (shown.length === 0
          ? <div className="empty">
              <div className="lens"><i /></div>
              <h2>{cams.length ? 'Все камеры выключены' : 'Камер пока нет'}</h2>
              <p>{cams.length ? 'Включи их во вкладке «Камеры».' : 'Rack Rec уже ищет камеры в сети. Открой вкладку «Камеры», чтобы подключить найденные.'}</p>
              <button className="btn primary" onClick={() => setTab('cameras')}><Icon n="camera" /> К камерам</button>
            </div>
          : <div className="grid">{shown.map(c => <Tile key={c.id} cam={c} onOpen={() => setViewing(c.id)} />)}</div>)}
        {tab === 'archive' && <ArchiveTab s={s} onEdit={setEditing} seek={seek} />}
        {tab === 'events' && <EventsTab s={s} onArchive={(cid, t) => { setSeek({ cid, t, n: Date.now() }); setTab('archive'); }} />}
        {tab === 'cameras' && <CamerasTab s={s} reload={load} onView={setViewing} onEdit={setEditing} onAdd={() => setAdding(true)} />}
        {tab === 'settings' && <SettingsTab s={s} mode={mode} setMode={setMode} onLogout={logout} />}
      </main>
      <nav className="dock">{TABS.map(t => <button key={t.id} className={tab === t.id ? 'on' : ''} onClick={() => setTab(t.id)}><Icon n={t.icon} /><span>{t.label}</span></button>)}</nav>
      {adding && <CameraForm onClose={() => setAdding(false)} onSaved={() => { setAdding(false); load(); }} />}
      {editCam && <CameraForm cam={editCam} onClose={() => setEditing(null)} onSaved={c => { setEditing(null); if (!c) setViewing(null); load(); }} />}
      {viewCam && <Viewer cam={viewCam} onClose={() => { api('POST', 'cameras/' + viewCam.id + '/live/stop').catch(() => {}); setViewing(null); }} onSettings={() => setEditing(viewCam.id)} />}
      <Toasts />
    </>
  );
}

ReactDOM.createRoot(document.getElementById('root')).render(<App />);