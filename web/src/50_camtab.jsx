// Tab «Камеры» — the channel manager of the recorder: connected cameras (manage), found ones to add, new ones to activate.
// The automatic search runs by itself (server: shortly after start and every 6 h; here: when the tab opens and the last search is old).
function ago(t) {
  if (!t) return '';
  const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 60) return 'только что';
  if (s < 3600) return Math.round(s / 60) + ' мин назад';
  if (s < 86400) return Math.round(s / 3600) + ' ч назад';
  return Math.round(s / 86400) + ' дн назад';
}

function Thumb({ cam }) {
  const [ok, setOk] = useState(true);
  const [t] = useState(Date.now());
  if (!cam.enabled || !ok) return <div className="thumb none"><Icon n="camera" /></div>;
  return <div className="thumb"><img src={'/api/cameras/' + cam.id + '/snapshot.jpg?t=' + t} alt="" onError={() => setOk(false)} /></div>;
}

function CamRow({ cam, onView, onEdit, reload }) {
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState('');
  const toggle = async () => {
    setBusy('on');
    try { await api('PUT', 'cameras/' + cam.id, { name: cam.name, enabled: !cam.enabled }); await reload(); } catch (e) { toast(e.message, true); }
    setBusy('');
  };
  const reboot = async () => {
    if (!sure) { setSure(true); setTimeout(() => setSure(false), 4000); return; }
    setSure(false); setBusy('reboot');
    try { const r = await api('POST', 'cameras/' + cam.id + '/reboot'); r.ok ? toast('Камера перезагружается, вернётся через минуту') : toast(r.error, true); }
    catch (e) { toast(e.message, true); }
    setBusy('');
  };
  const state = !cam.enabled ? ['', 'выключена'] : cam.online === false ? ['off', cam.error || 'нет связи'] : cam.online ? ['on', 'в сети'] : ['', 'проверяю…'];
  return (
    <div className={'cam-row' + (cam.enabled ? '' : ' disabled')}>
      <button className="cam-thumb-btn" onClick={() => cam.enabled && onView(cam.id)} aria-label="Смотреть"><Thumb cam={cam} /></button>
      <div className="cam-info">
        <b>{cam.name}</b>
        <div className="mono">{cam.demo ? 'демо' : cam.host}{cam.width ? ` · ${cam.width}×${cam.height}` : ''}{cam.codec ? ' · ' + cam.codec.toUpperCase() : ''}{cam.fps ? ` · ${cam.fps} к/с` : ''}</div>
        <div className="cam-state"><span className={'dot ' + state[0]} />{state[1]}{cam.sub ? <span className="badge">2 потока</span> : null}{cam.record === 'schedule' && cam.scheduleText ? <span className="badge" title={cam.scheduleText}>расписание</span> : null}{cam.rec && cam.rec.state === 'recording' ? <span className="badge rec">● запись</span> : cam.rec && cam.rec.state === 'error' ? <span className="badge bad" title={cam.rec.error}>запись: ошибка</span> : null}</div>
      </div>
      <div className="cam-actions">
        <button className="icon-btn" title="Смотреть" disabled={!cam.enabled} onClick={() => onView(cam.id)}><Icon n="play" /></button>
        <button className="icon-btn" title="Настройки" onClick={() => onEdit(cam.id)}><Icon n="edit" /></button>
        {!cam.demo && <button className={'icon-btn' + (sure ? ' warn' : '')} title={sure ? 'Нажми ещё раз — перезагрузить' : 'Перезагрузить камеру'} disabled={!!busy || !cam.enabled} onClick={reboot}><Icon n="refresh" /></button>}
        <button className={'switch' + (cam.enabled ? ' on' : '')} disabled={!!busy} onClick={toggle} title={cam.enabled ? 'Выключить' : 'Включить'} aria-label="Включена"><i /></button>
      </div>
    </div>
  );
}

