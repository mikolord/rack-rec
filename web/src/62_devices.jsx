function TvPairing({ list }) {
  const options = list.filter(u => u.role === 'viewer');
  const [picked, setPicked] = useState(''), [grant, setGrant] = useState(null), [busy, setBusy] = useState(false);
  const [left, setLeft] = useState(0);
  const name = options.some(u => u.name === picked) ? picked : (options[0] || {}).name;
  useEffect(() => {
    if (!grant) return;
    const tick = () => {
      const t = Math.max(0, Math.ceil((grant.end - Date.now()) / 1000));
      setLeft(t);
      if (!t) setGrant(null);
    };
    tick(); const timer = setInterval(tick, 1000); return () => clearInterval(timer);
  }, [grant]);
  const issue = async () => {
    setBusy(true);
    try {
      const r = await apiConfirm('POST','tv/code',{ name },'Привязать телевизор');
      setGrant({ name, code: r.code, end: Date.now() + r.expiresIn * 1000 });
    } catch (e) { toast(e.message, true); } finally { setBusy(false); }
  };
  const cancel = async () => {
    try { await api('DELETE','tv/code'); setGrant(null); } catch (e) { toast(e.message, true); }
  };
  return <div className="vi-device" data-private="">
    <h3 className="sec">Android TV</h3>
    {!options.length ? <div className="hint-line">Создайте зрителя с доступом к нужным камерам для входа по коду.</div> :
      grant ? <div>
        <div className="hint-line">На телевизоре укажите адрес этого сервера и введите код для зрителя «{grant.name}». Он действует один раз.</div>
        <div className="vi-tv-code" aria-label="Одноразовый код">{grant.code.slice(0,4)} {grant.code.slice(4)}</div>
        <div className="kv"><span>Осталось {left} с</span><button className="btn sm" onClick={cancel}>Закрыть и отменить код</button></div>
      </div> : <>
        <div className="hint-line">Выберите зрителя. Код действует две минуты и заменяет предыдущий. Выданный доступ можно отозвать сменой пароля зрителя.</div>
        <Select value={name} onChange={setPicked} title="Зритель для Android TV" options={options.map(u => ({ value: u.name, label: u.name }))} />
        <div className="actions"><button className="btn sm primary" disabled={busy} onClick={issue}>Получить код для ТВ</button></div>
      </>}
  </div>;
}

function VioraRemote() {
  const [form,setForm] = useState(null), [busy,setBusy] = useState(false), [error,setError] = useState('');
  useEffect(() => { api('GET','connections').then(setForm).catch(e => setError(e.message)); }, []);
  const submit = async test => {
    setBusy(true); setError('');
    try {
      const r = await apiConfirm(test ? 'POST' : 'PUT',test ? 'connections/test' : 'connections',form);
      if (test) { if (!r.ok) setError(r.message); else toast(r.message); }
      else { setForm(r); toast('Подключения сохранены'); }
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  if (!form) return <div className="hint-line">{error || 'Загружаю подключения…'}</div>;
  return <section className="panel">
    <h3 className="sec">Внешний доступ</h3>
    <Field label="Внешний адрес Viora" hint="Необязательно. Укажите уже работающий HTTPS-адрес для приглашений и ссылок из настроек. Сама Viora не открывает порты.">
      <input type="url" aria-label="Внешний адрес Viora" autoCapitalize="off" placeholder="https://video.example.org" value={form.publicUrl} onChange={e => setForm({...form,publicUrl:e.target.value})} />
    </Field>
    <h3 className="sec" style={{marginTop:20}}>Rack Live</h3>
    <div className="hint-line">Передаёт раз в минуту состояние сервера, имена камер, доступность, запись и свободное место. Видео, адреса камер и пароли не отправляются.</div>
    <label className="check"><input type="checkbox" checked={form.enabled} onChange={e => setForm({...form,enabled:e.target.checked})} /> Отправлять сводку</label>
    <Field label="Сервер Rack Live"><input autoComplete="off" autoCapitalize="off" inputMode="url" placeholder="https://rack.example.org" value={form.url} onChange={e => setForm({...form,url:e.target.value,hasToken:false,token:''})} /></Field>
    <Field label="Токен агента"><input type="password" autoComplete="new-password" value={form.token || ''} placeholder={form.hasToken ? 'Сохранён' : 'Токен из Rack Live'} onChange={e => setForm({...form,token:e.target.value})} /></Field>
    {error && <div role="alert" className="note bad">{error}</div>}
    <div className="actions"><button className="btn sm primary" disabled={busy} onClick={() => submit(false)}>Сохранить подключения</button>
    <button className="btn sm" disabled={busy || !form.url || !(form.hasToken || form.token)} onClick={() => submit(true)}>Отправить тест</button></div>
  </section>;
}
extCss('vi-devices','.vi-device{margin:20px 0 25px;padding:16px;border:1px solid #80808045;border-radius:16px}.vi-tv-code{font-variant-numeric:tabular-nums;font-weight:650;font-size:clamp(23px,6vw,32px);letter-spacing:.08em;text-align:center;padding:15px 0}.vi-device .kv button{white-space:normal}');
