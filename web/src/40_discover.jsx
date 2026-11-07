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

function Connect({ item, onClose, onAdded }) {
  const [user, setUser] = useState(lsGet('rr_last_user', '') || 'admin');
  const [pw, setPw] = useState('');
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState(null);
  const [main, setMain] = useState(0);
  const [sub, setSub] = useState(-1);
  const [name, setName] = useState('');
  const [err, setErr] = useState(null);

  const identify = async () => {
    setBusy(true); setRes(null); setErr(null);
    try {
      const r = await api('POST', 'discover/identify', { ip: item.ip, user, password: pw, brand: item.brand, family: item.family });
      setRes(r);
      if (r.ok) {
        lsSet('rr_last_user', user);
        setMain(0);
        const list = r.streams;
        let best = -1;      // a light stream for the preview: the smallest picture that is not the main one
        list.forEach((s, i) => { if (i !== 0 && (best < 0 || s.width * s.height < list[best].width * list[best].height)) best = i; });
        setSub(best);
        const dev = r.device || {};
        setName(name || [item.brand || dev.manufacturer, dev.model || item.model].filter(Boolean).join(' ') || ('Камера ' + item.ip));
      }
    } catch (e) { setRes({ ok: false, error: e.message }); }
    setBusy(false);
  };

  const add = async force => {
    setBusy(true); setErr(null);
    try {
      const r = await api('POST', 'cameras', { name, url: res.streams[main].url, sub: sub >= 0 ? res.streams[sub].url : '', user, password: pw, force: !!force });
      if (r.ok === false) { setErr(r); setBusy(false); return; }
      toast('Камера подключена'); onAdded();
    } catch (e) { setErr({ error: e.message }); setBusy(false); }
  };

  return (
    <Sheet title="Подключить камеру" onClose={onClose}>
      <div style={{ marginBottom: 12 }}><b>{item.brand || 'Видеоустройство'}{item.model ? ' · ' + item.model : ''}</b><div className="mono">{item.ip}</div></div>
      {!res?.ok && <>
        <div className="row">
          <Field label="Логин"><input value={user} onChange={e => setUser(e.target.value)} autoCapitalize="off" autoCorrect="off" autoComplete="off" /></Field>
          <Field label="Пароль"><input type="password" value={pw} onChange={e => setPw(e.target.value)} autoComplete="new-password" autoFocus onKeyDown={e => { if (e.key === 'Enter') identify(); }} /></Field>
        </div>
        <div className="note">Rack Rec спросит у камеры по ONVIF, какие у неё потоки. Если ONVIF выключен, переберёт типичные адреса этой марки. При неверном пароле остановится сразу, чтобы камера не заблокировала вход.</div>
        {res && res.ok === false && <div className="note bad">{res.error}</div>}
        <div className="actions"><button className="btn primary" disabled={busy || !user} onClick={identify}>{busy ? 'Спрашиваю камеру…' : 'Подключиться'}</button></div>
      </>}
      {res?.ok && <>
        <div className="note good">Потоков: {res.streams.length}{res.via === 'onvif' ? ' — камера сама рассказала по ONVIF' : ' — подобраны по адресам марки'}.</div>
        <Field label="Основной поток (просмотр и запись)">
          <select value={main} onChange={e => setMain(+e.target.value)}>{res.streams.map((s, i) => <option key={i} value={i}>{streamLabel(s)}</option>)}</select>
        </Field>
        {res.streams.length > 1 && <Field label="Лёгкий поток (превью в плитках)" hint="Экономит камеру и сеть: кадры для плиток берутся из него.">
          <select value={sub} onChange={e => setSub(+e.target.value)}><option value={-1}>не использовать</option>{res.streams.map((s, i) => i !== main && <option key={i} value={i}>{streamLabel(s)}</option>)}</select>
        </Field>}
        <Field label="Название"><input value={name} onChange={e => setName(e.target.value)} /></Field>
        {err && <div className="note bad">{err.error}</div>}
        <div className="actions">
          {err && err.canForce ? <button className="btn primary" disabled={busy} onClick={() => add(true)}>Подключить всё равно</button>
            : <button className="btn primary" disabled={busy || !name} onClick={() => add(false)}>{busy ? 'Подключаю…' : 'Подключить'}</button>}
        </div>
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
