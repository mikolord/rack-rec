// Каналы уведомлений: почта и webhook + журнал доставок + матрица «событие × канал» (Surveillance Station: Notification, Notification.Webhook).
// Секция «Уведомления» в Настройках.
const NM_EVENTS = [
  ['motion', 'Движение', 'со снимком, не чаще раза в минуту на камеру'],
  ['offline', 'Камера пропала со связи', ''],
  ['object', 'Человек, машина, животное', 'если сама камера их различает'],
  ['system', 'Проблемы регистратора', 'кончилось место, запись встала'],
  ['alarm', 'Тревога (охрана)', 'приходит всегда, даже в тихие часы'],
];
const NM_CHANNELS = [['telegram', 'Telegram'], ['email', 'Почта'], ['webhook', 'Webhook']];

function NotifyChannels({ s }) {
  const [data, setData] = useState(null);
  const [log, setLog] = useState([]);
  const [em, setEm] = useState({ enabled: false, host: '', port: 587, user: '', password: '', sender: '', to: '', secure: false, starttls: true });
  const [wh, setWh] = useState({ enabled: false, url: '', headers: '' });
  const [busy, setBusy] = useState('');
  const [err, setErr] = useState('');
  const load = useCallback(() => {
    api('GET', 'notify/settings').then(r => {
      setData(r);
      const e = r.email || {};
      setEm({ enabled: !!e.enabled, host: e.host || '', port: e.port || 587, user: e.user || '', password: '', sender: e.sender || '', to: (e.to || []).join(', '), secure: !!e.secure, starttls: e.starttls !== false });
      const w = r.webhook || {};
      setWh({ enabled: !!w.enabled, url: w.url || '', headers: '' });
    }).catch(e => setErr(e.message));
    api('GET', 'notify/log').then(r => setLog(r.deliveries || [])).catch(() => {});
  }, []);
  useEffect(() => { load(); }, [load]);
  if (!data) return React.createElement('div', { className: 'hint-line' }, 'Загружаю…');
  const save = async () => {
    setBusy('save'); setErr('');
    const r = await api('PUT', 'notify/settings', {
      email: { ...em, to: em.to },
      webhook: { ...wh, headers: wh.headers },
    }).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) { setErr(r.error); setBusy(''); return; }
    toast('Сохранено');
    setEm({ ...em, password: '' });
    load();
    setBusy('');
  };
  const test = async channel => {
    setBusy('test' + channel); setErr('');
    const body = channel === 'email' ? { channel: 'email', email: { ...em, to: em.to } } : { channel: 'webhook', webhook: { url: wh.url, headers: wh.headers } };
    const r = await api('POST', 'notify/test', body).catch(e => ({ ok: false, error: e.message }));
    if (r.ok) toast(r.text); else setErr(r.error || r.text);
    setBusy('');
  };
  const when = t => { const d = new Date(t * 1000); return d.toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }); };
  const admin = !s || !s.user || s.user.role === 'admin';
  if (!admin) return null;
  return (
    <>
    <section className="panel">
      <h3 className="sec">Почта и webhook</h3>
      {err && <div className="note bad">{err}</div>}
      <label className="check"><input type="checkbox" checked={em.enabled} onChange={e => setEm({ ...em, enabled: e.target.checked })} /> Присылать письма на почту</label>
      <div className="row">
        <Field label="Сервер" hint="Например smtp.yandex.ru или smtp.gmail.com">
          <input value={em.host} onChange={e => setEm({ ...em, host: e.target.value })} placeholder="smtp.yandex.ru" autoCapitalize="off" autoCorrect="off" spellCheck="false" />
        </Field>
        <Field label="Порт" hint="587 — обычный, 465 — сразу через SSL">
          <input type="number" value={em.port} onChange={e => setEm({ ...em, port: +e.target.value || 587 })} inputMode="numeric" />
        </Field>
      </div>
      <div className="row">
        <Field label="Логин" hint="Если сервер требует вход">
          <input value={em.user} onChange={e => setEm({ ...em, user: e.target.value })} autoCapitalize="off" autoComplete="off" />
        </Field>
        <Field label="Пароль" hint="Пароль приложения (у Gmail — код, а не пароль аккаунта). Сохранённый пароль сюда не показывается.">
          <input type="password" value={em.password} onChange={e => setEm({ ...em, password: e.target.value })} placeholder={data && data.email && data.email.hasPassword ? 'сохранён — не менять' : '••••'} autoComplete="new-password" />
        </Field>
      </div>
      <Field label="Кому" hint="Несколько адресов через запятую">
        <input value={em.to} onChange={e => setEm({ ...em, to: e.target.value })} placeholder="m@example.com" inputMode="email" autoCapitalize="off" autoCorrect="off" spellCheck="false" />
      </Field>
      <label className="check"><input type="checkbox" checked={em.secure} onChange={e => setEm({ ...em, secure: e.target.checked, starttls: !e.target.checked })} /> Сразу через SSL (порт 465)</label>
      <label className="check"><input type="checkbox" checked={em.starttls} onChange={e => setEm({ ...em, starttls: e.target.checked })} /> Защищать STARTTLS</label>

      <label className="check" style={{ marginTop: 12 }}><input type="checkbox" checked={wh.enabled} onChange={e => setWh({ ...wh, enabled: e.target.checked })} /> Отправлять в webhook</label>
      <Field label="Адрес" hint="Регистратор отправит POST с JSON: текст, тип события, камера, время и кадр в base64">
        <input value={wh.url} onChange={e => setWh({ ...wh, url: e.target.value })} placeholder="https://example.com/hook" inputMode="url" autoCapitalize="off" autoCorrect="off" spellCheck="false" />
      </Field>
      <Field label="Заголовки" hint={'Строки вида «имя: значение», по одной на строку. Пустое поле оставит сохранённые заголовки. Сохранено: ' + ((data && data.webhook && data.webhook.headers || []).join(', ') || 'нет')}>
        <input value={wh.headers} onChange={e => setWh({ ...wh, headers: e.target.value })} placeholder="X-Token: abc123" />
      </Field>

      <div className="actions">
        <button type="button" className="btn sm" disabled={!!busy} onClick={() => test('email')}>{busy === 'testemail' ? 'Проверяю…' : 'Проверить почту'}</button>
        <button type="button" className="btn sm" disabled={!!busy} onClick={() => test('webhook')}>{busy === 'testwebhook' ? 'Проверяю…' : 'Проверить webhook'}</button>
        <button type="button" className="btn sm primary" disabled={!!busy} onClick={save}>{busy === 'save' ? 'Сохраняю…' : 'Сохранить'}</button>
      </div>

      {log.length > 0 && <>
        <h3 className="sec" style={{ marginTop: 16 }}>Последние доставки</h3>
        {log.slice(0, 12).map((d, i) => <div key={i} className="kv"><span>{d.channel} · {when(d.t)}</span><b className={d.ok ? '' : 'note bad'} style={{ fontWeight: 500 }}>{d.ok ? 'доставлено' : 'не доставлено'}</b></div>)}
      </>}
    </section>
    <NotifyMatrix s={s} />
    </>
  );
}

