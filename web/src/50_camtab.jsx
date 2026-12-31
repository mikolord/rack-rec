// Tab «Камеры» — the channel manager of the recorder: connected cameras (manage), found ones to add, new ones to activate.
// Discovery is started with a button; previously discovered devices remain visible.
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

function CamRow({ cam, onView, onEdit, reload, compact }) {
  const [sure, setSure] = useState(false);
  const [expanded, setExpanded] = useState(false);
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
    <div className={'cam-row cam-connected-row' + (compact ? ' compact' : '') + (cam.enabled ? '' : ' disabled') + (expanded ? ' expanded' : '')}>
      <div className="cam-summary">
        {!compact && <button className="cam-thumb-btn" onClick={() => cam.enabled && onView(cam.id)} aria-label={'Смотреть: ' + cam.name}><Thumb cam={cam} /></button>}
        {compact && <span className={'dot cam-compact-dot ' + state[0]} />}
        <div className="cam-info">
          <b>{cam.name}</b>
          <div className="mono">{cam.demo ? 'демо' : cam.host}{!compact && cam.width ? ` · ${cam.width}×${cam.height}` : ''}{!compact && cam.codec ? ' · ' + cam.codec.toUpperCase() : ''}{!compact && cam.fps ? ` · ${cam.fps} к/с` : ''}</div>
          <div className="cam-state"><span className={'dot ' + state[0]} />{state[1]}{cam.sub ? <span className="badge">2 потока</span> : null}{cam.record === 'schedule' && cam.scheduleText ? <span className="badge" title={cam.scheduleText}>расписание</span> : null}{cam.rec && cam.rec.state === 'recording' ? <span className="badge rec">● запись</span> : cam.rec && cam.rec.state === 'error' ? <span className="badge bad" title={cam.rec.error}>запись: ошибка</span> : null}</div>
        </div>
        <button type="button" className="cam-more" aria-label={'Действия: ' + cam.name} aria-expanded={expanded} aria-controls={'cam-actions-' + cam.id} onClick={() => { setExpanded(x => !x); setSure(false); }}><Icon n="more" /></button>
      </div>
      <div id={'cam-actions-' + cam.id} className="cam-action-reveal" aria-hidden={!expanded}>
        <div className="cam-action-inner"><div className="cam-action-buttons">
          <button type="button" className="cam-action" tabIndex={expanded ? 0 : -1} disabled={!cam.enabled} onClick={() => onView(cam.id)}><Icon n="play" /><span>Смотреть</span></button>
          <button type="button" className="cam-action" tabIndex={expanded ? 0 : -1} onClick={() => onEdit(cam.id)}><Icon n="edit" /><span>Настройки</span></button>
          {!cam.demo && <button type="button" className={'cam-action' + (sure ? ' warn' : '')} tabIndex={expanded ? 0 : -1} disabled={!!busy || !cam.enabled} onClick={reboot}><Icon n="refresh" /><span>{sure ? 'Подтвердить' : 'Перезагрузка'}</span></button>}
          <button type="button" className={'cam-action cam-power' + (cam.enabled ? ' on' : '')} tabIndex={expanded ? 0 : -1} disabled={!!busy} onClick={toggle} aria-pressed={!!cam.enabled}><span className={'switch' + (cam.enabled ? ' on' : '')}><i /></span><span>{cam.enabled ? 'Выключить' : 'Включить'}</span></button>
        </div></div>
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
  const [compact, setCompact] = useState(() => lsGet('rr_cam_compact', '0') === '1');
  const [connect, setConnect] = useState(null);
  const [recorderImport, setRecorderImport] = useState(null);
  const [activate, setActivate] = useState(null);
  const [netsOpen, setNetsOpen] = useState(false);
  const [ip, setIp] = useState('');
  const [picked, setPicked] = useState({});
  const [bulk, setBulk] = useState(null);

  const load = useCallback(async () => { try { const x = await api('GET', 'discover'); setD(x); return x; } catch (e) { return null; } }, []);
  const search = async () => { const r = await api('POST', 'discover/start', {}).catch(e => ({ ok: false, error: e.message })); if (!r.ok && r.error) toast(r.error, true); load(); };
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (d && d.running) { const t = setTimeout(load, 1200); return () => clearTimeout(t); } }, [d]);

  const cams = s.cameras || [];
  const hosts = new Set(cams.map(c => String(c.host || '').trim().toLowerCase()).filter(Boolean));
  const items = (d && d.items) || [];
  const isNew = x => !hosts.has(String(x.ip || '').trim().toLowerCase());
  const toActivate = items.filter(x => x.activated === false && isNew(x));
  const toAdd = items.filter(x => x.activated !== false && isNew(x));
  const pickedList = toAdd.filter(x => picked[x.ip]);
  const byIp = () => {
    if (!/^\d{1,3}(\.\d{1,3}){3}$/.test(ip.trim())) { toast('Введи адрес камеры цифрами, например 192.168.1.50', true); return; }
    setConnect(items.find(x => x.ip === ip.trim()) || { ip: ip.trim(), brand: '', family: '', model: '' });
  };
  const progress = d && d.running ? (d.phase === 'multicast' ? 'опрашиваю сеть…' : `проверяю адреса ${d.done} из ${d.total}`) : '';

  return (
    <div className="camtab">
      <div className="page-head"><h2>Камеры</h2></div>

      <div className="cam-panels">
      <section className="cam-section cam-section-connected" aria-label="Подключённые камеры">
        <div className="cam-section-head"><div><h3>Подключённые</h3><p>Ваши камеры и управление ими</p></div><div className="cam-view-actions"><span className="cam-section-count">{cams.length}</span><button type="button" className="cam-view-toggle" onClick={() => setCompact(x => { lsSet('rr_cam_compact', x ? '0' : '1'); return !x; })} aria-label={compact ? 'Показать камеры с превью' : 'Показать камеры списком'} title={compact ? 'Показать с превью' : 'Показать списком'}><Icon n={compact ? 'camera' : 'list'} /><span>Вид</span></button></div></div>
        {cams.length ? <div className="list cam-connected-list" role="region" aria-label="Список подключённых камер" tabIndex={0}>{cams.map(c => <CamRow key={c.id} cam={c} compact={compact} onView={onView} onEdit={onEdit} reload={reload} />)}</div> : null}
        {!cams.length && <div className="cam-empty">Пока нет подключённых камер</div>}
      </section>

      <section className="cam-section cam-section-add" aria-label="Добавить камеры">
        <div className="cam-section-head"><div><h3>Добавить камеры</h3><p>Найдите устройства в сети или добавьте вручную</p></div></div>
        <div className="cam-discover-actions">
          <button type="button" className="btn primary cam-search-button" disabled={d && d.running} onClick={search}><Icon n={d && d.running ? 'refresh' : 'search'} />{d && d.running ? 'Ищем камеры…' : 'Найти камеры'}</button>
          <button type="button" className="btn cam-manual-button" onClick={onAdd}><Icon n="plus" /> Вручную</button>
          <button type="button" className="btn" onClick={() => setRecorderImport({})}>Каналы регистратора</button>
        </div>
        <div className="cam-search-status" aria-live="polite"><span className={'dot' + (d && d.running ? ' on pulse' : '')} /><span>{progress || (d && d.finished ? 'Поиск ' + ago(d.finished) : 'Нажмите «Найти камеры»')}</span><button type="button" onClick={() => setNetsOpen(o => !o)} aria-expanded={netsOpen}>Сети</button></div>
        {d && d.running && d.total ? <div className="cam-search-progress"><i style={{ width: Math.round(100 * d.done / d.total) + '%' }} /></div> : null}
        {netsOpen && d && <SearchNets d={d} saved={(s.settings && s.settings.searchNets) || []} onSaved={async () => { await reload(); setNetsOpen(false); search(); }} />}

        {toActivate.length > 0 && <div className="cam-discovery-group">
          <h4>Нужно активировать <span>{toActivate.length}</span></h4>
          <div className="list">{toActivate.map(it => <FoundRow key={it.ip} it={it} action="Активировать" onClick={() => setActivate(it)} />)}</div>
        </div>}
        <div className="cam-discovery-group">
          <h4>Найденные устройства <span>{toAdd.length}</span></h4>
          {toAdd.length > 1 && <div className="pick-bar">
            <label className="check"><input type="checkbox" checked={toAdd.every(x => picked[x.ip])} onChange={e => setPicked(e.target.checked ? Object.fromEntries(toAdd.map(x => [x.ip, true])) : {})} /> Выбрать все</label>
            {pickedList.length > 0 && <button className="btn sm primary" onClick={() => setBulk(pickedList)}>Подключить выбранные: {pickedList.length}</button>}
          </div>}
          {toAdd.length ? <div className="list">{toAdd.map(it => <FoundRow key={it.ip} it={it} action={it.kind === 'recorder' ? 'Каналы' : 'Подключить'} onClick={() => it.kind === 'recorder' ? setRecorderImport(it) : setConnect(it)} checked={picked[it.ip]} onCheck={toAdd.length > 1 ? v => setPicked(p => ({ ...p, [it.ip]: v })) : null} />)}</div>
            : <div className="cam-empty">{d && d.running ? 'Ищем устройства в сети…' : d && d.finished ? 'Новых камер пока не найдено' : 'Здесь появятся найденные камеры'}</div>}
        </div>
        <div className="row by-ip">
          <input className="plain" value={ip} onChange={e => setIp(e.target.value)} placeholder="IP-адрес камеры" inputMode="decimal" onKeyDown={e => { if (e.key === 'Enter') byIp(); }} />
          <button className="btn" style={{ flex: 'none' }} onClick={byIp}>По IP</button>
        </div>
      </section>
      </div>

      {recorderImport && <RecorderImport item={recorderImport} onClose={() => setRecorderImport(null)} onDone={() => { setRecorderImport(null); reload(); load(); }} />}
      {connect && <Connect item={connect} onClose={() => setConnect(null)} onAdded={() => { setConnect(null); setIp(''); reload(); load(); }} />}
      {bulk && <BulkConnect items={bulk} onClose={() => { setBulk(null); setPicked({}); reload(); load(); }} onDone={() => { reload(); load(); }} />}
      {activate && <Activate item={activate} onClose={() => setActivate(null)} onDone={() => { const it = activate; setActivate(null); load(); setConnect(it); }} />}
    </div>
  );
}
