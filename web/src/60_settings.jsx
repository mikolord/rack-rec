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
      <h3 className="sec">Сохранённые логины камер <span>{list ? list.length : ''}</span></h3>
      <div className="hint-line" style={{ paddingTop: 0 }}>Viora использует их при поиске камер. Пароли остаются на сервере. Вход для каждого регистратора меняется в разделе «Регистраторы».</div>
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

// Второй пароль для опасных действий: удаление камеры, удаление пользователя, восстановление из копии.
function DualAuthPanel({ s }) {
  const saved = !!(s.settings || {}).dualAuth;
  const [v, setV] = useState(saved);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setV(saved); }, [saved]);
  const save = async val => {
    setBusy(true);
    try { await api('PUT', 'settings', { dualAuth: val }); s.settings.dualAuth = val; toast(val ? 'Подтверждение включено' : 'Подтверждение выключено'); }
    catch (e) { setV(saved); toast(e.message, true); }
    setBusy(false);
  };
  return <section className="panel">
    <h3 className="sec">Подтверждение действий</h3>
    <label className="check"><input type="checkbox" checked={v} disabled={busy} onChange={e => { setV(e.target.checked); save(e.target.checked); }} /> Повторно запрашивать пароль Viora</label>
    <div className="hint-line" style={{ paddingTop: 0 }}>Удаление камеры, удаление пользователя и восстановление из резервной копии спросят пароль повторно, даже если ты уже вошёл.</div>
  </section>;
}

// A second factor is configured by the signed-in user and shown only once.
function MfaPanel() {
  const [status, setStatus] = useState(null);
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [setup, setSetup] = useState(null);
  const [codes, setCodes] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = () => api('GET', 'mfa').then(setStatus).catch(e => toast(e.message, true));
  useEffect(() => { load(); }, []);
  const run = async (path, body) => {
    setBusy(true);
    try { return await api('POST', path, body); }
    catch (e) { toast(e.message, true); return null; }
    finally { setBusy(false); }
  };
  const start = async () => { const r = await run('mfa/start', { password }); if (r) { setSetup(r); setCode(''); } };
  const confirm = async () => { const r = await run('mfa/confirm', { code }); if (r) { setCodes(r.recovery); setSetup(null); setPassword(''); setCode(''); load(); } };
  const disable = async () => { const r = await run('mfa/disable', { password, code }); if (r) { setPassword(''); setCode(''); setCodes(null); load(); toast('Защита выключена'); } };
  return <section className="panel" data-private="">
    <h3 className="sec">Двухфакторная защита</h3>
    <div className="hint-line">Второй фактор защищает вход по паролю и через привязанные сервисы. На случай потери телефона сохрани запасные коды отдельно.</div>
    {!status ? <Spinner /> : <>
      <div className="kv"><span>Защита</span><b>{status.enabled ? 'Включена · запасных кодов: ' + status.remaining : 'Выключена'}</b></div>
      {codes && <div className="note good"><b>Сохрани эти одноразовые коды в надёжном месте. Повторно их показать нельзя.</b><div className="mono" style={{ whiteSpace: 'pre-wrap', marginTop: 8 }}>{codes.join('\n')}</div></div>}
      {!setup && <Field label="Текущий пароль"><input type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} /></Field>}
      {!status.enabled && !setup && <button className="btn sm primary" disabled={busy || !password} onClick={start}>Подключить приложение</button>}
      {setup && <>
        <div className="note">Добавь ключ в приложение для кодов (например, Яндекс Ключ или Google Authenticator):<div className="mono" style={{ overflowWrap: 'anywhere', marginTop: 8 }}>{setup.secret}</div></div>
        <a className="btn sm" href={setup.uri}>Открыть приложение с кодами</a>
      </>}
      {(setup || status.enabled) && <Field label={setup ? 'Код из приложения' : 'Код или запасной код'}><input value={code} onChange={e => setCode(e.target.value)} autoComplete="one-time-code" autoCapitalize="off" /></Field>}
      {setup && <div className="actions"><button className="btn sm" onClick={() => setSetup(null)}>Отмена</button><button className="btn sm primary" disabled={busy || !code} onClick={confirm}>Включить</button></div>}
      {status.enabled && <button className="btn sm" disabled={busy || !password || !code} onClick={disable}>Выключить защиту</button>}
    </>}
  </section>;
}

