// Saved camera logins: shown by name only (the password never comes to the browser); added here or remembered when a camera is connected.
function SavedCreds() {
  const [list, setList] = useState(null);
  const [f, setF] = useState({ user: 'admin', password: '', label: '' });
  const [sure, setSure] = useState('');
  useEffect(() => { api('GET', 'creds').then(r => setList(r.creds)).catch(() => setList([])); }, []);
  const add = async () => {
    try { const r = await api('POST', 'creds', f); setList(r.creds); setF({ user: 'admin', password: '', label: '' }); toast('Пароль сохранён'); }
    catch (e) { toast(e.message, true); }
  };
  const del = async id => {
    if (sure !== id) { setSure(id); setTimeout(() => setSure(''), 4000); return; }
    const r = await api('DELETE', 'creds/' + id).catch(e => { toast(e.message, true); return null; });
    if (r) setList(r.creds);
  };
  return (
    <section className="panel">
      <h3 className="sec">Пароли камер <span>{list ? list.length : ''}</span></h3>
      <div className="hint-line" style={{ paddingTop: 0 }}>Rack Rec подставляет их сам при подключении камер: сначала тот, что подошёл к большему числу камер. Пароли хранятся только на сервере и сюда не показываются.</div>
      {list && list.map(c => (
        <div key={c.id} className="kv">
          <span><b style={{ color: 'var(--text)' }}>{c.user}</b>{c.label ? ' · ' + c.label : ''}{c.used ? ` · камер: ${c.used}` : ''}</span>
          <button className={'btn sm' + (sure === c.id ? ' danger' : '')} onClick={() => del(c.id)}>{sure === c.id ? 'Точно удалить' : 'Удалить'}</button>
        </div>))}
      <div className="row" style={{ marginTop: 12 }}>
        <Field label="Логин"><input value={f.user} onChange={e => setF({ ...f, user: e.target.value })} autoCapitalize="off" autoComplete="off" /></Field>
        <Field label="Пароль"><input type="password" value={f.password} onChange={e => setF({ ...f, password: e.target.value })} autoComplete="new-password" /></Field>
        <Field label="Подпись (необязательно)"><input value={f.label} onChange={e => setF({ ...f, label: e.target.value })} placeholder="двор, улица…" /></Field>
      </div>
      <div className="actions"><button className="btn sm primary" disabled={!f.user} onClick={add}>Сохранить пароль</button></div>
    </section>
  );
}

function SystemPanel({ s }) {
  const [d, setD] = useState(null);
  const load = useCallback(() => api('GET', 'system').then(setD).catch(() => {}), []);
  useEffect(() => { load(); const t = setInterval(() => { if (!document.hidden) load(); }, 30000); return () => clearInterval(t); }, [load]);
  const h = (d && d.health) || {}, fc = (d && d.forecast) || {}, use = (d && d.usage) || {};
  const name = id => ((s.cameras || []).find(c => c.id === id) || {}).name || id;
  const pct = (a, b) => b ? Math.round(100 * a / b) : 0;
  return (
    <section className="panel">
      <h3 className="sec">Состояние регистратора</h3>
      {d && d.problems && d.problems.length > 0 && <div className="list" style={{ marginBottom: 12 }}>{d.problems.map((p, i) =>
        <div key={i} className={'note ' + (p.level === 'bad' ? 'bad' : '')}><b>{p.cam ? name(p.cam) + ': ' : ''}{p.text}</b><div style={{ marginTop: 4 }}>{p.fix}</div></div>)}</div>}
      {d && (!d.problems || !d.problems.length) && <div className="note good" style={{ marginBottom: 12 }}>Всё в порядке.</div>}
      {fc.text && <div className="kv"><span>Архив</span><b style={{ textAlign: 'right' }}>{fc.text}</b></div>}
      {h.cpu != null && <div className="kv"><span>Процессор</span><b>{Math.round(h.cpu)} %{h.load ? ` · нагрузка ${h.load.map(x => x.toFixed(1)).join(' / ')}` : ''}</b></div>}
      {h.mem && h.mem.total ? <div className="kv"><span>Память</span><b>занято {pct(h.mem.total - h.mem.avail, h.mem.total)} % из {fmtBytes(h.mem.total)}</b></div> : null}
      {h.disk && h.disk.total ? <div className="kv"><span>Диск записей</span><b>свободно {fmtBytes(h.disk.free)} из {fmtBytes(h.disk.total)}</b></div> : null}
      {h.temp != null && <div className="kv"><span>Температура</span><b>{Math.round(h.temp)} °C</b></div>}
      {h.ffmpeg != null && <div className="kv"><span>Процессов ffmpeg</span><b>{h.ffmpeg}</b></div>}
      {use.cams && Object.keys(use.cams).length > 0 && <>
        <div className="mono" style={{ margin: '12px 0 4px' }}>Архив по камерам · всего {fmtBytes(use.total)}</div>
        {Object.entries(use.cams).map(([id, c]) => <div key={id} className="kv"><span>{name(id)}</span><b>{fmtBytes(c.bytes)} · {c.days} дн{c.bitrate ? ` · ${(c.bitrate / 1e6).toFixed(1)} Мбит/с` : ''}</b></div>)}
      </>}
      {(h.warnings || []).map((w, i) => <div key={i} className="note">{w}</div>)}
    </section>
  );
}

