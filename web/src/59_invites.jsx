function InvitationSettings({ s }) {
  const [data, setData] = useState({ links: [], pending: [] });
  const [link, setLink] = useState('');
  const [selected, setSelected] = useState(null);
  const [role, setRole] = useState('viewer');
  const [perms, setPerms] = useState({ '*': ['view', 'archive'] });
  const load = () => api('GET', 'invitations').then(setData).catch(e => toast(e.message, true));
  useEffect(() => { load(); }, []);
  const create = async () => {
    try { const r = await api('POST', 'invitations', {}); setLink((r.origin || (s.settings || {}).publicUrl || location.origin) + '/#invite=' + r.token); load(); }
    catch (e) { toast(e.message, true); }
  };
  const copy = async () => {
    try { await navigator.clipboard.writeText(link); toast('Ссылка скопирована'); }
    catch (e) { askText('Ссылка для регистрации', link, { readOnly: true, hint: 'Скопируй и отправь ссылку приглашённому.' }); }
  };
  const revoke = async id => { try { await api('DELETE', 'invitations/' + id); setLink(''); load(); } catch (e) { toast(e.message, true); } };
  const decide = async (id, action) => {
    try { await api('POST', 'invitations/pending/' + id, { action, role, perms }); setSelected(null); toast(action === 'approve' ? 'Доступ подтверждён' : 'Заявка отклонена'); load(); }
    catch (e) { toast(e.message, true); }
  };
  return <section className="panel" data-private="">
    <h3 className="sec">Пригласить пользователя</h3>
    <div className="hint-line" style={{ paddingTop: 0 }}>Одноразовая ссылка действует 7 дней. После регистрации подтверди заявку и выбери права. Ссылка должна вести на адрес, доступный приглашённому.</div>
    <button className="btn primary" onClick={create}>Создать ссылку</button>
    {link && <div className="note"><div style={{ overflowWrap: 'anywhere' }}>{link}</div><button className="btn sm" onClick={copy}>Копировать</button></div>}
    {data.links.map(x => <div className="kv" key={x.id}><span>Ссылка до {new Date(x.expires * 1000).toLocaleDateString('ru-RU')}</span><button className="btn sm" onClick={() => revoke(x.id)}>Отозвать</button></div>)}
    <h3 className="sec">Заявки <span>{data.pending.length}</span></h3>
    {!data.pending.length && <div className="hint-line">Новых заявок нет.</div>}
    {data.pending.map(x => <div className="user-row" key={x.id}>
      <div className="cam-info"><b>{x.name}</b><div className="mono">{new Date(x.created * 1000).toLocaleString('ru-RU')}</div></div>
      <button className="btn sm" onClick={() => { setSelected(selected === x.id ? null : x.id); setRole('viewer'); setPerms({ '*': ['view', 'archive'] }); }}>Рассмотреть</button>
      {selected === x.id && <div className="user-edit">
        <div className="seg" style={{ marginBottom: 10 }}>{[['viewer', 'Зритель'], ['admin', 'Администратор']].map(([k, text]) => <button type="button" key={k} className={role === k ? 'on' : ''} onClick={() => setRole(k)}>{text}</button>)}</div>
        {role === 'admin' ? <div className="note">Администратор получит полный доступ к настройкам и всем камерам.</div> : <Field group label="Права по камерам"><PermsEditor cams={s.cameras || []} value={perms} onChange={setPerms} /></Field>}
        <div className="actions"><button className="btn sm" onClick={() => decide(x.id, 'reject')}>Отклонить</button><button className="btn sm primary" onClick={() => decide(x.id, 'approve')}>Подтвердить</button></div>
      </div>}
    </div>)}
  </section>;
}

function InvitationRegister({ token, onClose }) {
  const options = useIdentityOptions();
  const [name, setName] = useState(''), [pw, setPw] = useState(''), [again, setAgain] = useState('');
  const [error, setError] = useState(''), [busy, setBusy] = useState(false), [done, setDone] = useState(false);
  const submit = async e => {
    e.preventDefault(); setError('');
    if (pw !== again) { setError('Пароли не совпадают'); return; }
    setBusy(true);
    try { await api('POST', 'invitations/register', { token, name, password: pw }); setDone(true); setPw(''); setAgain(''); }
    catch (e) { setError(e.message); }
    setBusy(false);
  };
  return <form className="auth vi-auth" onSubmit={submit}>
    <img src="/icon.svg" alt="" /><h1>Приглашение</h1>
    {done ? <><p>Заявка отправлена. После подтверждения администратора войди со своим именем и паролем.</p><button type="button" className="btn primary" onClick={onClose}>Перейти ко входу</button></> : <>
      <p>Создай учётную запись. Доступ появится после подтверждения администратора.</p>
      <Field label="Имя"><input value={name} onChange={e => setName(e.target.value)} autoCapitalize="off" autoComplete="username" /></Field>
      <Field label="Пароль" hint="Не короче 8 знаков"><input type="password" value={pw} onChange={e => setPw(e.target.value)} autoComplete="new-password" /></Field>
      <Field label="Повтори пароль"><input type="password" value={again} onChange={e => setAgain(e.target.value)} autoComplete="new-password" /></Field>
      {error && <div className="note bad">{error}</div>}
      <button className="btn primary" disabled={busy || !name || !pw || !again}>Отправить заявку</button>
      <IdentityButtons options={options} intent="invite" invite={token} disabled={busy} />
      <button type="button" className="btn" onClick={onClose}>Ко входу</button>
    </>}
  </form>;
}
