// Wide live view. Navigation and commands surround the same stream wall used on phones.
function DeskGrid({ grid, single, setGrid, setSingle, disabled }) {
  const active = single ? 1 : [1, 4, 9, 16, 25].find(n => grid <= n);
  return <div className="vd-grids" role="group" aria-label="Раскладка камер">
    {[1, 4, 9, 16].map(n => <button key={n} type="button" disabled={disabled}
      title={n === 1 ? 'Одна камера' : Math.sqrt(n) + ' × ' + Math.sqrt(n)}
      aria-label={n === 1 ? 'Одна камера' : n + ' ' + camWord(n)} aria-pressed={active === n}
      onClick={() => n === 1 ? setSingle(true) : setGrid(n)}>
      <span className={'vd-matrix vd-m' + n} aria-hidden="true" style={{ gridTemplateColumns: 'repeat(' + Math.sqrt(n) + ', 1fr)' }}>
        {Array.from({ length: n }, (_, i) => <i key={i} />)}
      </span>
    </button>)}
  </div>;
}

function DeskSide({ tab = 'live', all, cams, sel, setSel, setSingle, toggleFav, favs, name, admin, theme, toggleTheme,
    onRecSettings, offline, tabs, setTab, streams, children, tick, remotePrefix = '', sample, siteId }) {
  React.useLayoutEffect(() => {
    document.body.classList.add('vd-open');
    return () => document.body.classList.remove('vd-open');
  }, []);
  const [expanded, setExpanded] = useState(true);
  const dir = useRef(null);
  const online = all.filter(c => c.online).length;
  useEffect(() => {
    const row = dir.current && dir.current.querySelector('.vd-current');
    if (row) row.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }, [sel, expanded]);
  const status = c => {
    if (sample) return 'Демо';
    if (!c.enabled) return 'Камера выключена';
    if (offline) return 'Нет связи с сервером';
    if (c.online === false) return 'Нет связи';
    if (c.rec && c.rec.state === 'error') return 'Ошибка записи';
    if (streams[c.id] === 'error') return 'Переподключение';
    if (c.rec && c.rec.state === 'recording') return 'Идёт запись';
    if (streams[c.id] === 'preview') return 'Превью';
    if (streams[c.id] === 'starting') return 'Подключение';
    return c.online ? 'В сети' : 'Проверка';
  };
  return <aside className="vd-side">
    <div className="vd-brand"><img src="/icon.svg" alt="" /><div><b>Viora</b>
      {sample ? <small>Демо · {hubCount(all.length)}</small> : <small><i className={'dot' + (!offline && online ? ' on' : '')} />
        {offline ? 'Нет связи' : all.some(c => c.online == null) ? 'Проверка камер…' : online + ' из ' + all.length + ' в сети'}</small>}
    </div></div>
    <HubSwitch rail />
    <nav aria-label="Разделы">{tabs.map(t => <button key={t.id} aria-current={t.id === tab ? 'page' : undefined}
      onClick={() => setTab(t.id)}><Icon n={t.icon} /><span>{t.label}</span></button>)}</nav>
    <div className="vd-split" />
    <button className="vd-channel-title" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
      Каналы<Icon n={expanded ? 'down2' : 'chev'} />
    </button>
    {expanded && <div ref={dir} className="vd-channels" aria-label="Каналы регистратора">{cams.map(c => {
      const current = c.id === sel, star = favs.includes(c.id);
      return <div key={c.id} className={'vd-row' + (current ? ' vd-current' : '')}>
        <button type="button" className="vd-open-channel" aria-pressed={current} title={c.name}
          onClick={() => setSel(c.id)} onDoubleClick={setSingle ? () => setSingle(true) : undefined}>
           {sample ? <span className="cthumb vd-sample-thumb"><VioraDemoPicture index={c.illustration} /></span> :
            remotePrefix && offline ? <span className="cthumb"><Icon n="camera" /></span> :
            <CamThumb key={tick} id={c.id} prefix={remotePrefix} />}<span><b>{c.name}</b><small>{status(c)}</small></span>
        </button>
        {!remotePrefix && <button type="button" className="vd-star" aria-label={(star ? 'Убрать из избранного' : 'В избранное') + ' · ' + c.name}
          aria-pressed={star} onClick={() => toggleFav(c.id)}><Icon n="star" /></button>}
      </div>;
    })}</div>}
    <div className="vd-bottom">
      {children}
      <div className="vd-split" />
      <button className="vd-device" onClick={() => admin ? onRecSettings(sample?.id || (siteId ? 'hub:' + siteId : 'local'), 'recorder') : onRecSettings('privacy')}><Icon n="nvr" />
        <span><b>{name}</b><small>{sample ? 'Демо' : remotePrefix ? 'Viora Hub' : 'Регистратор'}</small></span><Icon n="chev" />
      </button>
      <div className="vd-account">
        <button onClick={() => onRecSettings('privacy')}><span><Icon n="user" /></span>{admin ? 'Администратор' : 'Зритель'}</button>
        <button className="vd-theme" onClick={toggleTheme} aria-label="Тема"><Icon n={theme === 'dark' ? 'sun' : 'moon'} /></button>
      </div>
    </div>
  </aside>;
}