function FoundRow({ it, action, onClick, checked, onCheck }) {
  return (
    <div className={'cam-row found' + (checked ? ' picked' : '')}>
      {onCheck && <label className="pick"><input type="checkbox" checked={!!checked} onChange={e => onCheck(e.target.checked)} /></label>}
      <div className="thumb none"><Icon n={it.kind === 'recorder' ? 'grid' : 'camera'} /></div>
      <div className="cam-info">
        <b>{it.brand || 'Видеоустройство'}{it.model ? ' · ' + it.model : ''}</b>
        <div className="mono">{it.ip}{it.mac ? ' · ' + it.mac : ''}</div>
        <div className="chips" style={{ margin: '6px 0 0' }}>
          <span className="badge">{it.kind === 'recorder' ? 'регистратор' : 'камера'}</span>
          {it.onvif ? <span className="badge">ONVIF</span> : null}
          {LOGIN_TXT[it.login] ? <span className="badge">{LOGIN_TXT[it.login]}</span> : null}
        </div>
      </div>
      <div className="cam-actions"><button className="btn sm primary" onClick={onClick}>{action}</button></div>
    </div>
  );
}

function SearchNets({ d, saved, onSaved }) {
  const [text, setText] = useState(saved.join(', '));
  const [err, setErr] = useState('');
  const save = async () => {
    const r = await api('PUT', 'settings', { searchNets: text.split(/[,\s;]+/).filter(Boolean) }).catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) { setErr(r.error); return; }
    setErr(''); onSaved();
  };
  return (
    <div className="nets">
      <div className="mono" style={{ marginBottom: 6 }}>Ищу в сетях</div>
      <div className="chips">{(d.auto || []).map(n => <span key={n} className="badge">{n}</span>)}</div>
      <Field label="Дополнительные сети" hint="Свои сети и сети подключённых камер ищутся сами. Сюда — другие, например отдельная VLAN для камер: 192.168.10.0/24">
        <input className="plain" value={text} onChange={e => setText(e.target.value)} placeholder="192.168.10.0/24" autoCapitalize="off" autoCorrect="off" />
      </Field>
      {err && <div className="note bad">{err}</div>}
      <div className="actions"><button className="btn sm primary" onClick={save}>Сохранить и искать</button></div>
    </div>
  );
}

