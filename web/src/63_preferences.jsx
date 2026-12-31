// Client preferences live in this browser. No shared configuration write.
function ClientSettings({ s, mode, setMode, onDemo }) {
  const layouts = [['classic','Обычный'], ['tiles','Плитки'], ['feed','Лента'], ['mosaic','Мозаика']];
  const [view, setView] = useState(() => lsGet('rr_mobile_view', 'classic'));
  const demo = demoRecordersEnabled(s);
  const pick = v => { setView(v); lsSet('rr_mobile_view', v); };
  const useDemo = on => {
    setDemoRecordersEnabled(s, on);
    if (on && view === 'classic') pick('tiles');
  };
  return <>
    <section className="panel">
      <h3 className="sec">Вид на телефоне</h3>
      <div className="vp-layouts">{layouts.map(([id, name]) =>
        <button type="button" aria-pressed={id === view} key={id} onClick={() => pick(id)}>
          <span className={'vp-layout vp-' + id} aria-hidden="true">{Array.from({ length: id === 'mosaic' ? 3 : id === 'tiles' ? 4 : 2 }, (_, i) => <i key={i} />)}</span>{name}
        </button>)}</div>
      <p className="vp-hint">На телефоне вид также можно поменять через «…» в окне просмотра. На компьютере остаётся большая сетка.</p>
    </section>
    <section className="panel">
      <h3 className="sec">Демо-регистраторы</h3>
      <label className="check"><input type="checkbox" checked={demo} onChange={e => useDemo(e.target.checked)} /> Показывать примеры</label>
      <p className="vp-hint">Три объекта и 12 иллюстраций. Не подключаются к сети, не создают архив и уведомления.</p>
      <div className="actions"><button type="button" className="btn sm" onClick={() => { useDemo(true); onDemo(view === 'classic' ? 'tiles' : view); }}><Icon n="play" /> Открыть демо</button></div>
    </section>
    <section className="panel">
      <h3 className="sec">Оформление</h3>
      <div className="seg">{[['auto', 'Как в системе'], ['dark', 'Тёмная'], ['light', 'Светлая']].map(([k, l]) =>
        <button key={k} className={mode === k ? 'on' : ''} aria-pressed={mode === k} onClick={() => setMode(k)}>{l}</button>)}</div>
      <p className="vp-hint">Эти настройки сохраняются только в этом браузере.</p>
    </section>
    <InstallHint />
  </>;
}

