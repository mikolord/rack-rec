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
