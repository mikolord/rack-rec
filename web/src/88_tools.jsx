// Surveillance-Station-like tools: bookmarks, timelapse and smart search in the archive; camera clock; archive check, backup, daily report in settings.
const hm = t => new Date(t * 1000).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
const dayStart = day => new Date(day + 'T00:00:00').getTime() / 1000;

function useJob(path) {
  const [job, setJob] = useState(null);
  const [st, setSt] = useState(null);
  useEffect(() => {
    if (!job) return;
    let stop = false;
    const tick = async () => {
      const r = await api('GET', path + '/' + job).catch(() => null);
      if (stop) return;
      if (r) setSt(r);
      if (!r || r.state === 'work') setTimeout(tick, 1500);
    };
    tick();
    return () => { stop = true; };
  }, [job]);
  return [st, j => { setSt({ state: 'work', progress: 0 }); setJob(j); }, () => { setJob(null); setSt(null); }];
}

function ArchiveTools({ cam, cid, day, cur, play }) {
  const [open, setOpen] = useState('');
  const [bms, setBms] = useState([]);
  const loadBm = () => api('GET', 'bookmarks?cam=' + cid).then(r => setBms(r.bookmarks)).catch(() => {});
  useEffect(() => { loadBm(); }, [cid]);
  const d0 = dayStart(day), mine = bms.filter(b => b.t >= d0 && b.t < d0 + 86400);
  const addBm = async () => {
    if (cur == null) { toast('Сначала включи воспроизведение', true); return; }
    const text = await askText('Новая закладка', 'Закладка', { label: 'Подпись · ' + hm(cur), ok: 'Добавить' });
    if (text === null) return;
    const r = await api('POST', 'bookmarks', { cam: cid, t: cur, text }).catch(e => ({ ok: false, error: e.message }));
    r.ok ? (toast('Закладка добавлена'), loadBm()) : toast(r.error, true);
  };
  const delBm = async id => { await api('DELETE', 'bookmarks/' + id).catch(() => {}); loadBm(); };
  // timelapse
  const [tlEvery, setTlEvery] = useState(60);
  const [tl, tlRun, tlReset] = useJob('timelapse');
  const tlStart = async () => {
    const r = await api('POST', `cameras/${cid}/timelapse`, { day, every: +tlEvery, fps: 25 }).catch(e => ({ ok: false, error: e.message }));
    r.ok ? tlRun(r.job) : toast(r.error, true);
  };
  // smart search
  const [win, setWin] = useState(60);
  const [sens, setSens] = useState(5);
  const [ss, ssRun, ssReset] = useJob('search');
  const ssStart = async () => {
    const mid = cur != null ? cur : d0 + 43200;
    const a = Math.max(d0, mid - win * 30), b = Math.min(d0 + 86400, a + win * 60);
    const r = await api('POST', `cameras/${cid}/search`, { from: a, to: b, sens: +sens }).catch(e => ({ ok: false, error: e.message }));
    r.ok ? ssRun(r.job) : toast(r.error, true);
  };
  const T = (k, l, ic) => <button className={'chip' + (open === k ? ' on' : '')} onClick={() => setOpen(open === k ? '' : k)}><Icon n={ic} /> {l}</button>;
  return (
    <section className="panel au-tools">
      <div className="chips" style={{ margin: '12px 0 4px' }}>
        <button className="chip" onClick={addBm}><Icon n="plus" /> Закладка</button>
        {T('bm', 'Закладки' + (mine.length ? ' · ' + mine.length : ''), 'film')}
        {T('ss', 'Умный поиск', 'search')}
        {T('tl', 'Таймлапс', 'play')}
      </div>
      {open === 'bm' && <div className="list">
        {!mine.length && <div className="hint-line">За этот день закладок нет. Поставь кнопкой «Закладка» на нужном моменте.</div>}
        {mine.map(b => <div key={b.id} className="kv"><span><button className="btn sm" onClick={() => play(b.t)}>{hm(b.t)}</button> {b.text}{b.by ? ' · ' + b.by : ''}</span>
          <button className="btn sm danger" onClick={() => delBm(b.id)}>Удалить</button></div>)}
      </div>}
      {open === 'ss' && <div>
        <div className="hint-line">Ищет движение в записи вокруг текущего момента — даже если детектор был выключен.</div>
        <div className="row">
          <Field label="Сколько смотреть" group><div className="seg">{[[30, '30 мин'], [60, '1 ч'], [180, '3 ч'], [360, '6 ч']].map(([k, l]) =>
            <button key={k} className={win === k ? 'on' : ''} onClick={() => setWin(k)}>{l}</button>)}</div></Field>
          <Field label={'Чувствительность · ' + sens}><input type="range" min="1" max="10" value={sens} onChange={e => setSens(+e.target.value)} /></Field>
        </div>
        <div className="actions">
          {ss && ss.state === 'work' ? <span className="hint-line">Ищу… {Math.round((ss.progress || 0) * 100)} %</span> : null}
          <button className="btn sm primary" disabled={ss && ss.state === 'work'} onClick={ssStart}>Найти</button>
        </div>
        {ss && ss.error && <div className="note bad">{ss.error}</div>}
        {ss && ss.state !== 'work' && !ss.error && <div className="chips">{!(ss.hits || []).length ? <span className="hint-line">Движения не найдено.</span> :
          ss.hits.slice(0, 200).map((h, i) => <button key={i} className="chip" onClick={() => play(h.start)}>{hm(h.start)}</button>)}</div>}
      </div>}
      {open === 'tl' && <div>
        <div className="hint-line">Сжимает весь день в короткий ролик: один кадр через выбранный шаг.</div>
        <Field label="Кадр каждые" group><div className="seg">{[[10, '10 с'], [30, '30 с'], [60, '1 мин'], [300, '5 мин']].map(([k, l]) =>
          <button key={k} className={tlEvery === k ? 'on' : ''} onClick={() => setTlEvery(k)}>{l}</button>)}</div></Field>
        <div className="actions">
          {tl && tl.state === 'work' && <span className="hint-line">Собираю… {Math.round((tl.progress || 0) * 100)} %</span>}
          {tl && tl.url && <a className="btn sm" href={tl.url} download>Скачать ролик</a>}
          <button className="btn sm primary" disabled={tl && tl.state === 'work'} onClick={() => { tlReset(); tlStart(); }}>Собрать: {dayTitle(day)}</button>
        </div>
        {tl && tl.error && <div className="note bad">{tl.error}</div>}
        {tl && tl.url && <video className="au-tl-video" src={tl.url} controls playsInline />}
      </div>}
    </section>
  );
}
EXT.archive.push(ArchiveTools);

