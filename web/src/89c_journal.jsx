// Журнал действий: что происходило в регистраторе — движение, тревоги, срабатывания правил,
// доставка уведомлений, ошибки записи, входы пользователей (Surveillance Station: Log).
// Секция «Журнал» в Настройках.
extCss('journal', `
.jr-bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 10px 0; }
.jr-bar input, .jr-bar select { flex: 1 1 160px; min-width: 0; }
.jr-row { display: grid; grid-template-columns: auto 1fr; gap: 4px 10px; padding: 8px 0; border-bottom: 1px solid var(--line2); font-size: 13.5px; }
.jr-when { color: var(--text2); font-family: var(--mono); font-size: 11.5px; white-space: nowrap; padding-top: 2px; }
.jr-text { min-width: 0; overflow-wrap: anywhere; }
.jr-cat { display: inline-block; font-size: 11px; padding: 1px 7px; border-radius: 8px; background: var(--fill); color: var(--text2); margin-right: 6px; white-space: nowrap; }
.jr-cat.warn { background: rgba(255,159,10,.18); color: #ff9f0a; }
.jr-cat.error { background: rgba(255,59,48,.18); color: #ff453a; }
.jr-more { text-align: center; padding: 10px 0; }
`);

const JR_PERIODS = [['day', 'Сегодня'], ['3', '3 дня'], ['7', '7 дней'], ['0', 'Всё время']];

