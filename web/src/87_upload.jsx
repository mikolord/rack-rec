// Settings → «Диск и запись» → «Выгрузка на FTP-сервер»: finished recordings are copied to an FTP/FTPS server.
// «Копия» keeps the local archive; «Только буфер» keeps a file on this disk for N hours after it is on the server.
function UploadSettings({ s }) {
  const [d, setD] = useState(null);
  const [st, setSt] = useState(null);
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState('');
  const load = useCallback(() => api('GET', 'upload').then(r => { setSt(r.status); setD(r.conf); setF(x => x || { ...r.conf, password: '', mode: r.conf.keep_local_hours >= 0 ? 'buffer' : 'copy', hours: r.conf.keep_local_hours >= 0 ? r.conf.keep_local_hours : 24 }); }).catch(() => {}), []);
  useEffect(() => { load(); const t = setInterval(() => { if (!document.hidden) api('GET', 'upload').then(r => { setSt(r.status); }).catch(() => {}); }, 10000); return () => clearInterval(t); }, [load]);
  if (!f) return null;
  const set = (k, v) => setF({ ...f, [k]: v });
  const body = () => ({ enabled: f.enabled, proto: f.proto || 'ftp', host: f.host, port: +f.port || 21, user: f.user, password: f.password,
    dir: f.dir || '/rackrec', keep_local_hours: f.mode === 'buffer' ? +f.hours || 0 : -1, cams: f.cams == null ? null : f.cams, verify: !!f.verify });
  const save = async () => {
    setBusy('save');
    const r = await api('PUT', 'upload', body()).catch(e => ({ ok: false, error: e.message }));
    r.ok ? (toast('Сохранено'), setF({ ...f, password: '' }), load()) : toast(r.error, true);
    setBusy('');
  };
  const test = async () => {
    setBusy('test');
    const r = await api('POST', 'upload/test', body()).catch(e => ({ ok: false, text: e.message }));
    toast(r.text, !r.ok); setBusy('');
  };
  const cams = s.cameras || [];
  const text = !st ? '' : st.state === 'off' ? 'Выгрузка выключена' : st.state === 'error' ? 'Ошибка: ' + st.error + (st.pending ? ` · ждут отправки: ${st.pending}` : '')
    : st.state === 'uploading' ? `Выгружаю… осталось файлов: ${st.pending}` : `Всё отправлено${st.last_ok ? ' · последний файл ' + new Date(st.last_ok * 1000).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' }) : ''}`;
  return (
    <section className="panel">
      <h3 className="sec">Выгрузка на FTP-сервер</h3>
      <div className="hint-line" style={{ paddingTop: 0 }}>Готовые пятиминутные файлы отправляются на другой сервер (второй NAS, хостинг, роутер с диском). Отправляется только то, что записано после включения.</div>
      <label className="check"><input type="checkbox" checked={!!f.enabled} onChange={e => set('enabled', e.target.checked)} /> Выгружать записи</label>
      <Field group label="Протокол" hint={(f.proto || 'ftp') === 'ftps' ? 'Пароль и записи идут по сети в зашифрованном виде.' : 'Без шифрования — подходит для своей домашней сети.'}>
        <div className="seg">{[['ftp', 'FTP'], ['ftps', 'FTPS · с шифрованием']].map(([k, l]) =>
          <button key={k} type="button" className={(f.proto || 'ftp') === k ? 'on' : ''} onClick={() => set('proto', k)}>{l}</button>)}</div>
      </Field>
      <div className="row">
        <Field label="Адрес сервера"><input value={f.host || ''} onChange={e => set('host', e.target.value)} placeholder="192.168.1.50" autoCapitalize="off" /></Field>
        <Field label="Порт"><input className="port-in" value={f.port || ''} onChange={e => set('port', e.target.value.replace(/\D/g, '').slice(0, 5))} placeholder="21" inputMode="numeric" /></Field>
      </div>
      <div className="row">
        <Field label="Логин"><input value={f.user || ''} onChange={e => set('user', e.target.value)} autoCapitalize="off" autoComplete="off" /></Field>
        <Field label="Пароль" hint="Сохранённый пароль сюда не показывается."><input type="password" value={f.password} onChange={e => set('password', e.target.value)} placeholder={d && d.hasPassword ? 'сохранён — не менять' : ''} autoComplete="new-password" /></Field>
        <Field label="Папка на сервере"><input value={f.dir || '/rackrec'} onChange={e => set('dir', e.target.value)} autoCapitalize="off" /></Field>
      </div>
      {f.proto === 'ftps' && <label className="check"><input type="checkbox" checked={!!f.verify} onChange={e => set('verify', e.target.checked)} /> Проверять сертификат сервера (выключи для самоподписанного)</label>}
      <Field label="Что делать с записью на этом диске" group>
        <div className="seg wide">{[['copy', 'Оставлять копию'], ['buffer', 'Только буфер']].map(([k, l]) => <button key={k} type="button" className={f.mode === k ? 'on' : ''} onClick={() => set('mode', k)}>{l}</button>)}</div>
        <small>{f.mode === 'buffer' ? 'После отправки файл удаляется с этого диска через указанное число часов. Архив живёт на FTP-сервере; смотреть его здесь можно только за последние часы.' : 'Архив остаётся здесь как раньше, на сервер уходит копия.'}</small>
      </Field>
      {f.mode === 'buffer' && <Field group label="Держать здесь после отправки" hint="0 — удалять сразу после отправки. Если сервер недоступен, файлы ждут на диске и догоняются.">
        <Stepper label="Держать здесь после отправки" unit="ч" min={0} max={720} value={+f.hours || 0} onChange={v => set('hours', v)} /></Field>}
      <Field label="Камеры" group>
        <CamsPicker cams={cams} value={f.cams == null ? null : f.cams} onChange={v => set('cams', v)} title="Какие камеры выгружать" />
      </Field>
      {text && <div className={'note' + (st.state === 'error' ? ' bad' : '')}>{text}</div>}
      <div className="actions">
        <button className="btn sm" disabled={!!busy} onClick={test}>{busy === 'test' ? 'Проверяю…' : 'Проверить подключение'}</button>
        <button className="btn sm primary" disabled={!!busy} onClick={save}>Сохранить</button>
      </div>
    </section>
  );
}
UploadSettings.section = 'disk';
EXT.settings.push(UploadSettings);
