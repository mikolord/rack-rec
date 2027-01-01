// Provider graphics are local copies of the providers' official sign-in icons.
// Merely opening the login page must not contact Google, Yandex or Telegram.
extCss('identity', `
.auth.vi-auth{width:calc(100% - 28px);margin:clamp(16px,7vh,88px) auto calc(24px + var(--sab));min-width:0}
html[data-look="aurora"] .auth.vi-auth{margin-top:calc(clamp(16px,7vh,88px) + var(--sat));padding:24px 23px 16px}
html[data-look="aurora"] .auth.vi-auth img{width:68px;height:68px;border-radius:17px}
html[data-look="aurora"] .auth.vi-auth h1{margin-top:7px;line-height:1.15;font-size:26px}
.vi-auth>*{min-width:0}.vi-auth p{font-size:14px;line-height:1.4;overflow-wrap:anywhere}
.vi-auth .vi-host{margin:-1px 0 11px;color:var(--text2);font-size:14px;overflow-wrap:anywhere}
.vi-auth .field{margin-bottom:5px}
.vi-link{background:none;color:var(--accent);border:0;min-height:44px;font-size:15px;font-weight:500;line-height:1.32;padding:6px 8px}
.vi-link:active{opacity:.62}
.vi-login-ways{margin:11px 0 0;display:grid;min-width:0;gap:12px}
.vi-login-divider{display:flex;align-items:center;color:var(--text2);font-size:13px;gap:12px;justify-content:center}
.vi-login-divider:before,.vi-login-divider:after{content:'';flex:1;background:var(--line2);height:.5px}
.vi-login-providers{display:flex;align-items:stretch;justify-content:space-evenly;gap:4px}
.vi-login-provider{display:grid;justify-items:center;align-content:center;gap:7px;flex:1;max-width:118px;min-width:0;
 background:none;color:var(--text);border:0;min-height:72px;padding:5px 0;font-size:13px;font-weight:500;border-radius:15px}
.vi-login-provider:active,.vi-login-provider:focus-visible{background:var(--fill)}
.vi-login-provider[disabled]{opacity:.54}
.vi-id-mark{width:32px;height:32px;display:inline-block;flex:none;background:var(--vi-image) center / contain no-repeat}
.vi-login-provider .vi-id-mark{width:42px;height:42px}
.vi-id-row{display:flex;align-items:center;gap:11px;padding:13px 0;min-width:0}
.vi-id-row+.vi-id-row,.vi-id-row+.vi-confirm{border-top:.5px solid var(--line)}
.vi-id-row .vi-id-name,.vi-id-name{display:grid;flex:1;gap:3px;min-width:0;overflow-wrap:anywhere;line-height:1.3}
.vi-id-name b{font-size:15px;font-weight:590}.vi-id-name small{font-size:13px;color:var(--text2);font-weight:400}
.vi-id-row .btn.sm{flex:none}
.vi-review{display:grid;gap:0;border-radius:16px;background:var(--fill);padding:0 15px;margin-bottom:8px;text-align:left}
.vi-review .vi-id-row{padding:14px 0}
.vi-review .vi-id-mark,.vi-review .vi-local{width:36px;height:36px}
.vi-review .vi-local{background:url(/icon.svg) center / contain no-repeat;border-radius:10px;flex-shrink:0}
.vi-review .vi-id-name b{font-weight:600;unicode-bidi:isolate}
.vi-auth .vi-review+p{margin:0 0 3px}
.vi-id-mail{flex-wrap:wrap}.vi-id-mail>.vi-id-name{flex:1 1 124px}
.vi-id-mail .actions{margin:0;gap:5px;justify-content:flex-start}
.vi-confirm{padding-top:12px}.vi-confirm .vp-hint{margin-bottom:12px}
.vi-confirm .actions{justify-content:flex-start}
.vi-config .vi-config-section{border:0;margin:0;padding:0;min-width:0}
.vi-config-details+.vi-config-details{border-top:.5px solid var(--line)}
.vi-config-details summary{cursor:pointer;list-style:none;padding:14px 0;display:flex;gap:12px;align-items:center}
.vi-config-details summary::-webkit-details-marker{display:none}
.vi-config-details summary>svg.ic{color:var(--text3);width:16px;transition:transform .15s}
.vi-config-details[open] summary>svg.ic{transform:rotate(90deg)}
.vi-config-details .vi-id-mark{width:33px;height:33px}
.vi-config-details .vp-hint a,.vi-auth .vi-link,.vi-config a{color:var(--accent);text-decoration:none}
.vi-config-details .check,.vi-config .check{min-height:48px}
.vi-config-details code{display:block;overflow-wrap:anywhere;font-family:var(--mono);font-size:12px;line-height:1.45;user-select:all;white-space:normal;margin:3px 0 8px}
.vi-config .vi-callback{padding:10px 12px;margin:8px 0 14px;background:var(--bg2);border-radius:12px}
.vi-config .vi-callback span{display:block;color:var(--text2);font-size:13px}
.vi-config .vi-callback button{min-height:36px;padding:3px 0}
.vi-config .vi-confirm{border-top:.5px solid var(--line)}
.vi-muted{color:var(--text2);font-size:14px;line-height:1.4}
.vi-config .note,.vi-id-panel .note{overflow-wrap:anywhere}
@media (max-width:355px){html[data-look="aurora"] .auth.vi-auth{padding:18px 15px 12px}.vi-id-row{gap:7px}.vi-id-row .btn.sm{padding-inline:10px}.vi-login-provider{font-size:12px}}
@media (max-height:735px){html[data-look="aurora"] .auth.vi-auth{margin-top:calc(12px + var(--sat));padding-top:16px}
html[data-look="aurora"] .auth.vi-auth img{width:52px;height:52px;border-radius:13px}}
`);

