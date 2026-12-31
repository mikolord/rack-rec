// A UI key has an explicit scope. Never resolve a missing remote site or
// illustration to the local recorder, even when permissions change mid-edit.
const RECORDER_SECTIONS = {
  connection: ['Подключение и пароль', 'key', '#5856d6'],
  cameras: ['Камеры', 'camera', '#1683f5'],
  disk: ['Запись и хранилище', 'disk', '#657788'],
  ai: ['Видеоаналитика и Frigate', 'spark', '#0b9584'],
  notify: ['Уведомления', 'bell', '#f34c53'],
  rules: ['Правила', 'joy', '#ec9025'],
  users: ['Пользователи и права', 'user', '#0a84ff'],
  security: ['Безопасность', 'lock', '#5856d6'],
  share: ['Общий доступ', 'share', '#29ad68'],
  net: ['Сеть', 'net', '#0a84ff'],
  journal: ['Журнал', 'list', '#30ac73'],
  about: ['Система и обновления', 'info', '#697580'],
};

function vioraSettingsRecorders(s, showDemo) {
  const local = (s.recorders || []).find(r => r.id === 'local');
  const entries = [{ kind: 'local', id: 'local', name: local?.name || s.settings?.name || 'Viora' },
    ...(s.recorders || []).filter(r => r.id !== 'local').map(r => ({ ...r, kind: 'nvr' }))];
  for (const r of entries) {
    const cameras = (s.cameras || []).filter(c => (c.recorderId || 'local') === r.id);
    r.total = cameras.length;
    r.key = r.id;
    const family = cameras[0]?.nvrFamily;
    r.label = r.kind === 'local' ? 'Этот регистратор' :
      ({ dahua: 'Dahua', tiandy: 'Tiandy', hikvision: 'Hikvision', xmeye: 'XMEye', onvif: 'ONVIF' }[family] || 'Видеорегистратор');
  }
  for (const site of s.hub?.sites || []) {
    entries.push({ ...site, key: 'hub:' + site.id, kind: 'hub', label: site.online ? 'В сети' : 'Нет связи' });
  }
  if (showDemo) for (const rec of vioraDemoRecorders()) {
    entries.push({ ...rec, key: 'demo:' + rec.id, kind: 'demo', label: 'Демо', total: rec.cameras.length });
  }
  return entries;
}

function vioraObjectGroups(rec) {
  if (!rec) return [];
  if (rec.kind === 'nvr') return [['connection', 'cameras', 'disk']];
  if (rec.kind === 'hub') return [['connection', 'cameras', 'disk', 'ai'], ['notify', 'users'], ['about']];
  if (rec.kind === 'demo') return [['connection', 'cameras', 'disk', 'ai'], ['notify', 'users'], ['net', 'journal', 'about']];
  return [['connection', 'cameras', 'disk', 'ai'], ['notify', 'rules', 'users', 'security', 'share'], ['net', 'journal', 'about']];
}

function vioraSectionTitle(rec, section) {
  if (rec?.kind === 'hub') {
    const names = { connection: 'Подключение к Hub', users: 'Пользователи и права', ai: 'Видеоаналитика', about: 'Система' };
    if (names[section]) return names[section];
  }
  if (rec?.kind === 'nvr' && section === 'disk') return 'Запись каналов';
  if (rec?.kind === 'demo' && section === 'connection') return 'Подключение';
  return RECORDER_SECTIONS[section]?.[0];
}

function RecorderMenu({ recorder, pick, watch }) {
  const rec = recorder, demo = rec.kind === 'demo', remote = rec.kind === 'hub';
  return <div className="vr-menu">
    <div className="vr-summary">
      <span>{demo && <b className="vr-demo">Демо</b>}{!demo && (remote ? 'Viora Hub · ' + rec.label : rec.label)}
        {demo ? ' ' : ' · '}{rec.total} {camWord(rec.total)}</span>
      {watch && <button className="btn sm" onClick={watch}><Icon n="play" /> Смотреть</button>}
    </div>
    {remote && <p className="vr-caption">{rec.manage ? 'Объект разрешил менять сроки хранения, уведомления и чувствительность аналитики.' :
      'Подключён для просмотра. Управление можно разрешить на самом объекте в разделе «Viora Hub».'}</p>}
    {rec.kind === 'nvr' && <p className="vr-caption">Здесь настраиваются подключение и каналы этого устройства. Хранилище Viora и доступ к нему настраиваются у местного регистратора.</p>}
    {vioraObjectGroups(rec).map(group => <div className="set-group" key={group[0]}>
      {group.map(id => <button key={id} type="button" className="set-cell" data-section={id} onClick={() => pick(id)}>
        <SetTile icon={RECORDER_SECTIONS[id][1]} color={RECORDER_SECTIONS[id][2]} />
        <span>{vioraSectionTitle(rec, id)}</span><Icon n="chev" />
      </button>)}
    </div>)}
  </div>;
}

