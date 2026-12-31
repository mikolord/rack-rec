// Only predefined, non-sensitive demo options are stored in this browser.
function DemoSettings({ recorder, section, onWatch }) {
  const storageKey = 'rr_demo_settings_' + recorder.id;
  const defaults = { days: '14', quality: 'high', overwrite: true, motion: true, person: false,
    vehicle: false, alerts: true, offline: false, schedule: 'always', connection: 'local' };
  const [values, setValues] = useState(() => {
    const saved = lsJson(storageKey, {});
    return saved && typeof saved === 'object' && !Array.isArray(saved) ? saved : {};
  });
  useEffect(() => { const saved = lsJson(storageKey, {}); setValues(saved && typeof saved === 'object' && !Array.isArray(saved) ? saved : {}); }, [storageKey]);
  const value = key => values[key] === undefined ? defaults[key] : values[key];
  const set = (key, next) => setValues(old => {
    const updated = { ...old, [key]: next };
    lsSet(storageKey, JSON.stringify(updated));
    return updated;
  });
  const check = (key, label, description) => <div style={{ margin: '12px 0' }} key={key}>
    <label className="check"><input type="checkbox" checked={!!value(key)} onChange={e => set(key, e.target.checked)} /> {label}</label>
    {description && <p className="vp-hint">{description}</p>}
  </div>;
  const select = (key, label, options) => <div style={{ margin: '12px 0' }} key={key}>
    <label>{label} {' '}<select className="sel" value={value(key)} onChange={e => set(key, e.target.value)}>{options.map(([id, title]) => <option key={id} value={id}>{title}</option>)}</select></label>
  </div>;
  const cameras = recorder.cameras || [];
  const content = {
    connection: <><div className="kv"><span>Объект</span><b>{recorder.name}</b></div>
      {select('connection', 'Способ подключения', [['local', 'Локальная сеть'], ['remote', 'Удалённый доступ']])}
      <p className="vp-hint">Учебное подключение: адреса и пароли не нужны.</p></>,
    cameras: <><p className="vp-hint">Выбери камеры, которые будут включены в примере.</p>{cameras.map(c => {
      const key = 'camera-' + c.id;
      const enabled = values[key] !== false;
      return <div key={c.id} style={{ display: 'flex', alignItems: 'center', gap: 12, margin: '10px 0' }}>
        <span style={{ position: 'relative', width: 96, aspectRatio: '16 / 9', overflow: 'hidden', borderRadius: 8, flex: 'none' }}><VioraDemoPicture index={c.illustration} /></span>
        <label className="check"><input type="checkbox" checked={enabled} onChange={e => set(key, e.target.checked)} /> {c.name}</label>
      </div>;
    })}</>,
    disk: <>{select('days', 'Срок хранения', [['7', '7 дней'], ['14', '14 дней'], ['30', '30 дней']])}
      {select('quality', 'Качество записи', [['standard', 'Стандартное'], ['high', 'Высокое']])}
      {check('overwrite', 'Удалять старые записи при заполнении')}<p className="vp-hint">В примере запись на диск не ведётся.</p></>,
    ai: <>{check('motion', 'Обнаружение движения', 'Отмечать движение в кадре.')}{check('person', 'Распознавание людей')}{check('vehicle', 'Распознавание автомобилей')}</>,
    notify: <>{check('alerts', 'Уведомления о событиях')}{check('offline', 'Потеря связи с камерой')}
      {select('schedule', 'Когда уведомлять', [['always', 'Всегда'], ['day', 'Днём'], ['night', 'Ночью']])}<p className="vp-hint">Демонстрационные уведомления не отправляются.</p></>,
    users: <><div className="kv"><span>Администратор</span><span>Полный доступ</span></div><div className="kv"><span>Наблюдатель</span><span>Просмотр камер</span></div><p className="vp-hint">Пример списка пользователей, настоящие учётные записи не создаются.</p></>,
    net: <><div className="kv"><span>Состояние</span><span>Демо</span></div><div className="kv"><span>Подключение</span><span>Пример локальной сети</span></div><p className="vp-hint">Сетевые параметры здесь не меняются.</p></>,
    journal: <><div className="kv"><span>Просмотр примера</span><span>Демо</span></div><p className="vp-hint">Настоящие события и записи не создаются.</p></>,
    about: <><div className="kv"><span>Объект</span><span>{recorder.name}</span></div><div className="kv"><span>Камер в примере</span><span>{cameras.length}</span></div><div className="kv"><span>Режим</span><span>Демонстрация</span></div></>,
  };
  return <section className="panel"><p className="vp-hint"><b>ДЕМО</b> · Настройки примера хранятся только на этом устройстве.</p>
    {content[section] || content.about}
    {onWatch && <div className="actions"><button type="button" className="btn sm" onClick={onWatch}><Icon n="play" /> Смотреть камеры</button></div>}
  </section>;
}