const IDENTITY_NAMES = { google: 'Google', yandex: 'Яндекс ID', telegram: 'Telegram' };
const IDENTITY_SETUP = {
  google: ['Google Cloud', 'https://console.cloud.google.com/auth/clients', 'Создай OAuth-клиент для веб-приложения.'],
  yandex: ['Яндекс OAuth', 'https://oauth.yandex.ru/', 'Создай веб-приложение с доступом к логину и ID пользователя.'],
  telegram: ['BotFather', 'https://t.me/BotFather', 'В разделе Login Widget добавь адрес сайта и адрес возврата. Используй Client ID и Client Secret для входа. Токен бота для уведомлений сюда не подходит.'],
};

function IdentityMark({ id }) {
  const logo = id === 'google' ? 'id-google.png' : id === 'yandex' ? 'id-yandex.svg' : 'id-telegram.svg';
  return <i className="vi-id-mark" aria-hidden="true" style={{ '--vi-image': 'url(/vendor/' + logo + ')' }} />;
}

function useIdentityOptions() {
  const [options, setOptions] = useState({ providers: [], mail: false });
  useEffect(() => {
    let live = true;
    api('GET', 'identity/options').then(data => { if (live) setOptions(data); }).catch(() => {});
    return () => { live = false; };
  }, []);
  return options;
}