// Права по камерам: три действия на каждую камеру — смотреть, архив, управлять.
// «Управлять» включает остальные; звёздочка — умолчание для всех камер (и будущих).
const RIGHT_TXT = { view: 'Смотреть', archive: 'Архив', manage: 'Управлять' };
const RIGHT_ORDER = ['view', 'archive', 'manage'];
function permsList(perms) {
  const out = {};
  Object.keys(perms || {}).forEach(cid => {
    const set = new Set(perms[cid] || []);
    if (set.has('manage')) { set.add('view'); set.add('archive'); }
    if (set.has('archive')) set.add('view');
    out[cid] = RIGHT_ORDER.filter(r => set.has(r));
  });
  return out;
}
function PermsEditor({ cams, value, onChange }) {
  const perms = permsList(value);
  const star = perms['*'] || [];
  const toggle = (cid, right) => {
    const next = { ...perms };
    const cur = new Set(next[cid] || star);
    const on = cur.has(right);
    if (on) cur.delete(right);
    else { cur.add(right); if (right === 'archive') cur.add('view'); if (right === 'manage') { cur.add('archive'); cur.add('view'); } }
    if (right === 'view' && on) { cur.delete('archive'); cur.delete('manage'); }
    if (right === 'archive' && on) cur.delete('manage');
    next[cid] = RIGHT_ORDER.filter(r => cur.has(r));
    if (cid !== '*' && next[cid].join() === star.join()) delete next[cid];
    onChange(next);
  };
  const row = (cid, label, sub) => {
    const cur = perms[cid] || star;
    const custom = cid !== '*' && Object.prototype.hasOwnProperty.call(perms, cid);
    return <div className="perm-row" key={cid}>
      <span className="perm-lbl">{label}{sub ? <small>{sub}</small> : null}
        {custom && <button className="btn sm" type="button" onClick={() => {
          const next = { ...perms };
          delete next[cid];
          onChange(next);
        }}>Как у всех</button>}
      </span>
      <span className="perm-chips">{RIGHT_ORDER.map(r =>
        <button key={r} type="button" aria-pressed={cur.includes(r)} className={'chip' + (cur.includes(r) ? ' on' : '')} onClick={() => toggle(cid, r)}>{RIGHT_TXT[r]}</button>)}</span>
    </div>;
  };
  return <div className="perms">
    <div className="hint-line" style={{ paddingTop: 0 }}>«Смотреть» — живое видео и события. «Архив» — записи. «Управлять» — поворот, свет, снимки и закладки (включает остальные).</div>
    <div className="perm-list" role="group" aria-label="Права по камерам">
      {row('*', 'Все камеры', 'включая будущие')}
      {cams.map(c => row(c.id, c.name, c.online === false ? 'нет связи' : ''))}
    </div>
  </div>;
}

