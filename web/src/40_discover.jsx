// Dialogs of the «Камеры» tab: connect a found device (login -> its own streams -> add) and activate a new one.
const LOGIN_TXT = { password: 'нужен пароль', open: 'открыта без пароля', unknown: '' };

function streamLabel(s) {
  const bits = [s.name];
  if (s.width) bits.push(s.width + '×' + s.height);
  if (s.codec) bits.push(s.codec.toUpperCase());
  if (s.fps) bits.push(s.fps + ' к/с');
  if (s.verified === false) bits.push('не проверен');
  return bits.join(' · ');
}

function streamOpt(s, i) {
  const bits = [];
  if (s.width) bits.push(s.width + '×' + s.height);
  if (s.codec) bits.push(s.codec.toUpperCase());
  if (s.fps) bits.push(s.fps + ' к/с');
  if (s.verified === false) bits.push('не проверен');
  return { value: i, label: s.name || 'Поток ' + (i + 1), sub: bits.join(' · ') };
}

// Login for a camera: «pick from saved» (the server tries up to 3, cameras lock out after a few wrong ones), one saved login, or a new one.
function useCreds() {
  const [creds, setCreds] = useState(null);
  useEffect(() => { api('GET', 'creds').then(r => setCreds(r.creds)).catch(() => setCreds([])); }, []);
  return creds;
}

function LoginPicker({ creds, v, set, onEnter }) {
  const has = creds && creds.length > 0;
  return <>
    {has && <Field group label="Логин и пароль">
      <Select title="Логин и пароль" value={v.mode === 'cred' ? v.credId : v.mode} onChange={x =>
        set(x === 'auto' || x === 'new' ? { ...v, mode: x } : { ...v, mode: 'cred', credId: x })} options={[
        { value: 'auto', label: 'Подобрать из сохранённых', sub: `попробую до 3 из ${creds.length}, чтобы камера не заблокировала вход`, icon: 'spark' },
        { header: 'Сохранённые' },
        ...creds.map(c => ({ value: c.id, label: c.user, sub: c.label || '', icon: 'key' })),
        { sep: true },
        { value: 'new', label: 'Ввести другие…', icon: 'edit' }]} />
    </Field>}
    {(!has || v.mode === 'new') && <>
      <div className="row">
        <Field label="Логин"><input value={v.user} onChange={e => set({ ...v, user: e.target.value })} autoCapitalize="off" autoCorrect="off" autoComplete="off" /></Field>
        <Field label="Пароль"><input type="password" value={v.password} onChange={e => set({ ...v, password: e.target.value })} autoComplete="new-password" onKeyDown={e => { if (e.key === 'Enter' && onEnter) onEnter(); }} /></Field>
      </div>
      <label className="check"><input type="checkbox" checked={v.remember} onChange={e => set({ ...v, remember: e.target.checked })} /> Запомнить для других камер</label>
    </>}
  </>;
}

function loginBody(v) {
  if (v.mode === 'cred') return { credId: v.credId };
  if (v.mode === 'auto') return {};
  return { user: v.user, password: v.password, remember: v.remember };
}

function newLogin(creds) {
  return { mode: creds && creds.length ? 'auto' : 'new', credId: '', user: lsGet('rr_last_user', '') || 'admin', password: '', remember: true };
}

