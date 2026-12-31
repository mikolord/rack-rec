// Remote settings are an allowlisted snapshot owned by the selected recorder.
function RemoteRecorderSettings({ site, section, onAccess, onWatch }) {
  const [detail, setDetail] = useState(null), [snapshot, setSnapshot] = useState(null);
  const [values, setValues] = useState(null), [error, setError] = useState(''), [pending, setPending] = useState(null);
  const [loading, setLoading] = useState(false), [tick, setTick] = useState(0);
  const root = 'hub/sites/' + encodeURIComponent(site.id);
  useEffect(() => {
    let active = true;
    setDetail(null); setSnapshot(null); setValues(null); setError(''); setPending(null);
    if (!site.online) { setLoading(false); return () => { active = false; }; }
    setLoading(true);
    Promise.allSettled([api('GET', root), ...(site.manage ? [api('GET', root + '/admin')] : [])]).then(results => {
      if (!active) return;
      if (results[0].status === 'fulfilled') setDetail(results[0].value);
      else setError(results[0].reason.message);
      if (site.manage && results[1].status === 'fulfilled') {
        setSnapshot(results[1].value); setValues({ ...results[1].value.settings });
      } else if (site.manage) setError(results[1].reason.message);
      setLoading(false);
    });
    return () => { active = false; };
  }, [root, site.online, site.manage, tick]);
  const change = (key, value) => setValues(old => ({ ...old, [key]: value }));
  const keys = section === 'disk' ? ['keepDays', 'eventDays'] : section === 'ai' ? ['sensitivity'] : section === 'notify' ? ['notifyMotion', 'notifyObject'] : [];
  const changes = {};
  if (snapshot && values) keys.forEach(key => { if (values[key] !== snapshot.settings[key]) changes[key] = values[key]; });
  const valid = keys.every(key => typeof values?.[key] === 'boolean' || (Number.isInteger(values?.[key]) && values[key] >= (key === 'sensitivity' ? 1 : snapshot.settings[key]) && values[key] <= (key === 'sensitivity' ? 10 : 365)));
  const number = (key, label, min, max, hint) => <Field label={label} hint={hint}><input type="number" min={min} max={max} step="1" value={values[key]} onChange={e => change(key, e.target.value === '' ? '' : Number(e.target.value))} /></Field>;
  return <div className="vh-settings remote-settings">
    <section className="panel remote-summary">
      <div className="vh-title"><span className="vh-glyph"><Icon n="nvr" /></span><span><b>{site.name}</b><small><i className={'hub-dot' + (site.online ? ' on' : '')} />{site.online ? 'В сети' : 'Нет связи'} · {hubCount(site.total)}</small></span></div>
      <div className="actions"><button className="btn sm" onClick={onAccess}>Доступ к объекту</button><button className="btn sm" onClick={onWatch}>Смотреть</button></div>
    </section>
    {!site.online && <div className="note" role="status">Нет связи с объектом. Настройки будут доступны после подключения.</div>}
    {site.online && !site.manage && <div className="note" role="status">Управление не разрешено на объекте. Администратор объекта может выдать доступ к управлению.</div>}
    {error && <div className="note bad" role="alert">{error}</div>}
    {loading && <Spinner />}
    {detail && section === 'connection' && <section className="panel"><h3 className="sec">Подключение</h3><div className="kv"><span>Связь</span><b>{detail.online ? 'В сети' : 'Нет связи'}</b></div><div className="kv"><span>Архив</span><b>{detail.archive ? 'Разрешён' : 'Закрыт'}</b></div><div className="kv"><span>Доступные камеры</span><b>{detail.total}</b></div></section>}
    {detail && section === 'cameras' && <section className="panel"><h3 className="sec">Доступные камеры</h3>{detail.cameras.length ? <div className="vh-rights">{detail.cameras.map(cam => <div className="vh-checkbox" key={cam.id}><span>{cam.name}<small>{cam.online ? 'В сети' : 'Нет связи'}</small></span></div>)}</div> : <p className="vh-muted">Нет доступных камер.</p>}</section>}
    {snapshot && values && keys.length > 0 && <section className="panel">
      <h3 className="sec">{section === 'disk' ? 'Хранение' : section === 'ai' ? 'Аналитика' : 'Уведомления'}</h3>
      {section === 'disk' && <>{snapshot.disk && <div className="kv"><span>Свободно на диске</span><b>{(snapshot.disk.free / 1073741824).toFixed(1)} ГБ</b></div>}{number('keepDays', 'Хранить записи, дней', snapshot.settings.keepDays, 365, 'Сократить срок можно только на объекте.')}{number('eventDays', 'Хранить события, дней', snapshot.settings.eventDays, 365, 'Сократить срок можно только на объекте.')}</>}
      {section === 'ai' && <><div className="kv"><span>Аналитика</span><b>{snapshot.analyticsEnabled ? 'Включена' : 'Выключена'}</b></div>{number('sensitivity', 'Чувствительность', 1, 10, 'От 1 до 10')}</>}
      {section === 'notify' && <><div className="vh-rights">{[['notifyMotion', 'Движение'], ['notifyObject', 'Объекты']].map(([key, label]) => <label className="vh-checkbox" key={key}><span>{label}</span><input type="checkbox" checked={values[key]} onChange={e => change(key, e.target.checked)} /></label>)}</div><p className="vh-muted">Каналы на объекте: {Object.entries(snapshot.channels).filter(([, enabled]) => enabled).map(([name]) => name).join(', ') || 'не настроены'}.</p></>}
      <button className="btn primary" disabled={!valid || !Object.keys(changes).length} onClick={() => setPending(changes)}>Сохранить</button>
    </section>}
    {snapshot && section === 'about' && <section className="panel"><h3 className="sec">Об объекте</h3><div className="kv"><span>Версия Viora</span><b>{snapshot.version}</b></div><div className="kv"><span>Камер на объекте</span><b>{snapshot.total}</b></div></section>}
    {['users', 'net', 'journal'].includes(section) && <section className="panel"><p className="vh-muted">Этот раздел доступен только на самом объекте. Опасные операции выполняются на объекте.</p></section>}
    {pending && snapshot && <HubConfirm path={root + '/admin'} hint="Сохранить настройки на объекте? Подтверди действие паролем администратора Hub." request={{ action: 'admin', revision: snapshot.revision, settings: pending }} onClose={() => setPending(null)} onDone={result => { setSnapshot(result); setValues({ ...result.settings }); setPending(null); toast('Настройки объекта сохранены'); }} onStale={() => { setPending(null); setTick(n => n + 1); }} />}
  </div>;
}