function UsersPanel({ s }) {
  const [list, setList] = useState(null);
  const [f, setF] = useState({ name: '', password: '', role: 'viewer', perms: { '*': ['view', 'archive'] } });
  const [edit, setEdit] = useState(null);
  const cams = s.cameras || [];
  const load = () => api('GET', 'users').then(r => setList(r.users)).catch(() => setList([]));
  useEffect(() => { load(); }, []);
  const add = async () => {
    const r = await api('POST', 'users', { name: f.name, password: f.password, role: f.role, perms: f.role === 'viewer' ? f.perms : undefined }).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) { toast(r.error, true); return; }
    toast('Пользователь добавлен'); setF({ name: '', password: '', role: 'viewer', perms: { '*': ['view', 'archive'] } }); load();
  };
  const put = async (name, body) => {
    const r = await api('PUT', 'users/' + encodeURIComponent(name), body).catch(e => ({ ok: false, error: e.message }));
    r.ok ? (toast('Сохранено'), load()) : toast(r.error, true);
  };
  const del = async name => {
    if (edit !== 'del:' + name) { setEdit('del:' + name); setTimeout(() => setEdit(null), 4000); return; }
    const r = await apiConfirm('DELETE', 'users/' + encodeURIComponent(name)).catch(e => ({ ok: false, error: e.message }));
    r.ok ? load() : toast(r.error, true);
  };
  const rightsText = u => {
    const perms = permsList(u.perms);
    if (u.perms && !Object.values(perms).some(rights => rights.length)) return 'нет доступа к камерам';
    const names = Object.keys(perms).filter(cid => perms[cid].length || (cid !== '*' && perms['*']?.length)).map(cid => {
      const cam = cams.find(c => c.id === cid);
      const t = perms[cid].map(r => RIGHT_TXT[r]).join('+') || 'нет доступа';
      return cid === '*' ? 'все: ' + t : (cam ? cam.name : cid) + ': ' + t;
    });
    if (names.length) return names.join(', ');
    return u.cams == null ? 'все камеры · смотреть и архив' : (u.cams.map(id => (cams.find(c => c.id === id) || {}).name).filter(Boolean).join(', ') || 'нет камер') + ' · смотреть и архив';
  };
  return (
    <section className="panel">
      <h3 className="sec">Пользователи <span>{list ? list.length : ''}</span></h3>
      <div className="hint-line" style={{ paddingTop: 0 }}>Администратор управляет всем. Зритель смотрит те камеры, к которым даны права, — и не может ничего менять в регистраторе.</div>
      {list && list.map(u => <div key={u.name} className="user-row">
        <div className="cam-info"><b>{u.name}{s.user && s.user.name === u.name ? ' (это ты)' : ''}</b>
          <div className="mono">{u.role === 'admin' ? 'администратор' : 'зритель · ' + rightsText(u)}</div></div>
        <div className="row" style={{ flex: 'none', gap: 6 }}>
          <button className="btn sm" onClick={() => setEdit(edit === u.name ? null : u.name)}>Изменить</button>
          {!(s.user && s.user.name === u.name) && <button className={'btn sm' + (edit === 'del:' + u.name ? ' danger' : '')} onClick={() => del(u.name)}>{edit === 'del:' + u.name ? 'Точно удалить' : 'Удалить'}</button>}
        </div>
        {edit === u.name && <UserEdit u={u} cams={cams} onSave={b => { put(u.name, b); setEdit(null); }} />}
      </div>)}
      {list && <TvPairing list={list} />}
      <div className="mono" style={{ margin: '14px 0 8px' }}>Новый пользователь</div>
      <div className="row">
        <Field label="Имя"><input value={f.name} onChange={e => setF({ ...f, name: e.target.value })} autoCapitalize="off" autoComplete="off" placeholder="mama" /></Field>
        <Field label="Пароль" hint="Не короче 8 знаков"><input type="password" value={f.password} onChange={e => setF({ ...f, password: e.target.value })} autoComplete="new-password" /></Field>
      </div>
      <div className="seg" style={{ marginBottom: 10 }}>{[['viewer', 'Зритель'], ['admin', 'Администратор']].map(([k, l]) => <button key={k} type="button" className={f.role === k ? 'on' : ''} onClick={() => setF({ ...f, role: k })}>{l}</button>)}</div>
      {f.role === 'viewer' && <Field group label="Права по камерам"><PermsEditor cams={cams} value={f.perms} onChange={p => setF({ ...f, perms: p })} /></Field>}
      <div className="actions"><button className="btn sm primary" disabled={!f.name || !f.password} onClick={add}>Добавить</button></div>
    </section>
  );
}

