// Tab «События»: motion and camera on/offline, newest first, with the snapshot; a tap opens the archive at that moment.
const OBJ_NAME = { human: 'Человек', vehicle: 'Машина', animal: 'Животное' };
const objectsOf = e => ((e.data && e.data.objects) || []).map(o => OBJ_NAME[o]).filter(Boolean);
const EV_KIND = { motion: ['Движение', 'motion'], offline: ['Нет связи', 'bad'], online: ['Снова на связи', 'good'], record_error: ['Ошибка записи', 'bad'], login: ['Вход', ''], system: ['Система', ''] };

function EventsTab({ s, onArchive }) {
  const cams = s.cameras || [];
  const [cam, setCam] = useState(''), [kind, setKind] = useState('');
  const [list, setList] = useState(null), [big, setBig] = useState(null), [imageZoom, setImageZoom] = useState(1), [imagePan, setImagePan] = useState({ x: 0, y: 0 });
  const [compact, setCompact] = useState(() => lsGet('rr_events_compact', '0') === '1');
  const [days, setDays] = useState({}), [groups, setGroups] = useState({}), [selected, setSelected] = useState('');
  const load = useCallback(async () => {
    const q = new URLSearchParams({ limit: 300 });
    if (cam) q.set('cam', cam);
    if (kind) q.set('kinds', ['obj','alarm','frigate','openvino','human','animal','vehicle'].includes(kind) ? 'motion' : kind);
    try { const ev = (await api('GET', 'events?' + q)).events; setList(kind === 'openvino' ? ev.filter(e => e.data && e.data.openvino) : kind === 'frigate' ? ev.filter(e => e.data && e.data.source === 'frigate') : OBJ_NAME[kind] ? ev.filter(e => ((e.data && e.data.objects) || []).includes(kind)) : kind === 'obj' ? ev.filter(e => objectsOf(e).length) : kind === 'alarm' ? ev.filter(e => e.data && e.data.alarm) : ev); } catch (e) { toast(e.message, true); }
  }, [cam, kind]);
  useEffect(() => { load(); const t = setInterval(() => { if (!document.hidden) load(); }, 15000); return () => clearInterval(t); }, [load]);
  const camera = id => cams.find(c => c.id === id);
  const name = id => (camera(id) || {}).name || (id ? 'Удалённая камера' : 'Система');
  const grouped = [];
  (list || []).forEach(e => {
    const d = dayOf(e.t); let day = grouped.find(x => x.day === d);
    if (!day) { day = { day: d, cameras: [], count: 0 }; grouped.push(day); }
    const id = e.cam || ''; let group = day.cameras.find(x => x.id === id);
    if (!group) { group = { id, events: [] }; day.cameras.push(group); }
    group.events.push(e); day.count++;
  });
  const toggleDay = day => setDays(o => ({ ...o, [day]: !(o[day] !== undefined ? o[day] : day === grouped[0].day) }));
  return <div className={"events" + (compact ? " ev-compact" : "")}>
    <div className="page-head"><h2>События</h2><button className="btn sm" onClick={load}><Icon n="refresh" /> Обновить</button></div>
    <div className="row ev-filters">
      <Select className="compact" title="Камера" value={cam} onChange={setCam} options={[{ value: '', label: 'Все камеры', icon: 'grid' }, ...cams.map(c => ({ value: c.id, label: c.name, dot: c.online === false ? 'off' : c.enabled ? 'on' : 'idle' }))]} />
      <Select className="compact" title="События" value={kind} onChange={setKind} options={[{ value: '', label: 'Все события', icon: 'bell' }, { value: 'motion', label: 'Движение', icon: 'spark' }, { value: 'alarm', label: 'Тревоги', icon: 'shield' }, { value: 'obj', label: 'Люди, машины, животные', icon: 'user' }, { value: 'human', label: 'Люди', icon: 'user' }, { value: 'vehicle', label: 'Транспорт', icon: 'grid' }, { value: 'animal', label: 'Животные', icon: 'spark' }, { value: 'frigate', label: 'Frigate', icon: 'spark' }, { value: 'openvino', label: 'OpenVINO', icon: 'spark' }, { value: 'offline,online', label: 'Связь с камерами', icon: 'net' }]} />
      <button className="btn sm ev-view" onClick={() => { setCompact(!compact); lsSet('rr_events_compact', compact ? '0' : '1'); }} aria-label={compact ? 'Показать события с миниатюрами' : 'Показать события списком'}><Icon n={compact ? 'grid' : 'list'} /> {compact ? 'С миниатюрами' : 'Списком'}</button>
    </div>
    {!list && <div className="hint-line">Загружаю события…</div>}
    {list && !list.length && <div className="hint-line">Событий пока нет.</div>}
    <div className="ev-days">{grouped.map(day => {
      const open = days[day.day] !== undefined ? days[day.day] : day.day === grouped[0].day;
      return <section className="ev-day" key={day.day}>
        <button className="ev-day-head" onClick={() => toggleDay(day.day)} aria-expanded={open}><b>{dayLabel(day.day)}</b><span>{day.count} · {open ? '−' : '+'}</span></button>
        {open && <div className="ev-groups">{day.cameras.map(group => {
          const key = day.day + ':' + group.id, expanded = !!groups[key], c = camera(group.id), first = group.events[0];
          return <div className="ev-group" key={key}>
            <button className="ev-group-head" onClick={() => setGroups(o => ({ ...o, [key]: !o[key] }))} aria-expanded={expanded}>
              {!compact && (first.snap ? <img src={`/api/events/${first.id}/snap.jpg`} loading="lazy" alt="" /> : <span className="ev-group-placeholder"><Icon n="camera" /></span>)}
              <span className="ev-group-title"><b>{name(group.id)}</b><small>{c && c.host ? c.host + ' · ' : ''}{group.events.length} событий</small></span><span className="ev-group-chevron">{expanded ? '−' : '+'}</span>
            </button>
            {expanded && <div className="ev-group-list">{group.events.map(e => {
              const k = EV_KIND[e.kind] || [e.kind, ''], isSelected = selected === e.id;
              const title = e.data && e.data.alarm ? 'Тревога' : objectsOf(e).length ? objectsOf(e).join(', ') : k[0];
              return <div key={e.id} className={'ev-entry' + (isSelected ? ' selected' : '')}>
                <button className="ev-entry-head" onClick={() => setSelected(isSelected ? '' : e.id)} aria-expanded={isSelected}>
                  {!compact && e.snap && <img src={`/api/events/${e.id}/snap.jpg`} alt="" loading="lazy" />}
                  <span><b>{title}</b><small>{e.data && e.data.source === 'frigate' ? 'Frigate · ' + Math.round(e.data.score * 100) + '% · ' : e.data && e.data.openvino ? 'OpenVINO · ' + Math.round(100 * Math.max(...Object.values(e.data.openvino))) + '% · ' : ''}{hms(e.t)}{e.end ? ' · ' + Math.max(1, Math.round(e.end - e.t)) + ' с' : e.kind === 'motion' ? ' · идёт' : ''}</small></span><span>{isSelected ? '−' : '+'}</span>
                </button>
                {isSelected && <div className="ev-entry-actions">
                  {e.snap && <button className="btn sm" onClick={() => { setImageZoom(1); setBig(e); }}>Снимок</button>}
                  {e.cam && camera(e.cam) && canRight(camera(e.cam), 'archive') && <button className="btn sm primary" onClick={() => onArchive(e.cam, Math.max(0, e.t - 3))}><Icon n="film" /> В архив</button>}
                  {e.cam && camera(e.cam) && canRight(camera(e.cam), 'archive') && e.kind === 'motion' && e.end && <a className="btn sm" href={`/api/archive/${e.cam}/clip?from=${Math.floor(e.t - 5)}&to=${Math.ceil(Math.min(e.end, e.t + 3540) + 5)}`} download><Icon n="download" /> Скачать</a>}
                </div>}
              </div>;
            })}</div>}
          </div>;
        })}</div>}
      </section>;
    })}</div>
    {big && ReactDOM.createPortal(<div className="overlay ev-preview" onPointerDown={e => { if (e.target === e.currentTarget) setBig(null); }}>
      <div className="ev-preview-stage"><img className="ev-big" style={{ transform: `translate(${imagePan.x}px, ${imagePan.y}px) scale(${imageZoom})` }} src={`/api/events/${big.id}/snap.jpg`} alt="" /><CameraGesture cam={{ id: big.id }} ptz={null} onZoom={setImageZoom} onPan={setImagePan} /></div>
      <button className="ev-preview-close" onClick={() => setBig(null)} aria-label="Закрыть снимок">×</button>
    </div>, document.body)}
  </div>;
}
