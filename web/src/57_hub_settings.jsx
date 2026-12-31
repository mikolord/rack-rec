// Public configuration is never used as enrollment proof. Confirmation lives
// in the sheet and unmounts immediately after success or cancellation.
function HubConfirm({ request, revision = request.revision, onClose, onDone, onStale, path = 'hub/config', hint }) {
  const [password, setPassword] = useState(''), [factor, setFactor] = useState(false), [code, setCode] = useState('');
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const hints = {
    connect: 'Подключить выбранные камеры к ' + (request.origin || '') + '?',
    scope: request.manage ? 'Разрешить администраторам Hub менять сроки хранения, уведомления и чувствительность аналитики на этом объекте?' :
      'Сохранить доступ к выбранным камерам? Управление настройками объекта через Hub будет выключено.',
    disconnect: 'Доступ из Hub к этому объекту прекратится. Камеры и записи останутся на месте.',
    remove: 'Код или подключение перестанет действовать. Архив объекта сохранится.',
    invite: 'Создать одноразовый код для объекта «' + (request.name || '') + '»?',
    update: 'Сохранить название и права на просмотр этого объекта?',
    configure: request.enabled ? 'Включить Hub на этом сервере?' : 'Просмотр других объектов будет приостановлен. Настройки сохранятся.',
  };
  const submit = async e => {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setError('');
    try {
      const fields = request.action === 'admin' ? { settings: request.settings } : request;
      const result = await api('POST', path, { ...fields, revision, password, code });
      if (result.needCode) { setCode(''); setFactor(true); return; }
      setPassword(''); setCode('');
      onDone(result);
    } catch (e) {
      setError(e.message); setCode('');
      if (e.status === 409) onStale();
    } finally { setBusy(false); }
  };
  return <Sheet title="Подтверждение" onClose={() => { if (!busy) onClose(); }}>
    <form className="vh-confirm" onSubmit={submit} data-private="">
      <p>{hint || hints[request.action]}</p>
      {!factor ? <Field label="Пароль" hint="Пароль администратора этого сервера Viora">
        <input required type="password" autoComplete="current-password" value={password}
          onChange={e => setPassword(e.target.value)} />
      </Field> : <Field label="Второй фактор" hint="Код из приложения или запасной код">
        <input required autoFocus autoComplete="one-time-code" value={code} onChange={e => setCode(e.target.value)} />
      </Field>}
      {error && <div className="note bad" role="alert">{error}</div>}
      <button className="btn primary" type="submit" disabled={busy || !password || (factor && !code)}>
        {busy ? 'Проверяю…' : 'Подтвердить'}
      </button>
    </form>
  </Sheet>;
}

function HubShareChoices({ cameras, chosen, onChange, archive, changeArchive, canArchive = true, local = false }) {
  const all = chosen === null;
  const toggle = id => onChange(chosen.includes(id) ? chosen.filter(k => k !== id) : [...chosen, id]);
  return <div className="vh-rights">
    <label className="vh-checkbox"><span>Все камеры<small>Включая те, что добавят позже</small></span>
      <input type="checkbox" checked={all} onChange={() => onChange(all ? [] : null)} />
    </label>
    {!all && <div className="vh-camera-list">
      {cameras.map(c => <label key={c.id} className="vh-checkbox"><span>{c.name}</span>
        <input type="checkbox" checked={chosen.includes(c.id)} onChange={() => toggle(c.id)} />
      </label>)}
      {!cameras.length && <small>Дождись подключения камер.</small>}
    </div>}
    <label className="vh-checkbox"><span>Разрешить архив
      <small>{canArchive ? (local ? 'Оригиналы останутся на этом объекте' : 'Кроме эфира и событий') : 'На объекте архив закрыт'}</small></span>
      <input type="checkbox" checked={canArchive && archive} disabled={!canArchive} onChange={e => changeArchive(e.target.checked)} />
    </label>
  </div>;
}

