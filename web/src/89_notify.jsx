// Каналы уведомлений: почта и webhook + журнал доставок (Surveillance Station: Notification, Notification.Webhook).
// Секция «Уведомления» в Настройках.
function NotifyChannels() {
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
  return (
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
          <input type="password" value={em.password} onChange={e => setEm({ ...em, password: e.target.value })} placeholder={data.email && data.email.hasPassword ? 'сохранён — не менять' : '••••'} autoComplete="new-password" />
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
      <Field label="Заголовки" hint={'Строки вида «имя: значение», по одной на строку. Пустое поле оставит сохранённые заголовки. Сохранено: ' + ((data.webhook && data.webhook.headers || []).join(', ') || 'нет')}>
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
  );
}
NotifyChannels.section = 'notify';
EXT.settings.push(NotifyChannels);