function CamTime({ cam }) {
  const [d, setD] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = () => api('GET', `cameras/${cam.id}/time`).then(setD).catch(e => setD({ ok: false, error: e.message }));
  useEffect(() => { load(); }, [cam.id]);
  const set = async op => {
    setBusy(true);
    const r = await api('POST', `cameras/${cam.id}/time`, { op }).catch(e => ({ ok: false, error: e.message }));
    r.ok ? toast(r.text) : toast(r.error, true);
    setBusy(false); load();
  };
  const drift = d && d.ok ? Math.round(d.drift) : null;
  return (
    <div className="field"><span>Время камеры</span>
      {!d ? <small>Спрашиваю камеру…</small> : !d.ok ? <small>{d.error}</small> : <>
        <div className="kv"><span>Расхождение с регистратором</span><b style={{ color: Math.abs(drift) > 30 ? 'var(--red)' : '' }}>{drift === 0 ? 'нет' : drift + ' с'}</b></div>
        <div className="kv"><span>Синхронизация</span><b>{d.ntp ? 'по сети (NTP)' : 'вручную'}{d.tz ? ' · ' + d.tz : ''}</b></div>
        {!d.demo && <div className="actions"><button className="btn sm" disabled={busy} onClick={() => set('now')}>Поставить время регистратора</button>
          <button className="btn sm primary" disabled={busy} onClick={() => set('ntp')}>Включить NTP</button></div>}
      </>}
    </div>
  );
}
EXT.camera.push(CamTime);

function ArchiveCheck({ s }) {
  const [r, setR] = useState(null);
  const [busy, setBusy] = useState('');
  const run = async deep => {
    setBusy(deep ? 'deep' : 'fast');
    const x = await api('POST', 'archive/check', { deep }).catch(e => ({ ok: false, error: e.message }));
    x.ok ? setR(x) : toast(x.error, true); setBusy('');
  };
  const fix = async f => { const x = await api('POST', 'archive/repair', { file: f }).catch(e => ({ ok: false, text: e.message })); toast(x.text, !x.ok); if (x.ok) run(false); };
  return (
    <section className="panel">
      <h3 className="sec">Проверка архива</h3>
      <div className="hint-line" style={{ paddingTop: 0 }}>Ищет повреждённые и пустые файлы записи (например, после пропажи питания). Сами файлы проверка не меняет.</div>
      <div className="actions" style={{ justifyContent: 'flex-start' }}>
        <button className="btn sm" disabled={!!busy} onClick={() => run(false)}>{busy === 'fast' ? 'Проверяю…' : 'Быстро'}</button>
        <button className="btn sm" disabled={!!busy} onClick={() => run(true)}>{busy === 'deep' ? 'Проверяю…' : 'Тщательно'}</button>
      </div>
      {r && <>
        <div className={'note ' + (r.bad.length ? 'bad' : 'good')}>Проверено файлов: {r.checked}. Повреждённых: {r.bad.length}, пустых: {r.empty.length}.</div>
        {r.bad.slice(0, 50).map(b => <div key={b.file} className="kv"><span>{b.file} · {b.reason}</span><button className="btn sm" onClick={() => fix(b.file)}>Починить</button></div>)}
      </>}
    </section>
  );
}
ArchiveCheck.section = 'disk';
EXT.settings.push(ArchiveCheck);

