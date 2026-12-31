// The recorder's gear in «Просмотр»: quick settings (уведомления, обновление, поделиться) and «Подробнее» — the full settings.
// «Поделиться» makes a viewer account: it only watches (live, archive, downloads a piece), it cannot change anything.

function genPassword() {
  const abc = 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  const a = new Uint32Array(10); crypto.getRandomValues(a);
  return Array.from(a, x => abc[x % abc.length]).join('');
}

function QuickSettings({ s, name, onClose, onMore, reload }) {
  const st = s.settings || {}, tg = st.telegram || {}, nt = st.notify || {};
  const [on, setOn] = useState(!!tg.enabled);
  const [n, setN] = useState({ motion: nt.motion !== false, object: nt.object !== false, offline: nt.offline !== false, system: nt.system !== false });
  const [view, setView] = useState('main');
  const ready = tg.hasToken && (tg.chats || []).length > 0;
  const save = async (en, nn) => {
    const r = await api('PUT', 'settings', { telegram: { enabled: en }, notify: { ...nn, quiet: nt.quiet || [] } }).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) { toast(r.error, true); return false; }
    reload(); return true;
  };
  const flip = async v => { setOn(v); if (!(await save(v, n))) setOn(!v); };
  const flipN = async (k, v) => { const nn = { ...n, [k]: v }; setN(nn); if (!(await save(on, nn))) setN(n); };
  const kinds = [['motion', 'Движение'], ['object', 'Человек, машина, животное'], ['offline', 'Камера пропала со связи'], ['system', 'Проблемы регистратора']];
  return (
    <Sheet title={view === 'share' ? 'Поделиться' : name} onClose={onClose}>
      {view === 'main' ? <div className="qs" key="m">
        <div className="qs-cap">Уведомления регистратора</div>
        <div className="set-group qs-group">
          {ready ? <>
            <label className="check"><input type="checkbox" checked={on} onChange={e => flip(e.target.checked)} /> Присылать в Telegram</label>
            {on && kinds.map(([k, l]) => <label key={k} className="check qs-sub"><input type="checkbox" checked={n[k]} onChange={e => flipN(k, e.target.checked)} /> {l}</label>)}
          </> : <button className="set-cell" onClick={() => onMore('notify')}>
            <SetTile icon="bell" color="#ff3b30" /><span>Подключить Telegram<small>бот ещё не настроен</small></span><Icon n="chev" />
          </button>}
        </div>
        <div className="qs-cap">Регистратор</div>
        <div className="set-group qs-group">
          <button className="set-cell" onClick={() => onMore('update')}>
            <SetTile icon="up" color="#ff9500" /><span>Обновление<small>установлена версия {s.version}</small></span><Icon n="chev" />
          </button>
          <button className="set-cell" onClick={() => setView('share')}>
            <SetTile icon="share" color="#34c759" /><span>Поделиться<small>доступ только для просмотра и архива</small></span><Icon n="chev" />
          </button>
        </div>
        <button className="btn wide-btn qs-more" onClick={() => onMore('recorders')}><Icon n="gear" /> Все настройки регистратора</button>
      </div> : <ShareAccess s={s} name={name} onBack={() => setView('main')} />}
    </Sheet>
  );
}