function VioraAddRecorder({ onClose, hardware, hub }) {
  return <Sheet title="Добавить регистратор" onClose={onClose}>
    <div className="vr-add-options">
      <button onClick={hub}><SetTile icon="net" color="#0da893" />
        <span><b>Объект Viora</b><small>Связать другой адрес с этим Hub по коду</small></span><Icon n="chev" /></button>
      <button onClick={hardware}><SetTile icon="nvr" color="#1683f5" />
        <span><b>Регистратор в локальной сети</b><small>Dahua, Tiandy, Hikvision, XMEye и другие</small></span><Icon n="chev" /></button>
    </div>
  </Sheet>;
}

function VioraLocalAccess({ s, recorder, pick }) {
  return <>
    <section className="panel">
      <h3 className="sec">Вход в «{recorder.name}»</h3>
      <div className="kv"><span>Адрес</span><b>{s.publicOrigin || location.origin}</b></div>
      <div className="kv"><span>Твой логин</span><b>{s.user?.name}</b></div>
      <p className="vp-hint">У каждого пользователя Viora свой пароль. Здесь можно сменить свой или настроить доступ для других.</p>
      <div className="actions">
        <button type="button" className="btn sm" onClick={() => pick('privacy')}>Мой пароль</button>
        <button type="button" className="btn sm" onClick={() => pick('users')}>Пользователи и права</button>
      </div>
    </section>
    <section className="panel">
      <h3 className="sec">Прямое подключение</h3>
      <p className="vp-hint">У каждой камеры свой логин и пароль. Выбери камеру, чтобы изменить их. У внешнего регистратора есть отдельная карточка подключения.</p>
      <div className="actions"><button type="button" className="btn sm" onClick={() => pick('cameras')}>Открыть камеры</button></div>
    </section>
    <SavedCreds />
  </>;
}

extCss('vr-objects', `
.vr-summary, .vr-add-options button {display:flex;align-items:center;gap:12px}
.vr-summary {justify-content:space-between;margin:-4px 1px 16px;color:var(--text2);font-size:14px}
.vr-summary>span {min-width:0;overflow-wrap:anywhere}
.vr-summary .btn {flex-shrink:0}
.vr-demo {display:inline-flex;font-size:12px;line-height:1.55;border-radius:6px;padding:1px 7px;background:color-mix(in srgb,var(--accent) 12%,transparent);color:var(--accent);font-weight:600;vertical-align:1px;margin-right:3px}
.vr-caption {color:var(--text2);font-size:13px;line-height:1.45;margin:0 2px 16px}
.vr-add-options {display:grid;gap:10px;padding-bottom:10px}
.vr-add-options button {width:100%;border:0;border-radius:16px;background:var(--fill);color:var(--text);padding:16px 14px;text-align:left}
.vr-add-options button:active {background:var(--fill2)}
.vr-add-options span {display:grid;gap:5px;flex:1;min-width:0}
.vr-add-options b {font-weight:550;font-size:16px}
.vr-add-options small {font-size:13px;color:var(--text2);line-height:1.35}
.vr-add-options button>.ic {width:16px;color:var(--text3)}
.settings .vr-back {max-width:100%;min-height:44px}
.settings .vr-back span {overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.settings .vr-back .ic {flex:none}
.settings .vr-menu .set-cell span {line-height:1.2;padding:10px 0}
.settings .vr-menu .set-group {margin-bottom:16px}
.settings .vr-objects-search {margin:0 0 10px;width:100%;box-sizing:border-box}
.settings .vr-scope {margin:-9px 0 16px;display:flex;align-items:center;gap:6px;min-width:0;overflow-wrap:anywhere;color:var(--text2);font-size:13px}
.settings .vr-scope .ic {width:16px;height:16px;flex:none}
.settings .vr-site-link {margin-bottom:14px}
@media(min-width:900px){html[data-look="aurora"] .settings.set-split.wide .set-side{min-width:0;max-height:calc(100dvh - 48px);overflow-y:auto;scrollbar-width:thin;padding:0 3px 14px}}
`);