function IdentityButtons({ options, intent, invite, disabled }) {
  const [error, setError] = useState(''), [busy, setBusy] = useState('');
  useEffect(() => {
    const back = () => setBusy('');
    window.addEventListener('pageshow', back);
    return () => window.removeEventListener('pageshow', back);
  }, []);
  const start = async provider => {
    setError(''); setBusy(provider);
    try {
      const result = await api('POST', 'identity/start', { provider, intent, ...(invite ? { invite } : {}) });
      location.assign(result.url);
    } catch (e) { setError(e.message); setBusy(''); }
  };
  const providers = (options.providers || []).filter(p => Object.hasOwn(IDENTITY_NAMES, p));
  if (!providers.length) return null;
  const title = intent === 'invite' ? 'Принять приглашение через' : 'Войти с помощью';
  return <div className="vi-login-ways">
    <div className="vi-login-divider">{title}</div>
    <div className="vi-login-providers" role="group" aria-label={title}>
      {providers.map(p => <button type="button" className="vi-login-provider" disabled={disabled || !!busy} key={p}
        onClick={() => start(p)} aria-label={title + ' ' + IDENTITY_NAMES[p]}>
        <IdentityMark id={p} /><span>{busy === p ? 'Переход…' : IDENTITY_NAMES[p]}</span>
      </button>)}
    </div>
    {error && <div role="alert" className="note bad">{error}</div>}
  </div>;
}

function IdentityFactor({ code, setCode, autoFocus = true }) {
  return <Field label="Код второго фактора" hint="Введи код из приложения или один из запасных кодов Viora.">
    <input value={code} onChange={e => setCode(e.target.value)} autoFocus={autoFocus} autoComplete="one-time-code"
      autoCapitalize="off" autoCorrect="off" spellCheck={false} maxLength={60} />
  </Field>;
}