// Connect one device: its login -> the streams it reports (ONVIF) -> add. `manual` = the owner types the address (ONVIF add form).
function ConnectBody({ item, manual, onAdded }) {
  const creds = useCreds();
  const [lg, setLg] = useState(null);
  const [ip, setIp] = useState(item ? item.ip : '');
  const [port, setPort] = useState('');
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState(null);
  const [main, setMain] = useState(0);
  const [sub, setSub] = useState(-1);
  const [name, setName] = useState('');
  const [err, setErr] = useState(null);
  useEffect(() => { if (creds && !lg) setLg(newLogin(creds)); }, [creds]);
  if (!lg) return <Spinner />;
  const it = item || { ip, brand: '', family: '', model: '' };

  const identify = async () => {
    if (!/^\d{1,3}(\.\d{1,3}){3}$/.test(ip.trim())) { setRes({ ok: false, error: 'Введи адрес камеры цифрами, например 192.168.1.50' }); return; }
    setBusy(true); setRes(null); setErr(null);
    try {
      const r = await api('POST', 'discover/identify', { ip: ip.trim(), port: +port || 0, brand: it.brand, family: it.family, ...loginBody(lg) });
      setRes(r);
      if (r.needLogin && lg.mode !== 'new') setLg({ ...lg, mode: 'new' });
      if (r.ok) {
        if (lg.mode === 'new') lsSet('rr_last_user', lg.user);
        setMain(0);
        const list = r.streams;
        let best = -1;      // a light stream for the preview: the smallest picture that is not the main one
        list.forEach((s, i) => { if (i !== 0 && (best < 0 || s.width * s.height < list[best].width * list[best].height)) best = i; });
        setSub(best);
        const dev = r.device || {};
        setName(name || [it.brand || dev.manufacturer, dev.model || it.model].filter(Boolean).join(' ') || ('Камера ' + ip.trim()));
      }
    } catch (e) { setRes({ ok: false, error: e.message }); }
    setBusy(false);
  };

  const add = async force => {
    setBusy(true); setErr(null);
    const login = res.credId ? { credId: res.credId } : { user: lg.user, password: lg.password, remember: lg.remember };
    try {
      const r = await api('POST', 'cameras', { name, url: res.streams[main].url, sub: sub >= 0 ? res.streams[sub].url : '', ...login, force: !!force });
      if (r.ok === false) { setErr(r); setBusy(false); return; }
      toast('Камера подключена'); onAdded();
    } catch (e) { setErr({ error: e.message }); setBusy(false); }
  };

  return <>
    {item && <div style={{ marginBottom: 12 }}><b>{item.brand || 'Видеоустройство'}{item.model ? ' · ' + item.model : ''}</b><div className="mono">{item.ip}</div></div>}
    {!res?.ok && <>
      {manual && <div className="row">
        <Field label="IP-адрес камеры"><input value={ip} onChange={e => setIp(e.target.value)} placeholder="192.168.1.50" inputMode="decimal" autoFocus /></Field>
        <Field label="Порт ONVIF" hint="Пусто — найду сам"><input value={port} onChange={e => setPort(e.target.value.replace(/\D/g, ''))} placeholder="80" inputMode="numeric" style={{ maxWidth: 140 }} /></Field>
      </div>}
      <LoginPicker creds={creds} v={lg} set={setLg} onEnter={identify} />
      <div className="note">Камера сама расскажет по ONVIF, какие у неё потоки. Если ONVIF выключен, Rack Rec переберёт типичные адреса марки. При неверном пароле сразу остановится, чтобы камера не заблокировала вход.</div>
      {res && res.ok === false && <div className="note bad">{res.error}</div>}
      <div className="actions"><button className="btn primary" disabled={busy || (lg.mode === 'new' && !lg.user)} onClick={identify}>{busy ? 'Спрашиваю камеру…' : 'Подключиться'}</button></div>
    </>}
    {res?.ok && <>
      <div className="note good">Потоков: {res.streams.length}{res.via === 'onvif' ? ' — камера сама рассказала по ONVIF' : ' — подобраны по адресам марки'}{res.credId ? ` · подошёл сохранённый пароль (${res.user})` : ''}.</div>
      <Field group label="Основной поток (просмотр и запись)">
        <Select title="Основной поток" value={main} onChange={v => { setMain(+v); if (+v === sub) setSub(-1); }} options={res.streams.map((s, i) => streamOpt(s, i))} />
      </Field>
      {res.streams.length > 1 && <Field group label="Лёгкий поток (превью в плитках)" hint="Экономит камеру и сеть: кадры для плиток берутся из него.">
        <Select title="Лёгкий поток" value={sub} onChange={v => setSub(+v)} options={[{ value: -1, label: 'Не использовать' },
          ...res.streams.map((s, i) => i !== main && streamOpt(s, i))]} />
      </Field>}
      <Field label="Название"><input value={name} onChange={e => setName(e.target.value)} /></Field>
      {err && <div className="note bad">{err.error}</div>}
      <div className="actions">
        {err && err.canForce ? <button className="btn primary" disabled={busy} onClick={() => add(true)}>Подключить всё равно</button>
          : <button className="btn primary" disabled={busy || !name} onClick={() => add(false)}>{busy ? 'Подключаю…' : 'Подключить'}</button>}
      </div>
    </>}
  </>;
}

function Connect({ item, onClose, onAdded }) {
  return <Sheet title="Подключить камеру" onClose={onClose}><ConnectBody item={item} onAdded={onAdded} /></Sheet>;
}

