// An independent draft for each channel. Guard zones and camera firmware are untouched.
function AiTypes({ labels, selected, onChange, disabled }) {
  return <div className="vi-ai-labels">{labels.map(([key, name]) =>
    <button type="button" disabled={disabled} key={key} className="btn sm" aria-pressed={selected.includes(key)}
      onClick={() => onChange(selected.includes(key) ? selected.filter(x => x !== key) : selected.concat(key))}>{name}</button>)}</div>;
}

function AiLiveStatus({ status, active, selected }) {
  if (!active) return <>Аналитика выключена</>;
  if (status.error) return <>{status.error}</>;
  const n = status.active || 0;
  if (status.online || status.phase === 'partial')
    return <><span className={'va-lamp' + (status.online ? ' ok' : '')} />Анализ видео · {n} из {selected} {camWord(selected)}</>;
  if (status.phase === 'waiting') return <>Ждём видеопотоки с камер…</>;
  return <>Запускается Frigate. Первый запуск может занять пару минут.</>;
}

function VideoRules({ s, form, edit, cams, status, busy, labels, onCount }) {
  const [expanded, setExpanded] = useState('');
  const chosen = form.videoCameras || [];
  const rules = form.rules || {};
  const rule = id => rules[id] || {};
  const update = (id, patch) => edit({ rules: { ...rules, [id]: { ...rule(id), ...patch } } });
  const choose = (c, on) => {
    const next = on ? [...chosen, c.id] : chosen.filter(k => k !== c.id);
    edit({ videoCameras: next });
    if (next.length) onCount(next.length);
    if (!on && expanded === c.id) setExpanded('');
  };
  const groups = vfRecorderList(s, cams, s.settings?.name || 'Viora', false);
  return <>
    <section className="panel va-selection">
      <h3 className="sec">Камеры <span>{chosen.length} из {cams.length}</span></h3>
      <p className="vp-hint">Для начала выбери одну камеру. По умолчанию Viora берёт дополнительный поток, если он есть.</p>
      {!cams.length && <div className="note">Сначала добавь и включи камеру.</div>}
      {groups.filter(g => g.cameras.length).map(g => <div className="va-group" key={g.id}>
        <div className="va-groupname"><Icon n="nvr" />{g.name}</div>
        {g.cameras.map(c => {
          const id = c.id, r = rule(id), picked = chosen.includes(id), opened = expanded === id && picked;
          const local = !!r.labels, live = status.streams?.[id], zones = r.zones || [];
          const activeZones = zones.filter(z => z.on !== false);
          const title = [c.hasSub && r.stream !== 'main' ? 'Доп. поток' : 'Основной поток', activeZones.length ? 'Зон — ' + activeZones.length : 'Весь кадр'];
          if (live) title.push(live.fps ? live.fps + ' кадр/с' : 'Нет кадров');
          return <div className="va-item" key={id}>
            <div className="va-head">
              <label className="check"><input aria-label={c.name} type="checkbox" checked={picked} disabled={busy || (!picked && chosen.length >= 16)} onChange={e => choose(c, e.target.checked)} />
                <span><b>{c.name}</b>{picked && <small>{title.join(' · ')}</small>}</span>
              </label>
              {picked && <button type="button" className="icon-btn" aria-expanded={opened} disabled={busy} aria-label={'Аналитика камеры ' + c.name} onClick={() => setExpanded(opened ? '' : id)}><Icon n="gear" /></button>}
            </div>
            {opened && <div className="va-rule">
              {c.hasSub && <><h4>Поток для анализа</h4><div className="seg">{[['sub','Дополнительный'],['main','Основной']].map(([value, name]) =>
                <button key={value} type="button" className={(r.stream || 'sub') === value ? 'on' : ''} disabled={busy} onClick={() => update(id, { stream: value })}>{name}</button>)}</div></>}
              <label className="check"><input type="checkbox" checked={local} disabled={busy} onChange={e => update(id, { labels: e.target.checked ? [...form.labels] : undefined, minScore: e.target.checked ? form.minScore : undefined })} /> Свои объекты и порог</label>
              {local && <>
                <AiTypes labels={labels} selected={r.labels} disabled={busy} onChange={v => update(id, { labels: v })} />
                <Field label={'Уверенность · ' + (r.minScore ?? form.minScore) + '%'}><input aria-label={'Уверенность для ' + c.name} type="range" min="0" max="100" step="1" disabled={busy} value={r.minScore ?? form.minScore} onChange={e => update(id, { minScore: Number(e.target.value) })} /></Field>
              </>}
              <h4>Зоны аналитики</h4>
              <p className="vp-hint">Без активных зон учитывается весь кадр. Настройки охраны останутся прежними.</p>
              <ZoneEditor camId={id} zones={zones} onChange={v => update(id, { zones: v })} emptyText="Весь кадр" />
              {zones.map((z, i) => <Field key={i} label={'Название зоны ' + (i + 1)}><input value={z.name} maxLength={30} disabled={busy} onChange={e => update(id, { zones: zones.map((item, n) => n === i ? { ...item, name: e.target.value } : item) })} /></Field>)}
              {!!c.zones?.length && !zones.length && <button type="button" className="btn sm" onClick={() => update(id, { zones: c.zones.map(z => ({ ...z })) })}>Скопировать зоны охраны</button>}
            </div>}
          </div>;
        })}
      </div>)}
      {!!chosen.length && <div className="vp-hint">Шестерёнка рядом с камерой открывает её поток, объекты и зоны.</div>}
      {chosen.length >= 16 && <p className="vp-hint">Выбрано максимально допустимое число камер для этого модуля.</p>}
    </section>
  </>;
}
extCss('va-rules', `
.vi-ai h4 { margin: 15px 0 8px; color: var(--text); font-size: 14px; font-weight:550 }
.va-lamp { display:inline-block; height:7px; width:7px; border-radius:50%; margin-right:6px; background:#ff9f0a }
.va-lamp.ok { background:#34c759 }
.va-selection h3 { margin-bottom:0 }
.va-groupname { display:flex; align-items:center; gap:7px; font-size:13px; font-weight:550; color:var(--text2); margin:18px 0 5px; overflow-wrap:anywhere }
.va-groupname .ic { flex:none; width:17px }
.va-item + .va-item { border-top:.5px solid var(--line) }
.va-head { display:flex; align-items:center; gap:8px; min-height:53px }
.va-head label.check { flex:1; display:flex; gap:11px; align-items:center; margin:0; min-width:0; padding: 10px 0 }
.va-head input { width:22px; height:22px; flex:none }
.va-head span { display:grid; gap:3px; min-width:0; overflow-wrap:anywhere }
.va-head b { font-size:15px; font-weight:500 }
.va-head small { font-size:12px; color:var(--text2) }
.va-head .icon-btn { width:42px; height:42px; flex:none; color:var(--accent) }
.va-head .icon-btn[aria-expanded=true] { background:var(--fill) }
.va-rule { border-radius:14px; padding:4px 10px 12px; margin:2px 0 10px; background:var(--fill); min-width:0 }
.va-rule .zone-box { margin-top:10px }
.va-rule .zone-row { min-width:0; overflow-wrap:anywhere }
.va-rule .seg button { font-size:13px; white-space:normal; overflow-wrap:anywhere }
.vi-ai .vi-ai-mode button { font-size:14px; flex:1; padding-inline:5px }
.vi-ai .vi-ai-labels button { min-height:36px }
.vi-ai .vi-ai-labels button[aria-pressed=true] { background:color-mix(in srgb,var(--accent) 12%,transparent) }
.vi-ai .vi-ai-switch { transition:background .16s ease }
.vi-ai .vi-ai-switch[aria-checked=true] { background:#30b968 }
.vi-ai .vi-ai-result .kv > * { overflow-wrap:anywhere }
.vi-ai .vi-ai-head > div { min-width:0 }
`);
