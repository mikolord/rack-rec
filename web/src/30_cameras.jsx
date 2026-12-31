function Tile({ cam, onOpen }) {
  const [src, setSrc] = useState(null);
  const [bad, setBad] = useState(false);
  useEffect(() => {
    let dead = false, timer = null;
    const load = () => {
      if (document.hidden || !cam.enabled) { timer = setTimeout(load, 5000); return; }
      const url = '/api/cameras/' + cam.id + '/snapshot.jpg?t=' + Date.now();
      const im = new Image();
      im.onload = () => { if (!dead) { setSrc(url); setBad(false); timer = setTimeout(load, 20000); } };
      im.onerror = () => { if (!dead) { setBad(true); timer = setTimeout(load, 30000); } };
      im.src = url;
    };
    load();
    return () => { dead = true; clearTimeout(timer); };
  }, [cam.id, cam.enabled, cam.url, cam.user]);

  const state = !cam.enabled ? 'off' : cam.online === false ? 'bad' : cam.online ? 'on' : '';
  return (
    <div className="tile" onClick={onOpen} role="button" tabIndex={0} onKeyDown={e => { if (e.key === 'Enter') onOpen(); }}>
      <div className="shot">
        {src && !bad && <img className="frame" src={src} alt={cam.name} />}
        {(!src || bad) && <div className="none">
          <Icon n={bad || cam.online === false ? 'off' : 'camera'} />
          <div>{!cam.enabled ? 'Камера выключена' : bad ? (cam.error || 'Нет кадра') : 'Получаю кадр…'}</div>
        </div>}
        {cam.live && <span className="live-chip">LIVE</span>}
        {cam.rec && cam.rec.state === 'recording' && <span className="rec-chip"><i />REC</span>}
        {cam.motionState && cam.motionState.moving && <span className="motion-chip">ДВИЖЕНИЕ</span>}
      </div>
      <div className="bar">
        <span className={'dot ' + (state === 'on' ? 'on' : state === 'bad' ? 'off' : '')} />
        <b>{cam.name}</b>
        {cam.demo && <span className="badge">демо</span>}
        {cam.width ? <span className="mono">{cam.height}p{cam.fps ? ' · ' + cam.fps : ''}</span> : null}
      </div>
    </div>
  );
}