function DeskQuality({ quality, setQuality, sound, cam }) {
  const [open, setOpen] = useState(false);
  const btn = useRef(null);
  const mainOnly = !cam || sound || cam.hasSub === false;
  return <>
    <button ref={btn} className="vd-quality" aria-label="Качество выбранной камеры" aria-haspopup="menu" aria-expanded={open}
      title={sound ? 'Звук работает на основном потоке' : 'Качество выбранной камеры'} disabled={!cam} onClick={() => setOpen(!open)}>
      {mainOnly || quality === 'main' ? 'HD' : 'SD'}<Icon n="down2" />
    </button>
    {open && <Pop anchor={btn} onClose={() => setOpen(false)} title="Качество">
      <div className="pop-list" role="menu">{[['main', 'HD · Основной поток'], ['sub', 'SD · Дополнительный поток']].map(([q, l]) =>
        <button className="pop-item" role="menuitemradio" key={q} aria-checked={(mainOnly ? 'main' : quality) === q}
          disabled={q === 'sub' && mainOnly} onClick={() => { setOpen(false); setQuality(q); lsSet('rr_desk_q', q); }}>
          <span className="pop-mark">{(mainOnly ? 'main' : quality) === q && <Check />}</span>
          <span className="pop-txt">{l}{q === 'sub' && mainOnly && <small>{sound ? 'Сначала выключи звук' : 'Дополнительный поток не настроен'}</small>}</span>
        </button>)}</div>
    </Pop>}
  </>;
}