function IdentityReturn({ result, onClose, onDone, onAccount }) {
  const [code, setCode] = useState(''), [name, setName] = useState(''), [pw, setPw] = useState(''), [again, setAgain] = useState('');
  const [error, setError] = useState(''), [busy, setBusy] = useState(false), [done, setDone] = useState(false);
  const [pending, setPending] = useState(null);
  const challenge = ['review', 'factor', 'enroll'].includes(result);
  useEffect(() => {
    if (!challenge) return;
    let active = true;
    api('GET', 'identity/pending/' + result)
      .then(data => { if (active) setPending(data); })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [result]);
  const cancel = async () => {
    if (busy) return;
    if (pending && !done) {
      setBusy(true);
      try { await api('POST', 'identity/cancel/' + result, { attempt: pending.attempt }); }
      catch (e) { /* An expired challenge cannot be used. No account is changed on cancel. */ }
    }
    if (result === 'review') onAccount(false); else onClose();
  };
  const messages = {
    review: ['Связать аккаунты?', 'Проверь, с каким профилем ты будешь входить в Viora.'],
    cancelled: ['Вход отменён', 'Можно попробовать ещё раз или войти по паролю.'],
    failed: ['Не удалось войти', 'Попробуй ещё раз или выбери другой способ входа.'],
    expired: ['Время входа истекло', 'Продолжи в том же браузере, в котором начал вход.'],
    conflict: ['Аккаунт уже используется', 'Проверь, какой профиль выбран у сервиса. Для смены привязки сначала отвяжи его в своём аккаунте Viora.'],
    unavailable: ['Способ недоступен', 'Войди с паролем или обратись к администратору сервера.'],
    pending: ['Заявка на рассмотрении', 'После одобрения администратором войди этим же способом.'],
    unknown: ['Нет привязки к Viora', 'Войди с паролем, чтобы открыть «Способы входа» и привязать свой профиль. Для нового аккаунта нужна ссылка от администратора.'],
    factor: ['Подтверди вход', 'На этом аккаунте включена двухфакторная защита.'],
    enroll: ['Заверши регистрацию', 'Выбери логин и резервный пароль Viora. Заявку проверит администратор.'],
  };
  const [title, detail] = done ? ['Заявка отправлена', 'Дождись подтверждения администратора. После этого сможешь войти выбранным способом или по паролю.']
    : (Object.hasOwn(messages, result) ? messages[result] : messages.failed);
  const submit = async e => {
    e.preventDefault();
    if (busy || done || !pending) return;
    if (result === 'enroll' && pw !== again) { setError('Пароли не совпадают'); return; }
    setBusy(true); setError('');
    try {
      const payload = result === 'review' ? { approve: true } : result === 'factor' ? { code } : { name, password: pw };
      await api('POST', 'identity/' + (result === 'factor' ? 'finish' : result), { ...payload, attempt: pending.attempt });
      setPw(''); setAgain(''); setCode('');
      if (result === 'review') onAccount(true);
      else if (result === 'factor') onDone();
      else setDone(true);
    } catch (e) { setError(e.message); setCode(''); }
    setBusy(false);
  };
  return <form className="auth vi-auth" onSubmit={submit}>
    <img src="/icon.svg" alt="" /><h1>{title}</h1><p>{detail}</p>
    {challenge && !pending && !error && <Spinner />}
    {pending && !done && result !== 'factor' && <div className="vi-review">
      <div className="vi-id-row">
        <IdentityMark id={pending.provider} />
        <span className="vi-id-name"><small>{IDENTITY_NAMES[pending.provider]}</small>
          <b dir="auto">{pending.label || 'Выбранный профиль'}</b></span>
      </div>
      <div className="vi-id-row"><i className="vi-local" aria-hidden="true" />
        <span className="vi-id-name"><small>Viora · {location.host}</small><b dir="auto">{pending.name || 'Новый аккаунт'}</b></span>
      </div>
    </div>}
    {pending && result === 'review' && <>
      <p>Вход с паролем сохранится. На других устройствах понадобится войти заново.</p>
      <button className="btn primary" disabled={busy}>Подтвердить привязку</button>
    </>}
    {pending && result === 'factor' && <IdentityFactor code={code} setCode={setCode} />}
    {pending && !done && result === 'enroll' && <>
      <Field label="Логин"><input value={name} onChange={e => setName(e.target.value)} autoCapitalize="off" autoComplete="username" maxLength={32} /></Field>
      <Field label="Резервный пароль" hint="Не короче 8 символов"><input type="password" value={pw} onChange={e => setPw(e.target.value)} autoComplete="new-password" maxLength={256} /></Field>
      <Field label="Повтори пароль"><input type="password" value={again} onChange={e => setAgain(e.target.value)} autoComplete="new-password" maxLength={256} /></Field>
    </>}
    {error && <div role="alert" className="note bad">{error}</div>}
    {pending && !done && (result === 'factor' || result === 'enroll') &&
      <button className="btn primary" disabled={busy || (result === 'factor' ? !code : !name.trim() || !pw || !again)}>{result === 'factor' ? 'Подтвердить' : 'Отправить заявку'}</button>}
    {result === 'unknown' && <button className="btn primary" type="button" onClick={() => onAccount(false)}>Войти с паролем</button>}
    <button type="button" className="vi-link" disabled={busy} onClick={cancel}>{result === 'review' ? 'Отмена' : 'Ко входу'}</button>
  </form>;
}

function IdentityMailCode({ code, setCode }) {
  return <Field label="Код из письма" hint="8 цифр. Код действует 10 минут.">
    <input value={code} onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 8))}
      inputMode="numeric" autoFocus autoComplete="one-time-code" />
  </Field>;
}

