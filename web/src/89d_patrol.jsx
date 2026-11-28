// Обход пресетов, авто-поворот и пресеты по расписанию (Surveillance Station: PTZ patrol).
// Секция «Поворот камер» в Настройках.
extCss('patrol', `
.pz-item { display: grid; gap: 6px; padding: 10px 0; border-bottom: 1px solid var(--line2); }
.pz-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.pz-head b { min-width: 0; overflow-wrap: anywhere; }
.pz-presets { display: flex; flex-wrap: wrap; gap: 6px; }
.pz-row { display: flex; gap: 10px; flex-wrap: wrap; }
.pz-row > * { flex: 1 1 140px; min-width: 0; }
`);

function PatrolPanel({ s }) {
  const [data, setData] = useState(null);
  const [plan, setPlan] = useState([]);
  const [draft, setDraft] = useState(null);
  const [planDraft, setPlanDraft] = useState(null);
  const [presets, setPresets] = useState([]);
  const [busy, setBusy] = useState('');
  const [err, setErr] = useState('');

  const load = useCallback(() => {
    api('GET', 'patrol').then(r => setData(r)).catch(e => setErr(e.message));
    api('GET', 'patrol/plan').then(r => setPlan(r.plan || [])).catch(() => {});
  }, []);
  useEffect(() => { load(); }, [load]);

  const cams = (data && data.cameras) || [];
  const camName = id => (cams.find(c => c.id === id) || {}).name || id || '';
  const modes = (data && data.modes) || [{ id: 'cycle', text: 'По кругу' }, { id: 'back', text: 'Туда-обратно' }, { id: 'auto', text: 'Авто-поворот' }];
  const when = t => new Date(t * 1000).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });

  // the presets of the camera: asked from the camera itself when it is not cached yet
  const loadPresets = async cid => {
    if (!cid) { setPresets([]); return; }
    const cam = cams.find(c => c.id === cid);
    if (cam && cam.presets && cam.presets.length) { setPresets(cam.presets); return; }
    try {
      const info = await api('GET', 'cameras/' + cid + '/ptz');
      setPresets(info && info.presets ? info.presets : []);
    } catch (e) { setPresets([]); }
  };

  const start = () => { setErr(''); setDraft({ cam: '', presets: [], mode: 'cycle', dwell: 30, enabled: true }); };
  const edit = r => { setErr(''); setDraft({ ...r, presets: (r.presets || []).slice() }); loadPresets(r.cam); };
  const patch = p => setDraft(d => ({ ...d, ...p }));
  const togglePreset = tok => setDraft(d => ({ ...d, presets: d.presets.includes(tok) ? d.presets.filter(x => x !== tok) : [...d.presets, tok] }));

  const save = async () => {
    setBusy('save'); setErr('');
    const body = { ...draft, id: undefined };
    const r = draft.id
      ? await api('PUT', 'patrol/' + draft.id, body).catch(e => ({ ok: false, error: e.message }))
      : await api('POST', 'patrol', body).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) { setErr(r.error || 'Не сохранено'); setBusy(''); return; }
    toast('Маршрут сохранён');
    setDraft(null);
    load();
    setBusy('');
  };
  const remove = async id => {
    setBusy('del' + id); setErr('');
    const r = await api('DELETE', 'patrol/' + id).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) setErr(r.error || 'Не удалось удалить');
    else toast('Маршрут удалён');
    load();
    setBusy('');
  };
  const toggleRun = async r => {
    setBusy('run' + r.id);
    await api('POST', 'patrol/' + r.id + (r.running ? '/stop' : '/start')).catch(e => setErr(e.message));
    load();
    setBusy('');
  };

  // the schedule of the presets
  const savePlan = async () => {
    setBusy('plan'); setErr('');
    const r = await api('PUT', 'patrol/plan', { plan: planDraft }).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) { setErr(r.error || 'Не сохранено'); setBusy(''); return; }
    toast('Расписание сохранено');
    setPlanDraft(null);
    load();
    setBusy('');
  };
  const patchPlan = (i, p) => setPlanDraft(list => list.map((row, j) => (j === i ? { ...row, ...p } : row)));

  const admin = !s || !s.user || s.user.role === 'admin';
  if (!admin) return null;
  const presetName = tok => {
    for (const c of cams) { const p = (c.presets || []).find(x => x.token === tok); if (p) return p.name || tok; }
    return tok;
  };

  if (draft) return (
    <section className="panel">
      <h3 className="sec">{draft.id ? 'Изменить маршрут' : 'Новый маршрут обхода'}</h3>
      {err && <div className="note bad">{err}</div>}
      <Field label="Камера" hint="Поворотные камеры отмечены значком">
        <select value={draft.cam} onChange={e => { patch({ cam: e.target.value }); loadPresets(e.target.value); }}>
          <option value="">Выберите камеру</option>
          {cams.map(c => <option key={c.id} value={c.id}>{c.name || c.id}{c.ptz ? '' : ' — не поворотная'}</option>)}
        </select>
      </Field>
      <Field label="Позиции" hint="По очереди: сначала выбранная, потом следующая">
        <div className="pz-presets">
          {presets.length === 0 && <span className="hint-line">Позиций нет: они записаны в самой камере</span>}
          {presets.map(p => (
            <button key={p.token} type="button" className={'chip' + (draft.presets.includes(p.token) ? ' on' : '')}
              onClick={() => togglePreset(p.token)}>{p.name || p.token}</button>
          ))}
        </div>
      </Field>
      <div className="pz-row">
        <Field label="Режим">
          <select value={draft.mode} onChange={e => patch({ mode: e.target.value })}>
            {modes.map(m => <option key={m.id} value={m.id}>{m.text}</option>)}
          </select>
        </Field>
        <Field label="Стоять на позиции, с" hint="Пауза между переходами">
          <input type="number" min={5} max={3600} value={draft.dwell || 30} inputMode="numeric"
            onChange={e => patch({ dwell: +e.target.value || 30 })} />
        </Field>
      </div>
      <div className="actions">
        <button type="button" className="btn sm" onClick={() => setDraft(null)}>Отмена</button>
        <button type="button" className="btn sm primary" disabled={!!busy} onClick={save}>{busy === 'save' ? 'Сохраняю…' : 'Сохранить'}</button>
      </div>
    </section>
  );

  if (planDraft) return (
    <section className="panel">
      <h3 className="sec">Расписание позиций</h3>
      {err && <div className="note bad">{err}</div>}
      <div className="hint-line">В указанное время камера сама повернётся на выбранную позицию.</div>
      {planDraft.map((row, i) => (
        <div className="pz-item" key={i}>
          <div className="pz-row">
            <Field label="Камера">
              <select value={row.cam} onChange={e => patchPlan(i, { cam: e.target.value })}>
                <option value="">Выберите камеру</option>
                {cams.map(c => <option key={c.id} value={c.id}>{c.name || c.id}</option>)}
              </select>
            </Field>
            <Field label="Позиция">
              <input value={row.preset || ''} maxLength={64} onChange={e => patchPlan(i, { preset: e.target.value })}
                placeholder="Номер или имя позиции" />
            </Field>
          </div>
          <div className="pz-row">
            <Field label="С часа">
              <input type="number" min={0} max={24} step={0.5} value={row.from ?? 0} inputMode="numeric"
                onChange={e => patchPlan(i, { from: +e.target.value })} />
            </Field>
            <Field label="До часа">
              <input type="number" min={0} max={24} step={0.5} value={row.to ?? 0} inputMode="numeric"
                onChange={e => patchPlan(i, { to: +e.target.value })} />
            </Field>
            <button type="button" className="btn sm danger" onClick={() => setPlanDraft(list => list.filter((_, j) => j !== i))}>Убрать</button>
          </div>
        </div>
      ))}
      <div className="actions">
        <button type="button" className="btn sm" onClick={() => setPlanDraft(list => [...list, { cam: '', preset: '', from: 8, to: 20 }])}>+ Ещё правило</button>
      </div>
      <div className="actions">
        <button type="button" className="btn sm" onClick={() => setPlanDraft(null)}>Отмена</button>
        <button type="button" className="btn sm primary" disabled={!!busy} onClick={savePlan}>{busy === 'plan' ? 'Сохраняю…' : 'Сохранить'}</button>
      </div>
    </section>
  );

  const routes = (data && data.routes) || [];
  return (
    <section className="panel">
      <h3 className="sec">Обход позиций</h3>
      {err && <div className="note bad">{err}</div>}
      <div className="hint-line">Камера сама переходит с позиции на позицию: по кругу, туда-обратно или медленно вращается. Маршрут работает, пока он включён.</div>
      {!data && <div className="hint-line">Загружаю…</div>}
      {data && routes.length === 0 && <div className="hint-line">Маршрутов пока нет.</div>}
      {routes.map(r => (
        <div className="pz-item" key={r.id}>
          <div className="pz-head">
            <b>{camName(r.cam)}</b>
            <span className={'jr-cat ' + (r.running ? '' : 'warn')}>{r.running ? 'идёт' : 'остановлен'}</span>
          </div>
          <div className="kv"><span>Режим</span><b>{r.modeText}</b></div>
          <div className="kv"><span>Пауза</span><b>{r.dwell} с</b></div>
          <div className="kv"><span>Позиции</span><b>{(r.presets || []).map(presetName).join(', ')}</b></div>
          <div className="actions">
            <button type="button" className="btn sm" disabled={!!busy} onClick={() => toggleRun(r)}>
              {busy === 'run' + r.id ? '…' : (r.running ? 'Остановить' : 'Запустить')}</button>
            <button type="button" className="btn sm" onClick={() => edit(r)}>Изменить</button>
            <button type="button" className="btn sm danger" disabled={!!busy} onClick={() => remove(r.id)}>Удалить</button>
          </div>
        </div>
      ))}
      <div className="actions">
        <button type="button" className="btn sm primary" onClick={start}>+ Новый маршрут</button>
      </div>

      <h3 className="sec" style={{ marginTop: 16 }}>Позиции по расписанию</h3>
      <div className="hint-line">В указанное время камера сама повернётся на нужную позицию (например, ночью — на ворота, днём — на въезд).</div>
      {plan.length === 0 && <div className="hint-line">Расписания пока нет.</div>}
      {plan.map((row, i) => (
        <div className="kv" key={i}>
          <span>{camName(row.cam)}</span>
          <b style={{ fontWeight: 500 }}>{row.preset} · с {row.from} до {row.to} ч</b>
        </div>
      ))}
      <div className="actions">
        <button type="button" className="btn sm" onClick={() => setPlanDraft(plan.map(r => ({ ...r })))}>
          {plan.length ? 'Изменить расписание' : '+ Задать расписание'}</button>
      </div>
    </section>
  );
}
PatrolPanel.section = 'ptz';
EXT.settings.push(PatrolPanel);