// Матрица: какое событие в какой канал уходит + свои тихие часы + выбор камер.
function NotifyMatrix({ s }) {
  const [rules, setRules] = useState({});
  const [cams, setCams] = useState([]);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState('');
  const [err, setErr] = useState('');
  const load = useCallback(() => {
    api('GET', 'notify/rules').then(r => { setRules(r.rules || {}); setCams(r.cameras || []); setReady(true); }).catch(e => { setErr(e.message); setReady(true); });
  }, []);
  useEffect(() => { load(); }, [load]);

  const glob = ((s && s.settings && s.settings.notify) || {});
  const defOn = k => glob[k] !== false;
  const rule = ch => (rules[ch] && typeof rules[ch] === 'object' ? rules[ch] : {});
  const evOn = (ch, k) => { const e = rule(ch).events; return e && typeof e === 'object' ? !!e[k] : defOn(k); };
  const setRule = (ch, patch) => setRules(prev => ({ ...prev, [ch]: { ...rule(ch), ...patch } }));
  const clearKey = (ch, key) => setRules(prev => {
    const r = { ...rule(ch) };
    delete r[key];
    const out = { ...prev };
    if (Object.keys(r).length) out[ch] = r; else delete out[ch];
    return out;
  });
  const toggleEvent = (ch, k, val) => {
    const e = rule(ch).events;
    const cur = e && typeof e === 'object' ? { ...e } : {};
    NM_EVENTS.forEach(([ek]) => { if (!(ek in cur)) cur[ek] = defOn(ek); });
    cur[k] = val;
    setRule(ch, { events: cur });
  };
  const quietMode = ch => { const r = rule(ch); if (!('quiet' in r)) return 'common'; return (r.quiet && r.quiet.length) ? 'own' : 'off'; };
  const setQuietMode = (ch, mode) => {
    if (mode === 'common') return clearKey(ch, 'quiet');
    if (mode === 'off') return setRule(ch, { quiet: [] });
    const cur = rule(ch).quiet;
    return setRule(ch, { quiet: (cur && cur.length) ? [[cur[0][0], cur[0][1]]] : [[23, 7]] });
  };
  const setQuietTime = (ch, idx, val) => {
    const cur = rule(ch).quiet;
    const q = (cur && cur.length) ? [[cur[0][0], cur[0][1]]] : [[23, 7]];
    q[0][idx] = val;
    setRule(ch, { quiet: q });
  };
  const onlySome = ch => Array.isArray(rule(ch).cameras) && rule(ch).cameras.length > 0;
  const toggleCam = (ch, id) => {
    const cur = onlySome(ch) ? [...rule(ch).cameras] : [];
    const i = cur.indexOf(id);
    if (i >= 0) cur.splice(i, 1); else cur.push(id);
    if (cur.length) setRule(ch, { cameras: cur }); else clearKey(ch, 'cameras');
  };
  const save = async () => {
    setBusy('save'); setErr('');
    const r = await api('PUT', 'notify/rules', { rules }).catch(e => ({ ok: false, error: e.message }));
    if (r.ok) { toast('Правила сохранены'); load(); } else setErr(r.error || 'Не сохранено');
    setBusy('');
  };
  if (!ready) return <section className="panel"><div className="hint-line">Загружаю…</div></section>;
  return (
    <section className="panel">
      <h3 className="sec">Кому что отправлять</h3>
      {err && <div className="note bad">{err}</div>}
      <div className="nmx">
        <div className="nmx-row nmx-hd">
          <span className="nmx-head">Событие</span>
          {NM_CHANNELS.map(([, name]) => <span key={name} className="nmx-head">{name}</span>)}
        </div>
        {NM_EVENTS.map(([k, name, hint]) => (
          <div className="nmx-row" key={k}>
            <span className="nmx-lbl">{name}{hint && <small>{hint}</small>}</span>
            {NM_CHANNELS.map(([ch]) => (
              <label className="nmx-cell" key={ch}>
                <input type="checkbox" checked={evOn(ch, k)} onChange={e => toggleEvent(ch, k, e.target.checked)} aria-label={name + ' → ' + ch} />
              </label>
            ))}
          </div>
        ))}
      </div>
      <div className="hint-line">Пока у канала нет своего правила, он получает все включённые события. Снятая галочка выключает событие только для этого канала; ниже каждому каналу можно задать свои тихие часы и свои камеры.</div>

      {NM_CHANNELS.map(([ch, name]) => {
        const q = quietMode(ch);
        const camIds = (rule(ch).cameras) || [];
        return (
          <div className="nmx-ch" key={ch}>
            <h4>{name}</h4>
            <div className="seg">
              {[['common', 'Тихие часы как у всех'], ['own', 'Свои часы'], ['off', 'Не присылать']].map(([k, l]) =>
                <button key={k} type="button" className={q === k ? 'on' : ''} onClick={() => setQuietMode(ch, k)}>{l}</button>)}
            </div>
            {q === 'own' && <div className="row quiet-row">
              <Field group label="С"><TimeField hours title={name + ': тихие часы с'} value={Math.round((rule(ch).quiet || [[23, 7]])[0][0]) % 24} onChange={v => setQuietTime(ch, 0, v)} /></Field>
              <Field group label="До"><TimeField hours title={name + ': тихие часы до'} value={Math.round((rule(ch).quiet || [[23, 7]])[0][1]) % 24} onChange={v => setQuietTime(ch, 1, v)} /></Field>
            </div>}
            <label className="check"><input type="checkbox" checked={onlySome(ch)} onChange={e => e.target.checked ? setRule(ch, { cameras: cams.map(c => c.id) }) : clearKey(ch, 'cameras')} /> Только выбранные камеры</label>
            {onlySome(ch) && <div className="chips">{cams.map(c => (
              <button key={c.id} type="button" className={'chip' + (camIds.includes(c.id) ? ' on' : '')} onClick={() => toggleCam(ch, c.id)}>{c.name || c.id}</button>
            ))}</div>}
          </div>
        );
      })}
      <div className="actions">
        <button type="button" className="btn sm primary" disabled={!!busy} onClick={save}>{busy === 'save' ? 'Сохраняю…' : 'Сохранить правила'}</button>
      </div>
    </section>
  );
}
NotifyChannels.section = 'notify';
EXT.settings.push(NotifyChannels);