function IdentityRecovery({ mail, onClose }) {
  const [email, setEmail] = useState(''), [code, setCode] = useState(''), [pw, setPw] = useState(''), [again, setAgain] = useState('');
  const [stage, setStage] = useState(mail ? 'recover' : 'help'), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const submit = async e => {
    e.preventDefault(); setError('');
    if (busy || !['recover', 'reset'].includes(stage)) return;
    if (stage === 'reset' && pw !== again) { setError('Пароли не совпадают'); return; }
    setBusy(true);
    try {
      await api('POST', stage === 'recover' ? 'identity/recover' : 'identity/reset',
        stage === 'recover' ? { email } : { email, code, password: pw });
      setPw(''); setAgain(''); setCode(''); setStage(stage === 'recover' ? 'reset' : 'done');
    } catch (e) { setError(e.message); }
    setBusy(false);
  };
  return <form className="auth vi-auth" onSubmit={submit}>
    <img src="/icon.svg" alt="" /><h1>{stage === 'done' ? 'Пароль изменён' : 'Помощь со входом'}</h1>
    {stage === 'help' && <>
      <p>Если забыл пароль или логин, попроси администратора этого сервера восстановить доступ.</p>
      <p>Если нет телефона с кодами, после ввода пароля используй запасной код Viora.</p>
    </>}
    {stage === 'recover' && <>
      <p>Укажи подтверждённую почту. Письмо напомнит логин и поможет изменить пароль.</p>
      <Field label="Электронная почта"><input type="email" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} required /></Field>
      <button className="btn primary" disabled={busy || !email}>Отправить код</button>
      <button type="button" className="vi-link" onClick={() => { setError(''); setStage('help'); }}>Нет доступа к почте или коду</button>
    </>}
    {stage === 'reset' && <>
      <p>Если этот адрес подтверждён в Viora, письмо придёт на <b>{email}</b>. Проверь также папку «Спам».</p>
      <IdentityMailCode code={code} setCode={setCode} />
      <Field label="Новый пароль" hint="Не короче 8 символов"><input type="password" autoComplete="new-password" value={pw} onChange={e => setPw(e.target.value)} maxLength={256} /></Field>
      <Field label="Повтори пароль"><input type="password" autoComplete="new-password" value={again} onChange={e => setAgain(e.target.value)} maxLength={256} /></Field>
      <button className="btn primary" disabled={busy || code.length !== 8 || pw.length < 8 || !again}>Изменить пароль</button>
      <button type="button" className="vi-link" onClick={() => { setPw(''); setAgain(''); setCode(''); setError(''); setStage('recover'); }}>Уточнить адрес или запросить код</button>
    </>}
    {stage === 'done' && <p>Войди с новым паролем. Если включена двухфакторная защита, понадобится и код.</p>}
    {error && <div role="alert" className="note bad">{error}</div>}
    <button type="button" className="vi-link" onClick={onClose}>Ко входу</button>
  </form>;
}