// Add / edit a camera. Editing: leave the password blank to keep the saved one.
function CameraForm({ cam, onClose, onSaved }) {
  const edit = !!cam;
  const [f, setF] = useState({ name: cam ? cam.name : '', url: cam ? cam.url : '', sub: cam ? cam.sub : '', user: cam ? cam.user : '', password: '', transport: cam ? cam.transport : 'tcp', enabled: cam ? cam.enabled : true, record: cam ? cam.record || 'off' : 'off', schedule: cam ? cam.schedule : null, motion: cam && cam.motion ? cam.motion : { source: 'off', sens: 5 }, guard: cam ? cam.guard || 'off' : 'off', zones: cam ? cam.zones || [] : [], light: cam ? cam.light || null : null, audio_rec: cam ? !!cam.audioRec : false, quota_gb: cam && cam.quotaGb ? cam.quotaGb : '', pre_rec: cam && cam.preRec !== undefined ? cam.preRec : 10, post_rec: cam && cam.postRec !== undefined ? cam.postRec : 20 });
  const [busy, setBusy] = useState('');
  const [res, setRes] = useState(null);
  const [confirmDel, setConfirmDel] = useState(false);
  const [mode, setMode] = useState('onvif');      // a new camera: ONVIF (the usual NVR way) | RTSP link | demo
  const set = k => e => { setF({ ...f, [k]: e.target.value }); setRes(null); };

  const check = async () => {
    setBusy('check'); setRes(null);
    try { setRes(await api('POST', 'cameras/test', { ...f, id: cam && cam.id })); }
    catch (e) { setRes({ ok: false, error: e.message }); }
    setBusy('');
  };
  const save = async (force) => {
    setBusy('save');
    try {
      const r = edit ? await api('PUT', 'cameras/' + cam.id, f) : await api('POST', 'cameras', { ...f, force: !!force });
      if (r.ok === false) { setRes({ ok: false, error: r.error, canForce: r.canForce }); setBusy(''); return; }
      toast(edit ? 'Сохранено' : 'Камера добавлена'); onSaved(r.camera);
    } catch (e) { setRes({ ok: false, error: e.message }); }
    setBusy('');
  };
  const del = async () => {
    setBusy('del');
    try {
      // a dangerous action: with the second password on, the server asks for it once more
      await apiConfirm('DELETE', 'cameras/' + cam.id, null, 'Введите пароль, чтобы удалить камеру');
      toast('Камера удалена'); onSaved(null);
    }
    catch (e) { toast(e.message, true); setBusy(''); }
  };

  const conn = f.url !== 'demo://test' && <>
    <Field label="Адрес потока" hint="Например rtsp://192.168.1.50:554/stream1. Путь потока у каждой марки свой, он есть в инструкции камеры.">
      <input value={f.url} onChange={set('url')} placeholder="rtsp://192.168.1.50:554/stream1" inputMode="url" autoCapitalize="off" autoCorrect="off" spellCheck="false" />
    </Field>
    <Field label="Лёгкий поток для превью (необязательно)" hint="Дополнительный поток с маленьким разрешением: из него плитки, лента и детектор движения.">
      <input value={f.sub} onChange={set('sub')} placeholder="rtsp://192.168.1.50:554/stream2" inputMode="url" autoCapitalize="off" autoCorrect="off" spellCheck="false" />
    </Field>
    <div className="row">
      <Field label="Логин"><input value={f.user} onChange={set('user')} autoCapitalize="off" autoCorrect="off" autoComplete="off" /></Field>
      <Field label="Пароль"><input type="password" value={f.password} onChange={set('password')} autoComplete="new-password" placeholder={edit && cam.hasPassword ? 'не менять' : ''} /></Field>
    </div>
    <Field group label="Транспорт" hint="TCP надёжнее. UDP — только если камера с TCP не дружит.">
      <div className="seg">{[['tcp', 'TCP'], ['udp', 'UDP']].map(([k, l]) =>
        <button key={k} type="button" className={f.transport === k ? 'on' : ''} onClick={() => { setF({ ...f, transport: k }); setRes(null); }}>{l}</button>)}</div>
    </Field>
    <div className="actions" style={{ justifyContent: 'flex-start', marginTop: 0 }}><button type="button" className="btn sm" disabled={!!busy || !f.url} onClick={check}>{busy === 'check' ? 'Проверяю…' : 'Проверить связь'}</button></div>
  </>;
  const recHint = f.record === 'continuous' ? 'Пишет без перерыва кусками по 5 минут, без перекодирования. Старое удаляется само по сроку хранения.' : f.record === 'motion' ? 'В архиве остаётся только само событие с запасом до и после: тишина вырезается точно.' : f.record === 'schedule' ? 'Режим меняется сам по дням и времени.' : 'Камеру можно смотреть вживую, но в архив она не пишется.';
  const detHint = f.motion.source === 'camera' ? 'Движение сообщает сама камера (ONVIF): почти не нагружает регистратор. Зоны охраны тогда задаются в камере.' : f.motion.source === 'video' ? 'Viora смотрит лёгкий поток камеры и ищет изменения.' : f.record === 'motion' || f.guard !== 'off' ? 'Для записи по движению и охраны включится детектор Viora.' : 'События движения не записываются.';
  return (
    <Sheet title={edit ? cam.name : 'Добавить камеру'} onClose={onClose}>
      {!edit && <div className="seg wide" style={{ marginBottom: 14 }}>{[['onvif', 'ONVIF'], ['rtsp', 'RTSP-ссылка'], ['demo', 'Демо']].map(([k, l]) =>
        <button key={k} className={mode === k ? 'on' : ''} onClick={() => { setMode(k); setRes(null); setF({ ...f, url: k === 'demo' ? 'demo://test' : (f.url === 'demo://test' ? '' : f.url), name: k === 'demo' ? (f.name || 'Демо') : f.name }); }}>{l}</button>)}</div>}
      {!edit && mode === 'onvif' ? <ConnectBody manual onAdded={() => onSaved(null)} /> : <>
      {edit ? <div className="cf-hero">
        <img src={`/api/cameras/${cam.id}/snapshot.jpg`} alt="" onError={e => { e.currentTarget.style.visibility = 'hidden'; }} />
        <div className="cf-hero-r">
          <Field label="Название"><input value={f.name} onChange={set('name')} /></Field>
          <label className="check"><input type="checkbox" checked={f.enabled} onChange={e => setF({ ...f, enabled: e.target.checked })} /> Камера включена</label>
        </div>
      </div> : <>
        {f.url !== 'demo://test' && <Field group label="Шаблон адреса по марке" hint="Подставит типичный путь потока. Адрес камеры впиши вместо IP-КАМЕРЫ.">
          <Select value="" placeholder="Выбрать марку" title="Марка камеры" onChange={t => {
            if (!t) return;
            const m = f.url.match(/^(?:rtsp:\/\/)?(?:[^@/]*@)?([^/:]+)(?::(\d+))?/);
            const host = m && m[1] ? m[1] : 'IP-КАМЕРЫ';
            setF({ ...f, url: 'rtsp://' + host + ':' + (m && m[2] ? m[2] : '554') + t }); setRes(null);
          }} options={(window.RR_TEMPLATES || []).map(t => ({ value: t.path, label: t.name, sub: t.path }))} />
        </Field>}
        <Field label="Название"><input value={f.name} onChange={set('name')} placeholder="Двор" autoFocus /></Field>
        {conn}
      </>}
      {edit && cam.rec && cam.rec.state === 'error' && <div className="note bad">Запись: {cam.rec.error}{cam.rec.restarts ? ` (перезапусков: ${cam.rec.restarts})` : ''}</div>}

      <CfGroup title="Запись" icon="film" color="#ff3b30" open>
        <Field group label="Запись в архив" hint={recHint}>
          <div className="seg wide">{[['off', 'Выкл'], ['continuous', 'Всегда'], ['motion', 'Движение'], ['schedule', 'Расписание']].map(([k, l]) =>
            <button key={k} type="button" className={f.record === k ? 'on' : ''} onClick={() => setF({ ...f, record: k, schedule: f.schedule || { default: 'motion', rules: [{ days: [0, 1, 2, 3, 4], from: '08:00', to: '20:00', mode: 'continuous' }] } })}>{l}</button>)}</div>
        </Field>
        {f.record === 'schedule' && <ScheduleEditor v={f.schedule} onChange={v => setF({ ...f, schedule: v })} />}
        {(f.record === 'motion' || f.record === 'schedule') && <div className="row">
          <Field label="До события, с" hint="Сколько секунд до события остаётся в архиве">
            <input type="number" min="0" max="120" value={f.pre_rec} onChange={e => setF({ ...f, pre_rec: Math.max(0, Math.min(120, +e.target.value || 0)) })} inputMode="numeric" />
          </Field>
          <Field label="После события, с" hint="Сколько секунд после события остаётся в архиве">
            <input type="number" min="0" max="600" value={f.post_rec} onChange={e => setF({ ...f, post_rec: Math.max(0, Math.min(600, +e.target.value || 0)) })} inputMode="numeric" />
          </Field>
        </div>}
        <Field group label="Записывать звук" hint={edit && !cam.hasAudio ? 'У этой камеры звука нет — включать нечего.' : 'Звук пишется в тот же файл, что и видео.'}>
          <label className="check"><input type="checkbox" disabled={edit && !cam.hasAudio} checked={!!f.audio_rec} onChange={e => setF({ ...f, audio_rec: e.target.checked })} /> Писать звук вместе с видео</label>
        </Field>
        <Field label="Квота архива этой камеры, ГБ" hint="Сколько места может занять архив этой камеры. Когда квота превышена, самые старые ролики удаляются. Пусто — общие правила хранения.">
          <input type="number" min="0.1" step="0.5" inputMode="decimal" value={f.quota_gb} placeholder="например, 100"
            onChange={e => setF({ ...f, quota_gb: e.target.value })} />
        </Field>
      </CfGroup>

      <CfGroup title="Охрана и движение" icon="shield" color="#34c759" open>
        <Field group label="Охранять камеру" hint="Режим охраны («Дома» / «Ушёл») включается кнопкой на вкладке «Просмотр». Тревога приходит в Telegram даже в тихие часы.">
          <Select title="Охранять камеру" value={f.guard} onChange={v => setF({ ...f, guard: v })} options={GUARD_ROLE} />
        </Field>
        <Field group label="Детектор движения" hint={detHint}>
          <div className="seg wide">{[['off', 'Выключен'], ['video', 'Viora'], ['camera', 'Камеры']].map(([k, l]) =>
            <button key={k} type="button" className={f.motion.source === k ? 'on' : ''} onClick={() => setF({ ...f, motion: { ...f.motion, source: k } })}>{l}</button>)}</div>
        </Field>
        {f.motion.source !== 'camera' && (f.motion.source === 'video' || f.guard !== 'off' || f.record === 'motion') && <>
          {f.motion.source === 'video' && <Field label={`Чувствительность: ${f.motion.sens}`} hint="Больше — замечает мелочи (и ветки на ветру), меньше — только крупное.">
            <input type="range" min="1" max="10" value={f.motion.sens} onChange={e => setF({ ...f, motion: { ...f.motion, sens: +e.target.value } })} />
          </Field>}
          {edit && <Field group label={'Зоны охраны' + (f.zones.length ? ' · ' + f.zones.length : '')} hint="Движение считается только внутри зон: например калитка и дорожка, но не улица за забором.">
            <ZoneEditor camId={cam.id} zones={f.zones} onChange={z => setF({ ...f, zones: z })} />
          </Field>}
          {edit && f.motion.source === 'video' && <Field group label={`Не замечать здесь${(f.motion.mask || []).length ? ' · ' + f.motion.mask.length : ''}`}>
            <MaskEditor camId={cam.id} mask={f.motion.mask || []} onChange={m => setF({ ...f, motion: { ...f.motion, mask: m } })} />
          </Field>}
        </>}
      </CfGroup>

      {edit && <CfGroup title="Свет и ночь" icon="bulb" color="#ff9f0a"><LightSection cam={cam} f={f} setF={setF} /></CfGroup>}
      {edit && <CfGroup title="Видео" icon="camera" color="#5856d6"><ExtList list={EXT.camera} section="video" cam={cam} /></CfGroup>}
      {edit && <CfGroup title="Подключение" icon="net" color="#007aff">{conn}</CfGroup>}
      {edit && <CfGroup title="О камере" icon="info" color="#8e8e93"><ExtList list={EXT.camera} section="about" cam={cam} /></CfGroup>}

      {res && res.ok && <div className="note good">Камера отвечает: {res.codec ? res.codec.toUpperCase() : '?'}, {res.width}×{res.height}{res.fps ? ', ' + res.fps + ' к/с' : ''}{res.audio ? ', есть звук' : ''}.{res.codec && res.codec !== 'h264' ? ' Для просмотра в браузере поток будет перекодироваться (нагрузка на процессор).' : ''}</div>}
      {res && res.ok === false && <div className="note bad">{res.error}</div>}
      {edit && confirmDel && <p className="note">При удалении «{cam.name}» Viora уберёт её события движения, аналитику и снимки. Файлы записей останутся на диске до штатной очистки. Устройство не изменится.</p>}
      <div className="actions">
        {edit && (confirmDel
          ? <button className="btn danger" disabled={!!busy} onClick={del}>Точно удалить</button>
          : <button className="btn danger" onClick={() => setConfirmDel(true)}>Удалить</button>)}
        <span style={{ flex: 1 }} />
        {res && res.canForce
          ? <button className="btn primary" disabled={!!busy} onClick={() => save(true)}>Добавить всё равно</button>
          : <button className="btn primary" disabled={!!busy || !f.name || !f.url} onClick={() => save(false)}>{busy === 'save' ? 'Сохраняю…' : edit ? 'Сохранить' : 'Добавить'}</button>}
      </div>
      </>}
    </Sheet>
  );
}

