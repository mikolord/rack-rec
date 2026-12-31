// Guard (как охрана дома): «Снято» / «Дома» (следят камеры периметра) / «Ушёл» (следят все охранные камеры).
// In a guarded camera, motion inside its zones becomes «Тревога»: a red event and a Telegram alarm that ignores quiet hours.
const GUARD_MODES = [
  { value: 'off', label: 'Снято с охраны', short: 'Снято', icon: 'shield', sub: 'камеры только пишут, тревог нет' },
  { value: 'home', label: 'Дома', short: 'Дома', icon: 'home', sub: 'следят камеры периметра: двор, калитка' },
  { value: 'away', label: 'Никого нет дома', short: 'Ушёл', icon: 'shieldok', sub: 'следят все охранные камеры' },
];
const GUARD_ROLE = [
  { value: 'off', label: 'Не охранять', sub: 'движение — обычное событие' },
  { value: 'perimeter', label: 'Периметр', sub: 'тревога и «Дома», и когда никого нет' },
  { value: 'inside', label: 'Внутри', sub: 'тревога только когда никого нет' },
];

function GuardButton({ mode, onChanged }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const btn = useRef(null);
  const cur = GUARD_MODES.find(g => g.value === mode) || GUARD_MODES[0];
  const set = async v => {
    setOpen(false);
    if (v === mode) return;
    setBusy(true);
    const r = await api('POST', 'guard', { mode: v }).catch(e => ({ ok: false, error: e.message }));
    setBusy(false);
    if (r.ok) { toast(r.text); onChanged && onChanged(v); } else toast(r.error, true);
  };
  return <>
    <button ref={btn} type="button" className={'guard-btn g-' + cur.value + (busy ? ' busy' : '')} onClick={() => setOpen(!open)} aria-haspopup="menu">
      <Icon n={cur.icon} /><span>{cur.short}</span>
    </button>
    {open && <Pop anchor={btn} onClose={() => setOpen(false)} title="Охрана">
      <div className="pop-list">{GUARD_MODES.map(g =>
        <button key={g.value} type="button" className={'pop-item' + (g.value === mode ? ' sel-on' : '')} onClick={() => set(g.value)}>
          <span className="pop-mark">{g.value === mode && <Check />}</span>
          <span className={'guard-ic g-' + g.value}><Icon n={g.icon} /></span>
          <span className="pop-txt">{g.label}<small>{g.sub}</small></span>
        </button>)}</div>
    </Pop>}
  </>;
}

// Draw guard zones on a snapshot: tap points, tap the first one (or «Готово») to close the shape. Up to 4 zones.
function ZoneEditor({ camId, zones, onChange, emptyText }) {
  const box = useRef(null);
  const [aspect, setAspect] = useState(null);
  const [failed, setFailed] = useState(false);
  const [snapshot, setSnapshot] = useState(0);
  const [draft, setDraft] = useState(null);         // points of the zone being drawn
  const at = e => { const r = box.current.getBoundingClientRect(); return [clampV((e.clientX - r.left) / r.width, 0, 1), clampV((e.clientY - r.top) / r.height, 0, 1)].map(v => Math.round(v * 1e4) / 1e4); };
  const tap = e => {
    if (!draft) return;
    const p = at(e);
    if (draft.length >= 3) {
      const r = box.current.getBoundingClientRect(), d = Math.hypot((p[0] - draft[0][0]) * r.width, (p[1] - draft[0][1]) * r.height);
      if (d < 18) { finish(); return; }
    }
    if (draft.length < 16) setDraft([...draft, p]);
  };
  const finish = () => {
    if (draft && draft.length >= 3) onChange([...zones, { name: 'Зона ' + (zones.length + 1), on: true, pts: draft }]);
    setDraft(null);
  };
  const pts = ps => ps.map(p => p.join(',')).join(' ');
  return <div className="zone-ed">
    <div ref={box} className={'zone-box' + (draft ? ' drawing' : '')} style={aspect ? {aspectRatio: String(aspect)} : undefined} onClick={tap}>
      <img src={'/api/cameras/' + camId + '/snapshot.jpg' + (snapshot ? '?refresh=' + snapshot : '')} alt="" draggable="false"
        onLoad={e => { if (e.target.naturalHeight) setAspect(e.target.naturalWidth / e.target.naturalHeight); setFailed(false); }}
        onError={() => setFailed(true)} />
      <svg viewBox="0 0 1 1" preserveAspectRatio="none">
        {zones.map((z, i) => <polygon key={i} className={'zone-poly' + (z.on === false ? ' off' : '')} points={pts(z.pts)} />)}
        {draft && draft.length > 1 && <polyline className="zone-draft" points={pts(draft)} />}
      </svg>
      {zones.map((z, i) => { const c = z.pts.reduce((a, p) => [a[0] + p[0] / z.pts.length, a[1] + p[1] / z.pts.length], [0, 0]);
        return <span key={i} className="zone-tag" style={{ left: c[0] * 100 + '%', top: c[1] * 100 + '%' }}>{z.name}</span>; })}
      {draft && draft.map((p, i) => <i key={i} className={'zone-pt' + (i === 0 && draft.length >= 3 ? ' first' : '')} style={{ left: p[0] * 100 + '%', top: p[1] * 100 + '%' }} />)}
      {!draft && !zones.length && <div className="zone-empty">{emptyText || 'Зон нет, движение считается по всему кадру'}</div>}
    </div>
    {failed && <div className="zone-bar"><span className="hint-line">Пока нет снимка камеры.</span><button type="button" className="btn sm" onClick={() => setSnapshot(Date.now())}>Обновить кадр</button></div>}
    {draft ? <div className="zone-bar">
      <span className="hint-line" style={{ padding: 0 }}>Нажимай по углам зоны ({draft.length}). Закончить — нажать на первую точку.</span>
      <button type="button" className="btn sm" onClick={() => setDraft(draft.length ? draft.slice(0, -1) : null)}>{draft.length ? 'Шаг назад' : 'Отмена'}</button>
      <button type="button" className="btn sm primary" disabled={draft.length < 3} onClick={finish}>Готово</button>
    </div> : <>
      {zones.map((z, i) => <label key={i} className="check">
        <input type="checkbox" checked={z.on !== false} onChange={e => onChange(zones.map((x, j) => j === i ? { ...x, on: e.target.checked } : x))} />
        <span className="zone-row">{z.name}<button type="button" className="btn sm danger" onClick={e => { e.preventDefault(); onChange(zones.filter((_, j) => j !== i)); }}>Удалить</button></span>
      </label>)}
      {zones.length < 4 && <button type="button" className="btn sm" onClick={() => setDraft([])}><Icon n="zone" /> Нарисовать зону</button>}
    </>}
  </div>;
}
