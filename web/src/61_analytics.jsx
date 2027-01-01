// Analytics stays optional. Testing a draft never changes the active service.
function AiSettings({ s }) {
  const cams = (s.cameras || []).filter(c => c.enabled);
  const [hasLocal, setHasLocal] = useState(false), [hasVideo, setHasVideo] = useState(false);
  const [savedMode, setSavedMode] = useState(''), [enabledCount, setEnabledCount] = useState(0);
  const [form, setForm] = useState(null), [status, setStatus] = useState({});
  const [busy, setBusy] = useState(''), [error, setError] = useState(''), [report, setReport] = useState(null);
  const [count, setCount] = useState(String(cams.length || 1));
  const [zones, setZones] = useState(''), [active, setActive] = useState(false);
  const load = (r) => {
    const f = r.settings;
    setHasLocal(!!r.localAvailable); setHasVideo(!!r.managedAvailable);
    setSavedMode(f.source); setEnabledCount(f.videoCameras?.length || 0);
    if (f.source === 'managed') setCount(String(f.videoCameras?.length || Math.min(16, cams.length) || 1));
    setActive(f.enabled); setStatus(r.status || {}); setZones(f.zones.join(', '));
    setForm({ ...f, videoCameras: (f.videoCameras || []).filter(id => cams.some(c => c.id === id)), rules: f.rules || {}, fps: f.fps || 5, localCameras: (f.localCameras || []).filter(id => cams.some(c => c.id === id)), mapping: Object.fromEntries(Object.entries(f.mapping).filter(([id]) => cams.some(c => c.id === id))) });
  };
  const initial = () => api('GET', 'frigate').then(load).catch(e => setError(e.message));
  useEffect(() => { initial(); }, []);
  useEffect(() => {
    if (!active) return;
    let alive = true;
    const t = setInterval(() => {
      if (!document.hidden) api('GET', 'frigate').then(r => { if (alive) setStatus(r.status || {}); }).catch(() => {});
    }, 5000);
    return () => { alive = false; clearInterval(t); };
  }, [active]);
  if (!form) return <section className="panel">{error || 'Загружаю настройки…'}{error && <button className="btn sm" onClick={initial}>Повторить</button>}</section>;
  const edit = changes => { setError(''); setForm(f => ({ ...f, ...changes })); };
  const run = async action => {
    setBusy(action); setError('');
    try {
      const draft = { ...form, zones: zones.split(/[,\s]+/).filter(Boolean) };
      if (action === 'test') {
        setReport(null);
        setReport(await api('POST', 'frigate/check', { ...draft, count: Number(count) }));
      } else {
        const r = await apiConfirm('PUT', 'frigate', action === 'stop' ? { enabled: false } : draft, 'Изменение видеоаналитики');
        load(r); setReport(null);
        toast(r.settings.enabled ? r.settings.source === 'managed' ? 'Настройки приняты. Запускаем Frigate' : 'Приём событий включён' : 'Настройки сохранены');
      }
    } catch (e) { setError(e.message); }
    finally { setBusy(''); }
  };
  const local = form.source === 'local', managed = form.source === 'managed', remote = form.source === 'remote';
  const modes = hasVideo || managed ? [['managed','Видео'],['local','Снимки'],['remote','Внешний']] : [['remote','Сервер Frigate'],['local','На этом сервере']];
  const switchMode = id => { setReport(null); edit({ source: id }); if (id === 'managed') setCount(String(form.videoCameras.length || Math.min(cams.length,16) || 1)); };
  const working = active && savedMode === form.source;
  const reportCount = v => { setReport(null); setCount(String(v)); };
  const l = report && report.local, f = report && report.remote, detector = report && report.detector;
  const cameraIds = form.localCameras || [];
  const labels = [['person','Люди'], ['car','Машины'], ['truck','Грузовики'], ['bus','Автобусы'], ['motorcycle','Мотоциклы'], ['dog','Собаки'], ['cat','Кошки']];
  const assign = (id, value) => {
    const mapping = { ...form.mapping };
    if (value) mapping[id] = value; else delete mapping[id];
    edit({ mapping });
  };
  const zoneNames = (f && f.names) || [];
  return <div className="vi-ai">
    <section className="panel">
      <div className="vi-ai-head"><div><h3 className="sec">Frigate</h3>
        <div className="hint-line" role="status">{active && !working ? 'До сохранения работает прежний режим' : managed ? <AiLiveStatus active={active} status={status} selected={enabledCount} /> : active ? (status.online ? 'Подключён' : status.error || 'Ожидаю события') : 'Приём событий выключен'}</div></div>
        <button type="button" className="vi-ai-switch" role="switch" aria-label="Интеграция Frigate" aria-checked={form.enabled} disabled={!!busy}
          onClick={() => form.enabled && active ? run('stop') : edit({ enabled: !form.enabled })}><span /></button>
      </div>
      {form.enabled !== active && <div className="hint-line">Для включения выберите камеры и сохраните настройки.</div>}
      <div className="seg vi-ai-mode" role="group" aria-label="Источник аналитики">
        {modes.map(([id, title]) => <button key={id} type="button" className={form.source === id ? 'on' : ''} aria-pressed={form.source === id} disabled={!!busy} onClick={() => switchMode(id)}>{title}</button>)}
      </div>
      {managed ? <>
        <p className="vp-hint">Frigate анализирует видео на сервере Viora. События и снимки появятся в «Событиях» и архиве своей камеры. Второй видеоархив не создаётся.</p>
        {!hasVideo && <div role="alert" className="note bad">Модуль Frigate недоступен. Проверь его состояние на сервере.</div>}
        <h4>Кадров в секунду на камеру</h4>
        <div className="seg" role="group" aria-label="Скорость анализа">{[2,5,8].map(n => <button key={n} type="button" disabled={!!busy} aria-pressed={form.fps === n} className={form.fps === n ? 'on' : ''} onClick={() => { setReport(null); edit({fps:n}); }}>{n} кадр/с</button>)}</div>
        {working && status.inferenceMs?.length > 0 && <div className="kv"><span>Время детекции</span><b>{status.inferenceMs.join(', ')} мс</b></div>}
      </> : local ? <>
        <div className="hint-line">OpenVINO использует модель из Frigate на одном снимке в начале движения. Кадры остаются на сервере. Полный сервис Frigate для этого режима не нужен.</div>
        {!hasLocal && <div className="note">Локальный модуль не установлен или остановлен. <a href="https://github.com/mikolord/rack-rec/tree/main/frigate" target="_blank" rel="noopener noreferrer">Инструкция по установке</a></div>}
        {status.processed > 0 && <div className="kv"><span>Проверено снимков</span><b>{status.processed}</b></div>}
        {(status.dropped > 0 || status.noImage > 0) && <div className="hint-line">Пропущено при перегрузке — {status.dropped || 0}. Без снимка — {status.noImage || 0}.</div>}
      </> : <div className="hint-line">Viora принимает события людей, транспорта и животных с отдельного сервера Frigate. Выключение останавливает приём в Viora.</div>}
      {status.lastEvent && <div className="kv"><span>Последнее событие</span><b>{new Date(status.lastEvent * 1000).toLocaleString('ru-RU')}</b></div>}
      {remote && <><Field label="Адрес Frigate" hint="Адрес должен быть доступен серверу Viora. HTTP допустим только в доверенной локальной сети.">
        <input aria-label="Адрес Frigate" value={form.url} type="url" disabled={!!busy} placeholder="http://127.0.0.1:5000" autoCapitalize="off" autoComplete="off" onChange={e => { setReport(null); edit({ url: e.target.value, token: '', hasToken: false }); }} />
      </Field>
      {form.url.startsWith('https://') && <Field label="Токен доступа" hint="При необходимости укажите Bearer-токен защищённого сервера.">
        <input type="password" autoComplete="new-password" value={form.token || ''} placeholder={form.hasToken ? 'Сохранён' : 'Необязательно'} onChange={e => { setReport(null); edit({ token: e.target.value }); }} />
        {form.hasToken && <button className="btn sm" onClick={() => edit({ token: '', hasToken: false })}>Убрать токен</button>}
      </Field>}</>}
    </section>
    {managed && <VideoRules s={s} form={form} edit={edit} cams={cams} status={working ? status : {}} busy={!!busy} labels={labels} onCount={reportCount} />}
    <section className="panel">
      <h3 className="sec">Проверка оборудования</h3>
      <Field label="Сколько камер нужно анализировать"><input aria-label="Количество камер" type="number" min="1" max="64" inputMode="numeric" disabled={!!busy} value={count} onChange={e => { setCount(e.target.value); setReport(null); }} /></Field>
      <button className="btn primary wide-btn" disabled={!!busy} onClick={() => run('test')}>{busy === 'test' ? 'Проверяю…' : 'Проверить нагрузку'}</button>
      <div className="hint-line">Тест H.264, 640 × 360. Оценка для {managed ? form.fps : 5} кадр/с на камеру. Проверка не включает аналитику и не меняет запись.</div>
      {busy === 'test' && <div className="hint-line" role="status">Измеряю скорость обработки видео и доступных детекторов…</div>}
      {l && <div className="vi-ai-result" role="status">
        {report.verdict && <div className="vi-ai-verdict"><b>Оценка · {l.count} {camWord(l.count)}</b><p>{report.verdict}</p></div>}
        <b>Оборудование регистратора</b>
        <div className="kv"><span>Процессор</span><b>{l.cpus} ядер · {l.cpu == null ? 'нет замера' : l.cpu + '%'}</b></div>
        <div className="kv"><span>Доступно памяти</span><b>{l.freeMb == null ? 'нет данных' : l.freeMb + ' МБ'}</b></div>
        <div className="kv"><span>Видеоустройство DRI</span><b>{l.gpu ? 'видно' : 'не видно'}</b></div>
        <div className="kv"><span>Декодирование и масштаб</span><b>{l.decodeFps == null ? 'нет замера' : l.decodeFps + ' кадр/с'}</b></div>
        <p>{detector && l.level === 'ready' ? 'Для тестового видеопотока есть запас.' : l.grade}</p>
        {remote && !f && !report.error && <div className="hint-line">Укажите адрес Frigate для замера детектора.</div>}
      </div>}
      {detector && <div className="vi-ai-result">
        <b>OpenVINO · процессор этого сервера</b>
        <div className="kv"><span>Медиана за {detector.samples} кадров</span><b>{detector.medianMs} мс</b></div>
        <div className="kv"><span>Самый медленный кадр</span><b>{detector.p95Ms} мс</b></div>
        <div className="kv"><span>Ориентир для детектора</span><b>{detector.estimated ? detector.estimated + ' ' + camWord(detector.estimated) : 'меньше одной камеры'}</b></div>
        <p>{detector.grade}</p>
        <div className="hint-line">Модель SSDLite, один поток CPU. Для {l.count} камер считаем по {report.targetFps || 5} кадр/с, одну область на кадр и 20% запаса. Декодирование и запись требуют дополнительных ресурсов. В режиме снимков нагрузка зависит от частоты движения.</div>
      </div>}
      {report && report.detectorError && <div role="alert" className="note bad">{report.detectorError}</div>}
      {report && report.error && <div role="alert" className="note bad">{report.error}</div>}
      {f && <div className="vi-ai-result">
        <b>Сервер Frigate</b>
        <div className="kv"><span>Камер с потоком</span><b>{f.active}</b></div>
        <div className="kv"><span>Получено / обработано</span><b>{f.inputFps} / {f.processedFps} кадр/с</b></div>
        <div className="kv"><span>Пропущено</span><b>{f.skippedFps} кадр/с</b></div>
        <div className="kv"><span>Время детекции</span><b>{f.inferenceMs.length ? f.inferenceMs.join(', ') + ' мс' : 'нет замера'}</b></div>
        <p>{f.grade}</p>
        <div className="hint-line">Оценка для {count} камер при одной области анализа на кадр. Реальная нагрузка зависит от движения и разрешения.</div>
      </div>}
    </section>
    <section className="panel">
      <h3 className="sec">{managed ? 'Общие правила' : 'Камеры и события'}</h3>
      {managed ? <p className="vp-hint">Для всех выбранных камер, кроме тех, которым ты задал свои объекты и порог.</p> : <>
      <div className="hint-line">{local ? 'Отметьте камеры для анализа снимков. Если детектор движения не настроен, Viora будет проверять движение по видео, пока этот режим включён. Режим записи не меняется.' : 'Напротив каждой камеры выберите её имя из Frigate. Список появится после проверки сервера.'}</div>
      {local && <Field label={'Чувствительность движения · ' + form.sensitivity + ' из 10'} hint="Только для камер без действующего детектора. Чем выше значение, тем меньше движения нужно для анализа. Порог уверенности ниже относится к распознаванию объекта.">
        <input aria-label="Чувствительность движения" type="range" min="1" max="10" step="1" value={form.sensitivity} onChange={e => edit({ sensitivity: Number(e.target.value) })} />
      </Field>}
      {!cams.length && <div className="note">Сначала добавьте и включите камеру в Viora.</div>}
      {local ? cams.map(c => <label className="check vi-ai-camera" key={c.id}>
        <input type="checkbox" checked={cameraIds.includes(c.id)} disabled={!!busy} onChange={e => edit({ localCameras: e.target.checked ? cameraIds.concat(c.id) : cameraIds.filter(id => id !== c.id) })} />
        <span>{c.name}</span>
      </label>) : cams.map(c => <Field label={c.name} key={c.id}>
        {zoneNames.length ? <Select title={c.name} value={form.mapping[c.id] || ''} options={[{ value: '', label: 'Не подключена' }, ...zoneNames.map(n => ({ value: n, label: n }))]} onChange={v => assign(c.id, v)} /> :
          <input aria-label={'Камера Frigate для ' + c.name} value={form.mapping[c.id] || ''} placeholder="Имя камеры в Frigate" onChange={e => assign(c.id, e.target.value)} autoCapitalize="off" />}
      </Field>)}
      </>}
      <AiTypes labels={labels} selected={form.labels} disabled={!!busy} onChange={v => edit({ labels: v })} />
      <Field label={'Минимальная уверенность · ' + form.minScore + '%'}><input aria-label="Минимальная уверенность" type="range" min="0" max="100" step="1" value={form.minScore} onChange={e => edit({ minScore: Number(e.target.value) })} /></Field>
      {remote && <Field label="Зоны Frigate" hint="Через запятую. Оставьте пустым для всех зон."><input value={zones} placeholder="gate, yard" onChange={e => setZones(e.target.value)} /></Field>}
      <div className="hint-line">{remote && 'Типы объектов и зоны должны быть настроены во Frigate. '}Уведомления включаются отдельно в Viora.</div>
      {error && <div className="note bad" role="alert">{error}</div>}
      <button className="btn primary wide-btn" disabled={!!busy || (form.enabled && ((local && !hasLocal) || (managed && !hasVideo)))} onClick={() => run('save')}>{busy === 'save' ? 'Сохраняю…' : form.enabled && !active ? 'Сохранить и включить' : 'Сохранить'}</button>
    </section>
  </div>;
}