function RecorderSettings({ s, recorder, section, onCamera, onAdd, reload }) {
  const id = recorder.id, local = id === 'local';
  const cameras = (s.cameras || []).filter(c => (c.recorderId || 'local') === id);
  const usernames = Array.from(new Set(cameras.map(c => c.user || '')));
  const shared = usernames.length === 1 ? usernames[0] : '';
  const [title, setTitle] = useState(recorder.name);
  const [login, setLogin] = useState(shared), [secret, setSecret] = useState('');
  const [change, setChange] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const [adding, setAdding] = useState(false);
  const host = cameras[0]?.host || '';
  const save = async () => {
    setBusy(true); setError('');
    try {
      const body = { name: title.trim() };
      if (change) body.access = { login: login.trim(), secret };
      const r = await apiConfirm('PUT', 'recorders/' + id, body, 'Пароль твоей учётной записи Viora');
      setChange(false); setSecret(''); setTitle(body.name);
      await reload();
      toast(r.tested ? 'Подключение проверено. Обновлено каналов — ' + r.count : 'Название сохранено');
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  return <>
    {section === 'connection' && <section className="panel">
      <h3 className="sec">Подключение регистратора</h3>
      <div className="kv"><span>Адрес</span><b>{host}</b></div>
      <Field label="Название в Viora" hint="Видно всем, у кого есть доступ к этим камерам."><input value={title} maxLength={48} disabled={busy} onChange={e => setTitle(e.target.value)} /></Field>
        <div className="kv"><span>Логин на регистраторе</span><b>{shared || (usernames.length > 1 ? 'Разный у каналов' : 'Не указан')}</b></div>
        <label className="check"><input type="checkbox" checked={change} disabled={busy} onChange={e => { setChange(e.target.checked); setError(''); setLogin(shared); setSecret(''); }} /> Изменить данные подключения</label>
        {change && <div className="vp-creds">
          <Field label="Логин регистратора"><input value={login} autoComplete="off" autoCorrect="off" maxLength={80} autoCapitalize="off" disabled={busy} onChange={e => setLogin(e.target.value)} /></Field>
          <Field label="Пароль регистратора"><input type="password" value={secret} autoComplete="new-password" maxLength={120} disabled={busy} onChange={e => setSecret(e.target.value)} /></Field>
          <p className="vp-hint">Viora проверит первый включённый канал и сохранит этот вход для всех каналов «{recorder.name}» ({cameras.length}). При переподключении возможна пауза записи.</p>
          <p className="vp-hint">Пароли на самом регистраторе, у других регистраторов и в твоём аккаунте Viora останутся прежними.</p>
        </div>}
      {error && <div className="note bad" role="alert">{error}</div>}
      <div className="actions"><button type="button" className="btn primary" disabled={busy || !title.trim() || (change ? !login.trim() || !secret : title.trim() === recorder.name)} onClick={save}>
        {busy ? change ? 'Проверяем подключение…' : 'Сохраняем…' : change ? 'Проверить и сохранить' : 'Сохранить название'}</button></div>
    </section>}
    {section !== 'connection' && <section className="panel">
      <h3 className="sec">{section === 'disk' ? 'Каналы' : 'Камеры'} <span>{cameras.length}</span></h3>
      {section === 'disk' && <p className="vp-hint">Выбери канал, чтобы настроить режим записи и расписание в Viora.</p>}
      {!cameras.length && <p className="vp-hint">Здесь появятся камеры, подключённые напрямую к этому регистратору.</p>}
      <div className="vp-members">{cameras.map(c => <button key={c.id} type="button" onClick={() => onCamera(c.id)}>
        <Icon n="camera" /><span><b>{c.name}</b><small>{!c.enabled ? 'Выключена' : c.online === false ? 'Нет связи' : c.online ? 'В сети' : 'Проверка связи'} · {c.schedule ? 'По расписанию' : c.record === 'continuous' ? 'Постоянная запись' : c.record === 'motion' ? 'Запись по движению' : 'Без записи'}</small></span><Icon n="chev" />
      </button>)}</div>
      {local && onAdd && <div className="actions"><button type="button" className="btn sm" onClick={onAdd}><Icon n="plus" /> Добавить камеру</button></div>}
      {!local && section !== 'disk' && host && <div className="actions"><button type="button" className="btn sm" onClick={() => setAdding(true)}><Icon n="plus" /> Добавить каналы</button></div>}
    </section>}
    {adding && <RecorderImport item={{ ip: host, recorderName: recorder.name, camera: cameras[0] }} onClose={() => setAdding(false)} onDone={() => { setAdding(false); reload(); }} />}
  </>;
}

extCss('vp-client', `
.vp-hint, .vp-scope { font-size: 13px; letter-spacing: -.007em; line-height: 1.45; color: var(--text2); margin: 10px 0 2px; overflow-wrap: anywhere }
.vp-scope { display: flex; align-items: center; gap: 7px; margin: -5px 2px 17px }
.vp-scope .ic { width: 17px; height: 17px; flex-shrink: 0 }
.vp-avatar { background: linear-gradient(150deg,#539dff,#3757c9); width:43px; height:43px; border-radius:50%; display:grid;place-items:center; color:#fff; font-size:20px; font-style:normal; font-weight:600; flex:none }
.settings .vp-account.selected { outline: 1.5px solid var(--accent); outline-offset:-1px }
.settings .vp-account span, .vp-rec-row span, .vp-members span { min-width:0; flex:1; display:grid; gap:2px }
.settings .vp-account small, .settings .vp-rec-row b, .vp-rec-row small, .vp-members span > * { white-space:nowrap; text-overflow:ellipsis; overflow:hidden }
html[data-look="aurora"] .settings .set-cell.vp-rec-row { min-height:59px; padding-block:7px }
.settings .vp-rec-row b, .vp-members b { color:inherit; font-weight:550; font-size:15px }
.settings .vp-rec-row small, .vp-members small { font-size:12px; color:var(--text2); font-weight:400 }
.settings .vp-rec-row.on small { color:#ffffffdb }
html[data-look="aurora"] .settings .set-cell.vp-add { color:var(--accent) }
.settings .page-head h2, .settings .set-group-label, .settings .kv b { min-width:0; overflow-wrap:anywhere }
.settings .vp-creds { margin: 8px 0 0; padding-top: 2px }
.vp-members button { width:100%; min-height:56px; padding: 8px 0; border:0; background:none; color:var(--text); display:flex; text-align:left; align-items:center; gap:13px }
.vp-members button + button { border-top:.5px solid var(--line) }
.vp-members button > .ic { color: var(--accent); width:20px }
.vp-members button > .ic:last-child { color:var(--text2); width:15px }
.vp-layouts { display:grid; grid-template-columns: repeat(4, minmax(0,1fr)); gap:8px; max-width:475px }
.vp-layouts button { color: var(--text2); font-size:13px; background:none; border:0; padding:0; display:grid; gap:8px; justify-items:center; font-weight:500; min-height:46px }
.vp-layouts button[aria-pressed=true] { color:var(--accent) }
.vp-layout { border:1px solid var(--line); background:var(--fill); display:grid; grid-template-columns:1fr 1fr; gap:3px; padding:8px; height:74px; width:100%; border-radius:12px }
.vp-layout i { background:color-mix(in srgb, currentColor 32%, transparent); border-radius:4px }
.vp-classic,.vp-feed { grid-template-columns:1fr }
.vp-classic { grid-template-rows:1.75fr .5fr }
.vp-mosaic { grid-template-rows:1.2fr 1fr }
.vp-mosaic i:first-child { grid-column:1 / -1 }
.vp-layouts button[aria-pressed=true] .vp-layout { border-color:currentColor; background:color-mix(in srgb,currentColor 10%, transparent); box-shadow:inset 0 0 0 .5px }
.vp-layouts button[aria-pressed=true] i { background:currentColor; opacity:.72 }
@media(max-width:390px){ .vp-layouts { gap:6px } .vp-layouts button { font-size:12px } .vp-layout { padding:6px; height:65px } }
@media(max-width:345px){ .vp-layouts { grid-template-columns:repeat(2,minmax(0,1fr)) } }
`);
