// Layouts belong to this login, recorder and presentation mode on this device.
// Keep known camera IDs only. New channels appear at the end and stay visible.
function vfLayoutKey(s, id, mode) {
  return 'rr_feed_layout_' + JSON.stringify([s.user?.name || '', id, mode]);
}
function vfLayout(key, cameras, fallback) {
  const saved = lsJson(key, null);
  const known = new Set(cameras.map(c => c.id));
  const order = Array.isArray(saved?.order) ? saved.order : [];
  const hidden = Array.isArray(saved?.hidden) ? saved.hidden : (fallback || []);
  const ids = [...new Set([...order.filter(id => known.has(id)), ...known])];
  return { order: ids, hidden: hidden.filter(id => known.has(id)), columns: saved?.columns === 3 ? 3 : 2 };
}

function VfLayoutSheet({ recorder, mode, start, onSave, onClose }) {
  const title = { tiles: 'Плитки', feed: 'Лента', mosaic: 'Мозаика' }[mode];
  const [draft, setDraft] = useState(start);
  const [pressed, setPressed] = useState('');
  const drag = useRef(null), list = useRef(null);
  const names = new Map(recorder.cameras.map(cam => [cam.id, cam.name]));
  const move = (id, target) => setDraft(prev => {
    const from = prev.order.indexOf(id);
    if (from < 0 || target < 0 || target >= prev.order.length || from === target) return prev;
    const order = prev.order.slice();
    order.splice(from, 1); order.splice(target, 0, id);
    return { ...prev, order };
  });
  const begin = (e, id) => {
    if (!e.isPrimary || e.button !== 0) return;
    drag.current = { pointer: e.pointerId, id };
    list.current.setPointerCapture(e.pointerId);
    setPressed(id);
  };
  const dragTo = e => {
    const active = drag.current;
    if (!active || active.pointer !== e.pointerId) return;
    const container = list.current, rect = container.getBoundingClientRect();
    if (e.clientY < rect.top + 26) container.scrollTop -= 14;
    if (e.clientY > rect.bottom - 26) container.scrollTop += 14;
    const row = document.elementFromPoint(e.clientX, e.clientY)?.closest('[data-order-row]');
    if (row && container.contains(row)) move(active.id, Number(row.dataset.orderRow));
  };
  const finish = () => { drag.current = null; setPressed(''); };
  const toggle = id => setDraft(old => ({ ...old, hidden: old.hidden.includes(id) ? old.hidden.filter(k => k !== id) : [...old.hidden, id] }));
  return <Sheet title={'Настроить окна · ' + title} onClose={onClose}>
    <div className="vf-arrange">
      <b>{recorder.name}</b>
      <p className="vp-hint">Перетащи камеру за полоски или нажми стрелку. Галочка показывает камеру в этом виде.</p>
      {mode === 'tiles' && <div className="seg" aria-label="Столбцы">
        {[2, 3].map(n => <button key={n} className={draft.columns === n ? 'on' : ''} aria-pressed={draft.columns === n}
          onClick={() => setDraft({ ...draft, columns: n })}>{n} столбца</button>)}
      </div>}
      {mode === 'mosaic' && <p className="vp-hint">Первая видимая камера занимает всю ширину.</p>}
      <div className="vf-arrange-list" ref={list} onPointerMove={dragTo} onPointerUp={finish} onPointerCancel={finish} onLostPointerCapture={finish}>
        {draft.order.map((id, i) => <div data-order-row={i} key={id} className={pressed === id ? 'moving' : ''}>
          <span className="vf-grip" onPointerDown={e => begin(e, id)} aria-hidden="true"><Icon n="grip" /></span>
          <label><input type="checkbox" checked={!draft.hidden.includes(id)} onChange={() => toggle(id)} /><span>{names.get(id)}</span></label>
          <button type="button" disabled={!i} aria-label={'Выше · ' + names.get(id)} onClick={() => move(id, i - 1)}><Icon n="up2" /></button>
          <button type="button" disabled={i === draft.order.length - 1} aria-label={'Ниже · ' + names.get(id)} onClick={() => move(id, i + 1)}><Icon n="down2" /></button>
        </div>)}
      </div>
      {!draft.order.length && <p className="vp-hint">Сначала включи камеры регистратора.</p>}
      {draft.order.length > 0 && draft.order.every(id => draft.hidden.includes(id)) && <p className="vp-hint">Выбери хотя бы одну камеру.</p>}
      <div className="actions">
        <button className="btn sm" onClick={() => setDraft({ order: recorder.cameras.map(c => c.id), hidden: [], columns: 2 })}>Сбросить</button>
        <button className="btn primary" disabled={!draft.order.some(id => !draft.hidden.includes(id))} onClick={() => onSave(draft)}>Готово</button>
      </div>
    </div>
  </Sheet>;
}

extCss('vf-arrange', `
.vf-arrange {padding:2px 0 8px;min-width:0}
.vf-arrange>b {display:block;overflow-wrap:anywhere;font-size:16px;font-weight:600}
.vf-arrange .seg {margin-top:14px}
.vf-arrange-list {margin:14px 0;background:var(--card);border-radius:16px;overflow:auto;max-height:min(46dvh,460px);overscroll-behavior:contain}
.vf-arrange-list>div {display:flex;align-items:center;padding:2px 6px;min-height:48px;user-select:none;-webkit-user-select:none}
.vf-arrange-list>div+div {border-top:1px solid var(--line)}
.vf-arrange-list .moving {background:var(--fill2);box-shadow:inset 3px 0 var(--accent)}
.vf-arrange-list label {display:flex;align-items:center;min-width:0;gap:10px;flex:1;font-size:15px;min-height:44px}
.vf-arrange-list label span {white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.vf-arrange-list input[type=checkbox] {width:18px;height:18px;flex:none;accent-color:var(--accent)}
.vf-arrange-list button,.vf-grip {display:grid;place-items:center;flex:none;width:42px;height:44px;color:var(--accent);border:0;background:transparent}
.vf-arrange-list button:disabled {color:var(--text3);opacity:.4}
.vf-arrange-list .ic {width:20px;height:20px}
.vf-grip {cursor:grab;color:var(--text2);touch-action:none}
.vf-grip .ic {pointer-events:none}
.vf-arrange .actions {display:flex;align-items:center;justify-content:space-between}
.vf-cameras.vf-dense {grid-template-columns:repeat(3,minmax(0,1fr));gap:7px}
.vf-dense .vf-card-foot {padding-left:7px;gap:0;min-height:40px}
.vf-dense .vf-card-title b {font-size:12px}
.vf-dense .vf-card-title small {font-size:10px}
.vf-dense .vf-card-action {width:30px}
.vf-dense .vf-card-action:not(.vf-star) {display:none}
`);
