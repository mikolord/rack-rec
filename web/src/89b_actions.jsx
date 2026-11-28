// Правила действий: что делать, когда что-то произошло (Surveillance Station: ActionRule).
// Секция «Правила» в Настройках.
const ACT_TRIGGERS = [
  ['motion', 'Движение'],
  ['object', 'Объект (человек, машина, животное)'],
  ['alarm', 'Тревога (охрана)'],
  ['offline', 'Камера пропала со связи'],
  ['online', 'Камера снова на связи'],
  ['system', 'Проблема регистратора'],
];
const ACT_TYPES = [
  ['light', 'Свет камеры'],
  ['snapshot', 'Снимок'],
  ['bookmark', 'Закладка в архиве'],
  ['notify', 'Уведомление'],
  ['ptz', 'Поворот камеры'],
];
const ACT_CHANNELS = [['telegram', 'Telegram'], ['email', 'Почта'], ['webhook', 'Webhook']];
const ACT_OBJECTS = [['human', 'Человек'], ['vehicle', 'Машина'], ['animal', 'Животное']];

function ActionRules({ s }) {
  const [rules, setRules] = useState(null);
  const [cams, setCams] = useState([]);
  const [runs, setRuns] = useState([]);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState('');
  const [err, setErr] = useState('');
  const load = useCallback(() => {
    api('GET', 'actions/rules').then(r => {
      setRules(r.rules || []);
      setCams(r.cameras || []);
    }).catch(e => setErr(e.message));
    api('GET', 'actions/log').then(r => setRuns(r.runs || [])).catch(() => {});
  }, []);
  useEffect(() => { load(); }, [load]);

  const empty = { name: '', trigger: 'motion', cams: [], objects: [], actions: [{ type: 'light', on: true }], cooldown: 0, enabled: true };
  const start = () => { setErr(''); setDraft({ ...empty, actions: [{ type: 'light', on: true }] }); };
  const edit = r => { setErr(''); setDraft({ ...r, actions: (r.actions || []).map(a => ({ ...a })) }); };

  const patch = p => setDraft(d => ({ ...d, ...p }));
  const patchAction = (i, p) => setDraft(d => { const acts = d.actions.slice(); acts[i] = { ...acts[i], ...p }; return { ...d, actions: acts }; });
  const dropAction = i => setDraft(d => ({ ...d, actions: d.actions.filter((_, j) => j !== i) }));
  const addAction = () => setDraft(d => ({ ...d, actions: [...d.actions, { type: 'snapshot' }] }));
  const toggleCam = cid => setDraft(d => ({ ...d, cams: d.cams.includes(cid) ? d.cams.filter(c => c !== cid) : [...d.cams, cid] }));
  const toggleObject = o => setDraft(d => ({ ...d, objects: d.objects.includes(o) ? d.objects.filter(x => x !== o) : [...d.objects, o] }));
  const toggleChannel = (i, ch) => {
    const cur = draft.actions[i].channels || [];
    const next = cur.includes(ch) ? cur.filter(c => c !== ch) : [...cur, ch];
    patchAction(i, { channels: next.length ? next : ['telegram'] });
  };

  const save = async () => {
    setBusy('save'); setErr('');
    const body = { ...draft, id: undefined };
    const r = draft.id
      ? await api('PUT', 'actions/rules/' + draft.id, body).catch(e => ({ ok: false, error: e.message }))
      : await api('POST', 'actions/rules', body).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) { setErr(r.error || 'Не сохранено'); setBusy(''); return; }
    toast('Правило сохранено');
    setDraft(null);
    load();
    setBusy('');
  };
  const remove = async id => {
    setBusy('del' + id); setErr('');
    const r = await api('DELETE', 'actions/rules/' + id).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) setErr(r.error || 'Не удалось удалить');
    else toast('Правило удалено');
    load();
    setBusy('');
  };
  const toggleOn = async r => {
    await api('PUT', 'actions/rules/' + r.id, { ...r, enabled: !r.enabled }).catch(() => {});
    load();
  };
  const test = async r => {
    setBusy('test' + r.id); setErr('');
    const res = await api('POST', 'actions/rules/' + r.id + '/test', { cam: (r.cams || [])[0] || '' }).catch(e => ({ ok: false, error: e.message }));
    if (res.ok) toast(res.text || 'Правило выполнено'); else setErr(res.error || 'Не выполнено');
    load();
    setBusy('');
  };

  const camName = id => (cams.find(c => c.id === id) || {}).name || id;
  const actName = t => (ACT_TYPES.find(x => x[0] === t) || [t, t])[1];
  const trigName = t => (ACT_TRIGGERS.find(x => x[0] === t) || [t, t])[1];
  const when = t => { const d = new Date(t * 1000); return d.toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }); };
  const admin = !s || !s.user || s.user.role === 'admin';
  if (!admin) return null;

  if (draft) return (
    <section className="panel">
      <h3 className="sec">{draft.id ? 'Изменить правило' : 'Новое правило'}</h3>
      {err && <div className="note bad">{err}</div>}
      <Field label="Название" hint="Например «Свет на движение»">
        <input value={draft.name} maxLength={60} onChange={e => patch({ name: e.target.value })} placeholder="Свет на движение" />
      </Field>
      <Field label="Когда" hint="Что должно произойти, чтобы правило сработало">
        <select value={draft.trigger} onChange={e => patch({ trigger: e.target.value })}>
          {ACT_TRIGGERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </Field>
      {draft.trigger === 'object' && <Field label="Что именно" hint="Пусто — любой объект">
        <div className="chips">
          {ACT_OBJECTS.map(([k, l]) => <button key={k} type="button" className={'chip' + (draft.objects.includes(k) ? ' on' : '')} onClick={() => toggleObject(k)}>{l}</button>)}
        </div>
      </Field>}
      <Field label="Камеры" hint="Пусто — все камеры">
        <div className="chips">
          {cams.length === 0 && <span className="hint-line">Камер пока нет</span>}
          {cams.map(c => <button key={c.id} type="button" className={'chip' + (draft.cams.includes(c.id) ? ' on' : '')} onClick={() => toggleCam(c.id)}>{c.name || c.id}</button>)}
        </div>
      </Field>
      <Field label="Что делать" hint="Действия выполняются по порядку">
        <div className="act-list">
          {draft.actions.map((a, i) => (
            <div className="act-row" key={i}>
              <div className="row">
                <Field label="Действие">
                  <select value={a.type} onChange={e => patchAction(i, { type: e.target.value })}>
                    {ACT_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                </Field>
                {a.type === 'light' && <Field label="Свет">
                  <div className="seg">
                    <button type="button" className={a.on !== false ? 'on' : ''} onClick={() => patchAction(i, { on: true })}>Включить</button>
                    <button type="button" className={a.on === false ? 'on' : ''} onClick={() => patchAction(i, { on: false })}>Выключить</button>
                  </div>
                </Field>}
              </div>
              {a.type === 'notify' && <>
                <Field label="Куда" hint="Если ничего не выбрано — Telegram">
                  <div className="chips">
                    {ACT_CHANNELS.map(([k, l]) => <button key={k} type="button" className={'chip' + (((a.channels || []).includes(k)) ? ' on' : '')} onClick={() => toggleChannel(i, k)}>{l}</button>)}
                  </div>
                </Field>
                <Field label="Текст" hint="Пусто — текст события">
                  <input value={a.text || ''} maxLength={200} onChange={e => patchAction(i, { text: e.target.value })} placeholder="Что случилось" />
                </Field>
              </>}
              {a.type === 'bookmark' && <Field label="Подпись" hint="Пусто — текст события">
                <input value={a.text || ''} maxLength={120} onChange={e => patchAction(i, { text: e.target.value })} placeholder="Отметка в архиве" />
              </Field>}
              {a.type === 'ptz' && <Field label="Пресет" hint="Номер или имя пресета камеры">
                <input value={a.preset || ''} maxLength={64} onChange={e => patchAction(i, { preset: e.target.value })} placeholder="1" />
              </Field>}
              <button type="button" className="btn sm danger" onClick={() => dropAction(i)}>Убрать действие</button>
            </div>
          ))}
          <button type="button" className="btn sm" onClick={addAction}>+ Ещё действие</button>
        </div>
      </Field>
      <Field label="Не чаще, чем раз в" hint="Пауза между срабатываниями, секунды. 0 — без ограничения">
        <input type="number" min={0} max={3600} value={draft.cooldown || 0} onChange={e => patch({ cooldown: +e.target.value || 0 })} inputMode="numeric" />
      </Field>
      <div className="actions">
        <button type="button" className="btn sm" onClick={() => setDraft(null)}>Отмена</button>
        <button type="button" className="btn sm primary" disabled={!!busy} onClick={save}>{busy === 'save' ? 'Сохраняю…' : 'Сохранить'}</button>
      </div>
    </section>
  );

  return (
    <section className="panel">
      <h3 className="sec">Правила действий</h3>
      {err && <div className="note bad">{err}</div>}
      <div className="hint-line">Правило = «когда» + условия + «что сделать». Например: при движении на камере «Двор» включить свет и прислать сообщение в Telegram.</div>
      {rules === null
        ? <div className="hint-line">Загружаю…</div>
        : rules.length === 0
          ? <div className="hint-line">Правил пока нет.</div>
          : rules.map(r => (
            <div className="act-item" key={r.id}>
              <div className="act-head">
                <b>{r.name}</b>
                <button type="button" className={'switch' + (r.enabled ? ' on' : '')} onClick={() => toggleOn(r)} aria-label="Включить или выключить правило"><i /></button>
              </div>
              <div className="kv"><span>Когда</span><b>{trigName(r.trigger)}</b></div>
              <div className="kv"><span>Камеры</span><b>{(r.cams || []).length ? (r.cams || []).map(camName).join(', ') : 'все'}</b></div>
              {(r.objects || []).length > 0 && <div className="kv"><span>Объект</span><b>{r.objects.map(o => (ACT_OBJECTS.find(x => x[0] === o) || [o])[1]).join(', ')}</b></div>}
              <div className="kv"><span>Действия</span><b>{(r.actions || []).map(a => actName(a.type)).join(', ')}</b></div>
              {r.cooldown > 0 && <div className="kv"><span>Пауза</span><b>{r.cooldown} с</b></div>}
              <div className="actions">
                <button type="button" className="btn sm" disabled={!!busy} onClick={() => test(r)}>{busy === 'test' + r.id ? 'Выполняю…' : 'Проверить'}</button>
                <button type="button" className="btn sm" onClick={() => edit(r)}>Изменить</button>
                <button type="button" className="btn sm danger" disabled={!!busy} onClick={() => remove(r.id)}>Удалить</button>
              </div>
            </div>
          ))}
      <div className="actions">
        <button type="button" className="btn sm primary" onClick={start}>+ Новое правило</button>
      </div>
      {runs.length > 0 && <>
        <h3 className="sec" style={{ marginTop: 16 }}>Последние срабатывания</h3>
        {runs.slice(0, 12).map((r, i) => (
          <div className="kv" key={i}>
            <span>{when(r.t)} · {r.rule}{r.camName ? ' · ' + r.camName : ''}</span>
            <b style={{ fontWeight: 500 }}>{(r.actions || []).map(a => a.text).join('; ')}</b>
          </div>
        ))}
      </>}
    </section>
  );
}
ActionRules.section = 'rules';
EXT.settings.push(ActionRules);