// Several found cameras at once with one login: the server identifies each, takes the main + light stream and adds it.
function BulkConnect({ items, onClose, onDone }) {
  const creds = useCreds();
  const [lg, setLg] = useState(null);
  const [job, setJob] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { if (creds && !lg) setLg(newLogin(creds)); }, [creds]);
  useEffect(() => {
    if (!job || !job.running) return;
    const t = setTimeout(async () => { try { setJob(await api('GET', 'cameras/bulk')); } catch (e) {} }, 1000);
    return () => clearTimeout(t);
  }, [job]);
  useEffect(() => { if (job && !job.running) onDone(); }, [job && job.running]);
  const go = async () => {
    setErr('');
    const r = await api('POST', 'cameras/bulk', { items, ...loginBody(lg) }).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) { setErr(r.error); return; }
    setJob(await api('GET', 'cameras/bulk'));
  };
  const ST = { wait: 'в очереди', work: 'подключаю…', ok: 'подключена', error: 'ошибка', skip: 'пропущена' };
  const done = job && !job.running;
  const okN = job ? job.items.filter(x => x.state === 'ok').length : 0;
  return (
    <Sheet title={`Подключить камеры: ${items.length}`} onClose={onClose}>
      {!job && lg && <>
        <LoginPicker creds={creds} v={lg} set={setLg} />
        <div className="note">Rack Rec по очереди спросит каждую камеру, возьмёт основной и лёгкий поток и подключит. Если пароль к какой-то не подойдёт, остальные всё равно подключатся.</div>
        {err && <div className="note bad">{err}</div>}
        <div className="actions"><button className="btn primary" disabled={lg.mode === 'new' && !lg.user} onClick={go}>Подключить все</button></div>
      </>}
      {job && <>
        <div className="list">{job.items.map(x => (
          <div key={x.ip} className={'bulk-row ' + x.state}>
            <span className={'dot ' + (x.state === 'ok' ? 'on' : x.state === 'error' ? 'off' : x.state === 'work' ? 'on pulse' : '')} />
            <div style={{ flex: 1, minWidth: 0 }}><b>{x.brand || 'Камера'} · {x.ip}</b><div className="bulk-txt">{x.state === 'ok' ? x.text : x.text || ST[x.state]}</div></div>
            <span className="mono">{ST[x.state]}</span>
          </div>))}</div>
        {done && <div className={'note ' + (okN ? 'good' : 'bad')} style={{ marginTop: 12 }}>Подключено {okN} из {job.items.length}.{okN < job.items.length ? ' С остальными — нажми на них по одной и введи их пароль.' : ''}</div>}
        {done && <div className="actions"><button className="btn primary" onClick={onClose}>Готово</button></div>}
      </>}
    </Sheet>
  );
}
const ACTIVATE_TIP = {
  dahua: 'Камеры Dahua (и Imou, RVi, Amcrest) активируются программой ConfigTool или на своей веб-странице: при первом входе она сама попросит задать пароль.',
  '': 'Открой веб-страницу камеры: при первом входе она попросит задать пароль. Или воспользуйся программой производителя.',
};

function Activate({ item, onClose, onDone }) {
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const hik = item.family === 'hikvision';
  const go = async () => {
    if (pw !== pw2) { setErr('Пароли не совпадают'); return; }
    setBusy(true); setErr('');
    try {
      const r = await api('POST', 'discover/activate', { ip: item.ip, password: pw });
      if (!r.ok) { setErr(r.error); setBusy(false); return; }
      toast('Камера активирована'); onDone();
    } catch (e) { setErr(e.message); setBusy(false); }
  };
  return (
    <Sheet title="Активировать камеру" onClose={onClose}>
      <div style={{ marginBottom: 12 }}><b>{item.brand || 'Видеоустройство'}{item.model ? ' · ' + item.model : ''}</b><div className="mono">{item.ip}{item.mac ? ' · ' + item.mac : ''}</div></div>
      <div className="note">У камеры ещё нет пароля: пока его не задать, она не отдаёт видео. Пароль станет паролем пользователя admin.</div>
      {hik ? <>
        <div className="row">
          <Field label="Новый пароль" hint="8–16 знаков: буквы и цифры"><input type="password" value={pw} onChange={e => setPw(e.target.value)} autoComplete="new-password" autoFocus /></Field>
          <Field label="Ещё раз"><input type="password" value={pw2} onChange={e => setPw2(e.target.value)} autoComplete="new-password" /></Field>
        </div>
        {err && <div className="note bad">{err}</div>}
        <div className="actions"><button className="btn primary" disabled={busy || !pw} onClick={go}>{busy ? 'Активирую…' : 'Активировать'}</button></div>
      </> : <>
        <div className="note">{ACTIVATE_TIP[item.family] || ACTIVATE_TIP['']}</div>
        <div className="actions"><a className="btn primary" href={'http://' + item.ip + '/'} target="_blank" rel="noopener">Открыть страницу камеры</a></div>
      </>}
    </Sheet>
  );
}