function ShareAccess({ s, name, onBack }) {
  const cams = s.cameras || [];
  const [f, setF] = useState({ name: '', password: genPassword(), cams: null });
  const [done, setDone] = useState(null);
  const [list, setList] = useState(null);
  const [busy, setBusy] = useState(false);
  const [del, setDel] = useState('');
  const load = () => api('GET', 'users').then(r => setList((r.users || []).filter(u => u.role === 'viewer'))).catch(() => setList([]));
  useEffect(() => { load(); }, []);
  const create = async () => {
    setBusy(true);
    const r = await api('POST', 'users', { name: f.name.trim(), password: f.password, role: 'viewer', cams: f.cams }).catch(e => ({ ok: false, error: e.message }));
    setBusy(false);
    if (!r.ok) { toast(r.error, true); return; }
    setDone({ name: f.name.trim(), password: f.password }); load();
  };
  const text = d => `Доступ к камерам «${name}»\nАдрес: ${((s.settings || {}).publicUrl || location.origin)}\nИмя: ${d.name}\nПароль: ${d.password}\n\nМожно смотреть камеры и архив, скачивать записи. Изменить ничего нельзя.`;
  const send = async d => {
    if (navigator.share) { try { await navigator.share({ title: 'Доступ к камерам', text: text(d) }); return; } catch (e) { if (e.name === 'AbortError') return; } }
    copy(d);
  };
  const copy = async d => {
    try { await navigator.clipboard.writeText(text(d)); toast('Скопировано'); }
    catch (e) { askText('Доступ к камерам', text(d), { readOnly: true }); }
  };
  const remove = async u => {
    if (del !== u) { setDel(u); setTimeout(() => setDel(''), 4000); return; }
    await api('DELETE', 'users/' + encodeURIComponent(u)).catch(e => toast(e.message, true)); setDel(''); load();
  };
  const camsText = u => u.cams == null ? 'все камеры' : u.cams.map(id => (cams.find(c => c.id === id) || {}).name).filter(Boolean).join(', ') || 'нет камер';
  return <div className="qs" key="s">
    <button className="nav-back" onClick={onBack}><Icon n="back" />Быстрые настройки</button>
    {done ? <div className="qs-done">
      <div className="qs-ok"><Icon n="shieldok" /></div>
      <b>Доступ для «{done.name}» готов</b>
      <div className="qs-cred">
        <div className="kv"><span>Адрес</span><b>{location.host}</b></div>
        <div className="kv"><span>Имя</span><b>{done.name}</b></div>
        <div className="kv"><span>Пароль</span><b className="mono">{done.password}</b></div>
      </div>
      <div className="actions">
        <button className="btn" onClick={() => copy(done)}>Скопировать</button>
        <button className="btn primary" onClick={() => send(done)}><Icon n="share" /> Отправить</button>
      </div>
      <button className="btn wide-btn" onClick={() => { setDone(null); setF({ name: '', password: genPassword(), cams: null }); }}>Ещё один доступ</button>
    </div> : <>
      <div className="hint-line" style={{ paddingTop: 0 }}>Человек сможет смотреть камеры, архив и скачивать записи. Менять настройки, удалять и добавлять камеры он не сможет.</div>
      <Field label="Имя для входа" hint="Латиница или цифры, например mama"><input value={f.name} onChange={e => setF({ ...f, name: e.target.value })} autoCapitalize="off" autoCorrect="off" autoComplete="off" placeholder="mama" /></Field>
      <Field group label="Пароль">
        <div className="qs-pw"><input className="mono" value={f.password} onChange={e => setF({ ...f, password: e.target.value })} autoComplete="off" /><button className="btn sm" onClick={() => setF({ ...f, password: genPassword() })}><Icon n="refresh" /></button></div>
      </Field>
      <Field group label="Какие камеры видит"><CamsPicker cams={cams} value={f.cams} onChange={v => setF({ ...f, cams: v })} /></Field>
      <button className="btn primary wide-btn" disabled={busy || f.name.trim().length < 2 || f.password.length < 8} onClick={create}>{busy ? 'Создаю…' : 'Создать доступ'}</button>
    </>}
    {list && list.length > 0 && <>
      <div className="qs-cap">Уже есть доступ</div>
      <div className="set-group qs-group">{list.map(u => <div key={u.name} className="qs-user">
        <span><b>{u.name}</b><small>{camsText(u)}</small></span>
        <button className={'btn sm' + (del === u.name ? ' danger' : '')} onClick={() => remove(u.name)}>{del === u.name ? 'Точно убрать' : 'Убрать'}</button>
      </div>)}</div>
    </>}
  </div>;
}