function TelegramSettings({ s }) {
  const st = s.settings || {};
  const tg = st.telegram || {}, nt = st.notify || {};
  const [f, setF] = useState({ token: '', chats: (tg.chats || []).join(', '), enabled: !!tg.enabled });
  const [n, setN] = useState({ motion: nt.motion !== false, offline: nt.offline !== false, quiet: (nt.quiet || [])[0] || null });
  const [busy, setBusy] = useState('');
  const body = () => ({ telegram: { ...f, chats: f.chats }, notify: { motion: n.motion, offline: n.offline, quiet: n.quiet ? [n.quiet] : [] } });
  const save = async () => {
    setBusy('save');
    const r = await api('PUT', 'settings', body()).catch(e => ({ ok: false, error: e.message }));
    r.ok ? (toast('Сохранено'), setF({ ...f, token: '' })) : toast(r.error, true);
    setBusy('');
  };
  const test = async () => {
    setBusy('test');
    const r = await api('POST', 'telegram/test', { token: f.token, chats: f.chats }).catch(e => ({ ok: false, error: e.message }));
    r.ok ? toast(r.text) : toast(r.error || r.text, true);
    setBusy('');
  };
  return (
    <section className="panel">
      <h3 className="sec">Уведомления в Telegram</h3>
      <label className="check"><input type="checkbox" checked={f.enabled} onChange={e => setF({ ...f, enabled: e.target.checked })} /> Присылать уведомления</label>
      <div className="row">
        <Field label="Токен бота" hint="Создай бота у @BotFather и вставь его токен. Сохранённый токен сюда не показывается.">
          <input type="password" value={f.token} onChange={e => setF({ ...f, token: e.target.value })} placeholder={tg.hasToken ? 'сохранён — не менять' : '123456789:AAE…'} autoComplete="off" />
        </Field>
        <Field label="ID чата" hint="Напиши своему боту /start, ID покажет @userinfobot. Можно несколько через запятую.">
          <input value={f.chats} onChange={e => setF({ ...f, chats: e.target.value })} placeholder="123456789" inputMode="numeric" />
        </Field>
      </div>
      <label className="check"><input type="checkbox" checked={n.motion} onChange={e => setN({ ...n, motion: e.target.checked })} /> Движение (со снимком, не чаще раза в минуту на камеру)</label>
      <label className="check"><input type="checkbox" checked={n.offline} onChange={e => setN({ ...n, offline: e.target.checked })} /> Камера пропала со связи</label>
      <label className="check"><input type="checkbox" checked={!!n.quiet} onChange={e => setN({ ...n, quiet: e.target.checked ? [23, 7] : null })} /> Тихие часы{n.quiet ? '' : ' (ночью не беспокоить)'}</label>
      {n.quiet && <div className="row" style={{ maxWidth: 320 }}>
        <Field label="С, час"><input type="number" min="0" max="24" value={n.quiet[0]} onChange={e => setN({ ...n, quiet: [+e.target.value, n.quiet[1]] })} /></Field>
        <Field label="До, час"><input type="number" min="0" max="24" value={n.quiet[1]} onChange={e => setN({ ...n, quiet: [n.quiet[0], +e.target.value] })} /></Field>
      </div>}
      <div className="actions">
        <button className="btn sm" disabled={!!busy} onClick={test}>{busy === 'test' ? 'Проверяю…' : 'Проверить'}</button>
        <button className="btn sm primary" disabled={!!busy} onClick={save}>Сохранить</button>
      </div>
    </section>
  );
}