function UserEdit({ u, cams, onSave }) {
  const [role, setRole] = useState(u.role);
  const [perms, setPerms] = useState(() => {
    if (u.perms) return u.perms;
    if (Array.isArray(u.cams)) return Object.fromEntries(u.cams.map(id => [id, ['view', 'archive']]));
    return { '*': ['view', 'archive'] };
  });
  const [pw, setPw] = useState('');
  return (
    <div className="user-edit">
      <div className="seg" style={{ marginBottom: 10 }}>{[['viewer', 'Зритель'], ['admin', 'Администратор']].map(([k, l]) => <button key={k} type="button" className={role === k ? 'on' : ''} onClick={() => setRole(k)}>{l}</button>)}</div>
      {role === 'viewer' && <Field group label="Права по камерам"><PermsEditor cams={cams} value={perms} onChange={setPerms} /></Field>}
      <Field label="Новый пароль" hint="Пусто — не менять. После смены пользователь выйдет на всех устройствах."><input type="password" value={pw} onChange={e => setPw(e.target.value)} autoComplete="new-password" /></Field>
      <div className="actions"><button className="btn sm primary" onClick={() => onSave({ role, perms: role === 'viewer' ? perms : undefined, ...(pw ? { password: pw } : {}) })}>Сохранить</button></div>
    </div>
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
      <h3 className="sec">Состояние сервера</h3>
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
  const [n, setN] = useState({ motion: nt.motion !== false, offline: nt.offline !== false, system: nt.system !== false, object: nt.object !== false, quiet: (nt.quiet || [])[0] || null });
  const [busy, setBusy] = useState('');
  const body = () => ({ telegram: { ...f, chats: f.chats }, notify: { motion: n.motion, offline: n.offline, system: n.system, object: n.object, quiet: n.quiet ? [n.quiet] : [] } });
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
      <div className="hint-line">Это общие настройки для всех каналов: движение, пропала камера, объекты, проблемы регистратора. Своё каждому каналу — в разделе «Кому что отправлять» ниже.</div>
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
      <label className="check"><input type="checkbox" checked={n.object} onChange={e => setN({ ...n, object: e.target.checked })} /> Человек, машина, животное (если сама камера их различает, со снимком)</label>
      <label className="check"><input type="checkbox" checked={n.system} onChange={e => setN({ ...n, system: e.target.checked })} /> Проблемы самого регистратора (кончается место, запись встала, перезапуск после сбоя питания)</label>
      <label className="check"><input type="checkbox" checked={!!n.quiet} onChange={e => setN({ ...n, quiet: e.target.checked ? [23, 7] : null })} /> Тихие часы{n.quiet ? '' : ' (ночью не беспокоить)'}</label>
      {n.quiet && <div className="row quiet-row">
        <Field group label="С"><TimeField hours title="Тихие часы: с" value={n.quiet[0] % 24} onChange={v => setN({ ...n, quiet: [v, n.quiet[1]] })} /></Field>
        <Field group label="До"><TimeField hours title="Тихие часы: до" value={n.quiet[1] % 24} onChange={v => setN({ ...n, quiet: [n.quiet[0], v] })} /></Field>
      </div>}
      <div className="actions">
        <button className="btn sm" disabled={!!busy} onClick={test}>{busy === 'test' ? 'Проверяю…' : 'Проверить'}</button>
        <button className="btn sm primary" disabled={!!busy} onClick={save}>Сохранить</button>
      </div>
    </section>
  );
}

function dayWord(n) { n = Math.abs(+n) % 100; const k = n % 10; return n > 10 && n < 20 ? 'дней' : k === 1 ? 'день' : k > 1 && k < 5 ? 'дня' : 'дней'; }

function ArchiveSettings({ s }) {
  const st = s.settings || {};
  const [keep, setKeep] = useState(st.keepDays || 14);
  const [free, setFree] = useState(st.minFreePct || 10);
  const [days, setDays] = useState(st.eventDays || 30);
  const save = async () => {
    const r = await api('PUT', 'settings', { keepDays: +keep, minFreePct: +free, eventDays: +days }).catch(e => ({ ok: false, error: e.message }));
    r.ok ? toast('Сохранено') : toast(r.error, true);
  };
  return (
    <section className="panel">
      <h3 className="sec">Архив</h3>
      <div className="row">
        <Field group label="Хранить записи" hint="Старше — удаляются сами."><Stepper label="Хранить записи" unit={dayWord(keep)} min={1} max={365} value={+keep} onChange={setKeep} /></Field>
        <Field group label="Оставлять свободным" hint="Если места меньше — сначала удаляются самые старые дни."><Stepper label="Оставлять свободным" unit="%" min={3} max={50} value={+free} onChange={setFree} /></Field>
      </div>
      <p className="vp-hint">События и снимки аналитики хранятся вместе с видео своей камеры. Когда Viora удалит последний связанный фрагмент, она уберёт и событие.</p>
      <Field group label="События без записи" hint="Для событий без локального видео и системных сообщений."><Stepper label="События без записи" unit={dayWord(days)} min={1} max={365} value={+days} onChange={setDays} /></Field>
      {s.disk && <div className="kv"><span>Диск для записей</span><b>свободно {fmtBytes(s.disk.free)} из {fmtBytes(s.disk.total)}</b></div>}
      <div className="actions"><button className="btn sm primary" onClick={save}>Сохранить</button></div>
    </section>
  );
}

function NetworkSettings({ s }) {
  const st = s.settings || {};
  const [nets, setNets] = useState((st.searchNets || []).join(', '));
  const save = async () => {
    const r = await api('PUT', 'settings', { searchNets: nets.split(/[,\s]+/).filter(Boolean) }).catch(e => ({ ok: false, error: e.message }));
    r.ok ? toast('Сохранено') : toast(r.error, true);
  };
  return (
    <section className="panel">
      <h3 className="sec">Сеть</h3>
      <div className="kv"><span>Адрес регистратора</span><b>{location.host}</b></div>
      <Field label="Дополнительные сети для поиска камер" hint="Свои сети регистратор ищет сам. Сюда впиши другие, например камеры в отдельной VLAN: 192.168.7.0/24, через запятую.">
        <input value={nets} onChange={e => setNets(e.target.value)} placeholder="192.168.7.0/24" autoCapitalize="off" />
      </Field>
      <div className="actions"><button className="btn sm primary" onClick={save}>Сохранить</button></div>
    </section>
  );
}