// a group of the camera settings, like a section of iPhone Settings; closed ones open on tap
function CfGroup({ title, icon, color, open: start, children }) {
  const [open, setOpen] = useState(!!start);
  return <section className={'cf-group' + (open ? ' open' : '')}>
    <button type="button" className="cf-head" onClick={() => setOpen(!open)} aria-expanded={open}>
      <SetTile icon={icon} color={color} /><span>{title}</span><Icon n="chev" />
    </button>
    {open && <div className="cf-body">{children}</div>}
  </section>;
}
// Draw rectangles on a snapshot where motion must not count (trees, a road, a flag) — Frigate / Dahua «motion mask».
function MaskEditor({ camId, mask, onChange }) {
  const box = useRef(null);
  const [draft, setDraft] = useState(null);
  const at = e => { const r = box.current.getBoundingClientRect(); return [Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)), Math.max(0, Math.min(1, (e.clientY - r.top) / r.height))]; };
  const down = e => { e.preventDefault(); box.current.setPointerCapture(e.pointerId); const p = at(e); setDraft([p, p]); };
  const move = e => { if (draft) setDraft([draft[0], at(e)]); };
  const up = () => {
    if (!draft) return;
    const [[x1, y1], [x2, y2]] = draft;
    const r = [Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1)];
    setDraft(null);
    if (r[2] > 0.02 && r[3] > 0.02 && mask.length < 8) onChange([...mask, r.map(v => Math.round(v * 1e4) / 1e4)]);
  };
  const pct = v => (v * 100) + '%';
  const d = draft && [Math.min(draft[0][0], draft[1][0]), Math.min(draft[0][1], draft[1][1]), Math.abs(draft[1][0] - draft[0][0]), Math.abs(draft[1][1] - draft[0][1])];
  return (
    <div className="mask-ed">
      <div ref={box} className="mask-box" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => setDraft(null)}>
        <img src={`/api/cameras/${camId}/snapshot.jpg`} alt="" draggable="false" />
        {mask.map((r, i) => <div key={i} className="mask-r" style={{ left: pct(r[0]), top: pct(r[1]), width: pct(r[2]), height: pct(r[3]) }}>
          <button type="button" onPointerDown={e => e.stopPropagation()} onClick={() => onChange(mask.filter((_, j) => j !== i))} aria-label="Убрать">×</button></div>)}
        {d && <div className="mask-r draft" style={{ left: pct(d[0]), top: pct(d[1]), width: pct(d[2]), height: pct(d[3]) }} />}
      </div>
      <div className="row" style={{ alignItems: 'center', marginTop: 6 }}>
        <span className="hint-line" style={{ padding: 0 }}>Проведи по кадру, чтобы закрыть область (до 8). Там движение не считается.</span>
        {mask.length > 0 && <button type="button" className="btn sm" style={{ flex: 'none' }} onClick={() => onChange([])}>Очистить</button>}
      </div>
    </div>
  );
}