function ArchiveSettings({ s }) {
  const st = s.settings || {};
  const [keep, setKeep] = useState(st.keepDays || 14);
  const [free, setFree] = useState(st.minFreePct || 10);
  const save = async () => {
    const r = await api('PUT', 'settings', { keepDays: +keep, minFreePct: +free }).catch(e => ({ ok: false, error: e.message }));
    r.ok ? toast('Сохранено') : toast(r.error, true);
  };
  return (
    <section className="panel">
      <h3 className="sec">Архив</h3>
      <div className="row">
        <Field label="Хранить записи, дней" hint="Старше — удаляются сами."><input type="number" min="1" max="365" value={keep} onChange={e => setKeep(e.target.value)} /></Field>
        <Field label="Оставлять свободным, %" hint="Если места меньше — сначала удаляются самые старые дни."><input type="number" min="3" max="50" value={free} onChange={e => setFree(e.target.value)} /></Field>
      </div>
      {s.disk && <div className="kv"><span>Диск для записей</span><b>свободно {fmtBytes(s.disk.free)} из {fmtBytes(s.disk.total)}</b></div>}
      <div className="actions"><button className="btn sm primary" onClick={save}>Сохранить</button></div>
    </section>
  );
}

function SettingsTab({ s, mode, setMode, onLogout }) {
  const [old, setOld] = useState('');
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [busy, setBusy] = useState(false);
  const change = async () => {
    if (pw !== pw2) { toast('Пароли не совпадают', true); return; }
    setBusy(true);
    try { await api('POST', 'password', { old, password: pw }); toast('Пароль сменён'); setOld(''); setPw(''); setPw2(''); }
    catch (e) { toast(e.message, true); }
    setBusy(false);
  };
  const up = s.uptime || 0;
  return (
    <div className="settings">
      <div className="page-head"><h2>Настройки</h2></div>
      <section className="panel">
        <h3 className="sec">Оформление</h3>
        <div className="seg">{[['auto', 'Как в системе'], ['dark', 'Тёмная'], ['light', 'Светлая']].map(([k, l]) =>
          <button key={k} className={mode === k ? 'on' : ''} onClick={() => setMode(k)}>{l}</button>)}</div>
      </section>
      <SystemPanel s={s} />
      <TelegramSettings s={s} />
      <ArchiveSettings s={s} />
      <SavedCreds />
      <section className="panel">
        <h3 className="sec">Пароль администратора</h3>
        <Field label="Текущий пароль"><input type="password" value={old} onChange={e => setOld(e.target.value)} autoComplete="current-password" /></Field>
        <div className="row">
          <Field label="Новый пароль" hint="Не короче 8 знаков"><input type="password" value={pw} onChange={e => setPw(e.target.value)} autoComplete="new-password" /></Field>
          <Field label="Ещё раз"><input type="password" value={pw2} onChange={e => setPw2(e.target.value)} autoComplete="new-password" /></Field>
        </div>
        <div className="actions"><button className="btn primary" disabled={busy || !old || !pw} onClick={change}>Сменить пароль</button></div>
      </section>
      <section className="panel">
        <h3 className="sec">О регистраторе</h3>
        <div className="kv"><span>Версия</span><b>{s.version}</b></div>
        <div className="kv"><span>ffmpeg</span><b>{s.ffmpeg && s.ffmpeg.ok ? s.ffmpeg.version : 'не найден'}</b></div>
        {s.disk && <div className="kv"><span>Диск для записей</span><b>свободно {fmtBytes(s.disk.free)} из {fmtBytes(s.disk.total)}</b></div>}
        <div className="kv"><span>Работает</span><b>{up < 3600 ? Math.round(up / 60) + ' мин' : up < 86400 ? Math.round(up / 3600) + ' ч' : Math.round(up / 86400) + ' дн'}</b></div>
        <div className="kv"><span>Камер</span><b>{(s.cameras || []).length}</b></div>
      </section>
      <div className="actions" style={{ justifyContent: 'flex-start' }}><button className="btn danger" onClick={onLogout}><Icon n="logout" /> Выйти</button></div>
    </div>
  );
}