function IdentityAccount() {
  const [data, setData] = useState(null), [action, setAction] = useState(null);
  const [password, setPassword] = useState(''), [code, setCode] = useState(''), [email, setEmail] = useState('');
  const [factor, setFactor] = useState(false), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const load = () => api('GET', 'identity/me').then(setData).catch(e => setError(e.message));
  useEffect(() => {
    load();
    const back = event => { if (event.persisted) { setBusy(false); clear(); load(); } };
    window.addEventListener('pageshow', back);
    return () => window.removeEventListener('pageshow', back);
  }, []);
  const clear = next => {
    setAction(next || null); setPassword(''); setCode(''); setFactor(false); setError('');
    if (next?.kind !== 'confirm') setEmail('');
  };
  const submit = async e => {
    e.preventDefault();
    if (busy || !action) return;
    setError(''); setBusy(true);
    const kind = action.kind;
    const paths = { link: 'start', unlink: 'unlink', email: 'email/start', remove: 'email/remove',
      confirm: 'email/confirm', sessions: 'end-sessions' };
    const body = kind === 'confirm' ? { code } : {
      password, ...(factor ? { code } : {}), ...(action.id ? { provider: action.id } : {}),
      ...(kind === 'link' ? { intent: 'link' } : {}), ...(kind === 'email' ? { email } : {}),
    };
    try {
      const result = await api('POST', 'identity/' + paths[kind], body);
      if (result.needCode) { setFactor(true); setCode(''); return; }
      if (kind === 'link') { setPassword(''); setCode(''); location.assign(result.url); return; }
      if (kind === 'email') { clear({ kind: 'confirm' }); return; }
      clear();
      await load();
      toast(kind === 'confirm' ? 'Почта подтверждена' : kind === 'unlink' ? 'Способ входа отключён' :
        kind === 'sessions' ? 'На других устройствах выполнен выход' : 'Почта отвязана');
    } catch (e) { setError(e.message); if (factor) setCode(''); }
    finally { setBusy(false); }
  };
  if (!data) return error ? <div role="alert" className="note bad">{error}</div> : null;
  const items = data.providers.filter(p => p.enabled || p.linked);
  const methods = !!(items.length || data.mail || data.email);
  if (!methods && !data.secure) return null;
  const caption = action && ({
    link: 'Привязать ' + IDENTITY_NAMES[action.id], unlink: 'Отвязать ' + IDENTITY_NAMES[action.id],
    sessions: 'Выйти на других устройствах',
    email: data.email ? 'Изменить почту' : 'Добавить почту', remove: 'Отвязать почту', confirm: 'Подтвердить почту',
  })[action.kind];
  return <section className="panel vi-id-panel">
    <h3 className="sec">{methods ? 'Способы входа' : 'Устройства'}</h3>
    {methods && <p className="vp-hint">Все привязанные способы открывают этот же аккаунт. Вход по паролю останется доступен.</p>}
    {!data.secure && <p className="vp-hint">Чтобы изменить привязки, открой сервер по HTTPS.</p>}
    {!action && <>
      {items.map(p => <div className="vi-id-row" key={p.id}>
        <IdentityMark id={p.id} />
        <span className="vi-id-name"><b>{IDENTITY_NAMES[p.id]}</b>
          <small>{!p.linked ? 'Не привязан' : p.changed ? 'Приложение изменилось. Нужна новая привязка.' :
            !p.enabled ? 'Привязан · вход здесь недоступен' : p.label || 'Привязан'}</small>
        </span>
        <button type="button" className="btn sm" disabled={!data.secure}
          aria-label={(p.linked ? 'Отвязать ' : 'Привязать ') + IDENTITY_NAMES[p.id]}
          onClick={() => clear({ kind: p.linked ? 'unlink' : 'link', id: p.id })}>
          {p.linked ? 'Отвязать' : 'Привязать'}
        </button>
      </div>)}
      {(data.mail || data.email) && <div className="vi-id-row vi-id-mail">
        <span className="vi-id-name"><b>Почта для входа и восстановления</b><small>{data.email || 'Ещё не подтверждена'}</small></span>
        <div className="actions">
          {data.mail && <button className="btn sm" onClick={() => clear({ kind: 'email' })}>{data.email ? 'Изменить' : 'Добавить почту'}</button>}
          {data.email && <button className="btn sm" disabled={!data.secure} onClick={() => clear({ kind: 'remove' })}>Отвязать</button>}
        </div>
      </div>}
      {data.secure && <div className="vi-id-row"><button type="button" className="vi-link"
        onClick={() => clear({ kind: 'sessions' })}>Выйти на других устройствах</button></div>}
      {error && <div className="note bad" role="alert">{error}</div>}
    </>}
    {action && <form className="vi-confirm" onSubmit={submit}>
      <b>{caption}</b>
      {action.kind === 'confirm' ? <>
        <p className="vp-hint">Отправили код на {email}. Если письма нет, проверь папку «Спам» или обратись к администратору сервера.</p>
        <IdentityMailCode code={code} setCode={setCode} />
      </> : <>
        <p className="vp-hint">{action.kind === 'link' ? 'После подтверждения выбери свой профиль в сервисе.' :
          action.kind === 'email' ? 'На новый адрес придёт код. После подтверждения на других устройствах потребуется войти заново.' :
          action.kind === 'sessions' ? 'Этот экран останется открытым. На других телефонах, компьютерах и ТВ с этим аккаунтом понадобится войти заново.' :
          'На остальных устройствах потребуется войти заново.'}</p>
        {action.kind === 'email' && <Field label="Электронная почта">
          <input type="email" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} required maxLength={254} />
        </Field>}
        <Field label="Текущий пароль Viora"><input type="password" value={password} autoComplete="current-password"
          onChange={e => setPassword(e.target.value)} /></Field>
        {factor && <IdentityFactor code={code} setCode={setCode} />}
      </>}
      {error && <div className="note bad" role="alert">{error}</div>}
      <div className="actions">
        <button className="btn primary" disabled={busy || (action.kind === 'confirm' ? code.length !== 8 :
          !password || (factor && !code) || (action.kind === 'email' && !email))}>
          {action.kind === 'confirm' ? 'Подтвердить почту' : action.kind === 'email' ? 'Отправить код' :
            action.kind === 'link' ? 'Продолжить' : action.kind === 'sessions' ? 'Завершить сеансы' : 'Отвязать'}
        </button>
        <button type="button" disabled={busy} className="btn" onClick={() => clear()}>Отмена</button>
      </div>
    </form>}
  </section>;
}

