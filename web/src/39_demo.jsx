// Bundled illustrations for trying the phone layouts. No URLs, devices or credentials.
function vioraDemoRecorders() {
  const sources = [
    ['home', 'Загородный дом', 0, ['Ворота', 'Парковка', 'Крыльцо', 'Сад', 'Терраса', 'Гараж']],
    ['office', 'Офис', 6, ['Вестибюль', 'Рабочий зал', 'Стоянка']],
    ['coffee', 'Кофейня', 9, ['Летняя веранда', 'За стойкой', 'Зал']],
  ];
  return sources.map(([id, name, first, views]) => ({
    id, name, demo: true,
    cameras: views.map((title, offset) => ({
      id: 'preview-' + (first + offset), name: title, illustration: first + offset,
    })),
  }));
}

function VioraDemoPicture({ index }) {
  const n = Math.min(11, Math.max(0, Number(index) || 0));
  return <span aria-hidden="true" style={{ position: 'absolute', inset: 0, overflow: 'hidden', pointerEvents: 'none' }}>
    <span style={{ position: 'absolute', inset: '-1.5%', backgroundImage: 'url(/demo-sites.webp)',
      backgroundPosition: (n % 3) * 50 + '% ' + Math.floor(n / 3) * (100 / 3) + '%', backgroundSize: '300% 400%' }} />
  </span>;
}

// The server offers demos once; subsequent choices belong to this browser.
function demoRecordersEnabled(s) {
  if (s && s.demoRecorders && lsGet('rr_demo_server_seen', '') !== '1') {
    lsSet('rr_demo_server_seen', '1');
    lsSet('rr_demo_recorders', '1');
    if (lsGet('rr_mobile_view', 'classic') === 'classic') lsSet('rr_mobile_view', 'tiles');
    if (lsGet('rr_mobile_recorder', '').startsWith('demo:')) lsSet('rr_mobile_recorder', lsGet('rr_mobile_real_recorder', 'local'));
  }
  if (s && s.demoRecorders === false && lsGet('rr_demo_server_seen', '') === '1') {
    lsSet('rr_demo_server_seen', '0');
    lsSet('rr_demo_recorders', '0');
    if (lsGet('rr_mobile_recorder', '').startsWith('demo:')) lsSet('rr_mobile_recorder', lsGet('rr_mobile_real_recorder', 'local'));
  }
  return lsGet('rr_demo_recorders', '0') === '1';
}
function setDemoRecordersEnabled(s, value) {
  demoRecordersEnabled(s);
  if (s && s.demoRecorders) lsSet('rr_demo_server_seen', '1');
  lsSet('rr_demo_recorders', value ? '1' : '0');
  if (value && lsGet('rr_mobile_view', 'classic') === 'classic') lsSet('rr_mobile_view', 'tiles');
  if (!value && lsGet('rr_mobile_recorder', '').startsWith('demo:')) lsSet('rr_mobile_recorder', lsGet('rr_mobile_real_recorder', 'local'));
  window.dispatchEvent(new Event('rr-demo-change'));
}

// The desktop sample wall never mounts a real recorder, video player or PTZ controls.
function vioraDesktopSamples() {
  return vioraDemoRecorders().map(rec => {
    const saved = lsJson('rr_demo_settings_' + rec.id, {});
    const cameras = rec.cameras.filter(c => saved?.['camera-' + c.id] !== false);
    return { id: 'demo:' + rec.id, sample: true, name: rec.name, cameras, total: cameras.length };
  });
}

