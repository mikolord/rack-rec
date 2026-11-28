// Tab «События»: motion and camera on/offline, newest first, with the snapshot; a tap opens the archive at that moment.
const OBJ_NAME = { human: 'Человек', vehicle: 'Машина', animal: 'Животное' };
const objectsOf = e => ((e.data && e.data.objects) || []).map(o => OBJ_NAME[o]).filter(Boolean);
const EV_KIND = { motion: ['Движение', 'motion'], offline: ['Нет связи', 'bad'], online: ['Снова на связи', 'good'], record_error: ['Ошибка записи', 'bad'], login: ['Вход', ''], system: ['Система', ''] };

function EventsTab({ s, onArchive }) {
  const cams = s.cameras || [];
  const [cam, setCam] = useState('');
  const [kind, setKind] = useState('');
  const [list, setList] = useState(null);
  const [big, setBig] = useState(null);
  const load = useCallback(async () => {
    const q = new URLSearchParams({ limit: 300 });
    if (cam) q.set('cam', cam);
    if (kind) q.set('kinds', kind === 'obj' || kind === 'alarm' ? 'motion' : kind);
    try { const ev = (await api('GET', 'events?' + q)).events; setList(kind === 'obj' ? ev.filter(e => objectsOf(e).length) : kind === 'alarm' ? ev.filter(e => e.data && e.data.alarm) : ev); } catch (e) { toast(e.message, true); }
  }, [cam, kind]);
  useEffect(() => { load(); const t = setInterval(() => { if (!document.hidden) load(); }, 15000); return () => clearInterval(t); }, [load]);
  const name = id => (cams.find(c => c.id === id) || {}).name || 'удалённая камера';

  let lastDay = '';
  return (
    <div className="events">
      <div className="page-head"><h2>События</h2><button className="btn sm" onClick={load}><Icon n="refresh" /> Обновить</button></div>
      <div className="row ev-filters">
        <Select className="compact" title="Камера" value={cam} onChange={setCam} options={[{ value: '', label: 'Все камеры', icon: 'grid' },
          ...cams.map(c => ({ value: c.id, label: c.name, dot: c.online === false ? 'off' : c.enabled ? 'on' : 'idle' }))]} />
        <Select className="compact" title="События" value={kind} onChange={setKind} options={[
          { value: '', label: 'Все события', icon: 'bell' },
          { value: 'motion', label: 'Движение', icon: 'spark' },
          { value: 'alarm', label: 'Тревоги', sub: 'движение под охраной', icon: 'shield' },
          { value: 'obj', label: 'Люди, машины, животные', sub: 'если камера сама их различает', icon: 'user' },
          { value: 'offline,online', label: 'Связь с камерами', icon: 'net' }]} />
      </div>
      {list && list.length === 0 && <div className="hint-line">Событий пока нет. Включи детектор движения у камеры (Камеры → настройки камеры).</div>}
      <div className="list">{(list || []).map(e => {
        const d = dayOf(e.t), head = d !== lastDay ? (lastDay = d) : null;
        const k = EV_KIND[e.kind] || [e.kind, ''];
        return <React.Fragment key={e.id}>
          {head && <h3 className="sec">{dayLabel(d)}</h3>}
          <div className={'ev-row ' + (e.data && e.data.alarm ? 'bad alarm' : k[1])}>
            {e.snap ? <button className="cam-thumb-btn" onClick={() => setBig(e)}><div className="thumb"><img src={`/api/events/${e.id}/snap.jpg`} alt="" loading="lazy" /></div></button>
              : <div className="thumb none"><Icon n={e.kind === 'motion' ? 'bell' : !e.cam ? 'shield' : 'camera'} /></div>}
            <div className="cam-info">
              <b>{e.data && e.data.alarm ? 'Тревога' : objectsOf(e).length ? objectsOf(e).join(', ') : !e.cam && /^Охрана/.test(e.text || '') ? 'Охрана' : k[0]}{e.cam ? ' · ' + name(e.cam) : ''}</b>
              <div className="mono">{hms(e.t)}{e.end ? ' — ' + hms(e.end) + ` (${Math.max(1, Math.round(e.end - e.t))} с)` : e.kind === 'motion' ? ' — идёт' : ''}</div>
              {e.text && e.kind !== 'motion' && <div className="ev-text">{e.text}</div>}
            </div>
            {e.cam && cams.some(c => c.id === e.cam) && <div className="row" style={{ flex: 'none', gap: 6 }}>
              {e.kind === 'motion' && e.end && <a className="btn sm" href={`/api/archive/${e.cam}/clip?from=${Math.floor(e.t - 5)}&to=${Math.ceil(Math.min(e.end, e.t + 3540) + 5)}`} download title="Видео события с запасом 5 с"><Icon n="download" /> Клип</a>}
              <button className="btn sm" onClick={() => onArchive(e.cam, Math.max(0, e.t - 3))}><Icon n="film" /> В архив</button></div>}
          </div>
        </React.Fragment>;
      })}</div>
      {big && ReactDOM.createPortal(<div className="overlay" onPointerDown={e => { if (e.target === e.currentTarget) { e.preventDefault(); setBig(null); } }}><img className="ev-big" src={`/api/events/${big.id}/snap.jpg`} alt="" /></div>, document.body)}
    </div>
  );
}