function SharePanel({ s }) {
  const [list, setList] = useState(null);
  const load = () => api('GET', 'shares').then(r => setList(r.shares)).catch(() => setList([]));
  useEffect(() => { load(); }, []);
  const name = id => ((s.cameras || []).find(c => c.id === id) || {}).name || id;
  const copy = async u => {
    const url = ((s.settings || {}).publicUrl || location.origin) + u;
    try { await navigator.clipboard.writeText(url); toast('Ссылка скопирована'); } catch (e) { askText('Ссылка на отрезок', url, { readOnly: true, hint: 'Браузер не дал скопировать сам: нажми «Скопировать».' }); }
  };
  const revoke = async id => { await api('DELETE', 'shares/' + id).catch(e => toast(e.message, true)); load(); };
  const left = t => { const h = Math.round((t - Date.now() / 1000) / 3600); return h < 1 ? 'меньше часа' : h < 48 ? h + ' ч' : Math.round(h / 24) + ' дн'; };
  return (
    <section className="panel">
      <h3 className="sec">Ссылки на отрезки <span>{list ? list.length : ''}</span></h3>
      <div className="hint-line" style={{ paddingTop: 0 }}>Ссылку на кусок записи делают в «Архиве» (кнопка «Ссылка»). Открыть её можно без входа, пока она не истекла или не отозвана.</div>
      {list && !list.length && <div className="hint-line">Активных ссылок нет.</div>}
      {list && list.map(r => (
        <div key={r.id} className="kv">
          <span><b style={{ color: 'var(--text)' }}>{name(r.cam)}</b>{r.note ? ' · ' + r.note : ''} · осталось {left(r.expires)}</span>
          <span className="row" style={{ flex: 'none', gap: 6 }}>
            <button className="btn sm" onClick={() => copy(r.url)}>Копировать</button>
            <button className="btn sm danger" onClick={() => revoke(r.id)}>Отозвать</button>
          </span>
        </div>))}
    </section>
  );
}

function UpdatePanel({ s }) {
  const [data, setData] = useState(null), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const load = useCallback(() => api('GET', 'update').then(setData).catch(() => {}), []);
  useEffect(() => { load(); const timer = setInterval(() => { if (!document.hidden) load(); }, 3000); return () => clearInterval(timer); }, [load]);
  const run = async (path, body, confirm) => {
    setBusy(true); setError('');
    try { await (confirm ? apiConfirm('POST', path, body, 'Пароль администратора') : api('POST', path, body)); await load(); }
    catch (e) { setError(e.message); }
    setBusy(false);
  };
  const latest = (data && data.latest) || {}, job = (data && data.job) || {}, state = (data && data.state) || {};
  return <section className="panel">
    <h3 className="sec">Обновление Viora</h3>
    <div className="hint-line">Браузер и PWA получают интерфейс от этого сервера. Для телевизора установите подписанный APK.</div>
    <div className="actions"><a className="btn sm" href="https://github.com/mikolord/rack-rec/releases/latest/download/viora-tv.apk" rel="noopener noreferrer">Скачать для Android TV</a></div>
    <div className="kv"><span>Установленная версия</span><b>{s.version}</b></div>
    <div className="hint-line">Новые версии доступны на GitHub. Записи и настройки сохраняются.</div>
    {data && <>
      <label className="check"><input type="checkbox" checked={!!data.autoCheck} disabled={busy || job.running} onChange={async e => {
        setBusy(true);
        try { await api('PUT', 'update/preferences', {enabled: e.target.checked}); await load(); }
        catch (err) { setError(err.message); } finally { setBusy(false); }
      }} /> Проверять GitHub раз в сутки</label>
      <div className="hint-line">Установку запускает администратор. {data.checkedAt ? 'Последняя проверка ' + new Date(data.checkedAt*1000).toLocaleString('ru-RU') : ''}</div>
      {data.checkError && <div className="note bad">{data.checkError}</div>}
      {latest.tag && <a className="btn sm" href={'https://github.com/mikolord/rack-rec/releases/tag/' + latest.tag} target="_blank" rel="noopener noreferrer">Что нового</a>}
      <div className="kv"><span>GitHub</span><b>{latest.version ? 'версия ' + latest.version : 'готов к проверке'}</b></div>
      {latest.version && !latest.newer && <div className="hint-line">Установлена актуальная версия.</div>}
      <div className="actions">
        <button className="btn sm" disabled={busy || job.running} onClick={() => run('update/check', {})}>Проверить</button>
        {data.canApply && latest.newer && <button className="btn sm primary" disabled={busy || job.running} onClick={() => run('update/apply', {}, true)}>Обновить до {latest.version}</button>}
        {data.canApply && state.active && <button className="btn sm" disabled={busy || job.running} onClick={() => run('update/rollback', {}, true)}>Откатить</button>}
      </div>
      {!data.canApply && <div className="hint-line">Установка доступна в Docker.</div>}
    </>}
    {(job.running || job.stage) && <div className="hint-line">{job.stage}</div>}
    {state.status === 'rolled_back' && state.error && <div className="note bad">{state.error}</div>}
    {(error || job.error) && <div className="note bad">{error || job.error}</div>}
    <div className="hint-line">Обновляются файлы приложения. Для обновления Docker-образа потребуется выкладка с компьютера.</div>
  </section>;
}

