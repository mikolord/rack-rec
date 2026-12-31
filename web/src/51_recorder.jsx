// Import is a two-step operation: no device is contacted until the user asks for channels.
function RecorderImport({ item, onClose, onDone }) {
  const [host, setHost] = useState(item.ip || '');
  const [recorderName, setRecorderName] = useState(item.recorderName || '');
  const [port, setPort] = useState(String(item.camera?.nvrPort || 554));
  const [mode, setMode] = useState(item.camera?.nvrFamily || 'onvif');
  const [user, setUser] = useState(item.camera?.user || '');
  const [password, setPassword] = useState('');
  const [count, setCount] = useState('16');
  const [path, setPath] = useState('');
  const [subPath, setSubPath] = useState('');
  const [result, setResult] = useState(null);
  const [selected, setSelected] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const clear = setter => e => { setter(e.target.value); setResult(null); setSelected([]); setError(''); };
  const preview = async () => {
    setBusy(true); setError(''); setResult(null); setSelected([]);
    try {
      const data = await api('POST', 'nvr/channels/preview', { host, mode, user, password, count: Number(count), rtspPort: Number(port), path, subPath });
      setResult(data); setSelected(data.channels.slice(0,64).map(c => c.ch));
    } catch (e) { setError(e.message); }
    setBusy(false);
  };
  const add = async () => {
    setBusy(true); setError('');
    try {
      const data = await api('POST', 'nvr/channels/import', { preview: result.preview, channels: selected, recorderName: recorderName.trim() });
      toast('Добавлено каналов: ' + data.count); onDone();
    } catch (e) { setError(e.message); setResult(null); setSelected([]); }
    setBusy(false);
  };
  return <Sheet title="Каналы регистратора" onClose={onClose}>
    <p className="note">Добавь каналы как отдельные камеры. Запись можно будет включить после добавления.</p>
    <fieldset disabled={busy} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
    <Field label="Название регистратора" hint="Для нового регистратора. Название можно изменить позже."><input className="plain" maxLength={48} value={recorderName} placeholder="Например, Загородный дом" onChange={e => setRecorderName(e.target.value)} /></Field>
    <Field label="IP регистратора"><input className="plain" value={host} onChange={clear(setHost)} inputMode="decimal" autoCapitalize="off" autoCorrect="off" /></Field>
    <Field label="Способ"><Select title="Способ подключения" value={mode} disabled={busy}
      onChange={v => { setMode(v); setResult(null); setSelected([]); setError(''); }}
      options={[['onvif', 'ONVIF — получить каналы'], ['dahua', 'Dahua — шаблон'], ['hikvision', 'Hikvision — шаблон'],
        ['tiandy', 'Tiandy — шаблон'], ['xmeye', 'XMEye / Xiongmai — шаблон'], ['manual', 'Другой — свой путь']]} /></Field>
    {mode !== 'onvif' && <Field label="Порт RTSP"><input className="plain" type="number" min="1" max="65535" inputMode="numeric" value={port} onChange={clear(setPort)} /></Field>}
    {mode === 'xmeye' && <div className="hint-line">У некоторых XMEye логин и пароль передаются регистратору в пути RTSP. Используй этот режим только в доверенной локальной сети.</div>}
    <Field label="Логин"><input className="plain" value={user} onChange={clear(setUser)} autoComplete="username" /></Field>
    <Field label="Пароль"><input className="plain" type="password" value={password} onChange={clear(setPassword)} autoComplete="current-password" /></Field>
    {mode !== 'onvif' && <Field label="Число каналов" hint="Шаблон не проверяет наличие камер. Выбери только нужные каналы."><input className="plain" type="number" min="1" max="64" value={count} onChange={clear(setCount)} /></Field>}
    {mode === 'manual' && <><Field label="Путь основного потока" hint="Начни с /, вместо номера канала укажи {ch}, например /channel/{ch}."><input className="plain" value={path} onChange={clear(setPath)} autoCapitalize="off" autoCorrect="off" /></Field>
      <Field label="Путь дополнительного потока (необязательно)"><input className="plain" value={subPath} onChange={clear(setSubPath)} autoCapitalize="off" autoCorrect="off" /></Field></>}
    </fieldset>
    {error && <div className="note bad" role="alert">{error}</div>}
    <div className="actions"><button className="btn" disabled={busy || !host.trim()} onClick={preview}>{busy ? 'Подожди…' : mode === 'onvif' ? 'Получить каналы' : 'Показать каналы'}</button></div>
    {result && <div><p>{result.channels.length ? 'Выбери каналы для добавления:' : 'Каналы не найдены.'}</p>
      {result.channels.length > 1 && <div className="actions">
        <button className="btn sm" disabled={busy} onClick={() => setSelected(result.channels.slice(0, 64).map(c => c.ch))}>{result.channels.length > 64 ? 'Выбрать первые 64' : 'Выбрать все'}</button>
        <button className="btn sm" disabled={busy} onClick={() => setSelected([])}>Снять выбор</button>
      </div>}
      {result.channels.map(c => <label className="check" key={c.ch} style={{ display: 'flex', padding: '8px 0' }}><input type="checkbox" disabled={busy || (selected.length >= 64 && !selected.includes(c.ch))} checked={selected.includes(c.ch)} onChange={e => setSelected(e.target.checked ? [...selected, c.ch] : selected.filter(n => n !== c.ch))} /> {c.name} · {c.ch}</label>)}
      <div className="actions"><button className="btn primary" disabled={busy || !selected.length} onClick={add}>Добавить выбранные: {selected.length}</button></div>
    </div>}
  </Sheet>;
}