function HubSiteEditor({ site, viewers, confirm, close, direct }) {
  const [name, setName] = useState(site.name), [grants, setGrants] = useState(site.grants || []);
  const [query, setQuery] = useState('');
  const change = (login, changes) => setGrants(old => old.map(g => g.name === login ? { ...g, ...changes } : g));
  const toggle = (login, yes) => setGrants(old => yes ?
    [...old, { name: login, cameras: [], archive: false }] : old.filter(g => g.name !== login));
  return <section className="panel vh-site-editor">
    {!direct && <button className="nav-back" onClick={close}><Icon n="back" />Все объекты</button>}
    <h3 className="sec">Доступ к объекту</h3>
    <Field label="Название объекта"><input maxLength={60} value={name} onChange={e => setName(e.target.value)} /></Field>
    <p className="vh-muted">Администраторы Hub видят все разрешённые объектом камеры. Зрителям доступ нужно выдать отдельно.</p>
    {!viewers.length ? <div className="note">Добавь зрителя в разделе «Аккаунты Hub».</div> : <>
      {viewers.length > 7 && <input className="plain" type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Найти зрителя" />}
      {viewers.filter(login => login.toLowerCase().includes(query.trim().toLowerCase())).map(login => {
        const grant = grants.find(g => g.name === login);
        return <div key={login} className="vh-person">
          <label className="vh-checkbox"><span><Icon n="user" />{login}</span>
            <input type="checkbox" checked={!!grant} onChange={e => toggle(login, e.target.checked)} />
          </label>
          {grant && <HubShareChoices cameras={site.cameras} chosen={grant.cameras} canArchive={site.archive}
            onChange={cameras => change(login, { cameras })} archive={grant.archive} changeArchive={archive => change(login, { archive })} />}
        </div>;
      })}
    </>}
    {grants.some(g => g.cameras?.length === 0) && <div className="note">Выбери камеры для каждого отмеченного зрителя.</div>}
    <div className="actions">
      <button className="btn primary" disabled={!name.trim() || grants.some(g => g.cameras?.length === 0)}
        onClick={() => confirm('update', { id: site.id, name: name.trim(), grants })}>Сохранить</button>
      <button className="btn danger" onClick={() => confirm('remove', { id: site.id })}>Отключить объект</button>
    </div>
  </section>;
}

function HubPair({ issued, cancel }) {
  const [now, setNow] = useState(Date.now() / 1000);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(timer);
  }, []);
  const time = Math.max(0, Math.ceil(issued.expires - now));
  const copy = async value => {
    try { await navigator.clipboard.writeText(value); toast('Скопировано'); }
    catch (e) { askText('Скопируй значение', value, { readOnly: true }); }
  };
  return <div className="vh-issued" data-private="" aria-label="Подключение объекта">
    {time ? <>
      <b>Код действует ещё {Math.floor(time / 60)}:{pad2(time % 60)}</b>
      <p>На другом сервере открой «Viora Hub» → «Подключить этот объект». Передай адрес и код администратору объекта.</p>
      <button type="button" onClick={() => copy(issued.origin)}>{issued.origin}<Icon n="link" /></button>
      <button type="button" onClick={() => copy(issued.pairCode)}><code>{issued.pairCode}</code><Icon n="link" /></button>
    </> : <p>Срок кода истёк. Создай новый код.</p>}
    {!!time && <button className="btn sm danger" onClick={cancel}>Отменить код</button>}
  </div>;
}