function identityOrigin(value) {
  try {
    const url = new URL(value.trim());
    if (url.protocol === 'https:' && url.pathname === '/' && !url.search && !url.hash && !url.username && !url.password) return url.origin;
  } catch (e) {}
  return '';
}

function IdentityProviderConfig({ item, origin, update, secure, openssl }) {
  const id = item.id, [title, link, instructions] = IDENTITY_SETUP[id];
  const callback = origin && origin + '/api/identity/callback/' + id;
  const copy = async () => {
    try { await navigator.clipboard.writeText(callback); toast('Адрес скопирован'); }
    catch (e) { askText('Адрес возврата', callback, { readOnly: true, hint: 'Скопируй этот адрес в настройках сервиса.' }); }
  };
  return <details className="vi-config-details">
    <summary>
      <IdentityMark id={id} />
      <span className="vi-id-name"><b>{IDENTITY_NAMES[id]}</b><small>{item.enabled ? 'Включён' : 'Выключен'}</small></span>
      <Icon n="chev" />
    </summary>
    <div className="vp-hint"><a href={link} target="_blank" rel="noopener noreferrer">{title} ↗</a> · {instructions}</div>
    {callback ? <div className="vi-callback">
      <span>Адрес возврата</span><code>{callback}</code>
      <button type="button" className="vi-link" onClick={copy}>Копировать адрес</button>
    </div> : <p className="vp-hint">Введи HTTPS-адрес сервера выше, чтобы получить адрес возврата.</p>}
    <fieldset className="vi-config-section" disabled={!secure}>
      <Field label="Идентификатор приложения · Client ID">
        <input value={item.clientId || ''} autoCapitalize="off" autoCorrect="off" spellCheck={false}
          autoComplete="off" maxLength={256} onChange={e => update({ clientId: e.target.value })} />
      </Field>
      <Field label="Секрет приложения · Client Secret"
        hint={item.hasSecret ? 'Уже сохранён. При смене Client ID задай новый секрет.' : 'Выдаётся при создании приложения для входа.'}>
        <input type="password" value={item.clientSecret || ''} autoComplete="new-password" maxLength={1024}
          placeholder={item.hasSecret ? 'Оставь пустым, чтобы сохранить' : ''} onChange={e => update({ clientSecret: e.target.value })} />
      </Field>
      <label className="check"><input type="checkbox" checked={item.enabled} disabled={!item.enabled && !openssl && id !== 'yandex'}
        onChange={e => update({ enabled: e.target.checked })} /> Включить вход через {IDENTITY_NAMES[id]}</label>
    </fieldset>
  </details>;
}