function DesktopLive({ fit, name, admin, all, favs, toggleFav, fav, pickOnly, tabs, setTab, theme, toggleTheme,
    onSeek, onRecSettings, header, editBar, done, streams, offline, live, toggleLive, cam, grid, setGrid,
    fullWall, wallProps, wallKey, streamState, refresh, openQuick, children }) {
  const { cams, sel, setSel, single, setSingle, editing, wallRef, tick } = wallProps;
  const [sound, setSound] = useState(false);
  const [quality, setQuality] = useState(() => lsGet('rr_desk_q', 'sub') === 'main' ? 'main' : 'sub');
  const [ptz, setPtz] = useState(null), [light, setLight] = useState(null);
  const [panel, setPanel] = useState(''), [shot, setShot] = useState(null);
  const [taking, setTaking] = useState(false);
  const canManage = !!cam && canRight(cam, 'manage');
  const canArchive = !!cam && canRight(cam, 'archive');
  const connected = !!cam && !offline && cam.online !== false;
  const canSound = connected && live && cam.hasAudio !== false;
  const audible = sound && canSound && !editing;
  const hasFavs = all.some(c => favs.includes(c.id));
  const selected = useRef(sel);
  selected.current = sel;
  useEffect(() => {
    let alive = true;
    setPtz(null); setLight(null); setPanel(''); setShot(null);
    if (connected && canManage) {
      if (!cam.demo) api('GET', 'cameras/' + sel + '/ptz').then(r => { if (alive) setPtz(r); }).catch(() => {});
      api('GET', 'cameras/' + sel + '/light').then(r => { if (alive) setLight(r); }).catch(() => {});
    }
    return () => { alive = false; };
  }, [sel, connected, canManage, tick]);
  useEffect(() => {
    if (!panel) return;
    const escape = e => { if (e.key === 'Escape' && !document.fullscreenElement) { e.preventDefault(); setPanel(''); } };
    document.addEventListener('keydown', escape);
    return () => document.removeEventListener('keydown', escape);
  }, [panel]);
  useEffect(() => {
    if (!shot) return;
    const t = setTimeout(() => setShot(null), 6000);
    return () => clearTimeout(t);
  }, [shot]);
  const take = async () => {
    if (!canManage || taking || !connected) return;
    setTaking(true);
    try {
      const r = await api('POST', 'cameras/' + sel + '/snapshot');
      if (sel === selected.current) setShot({ url: r.url, n: Date.now() });
      else toast('Снимок сохранён');
    } catch (e) { toast(e.message, true); } finally { setTaking(false); }
  };
  const toggleSound = () => {
    const v = wallRef.current && wallRef.current.querySelector('.nvr-cell.picked video, .nvr-wall.one .nvr-page:nth-child(' + (cams.findIndex(c => c.id === sel) + 1) + ') video');
    if (v) { v.muted = audible; if (!audible) v.play().catch(() => {}); }
    setSound(!audible);
  };
  const controls = [
    { icon: live ? 'stopv' : 'prev', label: live ? 'Стоп' : 'Просмотр', click: () => { setSound(false); setPanel(''); toggleLive(); } },
    { icon: audible ? 'vol' : 'mute', label: 'Звук', click: toggleSound, on: audible, disabled: !canSound, hint: cam && cam.hasAudio === false ? 'Нет звуковой дорожки' : 'Звук выбранной камеры' },
    { icon: 'film', label: 'Архив', click: () => onSeek(sel), show: canArchive },
    { icon: 'camera', label: 'Снимок', click: take, show: canManage, disabled: !connected || taking },
    { icon: 'joy', label: 'Поворот', click: () => setPanel(panel === 'ptz' ? '' : 'ptz'), on: panel === 'ptz', show: !!(canManage && ptz && ptz.ptz && ptz.pan_tilt !== false) },
    { icon: 'bulb', label: 'Свет', click: () => setPanel(panel === 'light' ? '' : 'light'), on: panel === 'light', show: canManage && hasCameraLight(cam, light) },
    { icon: 'photos', label: 'Снимки', click: () => { setShot(null); setPanel('gallery'); }, show: !!cam },
  ].filter(a => a.show !== false);
  return <div className="vd-layout">
    <DeskSide all={all} cams={cams} sel={sel} setSel={setSel} setSingle={setSingle} toggleFav={toggleFav} favs={favs}
      name={name} admin={admin} theme={theme} toggleTheme={toggleTheme} onRecSettings={onRecSettings} offline={offline}
      tabs={tabs} setTab={id => id === 'archive' && canArchive ? onSeek(sel) : setTab(id)} streams={streams} tick={tick}>{children}</DeskSide>
    <div className={'vd-content' + (!canArchive || editing ? ' vd-no-archive' : '')}>
      {header}
      <article className={'vd-console nvr-card' + (editing ? ' editing' : '')}>
        <header className="vd-tools">
          <div className="nvr-seg">
            <button className={!fav ? 'on' : ''} onClick={() => pickOnly(false)}>Все камеры</button>
            <button className={fav ? 'on' : ''} onClick={() => hasFavs ? pickOnly(true) : toast('Нажми звезду рядом с камерой, чтобы добавить её в избранное')}>Избранное</button>
          </div>
          {editing ? <button className="nvr-donebtn" onClick={done}><Icon n="check" />Готово</button> : <>
            <DeskGrid grid={grid} single={single} setGrid={setGrid} setSingle={setSingle} disabled={!cam} />
            <i className="vd-divider" />
            <button className="vd-quick" onClick={refresh} title="Обновить" aria-label="Обновить"><Icon n="refresh" /></button>
            {admin && <button className="vd-quick" onClick={openQuick} title="Быстрые настройки" aria-label="Быстрые настройки"><Icon n="gear" /></button>}
          </>}
        </header>
        <div className="vd-stage" data-fit={fit}>
          {cams.length === 0 ? <button className="vd-empty" onClick={() => wallProps.setEditing(true)}>Камеры скрыты · Настроить окна</button> :
            <NvrWall key={wallKey} {...wallProps} sound={audible} quality={quality} desktop ptzInfo={ptz} onStreamState={streamState} />}
          {shot && <><i key={shot.n} className="feed-flash" /><button className="vshot" onClick={() => { setShot(null); setPanel('gallery'); }} aria-label="Открыть снимки"><img src={shot.url} alt="" /></button></>}
          {panel === 'ptz' && ptz && canManage && <div className="vpanel nvr-panel">
            <div className="vpanel-head"><b>Поворот · {cam.name}</b><button className="vclose" onClick={() => setPanel('')} aria-label="Закрыть"><Icon n="close" /></button></div>
            <Ptz cam={cam} info={ptz} setInfo={setPtz} admin={admin} />
          </div>}
          {panel === 'light' && canManage && <LightPanel cam={cam} onClose={() => setPanel('')} />}
          {panel === 'gallery' && cam && <SnapGallery cam={cam} admin={admin} onClose={() => setPanel('')} />}
        </div>
        {editing ? editBar : <footer className="vd-actions">
          {controls.map(a => <button key={a.label} onClick={a.click} aria-pressed={a.on} title={a.hint || a.label} disabled={a.disabled}>
            <Icon n={a.icon} /><span>{a.label}</span>
          </button>)}
          <i className="vd-divider" />
          <DeskQuality quality={quality} setQuality={setQuality} sound={audible} cam={cam} />
          <button className="vd-expand" aria-label="Во весь экран" title="Во весь экран (F)" onClick={fullWall} disabled={!cam}><Icon n="full" /></button>
        </footer>}
      </article>
      {canArchive && !editing && <DeskScrub cam={cam} onSeek={onSeek} live={wallProps.live && connected && streams[cam.id] === 'playing'} />}
    </div>
  </div>;
}

// Keep navigation in the same position while the right pane changes.
function DesktopNavigation({ tab, s, shown, archiveId, onArchive, onRecSettings, tabs, setTab, admin, theme, toggleTheme, offline }) {
  const archive = tab === 'archive';
  const [ordered] = useCamOrder(archive ? s.cameras.filter(c => canRight(c, 'archive')) : shown);
  const [favs, toggleFav] = useFavs();
  const hidden = lsJson('rr_hidden', []);
  const cams = archive ? ordered : ordered.filter(c => !hidden.includes(c.id));
  const select = id => {
    if (archive) { onArchive(id); return; }
    lsSet('rr_sel', id);
    if (!favs.includes(id)) lsSet('rr_only_fav', '');
    else lsSet('rr_sel_fav', id);
    setTab('live');
  };
  return <div className="vd-layout vd-navigation"><DeskSide all={shown} cams={cams} sel={archive ? archiveId : ''}
    setSel={select} toggleFav={toggleFav} favs={favs} name={(s.settings || {}).name || 'Viora'} admin={admin}
    theme={theme} toggleTheme={toggleTheme} onRecSettings={onRecSettings} offline={offline} tab={tab}
    tabs={tabs} setTab={setTab} streams={{}} tick={0} /></div>;
}