function VioraConnections({ s }) {
  const address = s.publicOrigin || location.origin;
  const [copy, setCopy] = useState((s.settings || {}).preferCopy !== false);
  const [n, setN] = useState(String(s.liveLimit || 8)), [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { await api('PUT', 'live/limit', { limit: Number(n), preferCopy: copy }); toast('Лимит сохранён'); }
    catch (e) { toast(e.message, true); } finally { setBusy(false); }
  };
  return <section className="panel">
    <h3 className="sec">Живой просмотр</h3>
    <Field label="Общий лимит потоков" hint="От 1 до 25 на все устройства. Начните с 8. Остальные камеры показывают снимки. Уменьшение лимита не прерывает открытые потоки.">
      <input aria-label="Общий лимит потоков" type="number" min="1" max="25" value={n} onChange={e => setN(e.target.value)} /></Field>
    <label className="check"><input type="checkbox" checked={copy} disabled={busy} onChange={e => setCopy(e.target.checked)} /> Экономить процессор при просмотре</label>
    <div className="hint-line">Если дополнительный поток в H.265, а основной в H.264, Viora сможет передать основной поток без перекодирования. Это может увеличить расход трафика.</div>
    <button className="btn sm primary" disabled={busy} onClick={save}>Сохранить лимит</button>
    <h3 className="sec" style={{marginTop: 22}}>Подключить устройство</h3>
    <div className="hint-line">Открой Viora по этому адресу. Чтобы пригласить пользователя, перейди в {s.hub?.enabled ?
      '«Настройки → Viora Hub → Аккаунты Hub»' : '«Пользователи и права» в настройках этого регистратора'}.</div>
    <div className="kv"><span>Сервер</span><b style={{overflowWrap:'anywhere'}}>{address}</b></div>
    <button className="btn sm" onClick={async () => { try { await navigator.clipboard.writeText(address); toast('Адрес скопирован'); } catch { askText('Адрес регистратора', address, {readOnly: true}); } }}>Скопировать адрес</button>
  </section>;
}
extCss('vi-analytics', '.vi-ai-verdict{background:var(--field,#8881);border:1px solid #80808045;border-radius:14px;padding:12px 14px;margin-bottom:16px}.vi-ai-verdict p{margin:5px 0 0}.vi-ai-mode{margin:14px 0}.vi-ai-mode button{white-space:normal;min-height:40px}.vi-ai-camera{display:flex;align-items:center;gap:12px;min-height:46px;overflow-wrap:anywhere}.vi-ai-camera input[type=checkbox]{width:22px;height:22px;flex-shrink:0}.vi-ai-head,.vi-ai-labels{display:flex;align-items:center;gap:8px}.vi-ai-head{justify-content:space-between}.vi-ai-head h3.sec{margin-bottom:0}.vi-ai-labels{flex-wrap:wrap;margin:15px 0}.vi-ai-labels button[aria-pressed=false]{color:var(--text2)}.vi-ai-labels button[aria-pressed=true]{background:var(--accent,#3277ea);color:#fff;box-shadow:none}.vi-ai-result{padding:14px 0 0;font-size:14px;line-height:1.45}.vi-ai-result p{font-weight:550;margin:10px 0}.vi-ai-switch{display:flex;align-items:center;flex:0 0 50px;height:30px;border-radius:20px;padding:3px;background:#8887;border:0;cursor:pointer}.vi-ai-switch span{width:24px;height:24px;background:white;border-radius:50%;box-shadow:0 1px 5px #0003}.vi-ai-switch[aria-checked=true]{background:#148c6e;justify-content:flex-end}.vi-ai input[type=range]{accent-color:#148c6e;padding:0}');