function JournalPanel({ s }) {
  const [data, setData] = useState(null);
  const [cats, setCats] = useState([]);
  const [levels, setLevels] = useState([]);
  const [cams, setCams] = useState([]);
  const [cat, setCat] = useState([]);
  const [level, setLevel] = useState([]);
  const [cam, setCam] = useState('');
  const [q, setQ] = useState('');
  const [period, setPeriod] = useState('day');
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [days, setDays] = useState((s && s.settings && s.settings.journalDays) || 30);
  const [maxMb, setMaxMb] = useState((s && s.settings && s.settings.journalMaxMb) || 64);

  const limit = 100;
  const query = () => {
    const p = new URLSearchParams();
    p.set('limit', String(limit));
    p.set('offset', String(offset));
    if (cat.length) p.set('cat', cat.join(','));
    if (level.length) p.set('level', level.join(','));
    if (cam) p.set('cam', cam);
    if (q.trim()) p.set('q', q.trim());
    const days = +period || 0;
    if (days) p.set('from', String(Math.floor(Date.now() / 1000) - days * 86400));
    return p;
  };
  const load = useCallback(() => {
    setErr('');
    api('GET', 'journal?' + query().toString())
      .then(r => { setData(r); setCats(r.categories || []); setLevels(r.levels || []); setCams(r.cameras || []); })
      .catch(e => setErr(e.message));
    // eslint-disable-next-line
  }, [cat.join(','), level.join(','), cam, q, period, offset]);
  useEffect(() => { load(); }, [load]);

  const toggle = (list, setList, id) => setList(list.includes(id) ? list.filter(x => x !== id) : [...list, id]);
  const when = t => new Date(t * 1000).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });
  const camName = id => (cams.find(c => c.id === id) || {}).name || id || '';
  const catText = id => (cats.find(c => c.id === id) || {}).text || id;
  const csvUrl = () => '/api/journal/export.csv?' + query().toString();
  const clear = async () => {
    if (!confirm('Очистить журнал? Записи удалятся безвозвратно.')) return;
    setBusy(true);
    const r = await api('POST', 'journal/clear').catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) setErr(r.error || 'Не удалось очистить');
    else { toast('Журнал очищен'); setOffset(0); load(); }
    setBusy(false);
  };
  const admin = !s || !s.user || s.user.role === 'admin';
  if (!admin) return null;

  const saveStorage = async () => {
    setBusy(true);
    const r = await api('PUT', 'settings', { journalDays: days, journalMaxMb: maxMb })
      .catch(e => ({ ok: false, error: e.message }));
    if (!r.ok) setErr(r.error || 'Не сохранено');
    else { toast('Хранение журнала сохранено'); if (s.settings) { s.settings.journalDays = days; s.settings.journalMaxMb = maxMb; } }
    setBusy(false);
  };

  const rows = (data && data.rows) || [];
  const total = (data && data.total) || 0;
  const counts = (data && data.counts) || {};

  return (
    <section className="panel">
      <h3 className="sec">Журнал действий</h3>
      <div className="hint-line">Что происходило в регистраторе: движение и тревоги, срабатывания правил, доставка уведомлений, ошибки записи, входы пользователей. Можно выгрузить в CSV для Excel.</div>
      {err && <div className="note bad">{err}</div>}

      <div className="jr-bar">
        <input className="plain" value={q} maxLength={100} placeholder="Поиск по тексту" onChange={e => { setQ(e.target.value); setOffset(0); }} />
        <select className="plain" value={period} onChange={e => { setPeriod(e.target.value); setOffset(0); }}>
          {JR_PERIODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <select className="plain" value={cam} onChange={e => { setCam(e.target.value); setOffset(0); }}>
          <option value="">Все камеры</option>
          {cams.map(c => <option key={c.id} value={c.id}>{c.name || c.id}</option>)}
        </select>
      </div>

      <div className="chips" style={{ marginBottom: 6 }}>
        {cats.map(c => <button key={c.id} type="button" className={'chip' + (cat.includes(c.id) ? ' on' : '')} onClick={() => { toggle(cat, setCat, c.id); setOffset(0); }}>
          {c.text}{counts[c.id] ? ' · ' + counts[c.id] : ''}
        </button>)}
      </div>
      <div className="chips" style={{ marginBottom: 10 }}>
        {levels.map(l => <button key={l.id} type="button" className={'chip' + (level.includes(l.id) ? ' on' : '')} onClick={() => { toggle(level, setLevel, l.id); setOffset(0); }}>
          {l.text}
        </button>)}
      </div>

      {!data && <div className="hint-line">Загружаю…</div>}
      {data && rows.length === 0 && <div className="hint-line">В журнале пока нет записей за это время.</div>}
      {rows.map((r, i) => (
        <div className="jr-row" key={r.t + '-' + i}>
          <span className="jr-when">{when(r.t)}</span>
          <span className="jr-text">
            <span className={'jr-cat ' + (r.level || '')}>{catText(r.cat)}</span>
            {r.camName || r.cam ? <b style={{ fontWeight: 600 }}>{r.camName || r.cam}: </b> : null}
            {r.text}
          </span>
        </div>
      ))}
      {data && total > rows.length && <div className="jr-more">
        <button type="button" className="btn sm" onClick={() => setOffset(offset + limit)}>Показать ещё ({total - rows.length})</button>
      </div>}
      {data && offset > 0 && <div className="jr-more">
        <button type="button" className="btn sm" onClick={() => setOffset(Math.max(0, offset - limit))}>Назад</button>
      </div>}

      <div className="actions">
        <a className="btn sm" href={csvUrl()} download><Icon n="download" /> Скачать CSV</a>
        <button type="button" className="btn sm danger" disabled={busy} onClick={clear}>{busy ? 'Очищаю…' : 'Очистить журнал'}</button>
      </div>

      <h3 className="sec" style={{ marginTop: 16 }}>Хранение журнала</h3>
      <div className="row">
        <Field label="Хранить, дней" hint="Сколько дней хранить записи журнала">
          <input type="number" min={1} max={365} value={days} inputMode="numeric"
            onChange={e => setDays(+e.target.value || 30)} />
        </Field>
        <Field label="Предел, МБ" hint="Старое удаляется, если журнал стал больше">
          <input type="number" min={1} max={2048} value={maxMb} inputMode="numeric"
            onChange={e => setMaxMb(+e.target.value || 64)} />
        </Field>
      </div>
      <div className="actions">
        <button type="button" className="btn sm primary" onClick={saveStorage}>Сохранить</button>
      </div>
    </section>
  );
}
JournalPanel.section = 'journal';
EXT.settings.push(JournalPanel);