function CamerasTab({ s, reload, onView, onEdit, onAdd }) {
  const [d, setD] = useState(null);
  const [connect, setConnect] = useState(null);
  const [activate, setActivate] = useState(null);
  const [netsOpen, setNetsOpen] = useState(false);
  const [ip, setIp] = useState('');
  const [picked, setPicked] = useState({});
  const [bulk, setBulk] = useState(null);
  const started = useRef(false);

  const load = useCallback(async () => { try { const x = await api('GET', 'discover'); setD(x); return x; } catch (e) { return null; } }, []);
  const search = async () => { const r = await api('POST', 'discover/start', {}).catch(e => ({ ok: false, error: e.message })); if (!r.ok && r.error) toast(r.error, true); load(); };
  useEffect(() => {
    load().then(x => {                     // the list is old or empty: refresh it on opening
      if (x && !x.running && !started.current && (!x.finished || Date.now() / 1000 - x.finished > 600)) { started.current = true; search(); }
    });
  }, []);
  useEffect(() => { if (d && d.running) { const t = setTimeout(load, 1200); return () => clearTimeout(t); } }, [d]);

  const cams = s.cameras || [];
  const hosts = new Set(cams.map(c => c.host));
  const items = (d && d.items) || [];
  const toActivate = items.filter(x => x.activated === false);
  const toAdd = items.filter(x => x.activated !== false && !hosts.has(x.ip));
  const pickedList = toAdd.filter(x => picked[x.ip]);
  const byIp = () => {
    if (!/^\d{1,3}(\.\d{1,3}){3}$/.test(ip.trim())) { toast('Введи адрес камеры цифрами, например 192.168.1.50', true); return; }
    setConnect(items.find(x => x.ip === ip.trim()) || { ip: ip.trim(), brand: '', family: '', model: '' });
  };
  const progress = d && d.running ? (d.phase === 'multicast' ? 'опрашиваю сеть…' : `проверяю адреса ${d.done} из ${d.total}`) : '';

  return (
    <div className="camtab">
      <div className="page-head">
        <h2>Камеры</h2>
        <div className="row" style={{ flex: 'none' }}>
          <button className="btn sm primary" onClick={onAdd}><Icon n="plus" /> Добавить</button>
        </div>
      </div>

      <div className="search-bar">
        <span className={'dot' + (d && d.running ? ' on pulse' : '')} />
        <span className="search-txt">Автопоиск{progress ? ': ' + progress : d && d.finished ? ` · ${ago(d.finished)} · найдено ${items.length}` : ''}</span>
        {d && d.running && d.total ? <span className="bar-track"><i style={{ width: Math.round(100 * d.done / d.total) + '%' }} /></span> : null}
        <button className="btn sm" onClick={() => setNetsOpen(o => !o)}>Сети</button>
        <button className="btn sm" disabled={d && d.running} onClick={search}><Icon n="refresh" /> Искать</button>
      </div>
      {netsOpen && d && <SearchNets d={d} saved={(s.settings && s.settings.searchNets) || []} onSaved={async () => { await reload(); setNetsOpen(false); search(); }} />}

      <section>
        <h3 className="sec">Подключённые <span>{cams.length}</span></h3>
        {cams.length ? <div className="list">{cams.map(c => <CamRow key={c.id} cam={c} onView={onView} onEdit={onEdit} reload={reload} />)}</div>
          : <div className="hint-line">Пока ни одной. Подключи найденную ниже или добавь по ссылке.</div>}
      </section>

      {toActivate.length > 0 && <section>
        <h3 className="sec warn">Нужно активировать <span>{toActivate.length}</span></h3>
        <div className="list">{toActivate.map(it => <FoundRow key={it.ip} it={it} action="Активировать" onClick={() => setActivate(it)} />)}</div>
      </section>}

      <section>
        <h3 className="sec">Можно подключить <span>{toAdd.length}</span></h3>
        {toAdd.length > 1 && <div className="pick-bar">
          <label className="check"><input type="checkbox" checked={toAdd.every(x => picked[x.ip])} onChange={e => setPicked(e.target.checked ? Object.fromEntries(toAdd.map(x => [x.ip, true])) : {})} /> Выбрать все</label>
          {pickedList.length > 0 && <button className="btn sm primary" onClick={() => setBulk(pickedList)}>Подключить выбранные: {pickedList.length}</button>}
        </div>}
        {toAdd.length ? <div className="list">{toAdd.map(it => <FoundRow key={it.ip} it={it} action="Подключить" onClick={() => setConnect(it)}
          checked={picked[it.ip]} onCheck={toAdd.length > 1 ? v => setPicked(p => ({ ...p, [it.ip]: v })) : null} />)}</div>
          : <div className="hint-line">{d && d.running ? 'Ищу…' : 'Новых камер в сети не видно. Если камеры в отдельной сети, добавь её в «Сети».'}</div>}
        <div className="row by-ip">
          <input className="plain" value={ip} onChange={e => setIp(e.target.value)} placeholder="Подключить по IP: 192.168.1.50" inputMode="decimal" onKeyDown={e => { if (e.key === 'Enter') byIp(); }} />
          <button className="btn" style={{ flex: 'none' }} onClick={byIp}>Подключить</button>
        </div>
      </section>

      {connect && <Connect item={connect} onClose={() => setConnect(null)} onAdded={() => { setConnect(null); setIp(''); reload(); load(); }} />}
      {bulk && <BulkConnect items={bulk} onClose={() => { setBulk(null); setPicked({}); reload(); load(); }} onDone={() => { reload(); load(); }} />}
      {activate && <Activate item={activate} onClose={() => setActivate(null)} onDone={() => { const it = activate; setActivate(null); load(); setConnect(it); }} />}
    </div>
  );
}