// Weekly recording plan (Dahua «расписание записи»): a default mode + rules «these days, from–to, this mode»; the last matching rule wins.
const DAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];
const MODE_OPTS = [['continuous', 'постоянно'], ['motion', 'по движению'], ['off', 'не писать']];
const MODE_SEL = [
  { value: 'continuous', label: 'Писать постоянно', dot: 'rec' },
  { value: 'motion', label: 'Писать по движению', dot: 'on' },
  { value: 'off', label: 'Не писать', dot: 'idle' }];
function ScheduleEditor({ v, onChange }) {
  const s = v || { default: 'motion', rules: [] };
  const set = (i, patch) => onChange({ ...s, rules: s.rules.map((r, j) => j === i ? { ...r, ...patch } : r) });
  return (
    <div className="sched">
      <Field group label="Всё остальное время">
        <Select value={s.default} title="Всё остальное время" onChange={v => onChange({ ...s, default: v })} options={MODE_SEL} />
      </Field>
      {s.rules.map((r, i) => <div key={i} className="sched-rule">
        <div className="sched-top">
          <span className="sched-n">Правило {i + 1}</span>
          <button type="button" className="btn sm danger" onClick={() => onChange({ ...s, rules: s.rules.filter((_, j) => j !== i) })}>Убрать</button>
        </div>
        <div className="sched-days">{DAYS.map((d, n) => <button key={n} type="button" className={r.days.includes(n) ? 'on' : ''} aria-pressed={r.days.includes(n)}
          onClick={() => set(i, { days: r.days.includes(n) ? r.days.filter(x => x !== n) : [...r.days, n].sort() })}>{d}</button>)}</div>
        <div className="sched-grid">
          <Field group label="С"><TimeField title="Начало" value={r.from} onChange={v => set(i, { from: v })} /></Field>
          <Field group label="До"><TimeField title="Конец" value={r.to} onChange={v => set(i, { to: v })} /></Field>
          <Field group label="Режим"><Select value={r.mode} title="Режим записи" onChange={v => set(i, { mode: v })} options={MODE_SEL} /></Field>
        </div>
      </div>)}
      {s.rules.length < 12 && <button type="button" className="btn sm" onClick={() => onChange({ ...s, rules: [...s.rules, { days: [5, 6], from: '00:00', to: '23:59', mode: 'continuous' }] })}><Icon n="plus" /> Правило</button>}
      <div className="hint-line">Если правила пересекаются, действует нижнее. Время «до» меньше «с» — значит через полночь (например 22:00–06:00).</div>
    </div>
  );
}