function DesktopDemoWall({ site, tabs, setTab, admin, theme, toggleTheme, onRecSettings }) {
  const nav = React.useContext(HubNavigation);
  const [focus, setFocus] = useState('');
  const [favs, setFavs] = useState(() => {
    const saved = lsJson('rr_demo_fav', []);
    return Array.isArray(saved) ? saved : [];
  });
  const cams = site.cameras;
  const sel = cams.findIndex(cam => cam.id === focus);
  const ids = ['', ...nav.sites.map(item => item.id)];
  const pos = ids.indexOf(site.id);
  const next = n => nav.onSelect(ids[(pos + n + ids.length) % ids.length], n);
  const key = id => site.id + ':' + id;
  const favIds = cams.filter(cam => favs.includes(key(cam.id))).map(cam => cam.id);
  const toggle = id => {
    const name = key(id);
    const updated = favs.includes(name) ? favs.filter(item => item !== name) : [...favs, name];
    setFavs(updated); lsSet('rr_demo_fav', JSON.stringify(updated));
  };
  return <main className="vd-main"><div className="vd-layout vd-samples">
    <DeskSide sample={site} all={cams} cams={cams} sel={focus} setSel={setFocus} toggleFav={toggle} favs={favIds}
      name={site.name} admin={admin} theme={theme} toggleTheme={toggleTheme} onRecSettings={onRecSettings}
      tabs={tabs.filter(t => t.id === 'live' || t.id === 'settings')}
      setTab={id => id === 'settings' && admin ? onRecSettings(site.id, 'recorder') : setTab(id)} streams={{}} />
    <div className="vd-content vd-no-archive" data-arrival={nav.direction}>
      <div className="page-head"><h2>Просмотр</h2>
        <button className="btn sm" onClick={() => nav.onSelect('')}><Icon n="back" /> К своим камерам</button>
      </div>
      <section className="vd-example-wall">
        <header className="vd-example-bar">
          <button className="vf-rec-arrow" aria-label="Предыдущий регистратор" onClick={() => next(-1)}><Icon n="back" /></button>
          <div className="vf-rec-name"><b>{site.name}</b><small>{hubCount(site.total)}</small></div>
          <span className="vf-demo-badge">ДЕМО</span>
          {admin && <button className="vf-rec-settings" aria-label="Настройки регистратора" onClick={() => onRecSettings(site.id, 'recorder')}><Icon n="gear" /></button>}
          <button className="vf-rec-arrow" aria-label="Следующий регистратор" onClick={() => next(1)}><Icon n="chev" /></button>
        </header>
        <div className={'vd-example-grid' + (site.total > 4 ? ' vd-three' : '')}>
          {cams.map(cam => <article className="vf-card vf-demo-card" key={cam.id}>
            <button type="button" className="vf-media" aria-label={'Открыть демо: ' + cam.name} onClick={() => setFocus(cam.id)}>
              <VioraDemoPicture index={cam.illustration} />
            </button>
            <div className="vf-card-foot"><div className="vf-card-title"><b>{cam.name}</b></div>
              <button type="button" className={'vf-card-action vf-star' + (favIds.includes(cam.id) ? ' on' : '')} aria-pressed={favIds.includes(cam.id)}
                aria-label={'Избранное · ' + cam.name} onClick={() => toggle(cam.id)}><Icon n="star" /></button>
            </div>
          </article>)}
          {!cams.length && <p className="vp-hint">Все камеры примера выключены. Включи их в настройках регистратора.</p>}
        </div>
      </section>
    </div>
    {sel >= 0 && <VfDemoZoom cam={cams[sel]} onClose={() => setFocus('')} hasPrev={sel > 0}
      hasNext={sel < cams.length - 1} onMove={n => setFocus(cams[sel + n].id)} />}
  </div></main>;
}

extCss('vd-samples', `
.vd-example-wall {--vf-muted:var(--text2);--vf-surface:var(--card);display:flex;flex-direction:column;min-width:0;min-height:0;gap:14px}
.vd-example-bar {display:flex;gap:10px;align-items:center;background:var(--card);border-radius:18px;border:1px solid var(--line);padding:10px 12px}
.vd-example-bar .vf-rec-name {gap:3px}
.vd-example-bar .vf-rec-arrow:hover,.vd-example-bar .vf-rec-settings:hover {background:var(--fill)}
.vd-example-grid {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));align-content:start;gap:14px;min-height:0;overflow-y:auto;scrollbar-width:thin}
.vd-example-grid.vd-three {grid-template-columns:repeat(3,minmax(0,1fr))}
.vd-example-grid .vf-card-title b {font-size:15px}
.vd-sample-thumb {position:relative;display:block}
.vd-samples .vd-device b {white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.vd-samples .vd-side .vd-device>span {min-width:0}
.vd-samples .vf-media:hover {filter:brightness(1.05)}
@media(max-height:760px){.vd-example-grid{gap:10px}.vd-example-bar{padding:5px 10px}}
`);