function HubCenter({ config, confirm, issued, open }) {
  const [origin, setOrigin] = useState(config.origin), [name, setName] = useState(''), [query, setQuery] = useState('');
  const sites = config.sites.filter(site => site.id !== issued?.id);
  const controlled = config.fixed || (config.enabled && config.origin);
  return <>
    <section className="panel">
      <div className="vh-title">
        <span className="vh-glyph"><Icon n="net" /></span>
        <span><b>Мой Hub</b><small>{config.enabled ? 'Включён' : 'Выключен'}</small></span>
        <button className="btn sm" onClick={() => confirm('configure', { enabled: !config.enabled, origin: origin.trim() })}
          disabled={!config.enabled && !origin.trim()}>{config.enabled ? 'Выключить' : 'Включить'}</button>
      </div>
      {controlled ? <div className="vh-address">{config.origin}</div> :
        <Field label="HTTPS-адрес этого Hub"><input type="url" autoComplete="off" autoCorrect="off" autoCapitalize="none" spellCheck={false}
          placeholder="https://video.example.org" value={origin} onChange={e => setOrigin(e.target.value)} /></Field>}
      <p className="vh-muted">Один вход для всех твоих объектов. Для Google, Яндекса и Telegram настрой способы входа на этом сервере.</p>
    </section>
    {config.enabled && <>
      <section className="panel">
        <h3 className="sec">Новый объект</h3>
        {issued ? <HubPair issued={issued} cancel={() => confirm('remove', { id: issued.id })} /> :
          <form onSubmit={e => { e.preventDefault(); if (name.trim()) confirm('invite', { name: name.trim() }); }}>
            <Field label="Название объекта" hint="Код подключения можно использовать один раз в течение 10 минут.">
              <input value={name} maxLength={60} onChange={e => setName(e.target.value)} placeholder="Например, Склад" />
            </Field>
            <button type="submit" className="btn primary" disabled={!name.trim()}><Icon n="plus" />Создать код</button>
          </form>}
      </section>
      <section className="panel">
        <h3 className="sec">Объекты{sites.length ? ' · ' + sites.length : ''}</h3>
        {!sites.length && <p className="vh-muted">Здесь появятся подключённые регистраторы и доступ к их камерам.</p>}
        {sites.length > 6 && <div className="pop-search vh-search"><Icon n="search" /><input value={query} placeholder="Поиск объектов" onChange={e => setQuery(e.target.value)} /></div>}
        <div className="vf-choices vh-rows">{sites.filter(s => s.name.toLowerCase().includes(query.trim().toLowerCase())).map(site =>
          <button key={site.id} onClick={() => site.pending ? confirm('remove', { id: site.id }) : open(site)}>
            <span className="vh-glyph"><Icon n={site.pending ? 'clock' : 'nvr'} /></span>
            <span className="vf-choice-info"><b>{site.name}</b>
              <small>{site.pending ? 'Ожидает подключения · Отменить код' :
                (site.online ? 'В сети' : 'Нет связи') + ' · ' + hubCount(site.total) + ' · Доступ'}</small>
            </span>
            <Icon n={site.pending ? 'close' : 'chev'} />
          </button>)}</div>
      </section>
    </>}
  </>;
}

function HubObject({ connection, cameras, confirm }) {
  const [origin, setOrigin] = useState(''), [pairCode, setPairCode] = useState('');
  const [archive, setArchive] = useState(() => connection?.archive || false);
  const [chosen, setChosen] = useState(() => connection ? connection.cameras : []);
  const [manage, setManage] = useState(() => !!connection?.manage);
  if (connection) {
    const status = { online: 'В сети', connecting: 'Подключение…', offline: 'Нет связи', revoked: 'Доступ отозван' };
    return <section className="panel">
      <h3 className="sec">{connection.name}</h3>
      <div className="vh-address">{connection.origin}</div>
      <div className="kv"><span>Подключение</span><b>{status[connection.status]}</b></div>
      <div className="kv"><span>Камеры</span><b>{connection.cameras === null ? 'Все' : connection.cameras.length}</b></div>
      <div className="kv"><span>Архив</span><b>{connection.archive ? 'Разрешён' : 'Закрыт'}</b></div>
      {connection.status !== 'revoked' && <>
        <HubShareChoices cameras={cameras} chosen={chosen} onChange={ids => { setChosen(ids); if (ids !== null) setManage(false); }} archive={archive} changeArchive={setArchive} />
        <label className="vh-checkbox"><span>Управление через Hub
          <small>{chosen === null ? 'Администраторы Hub смогут увеличить сроки хранения, настроить уведомления и чувствительность аналитики.' : 'Для управления нужен доступ ко всем камерам.'}</small></span>
          <input type="checkbox" checked={chosen === null && manage} disabled={chosen !== null} onChange={e => setManage(e.target.checked)} />
        </label>
        <button className="btn primary" disabled={chosen?.length === 0 || (JSON.stringify(chosen) === JSON.stringify(connection.cameras) && archive === connection.archive && manage === !!connection.manage)}
          onClick={() => confirm('scope', { cameras: chosen, archive, manage: chosen === null && manage })}>Сохранить доступ</button>
      </>}
      <div className="actions"><button className="btn danger" onClick={() => confirm('disconnect')}>Отключить от Hub</button></div>
    </section>;
  }
  return <section className="panel">
    <h3 className="sec">Подключить этот объект</h3>
    <p className="vh-muted">Подключение идёт с этого сервера. Для камер и регистратора на объекте открывать порты в интернете не нужно.</p>
    <Field label="Адрес Hub"><input type="url" value={origin} autoComplete="off" autoCorrect="off" autoCapitalize="none" spellCheck={false}
      placeholder="https://video.example.org" onChange={e => setOrigin(e.target.value)} /></Field>
    <Field label="Код подключения"><input value={pairCode} maxLength={64} autoComplete="off" spellCheck={false}
      autoCorrect="off" data-private="" onChange={e => setPairCode(e.target.value)} /></Field>
    <HubShareChoices cameras={cameras} chosen={chosen} onChange={setChosen} archive={archive} changeArchive={setArchive} />
    <p className="vh-muted">Администраторы выбранного Hub смогут смотреть эти камеры и распределять доступ между своими зрителями.</p>
    <button className="btn primary" disabled={!origin.trim() || !pairCode.trim() || chosen?.length === 0}
      onClick={() => confirm('connect', { origin: origin.trim(), pairCode: pairCode.trim(), archive, cameras: chosen })}>Подключить</button>
  </section>;
}