function IdentityConfig({ hubEnabled }) {
  const [data, setData] = useState(null), [password, setPassword] = useState(''), [code, setCode] = useState('');
  const [factor, setFactor] = useState(false), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  useEffect(() => { api('GET', 'identity/config').then(setData).catch(e => setError(e.message)); }, []);
  const updateProvider = (id, patch) => setData(old => ({
    ...old, providers: old.providers.map(p => p.id === id ? { ...p, ...patch } : p),
  }));
  const save = async e => {
    e.preventDefault(); setBusy(true); setError('');
    try {
      const r = await api('POST', 'identity/config', {
        origin: data.origin, revision: data.revision,
        providers: data.providers.map(p => ({ id: p.id, enabled: p.enabled, clientId: p.clientId, clientSecret: p.clientSecret || '' })),
        mail: data.mail, password, ...(factor ? { code } : {}),
      });
      if (r.needCode) { setFactor(true); setCode(''); }
      else { setData(r); setPassword(''); setCode(''); setFactor(false); toast('Настройки входа сохранены'); }
    } catch (e) { setError(e.message); setCode(''); }
    setBusy(false);
  };
  if (!data) return <section className="panel">{error || <Spinner />}</section>;
  const origin = identityOrigin(data.origin);
  return <form className="vi-config" onSubmit={save}>
    <section className="panel">
      <h3 className="sec">Адрес для входа</h3>
      <p className="vp-hint">Кнопки сервисов появятся только по этому адресу. Локальный вход по паролю сохранится.</p>
      <Field label="HTTPS-адрес Viora" hint={data.fixed ? "Адрес задан в настройках запуска сервера" : "Только адрес сайта, без пути и номера камеры"}>
        <input type="url" readOnly={!!data.fixed} value={data.origin} placeholder="https://video.example.org" spellCheck={false} autoCorrect="off"
          autoCapitalize="off" onChange={e => setData({ ...data, origin: e.target.value })} />
      </Field>
      {!data.secure && <div className="note">Здесь можно подготовить адреса возврата. Для ввода ключей и сохранения настроек открой Viora по HTTPS.</div>}
      {origin && origin !== location.origin && data.secure && <div className="note">Вход будет доступен на {origin}. Проверь адрес перед сохранением.</div>}
      {data.origin && !origin && <div className="note bad" role="alert">Укажи полный HTTPS-адрес сервера без пути.</div>}
    </section>
    <section className="panel">
      <h3 className="sec">Сервисы для входа</h3>
      <p className="vp-hint">Регистрация по приглашению. Новую заявку и права на камеры подтверждает администратор в разделе «{hubEnabled ? 'Аккаунты Hub' : 'Аккаунты этого сервера'}».</p>
      {!data.openssl && <div className="note">Для Google и Telegram обнови Docker-образ Viora с OpenSSL.</div>}
      {data.providers.map(item => <IdentityProviderConfig key={item.id} item={item} origin={origin} secure={data.secure}
        update={patch => updateProvider(item.id, patch)} openssl={data.openssl} />)}
    </section>
    <section className="panel">
      <h3 className="sec">Почта</h3>
      <label className="check"><input type="checkbox" checked={data.mail} disabled={!data.secure || (!data.smtpReady && !data.mail)}
        onChange={e => setData({ ...data, mail: e.target.checked })} /> Восстановление пароля по почте</label>
      <p className="vp-hint">{!data.smtpReady ? 'Сначала настрой SMTP с TLS и адресом отправителя в разделе «Уведомления».' :
        data.mail && data.currentOrigin && !data.mailActive ? 'Для активации подтверди настройки паролем и сохрани их.' :
        'Пользователь подтвердит свой адрес в разделе «Мой аккаунт». Коды не отправляются получателям уведомлений с камер.'}</p>
    </section>
    {data.secure && <section className="panel">
      <h3 className="sec">Подтвердить изменения</h3>
      <Field label="Текущий пароль администратора"><input type="password" value={password} onChange={e => setPassword(e.target.value)} autoComplete="current-password" /></Field>
      {factor && <IdentityFactor code={code} setCode={setCode} />}
      {error && <div className="note bad" role="alert">{error}</div>}
      <button className="btn primary" disabled={busy || !password || (factor && !code) || (!!data.origin && !origin)}>Сохранить</button>
    </section>}
  </form>;
}
