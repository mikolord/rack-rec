// «Свет и ночь»: day / night / auto (the camera's IR-cut filter) and its lights (commands the camera lists itself), with
// automation: off / always / on motion / on motion only at night. Panel in the camera settings and a quick panel in the live view.
const IRCUT = [['AUTO', 'Авто'], ['ON', 'День'], ['OFF', 'Ночь']];
const LIGHT_MODES = [
  { value: 'off', label: 'Не включать сам', sub: 'только кнопкой в просмотре' },
  { value: 'motion', label: 'При движении', sub: 'включится и погаснет после' },
  { value: 'night', label: 'Ночью при движении', sub: 'с 20:00 до 7:00' },
  { value: 'always', label: 'Всегда', sub: 'держать включённым' },
];

function useLight(cam) {
  const [d, setD] = useState(null);
  const load = useCallback(refresh => api('GET', `cameras/${cam.id}/light${refresh ? '?refresh=1' : ''}`).then(setD).catch(e => setD({ ok: false, error: e.message })), [cam.id]);
  useEffect(() => { load(); }, [load]);
  const op = async body => {
    const r = await api('POST', `cameras/${cam.id}/light`, body).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) toast(r.error, true);
    return r.ok;
  };
  return [d, load, op];
}

// pairs of commands: «Подсветка» -> {on: 'tt:Light|On', off: 'tt:Light|Off'}
function lightPairs(d) {
  const by = {};
  for (const a of (d && d.aux) || []) {
    const k = a.name;
    by[k] = by[k] || { name: k };
    if (a.state === 'on') by[k].on = a.cmd; else if (a.state === 'off') by[k].off = a.cmd; else by[k].on = by[k].on || a.cmd;
  }
  const out = Object.values(by);
  for (const r of (d && d.relays) || []) out.push({ name: 'Реле ' + r.token, relay: r.token });
  return out;
}

function IrSeg({ d, op, onDone }) {
  const [mode, setMode] = useState(d.ircut.mode);
  return <div className="seg wide">{IRCUT.filter(([k]) => d.ircut.modes.includes(k)).map(([k, l]) =>
    <button key={k} type="button" className={mode === k ? 'on' : ''} onClick={async () => { const was = mode; setMode(k); if (!await op({ op: 'ircut', mode: k })) setMode(was); else onDone && onDone(); }}>{l}</button>)}</div>;
}

// in the camera settings: night mode now + what the light does by itself
function LightSection({ cam, f, setF }) {
  const [d, load, op] = useLight(cam);
  const pairs = lightPairs(d);
  const lt = f.light || { mode: 'off', kind: 'aux', on: '', off: '', token: '', hold: 30 };
  const set = patch => setF({ ...f, light: { ...lt, ...patch } });
  const cur = pairs.find(p => (p.relay && p.relay === lt.token) || (p.on && p.on === lt.on)) || pairs[0];
  const pick = p => p ? set({ kind: p.relay ? 'relay' : 'aux', token: p.relay || '', on: p.on || '', off: p.off || '' }) : null;
  useEffect(() => { if (pairs.length && !lt.on && !lt.token) pick(pairs[0]); }, [pairs.length]);
  if (!d) return <div className="hint-line">Спрашиваю камеру…</div>;
  if (!d.ok) return <div className="note">{d.error}<button type="button" className="btn sm" style={{ marginLeft: 8 }} onClick={() => load(true)}>Ещё раз</button></div>;
  return <>
    {d.ircut ? <Field group label="Режим дня и ночи" hint="«Авто» — камера сама переходит в ночной чёрно-белый режим, когда темнеет. Меняется в камере сразу.">
      <IrSeg d={d} op={op} />
    </Field> : <div className="hint-line">Камера не даёт переключать день/ночь по ONVIF.</div>}
    {pairs.length > 0 ? <>
      {pairs.length > 1 && <Field group label="Какой свет"><Select title="Свет камеры" value={pairs.indexOf(cur)} onChange={i => pick(pairs[+i])}
        options={pairs.map((p, i) => ({ value: i, label: p.name, icon: 'bulb' }))} /></Field>}
      <Field group label="Включать сам"><Select title="Когда включать свет" value={lt.mode} onChange={v => set({ mode: v })} options={LIGHT_MODES} /></Field>
      {(lt.mode === 'motion' || lt.mode === 'night') && <Field group label="Гаснет после движения через"><Stepper label="Задержка" unit="с" min={5} max={600} step={5} value={lt.hold || 30} onChange={v => set({ hold: v })} /></Field>}
      <div className="row light-test">
        <button type="button" className="btn sm" onClick={() => op(cur.relay ? { op: 'relay', token: cur.relay, on: true } : { op: 'aux', cmd: cur.on })}><Icon n="bulb" /> Включить</button>
        {(cur.off || cur.relay) && <button type="button" className="btn sm" onClick={() => op(cur.relay ? { op: 'relay', token: cur.relay, on: false } : { op: 'aux', cmd: cur.off })}>Выключить</button>}
      </div>
    </> : <div className="hint-line">Камера не сообщила о подсветке, которую можно включать по ONVIF. У многих камер белый свет включается только в их собственном приложении.</div>}
  </>;
}

// Only known light commands, or a relay explicitly configured as a light, are offered in live view.
function cameraLightPairs(cam, d) {
  const configured = cam && cam.light && cam.light.kind === 'relay' ? cam.light.token : '';
  return lightPairs(d).filter(p => p.relay ? p.relay === configured : /^(Подсветка|ИК-подсветка)$/i.test(p.name));
}
function hasCameraLight(cam, d) {
  return !!(d && d.ok && ((d.ircut && (d.ircut.modes || []).length) || cameraLightPairs(cam, d).length));
}

// quick panel in the live view
function LightPanel({ cam, onClose }) {
  const [d, , op] = useLight(cam);
  const pairs = cameraLightPairs(cam, d);
  return <div className="vpanel" onClick={e => e.stopPropagation()}>
    <div className="vpanel-head"><b>Свет камеры</b><button className="vclose" onClick={onClose} aria-label="Закрыть"><Icon n="close" /></button></div>
    {!d ? <div className="vpanel-msg"><Spinner /></div> : !d.ok ? <div className="vpanel-msg">{d.error}</div> : <>
      {d.ircut && <><div className="light-caption">Режим изображения</div><IrSeg d={d} op={op} /><div className="light-explain">Авто — камера сама выбирает день или ночь.</div></>}
      {pairs.map(p => <div key={p.name} className="vpanel-row"><span><Icon n="bulb" /> {p.relay ? 'Подсветка' : p.name}</span>
        <span className="vpanel-btns">
          {(p.on || p.relay) && <button onClick={() => op(p.relay ? { op: 'relay', token: p.relay, on: true } : { op: 'aux', cmd: p.on }).then(ok => ok && toast('Команда отправлена. Камера не сообщает состояние света'))}>Включить</button>}
          {(p.off || p.relay) && <button onClick={() => op(p.relay ? { op: 'relay', token: p.relay, on: false } : { op: 'aux', cmd: p.off }).then(ok => ok && toast('Команда отправлена. Камера не сообщает состояние света'))}>Выключить</button>}
        </span></div>)}
      {!d.ircut && !pairs.length && <div className="vpanel-msg">Камера не сообщила о доступном управлении светом</div>}
    </>}
  </div>;
}