function BackupPanel() {
  const [pw, setPw] = useState(false);
  const [file, setFile] = useState(null);
  const [pre, setPre] = useState(null);
  const [replace, setReplace] = useState(false);
  const send = async (path, data) => {
    const r = await fetch('/api/' + path, { method: 'POST', body: data, headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin' });
    return r.json();
  };
  const pick = async f => {
    setFile(f); setPre(null);
    if (!f) return;
    const r = await send('backup/preview', await f.arrayBuffer()).catch(() => ({ ok: false, error: 'Не удалось прочитать файл' }));
    r.ok ? setPre(r) : toast(r.error, true);
  };
  const restore = async () => {
    const r = await send('backup/restore' + (replace ? '?replace=1' : ''), await file.arrayBuffer()).catch(() => ({ ok: false, error: 'Ошибка' }));
    r.ok ? toast(`Восстановлено: добавлено камер ${r.added}, пропущено ${r.skipped}`) : toast(r.error, true);
    setPre(null); setFile(null);
  };
  return (
    <section className="panel">
      <h3 className="sec">Резервная копия настроек</h3>
      <div className="hint-line" style={{ paddingTop: 0 }}>Камеры, расписания, уведомления и пользователи в одном файле. Записи в копию не входят.</div>
      <label className="check"><input type="checkbox" checked={pw} onChange={e => setPw(e.target.checked)} /> С паролями камер и токеном Telegram (храни файл бережно)</label>
      <div className="actions" style={{ justifyContent: 'flex-start' }}><a className="btn sm primary" href={'/api/backup' + (pw ? '?pw=1' : '')} download>Скачать копию</a></div>
      <Field group label="Восстановить из файла"><FilePick accept=".json,application/json" label="Выбрать копию…" onPick={pick} /></Field>
      {pre && <>
        <div className="note">В файле: камер {pre.cameras}, пользователей {pre.users}.{pre.warnings.map(w => ' ' + w + '.').join('')}</div>
        <label className="check"><input type="checkbox" checked={replace} onChange={e => setReplace(e.target.checked)} /> Заменить камеры целиком (иначе только добавить новые)</label>
        <div className="actions"><button className="btn sm danger" onClick={restore}>Восстановить</button></div>
      </>}
    </section>
  );
}
BackupPanel.section = 'update';
EXT.settings.push(BackupPanel);

function durTxt(s) { const h = Math.floor(s / 3600), m = Math.round(s % 3600 / 60); return h ? h + ' ч' + (m ? ' ' + m + ' мин' : '') : m + ' мин'; }

function DailyReport() {
  const [day, setDay] = useState(todayIso);
  const [r, setR] = useState(null);
  useEffect(() => { setR(null); api('GET', 'report?day=' + day).then(setR).catch(e => setR({ ok: false, error: e.message })); }, [day]);
  return (
    <section className="panel">
      <h3 className="sec">Сводка за день</h3>
      <Field group label="День"><DateField value={day} onChange={setDay} title="Сводка за день" /></Field>
      {!r ? <div className="hint-line">Считаю…</div> : !r.ok ? <div className="note bad">{r.error}</div> : <>
        {!(r.cams || []).length && <div className="hint-line">Камеры не добавлены.</div>}
        {(r.cams || []).map(c => {
          const off = Math.max(0, 86400 - c.online_s), bad = off >= 60 || c.record_errors > 0;
          return <div key={c.id} className="rep-row">
            <i className={'sel-dot ' + (bad ? 'off' : 'on')} />
            <div className="rep-main"><b>{c.name}</b>
              <small>{bad ? [off >= 60 && 'нет связи ' + durTxt(off), c.record_errors > 0 && 'ошибок записи: ' + c.record_errors].filter(Boolean).join(' · ') : 'всё в порядке'}</small></div>
            <div className="rep-num"><b>{c.recorded_s >= 60 ? durTxt(c.recorded_s) : '—'}</b><small>запись</small></div>
            <div className="rep-num"><b>{c.motion}</b><small>движений</small></div>
          </div>;
        })}
        {(r.text || '').split('\n').filter(l => /^Свободно|^Ещё камер/.test(l)).map(l => <div key={l} className="hint-line">{l}</div>)}
      </>}
    </section>
  );
}
DailyReport.section = 'notify';
EXT.settings.push(DailyReport);

extCss('tools', `.au-tl-video{width:100%;margin-top:10px;border-radius:12px;background:#000}
.au-report{white-space:pre-wrap;font:13px/1.5 var(--mono);margin:0;color:var(--text2)}
.au-tools .chip svg.ic{width:15px;height:15px;vertical-align:-3px}`);
