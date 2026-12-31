// A separate recorder archive: the normal timeline only represents local recordings.
function nvrLocalInput(date) {
  const p = n => String(n).padStart(2, '0');
  return date.getFullYear() + '-' + p(date.getMonth() + 1) + '-' + p(date.getDate()) + 'T' + p(date.getHours()) + ':' + p(date.getMinutes()) + ':' + p(date.getSeconds());
}
function nvrOffsetDate(date) {
  const offset = -date.getTimezoneOffset(), sign = offset >= 0 ? '+' : '-';
  return nvrLocalInput(date) + sign + String(Math.floor(Math.abs(offset) / 60)).padStart(2, '0') + ':' + String(Math.abs(offset) % 60).padStart(2, '0');
}
function NvrArchiveAction({ cam, onOpen, prefix = '' }) {
  const [cap, setCap] = useState(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let alive = true; setCap(null);
    api('GET', prefix + 'archive/' + cam.id + '/nvr').then(r => { if (alive) setCap(r); }).catch(() => {});
    return () => { alive = false; };
  }, [cam.id, cam.url, prefix]);
  if (!cap || !cap.supported) return null;
  return <>
    <button className="btn sm" onClick={() => { onOpen(); setOpen(true); }}>Архив регистратора</button>
    {open && <NvrArchiveSheet prefix={prefix} cam={cam} cap={cap} onClose={() => setOpen(false)} />}
  </>;
}
function NvrArchiveSheet({ cam, cap, onClose, prefix = '' }) {
  const [when, setWhen] = useState(() => nvrLocalInput(new Date(Date.now() - 60000)));
  const [duration, setDuration] = useState('30');
  const [job, setJob] = useState('');
  const [state, setState] = useState('');
  const [error, setError] = useState('');
  const current = useRef(''), mounted = useRef(true);
  const base = prefix + 'archive/' + cam.id + '/nvr';
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; if (current.current) api('DELETE', base + '/' + current.current).catch(() => {}); }; }, [base]);
  useEffect(() => {
    if (!job || state !== 'working') return;
    let alive = true, timer;
    const poll = async () => {
      try {
        const r = await api('GET', base + '/' + job);
        if (!alive) return;
        if (r.state === 'working') timer = setTimeout(poll, 1000);
        else { setState(r.state); setError(r.error || ''); }
      } catch (e) { if (alive) { setState('error'); setError(e.message); } }
    };
    timer = setTimeout(poll, 500);
    return () => { alive = false; clearTimeout(timer); };
  }, [job, state, base]);
  const load = async () => {
    const date = new Date(when), seconds = Number(duration);
    if (!Number.isFinite(date.getTime()) || !Number.isInteger(seconds) || seconds < 1 || seconds > cap.maxSeconds) { setError('Укажи время и длину отрезка от 1 до 60 секунд'); return; }
    if (current.current) await api('DELETE', base + '/' + current.current).catch(() => {});
    current.current = ''; setJob(''); setError(''); setState('working');
    try {
      const r = await api('POST', base, { from: nvrOffsetDate(date), to: nvrOffsetDate(new Date(date.getTime() + seconds * 1000)) });
      if (!mounted.current) { api('DELETE', base + '/' + r.job).catch(() => {}); return; }
      current.current = r.job; setJob(r.job);
    } catch (e) { if (mounted.current) { setState('error'); setError(e.message); } }
  };
  const url = '/api/' + base + '/' + job + '/video';
  return <Sheet title="Архив регистратора" onClose={onClose}>
    <p className="note">Отдельная запись с регистратора. Совместимость зависит от модели и прошивки; нужна проверка. {cap.family === 'dahua' ? 'Укажи время по часам регистратора.' : 'Укажи время в часовом поясе этого устройства.'} Фрагмент до 60 секунд, без звука.</p>
    <Field label="Начало"><input className="plain" type="datetime-local" step="1" value={when} onChange={e => setWhen(e.target.value)} disabled={state === 'working'} /></Field>
    <Field label="Длительность, секунд"><input className="plain" type="number" min="1" max={cap.maxSeconds} value={duration} onChange={e => setDuration(e.target.value)} disabled={state === 'working'} /></Field>
    {error && <div className="note bad" role="alert">{error}</div>}
    <div className="actions"><button className="btn primary" onClick={load} disabled={state === 'working'}>{state === 'working' ? 'Получаю запись…' : 'Получить видео'}</button></div>
    {state === 'ready' && job && <div><video style={{ width: '100%', maxHeight: '50vh', background: '#000' }} src={url} controls playsInline /><p><a className="btn" href={url + '?download=1'} download="nvr-clip.mp4">Скачать видео</a></p><small>Отрезок доступен несколько минут.</small></div>}
  </Sheet>;
}