// [id, title, administrators only, icon, tile colour, scope]
const SET_SECS = [
  ['privacy', 'Мой аккаунт', false, 'user', '#5856d6', 'account'],
  ['device', 'Вид и оформление', false, 'grid', '#5856d6', 'device'],
  ['recorders', 'Регистраторы', true, 'nvr', '#0a84ff', 'recorder'],
  ['ai', 'Видеоаналитика', true, 'spark', '#0b9584', 'server'],
  ['disk', 'Диск и запись', true, 'disk', '#8e8e93', 'server'],
  ['notify', 'Уведомления', true, 'bell', '#ff3b30', 'server'],
  ['users', 'Пользователи', true, 'user', '#0a84ff', 'server'],
  ['hub', 'Viora Hub', true, 'net', '#0da893', 'server'],
  ['identity', 'Вход и регистрация', true, 'key', '#5856d6', 'server'],
  ['security', 'Безопасность', true, 'lock', '#5856d6', 'server'],
  ['net', 'Сеть', true, 'net', '#0a84ff', 'server'],
  ['rules', 'Правила', true, 'joy', '#ff9f0a', 'server'],
  ['share', 'Общий доступ', true, 'share', '#34c759', 'server'],
  ['journal', 'Журнал', true, 'list', '#30b759', 'server'],
  ['about', 'Система', false, 'info', '#636366', 'server'],
];

function useWide(q) {
  const [w, setW] = useState(() => matchMedia(q).matches);
  useEffect(() => { const m = matchMedia(q); const f = () => setW(m.matches); m.addEventListener('change', f); return () => m.removeEventListener('change', f); }, [q]);
  return w;
}

// the name of this recorder: shown on the card in «Просмотр» and in the header
function RecName({ s, reload }) {
  const saved = (s.settings || {}).name || '';
  const [v, setV] = useState(saved);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setV(saved); }, [saved]);
  const save = async () => {
    setBusy(true);
    try { await api('PUT', 'settings', { name: v }); await reload(); toast('Название сохранено'); }
    catch (e) { toast(e.message, true); }
    setBusy(false);
  };
  return <section className="panel">
    <h3 className="sec">Название сервера Viora</h3>
    <Field label="Имя сервера" hint="Видно всем пользователям этого сервера. По умолчанию — Viora."><input value={v} maxLength={40} placeholder="Например, Дом" onChange={e => setV(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && v !== saved) save(); }} /></Field>
    <div className="actions"><button className="btn primary" disabled={busy || v.trim() === saved} onClick={save}>Сохранить</button></div>
  </section>;
}

function SetTile({ icon, color }) { return <i className="set-tile" style={{ background: color }}><Icon n={icon} /></i>; }