function HubSettings({ s, reload, siteId, onReturn }) {
  const [config, setConfig] = useState(null), [error, setError] = useState('');
  const [page, setPage] = useState(''), [edit, setEdit] = useState(null);
  const [issued, setIssued] = useState(null), [pending, setPending] = useState(null);
  const serial = useRef(0), target = useRef(siteId);
  const refresh = useCallback(async () => {
    const seq = ++serial.current;
    try {
      const next = await api('GET', 'hub/config');
      if (seq !== serial.current) return;
      setConfig(next); setError('');
      if (target.current && next.secure) {
        const match = next.sites?.find(item => !item.pending && item.id === target.current);
        target.current = '';
        if (match) setEdit(match);
        else setError('Объект больше не подключён к Hub.');
      }
      setIssued(old => old && next.sites?.some(site => site.id === old.id && site.pending) ? old : null);
      setPage(old => old || (next.connection ? 'connect' : 'mine'));
    } catch (e) { if (seq === serial.current) setError(e.message); }
  }, []);
  useEffect(() => {
    if (pending || edit) return;
    refresh();
    const timer = setInterval(() => { if (!document.hidden && !pending && !edit) refresh(); }, issued ? 3500 : 12000);
    return () => { serial.current++; clearInterval(timer); };
  }, [refresh, !!issued, !!pending, !!edit]);
  const confirm = (action, fields = {}) => setPending({ action, revision: config.revision, ...fields });
  const done = async result => {
    setPending(null); setEdit(null);
    if (result.pairCode) setIssued(result);
    if (pending?.action === 'remove' || pending?.action === 'configure') setIssued(null);
    await refresh(); await reload();
    if (siteId && onReturn && pending?.action === 'update') onReturn();
    toast(result.pairCode ? 'Код создан' : 'Настройки Hub сохранены');
  };
  if (!config) return error ? <div className="note bad">{error}</div> : <Spinner />;
  if (!config.secure) return <section className="panel">
    <h3 className="sec">Защищённое подключение</h3>
    <p>Для настройки Hub открой Viora по HTTPS или на самом сервере через localhost.</p>
    {config.origin && <a className="btn primary" href={config.origin + '/#settings'}>Открыть по HTTPS</a>}
    <p className="vh-muted">На объекте без публичного адреса можно подключиться через локальный порт SSH. Открывать его в интернете не нужно.</p>
  </section>;
  return <div className="vh-settings">
    {!edit && <div className="vh-tabs" role="group" aria-label="Роль сервера">
      <button aria-pressed={page === 'mine'} onClick={() => setPage('mine')}>Мой Hub</button>
      <button aria-pressed={page === 'connect'} onClick={() => setPage('connect')}>Подключить этот объект</button>
    </div>}
    {error && <div className="note bad" role="alert">{error}</div>}
    {edit ? <HubSiteEditor direct={!!siteId} site={edit} viewers={config.viewers} confirm={confirm} close={() => { setEdit(null); if (siteId && onReturn) onReturn(); }} /> :
      page === 'connect' ? <HubObject key={config.revision} connection={config.connection} cameras={s.cameras.filter(c => c.enabled)} confirm={confirm} /> :
      <HubCenter config={config} confirm={confirm} issued={issued} open={setEdit} />}
    {pending && <HubConfirm request={pending} revision={pending.revision} onClose={() => setPending(null)} onDone={done} onStale={() => { setEdit(null); refresh(); }} />}
  </div>;
}