function SettingsTab({ s, mode, setMode, onLogout, admin, reload, onCamera, onDemo }) {
  const serverName = s.settings?.name || 'Viora';
  const devices = Array.isArray(s.recorders) ? s.recorders : (s.cameras || []).length ? [{ id: 'local', name: serverName }] : [];
  const [recId, setRecId] = useState(() => lsGet('rr_set_recorder', 'local'));
  const current = devices.find(r => r.id === recId) || devices[0];
  const [importing, setImporting] = useState(false);
  const [old, setOld] = useState('');
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [pwFactor, setPwFactor] = useState(false), [pwCode, setPwCode] = useState('');
  const [busy, setBusy] = useState(false);
  const secs = SET_SECS.filter(x => admin || !x[2]);
  const [sec0, setSec] = useState(() => { const saved = lsGet('rr_set_sec', 'device'); return saved === 'update' ? 'about' : saved; });
  const sec = secs.some(x => x[0] === sec0) ? sec0 : secs[0][0];
  const wide = useWide('(min-width: 900px)');
  const [opened, setOpened] = useState(() => { const o = lsGet('rr_set_open', '') === '1'; lsSet('rr_set_open', ''); return o; });   // phone: list → section → «‹ Настройки»; quick settings open a section directly
  const pick = k => { setSec(k); lsSet('rr_set_sec', k); setOpened(true); window.scrollTo(0, 0); };
  const meta = secs.find(x => x[0] === sec);
  const showList = wide || !opened, showPane = wide || opened;
  const change = async () => {
    if (pw !== pw2) { toast('Пароли не совпадают', true); return; }
    setBusy(true);
    try {
      const result = await api('POST', 'password', { old, password: pw, ...(pwFactor ? { code: pwCode } : {}) });
      if (result.needCode) { setPwFactor(true); return; }
      toast('Пароль сменён'); setOld(''); setPw(''); setPw2(''); setPwFactor(false);
    } catch (e) { toast(e.message, true); }
    finally { setPwCode(''); setBusy(false); }
  };
  const up = s.uptime || 0;
  return (
    <div className={'settings set-split' + (wide ? ' wide' : '')}>
      {showList && <aside className="set-side">
        <div className="page-head"><h2>Настройки</h2></div>
        <button className={'set-me vp-account' + (wide && sec === 'privacy' ? ' selected' : '')} onClick={() => pick('privacy')}>
          <i className="vp-avatar">{(s.user?.name || 'V').slice(0, 1).toUpperCase()}</i>
          <span><b>Мой аккаунт</b><small>{s.user?.name || 'Viora'} · {admin ? 'Администратор' : 'Зритель'}</small></span>
          <Icon n="chev" />
        </button>
        <div className="set-section"><div className="set-group-label">На этом устройстве</div><div className="set-group">
          <button className={'set-cell' + (wide && sec === 'device' ? ' on' : '')} onClick={() => pick('device')}>
            <SetTile icon="grid" color="#5e5ce6" /><span>Вид и оформление</span><Icon n="chev" />
          </button>
        </div></div>
        {admin && <div className="set-section"><div className="set-group-label">Регистраторы</div><div className="set-group">
          {devices.map(rec => {
            const members = (s.cameras || []).filter(c => (c.recorderId || 'local') === rec.id);
            return <button key={rec.id} className={'set-cell vp-rec-row' + (wide && sec === 'recorders' && current?.id === rec.id ? ' on' : '')}
              onClick={() => { setRecId(rec.id); lsSet('rr_set_recorder', rec.id); pick('recorders'); }}>
              <SetTile icon="nvr" color={rec.id === 'local' ? '#3587eb' : '#0da893'} />
              <span><b>{rec.name}</b><small>{rec.id === 'local' ? 'Прямое подключение' : 'Видеорегистратор'} · {members.length} {camWord(members.length)}</small></span><Icon n="chev" />
            </button>;
          })}
          <button className="set-cell vp-add" onClick={() => setImporting(true)}><SetTile icon="plus" color="#0a84ff" /><span>Добавить регистратор</span><Icon n="chev" /></button>
        </div></div>}
        <div className="set-section"><div className="set-group-label">Сервер Viora{serverName !== 'Viora' ? ' · ' + serverName : ''}</div><div className="set-group">
          {secs.filter(x => x[5] === 'server').map(([k, l, , ic, col]) => <button key={k} className={'set-cell' + (wide && sec === k ? ' on' : '')} onClick={() => pick(k)}>
            <SetTile icon={ic} color={col} /><span>{l}</span><Icon n="chev" />
          </button>)}
        </div></div>
      </aside>}
      {admin && importing && <RecorderImport item={{}} onClose={() => setImporting(false)} onDone={() => { setImporting(false); reload(); }} />}
      {showPane && <div className="set-pane" key={sec === 'recorders' ? sec + ':' + current?.id : sec}>
      {!wide && <button className="nav-back" onClick={() => setOpened(false)}><Icon n="back" />Настройки</button>}
      <div className="page-head"><h2>{sec === 'recorders' ? current?.name || 'Регистраторы' : meta?.[1]}</h2></div>
      {meta?.[5] === 'server' && <p className="vp-scope"><Icon n="nvr" /> Сервер Viora{serverName !== 'Viora' ? ' · ' + serverName : ''}</p>}
      {sec === 'device' && <ClientSettings mode={mode} setMode={setMode} onDemo={onDemo} />}
      {sec === 'recorders' && current && admin && <RecorderSettings recorder={current} s={s} onCamera={onCamera} reload={reload} />}
      {sec === 'recorders' && !current && admin && <section className="panel"><p>Здесь появятся подключённые регистраторы.</p><button className="btn primary" onClick={() => setImporting(true)}>Добавить регистратор</button></section>}
      {sec === 'security' && admin && <><DualAuthPanel s={s} /><SavedCreds /><ExtList list={EXT.settings} section="privacy" s={s} /></>}
      {sec === 'ai' && admin && <><AiSettings s={s} /><ExtList list={EXT.settings} section="ai" s={s} /></>}
      {sec === 'net' && <><NetworkSettings s={s} /><VioraConnections s={s} /><VioraRemote /><ExtList list={EXT.settings} section="net" s={s} /></>}
      {sec === 'disk' && <><ArchiveSettings s={s} /><SystemPanel s={s} /><ExtList list={EXT.settings} section="disk" s={s} /></>}
      {sec === 'notify' && <><TelegramSettings s={s} /><ExtList list={EXT.settings} section="notify" s={s} /></>}
      {sec === 'rules' && <ExtList list={EXT.settings} section="rules" s={s} />}
      {sec === 'journal' && <ExtList list={EXT.settings} section="journal" s={s} />}
      {sec === 'hub' && admin && <HubSettings s={s} reload={reload} />}
      {sec === 'identity' && admin && <IdentityConfig />}
      {sec === 'users' && admin && <><InvitationSettings s={s} /><UsersPanel s={s} /></>}
      {sec === 'privacy' && <>
        <p className="vp-scope"><Icon n="user" /> {s.user?.name} · {admin ? 'Администратор' : 'Зритель'}</p>
        <IdentityAccount />
        <section className="panel" data-private="">
          <h3 className="sec">Мой пароль Viora</h3>
          <p className="vp-hint">После смены пароля на других устройствах понадобится войти заново. Данные подключения к камерам и регистраторам сохранятся.</p>
          <Field label="Текущий пароль"><input type="password" value={old} onChange={e => setOld(e.target.value)} autoComplete="current-password" /></Field>
          <div className="row">
            <Field label="Новый пароль" hint="Не короче 8 знаков"><input type="password" value={pw} onChange={e => setPw(e.target.value)} autoComplete="new-password" /></Field>
            <Field label="Ещё раз"><input type="password" value={pw2} onChange={e => setPw2(e.target.value)} autoComplete="new-password" /></Field>
          </div>
          {pwFactor && <IdentityFactor code={pwCode} setCode={setPwCode} />}
          <div className="actions"><button className="btn primary" disabled={busy || !old || !pw || !pw2 || (pwFactor && !pwCode)} onClick={change}>Сменить пароль</button></div>
        </section>
        <MfaPanel />
        <button className="btn danger wide-btn" onClick={onLogout}><Icon n="logout" /> Выйти из аккаунта</button>
      </>}
      {sec === 'share' && <><SharePanel s={s} /><ExtList list={EXT.settings} section="share" s={s} /></>}
      {sec === 'about' && <>
        {admin && <RecName s={s} reload={reload} />}
        <section className="panel">
          <h3 className="sec">О сервере</h3>
          <div className="kv"><span>Версия</span><b>{s.version}</b></div>
          <div className="kv"><span>ffmpeg</span><b>{s.ffmpeg && s.ffmpeg.ok ? s.ffmpeg.version : 'не найден'}</b></div>
          {s.disk && <div className="kv"><span>Диск для записей</span><b>свободно {fmtBytes(s.disk.free)} из {fmtBytes(s.disk.total)}</b></div>}
          <div className="kv"><span>Работает</span><b>{up < 3600 ? Math.round(up / 60) + ' мин' : up < 86400 ? Math.round(up / 3600) + ' ч' : Math.round(up / 86400) + ' дн'}</b></div>
          <div className="kv"><span>Камер</span><b>{(s.cameras || []).length}</b></div>
        </section>
        {admin && <><UpdatePanel s={s} /><ExtList list={EXT.settings} section="update" s={s} /><ExtList list={EXT.settings} section="about" s={s} /></>}
      </>}
      </div>}
    </div>
  );
}
