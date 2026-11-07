# Rack Rec — правила для Codex

Ты работаешь вместе с Claude Code над одним проектом. Claude ведёт проект: раздаёт задания, собирает всё в сервер и интерфейс и выкладывает на NAS. Ты делаешь отдельные модули по заданиям.

## Что это
Rack Rec — видеорегистратор (NVR) в Docker с веб-интерфейсом (PWA). Сервер на Python 3.12, **только стандартная библиотека**. Единственная внешняя программа — ffmpeg/ffprobe (есть в Docker-образе). Интерфейс — React без фреймворка-сборщика: `web/src/NN_*.jsx` склеиваются в `web/app.js` командой `python build.py`.
Подробности и журнал работ — в `CLAUDE.md`. Прочитай его целиком перед первым заданием.

## Как устроен код
- `rackrec/server.py` — HTTP-сервер, все маршруты `/api/...`, класс `App`. `VERSION` только здесь.
- `rackrec/store.py` — `config.json` (камеры, пароли, настройки), права 600.
- `rackrec/ff.py` — всё про ffmpeg: `input_args(cam)`, `full_url(cam)`, `mask()`, `friendly()`, `snapshot()`, `live_cmd()`.
- `rackrec/live.py` — живой просмотр (ffmpeg → HLS по запросу).
- `rackrec/discover.py`, `onvif.py`, `brands.py` — поиск камер, ONVIF, RTSP-пути по маркам.
- `tools/smoke.py`, `tools/*_test.py` — тесты. Код выхода 0 = OK, в конце печатается «ВСЁ OK».
- Камера в конфиге: `{id, name, url (без логина), sub, user, password, transport, enabled, codec, width, height, fps}`. Демо-камера `demo://test` — картинка ffmpeg без железа.

## Правила
1. **Задания берёшь только из `TASKS.md`.** Делай только свою задачу и меняй только файлы, перечисленные в ней. Если нужно поменять чужой файл (особенно `server.py` и `web/src/*`), не меняй его, а напиши в отчёте, что и где нужно поменять: Claude встроит сам. Так вы не перезапишете работу друг друга.
2. **На NAS не выкладываешь** и `deploy.py` не запускаешь: выкладывает только Claude. Docker на NAS не трогаешь.
3. **git:** проект — закрытый репозиторий `mikolord/rack-rec`. Коммитит и пушит **только Claude**. Ты не коммитишь: оставляешь изменения в папке, Claude смотрит `git diff` и коммитит. Никаких `git reset`, `checkout`, `stash`, `clean`: этим можно стереть чужую несохранённую работу. Смотреть историю и diff можно (`C:\Users\Admin\network-tools\bin\git\cmd\git.exe`).
4. **Rack Live** (`C:\Users\Admin\network-tools\rack-live-v2`) только читать, если нужен пример. Ничего в нём не менять.
5. **Секреты:** пароли камер, RTSP-ссылки с паролем и пароль NAS не печатать, не писать в логи и не класть в код или тесты. В тестах только адреса 192.0.2.x / 198.51.100.x / 203.0.113.x / 127.0.0.1. Ошибки ffmpeg пропускай через `ff.mask` / `ff.friendly`.
6. **Без новых зависимостей:** только стандартная библиотека Python и ffmpeg.
7. **Windows + PowerShell 5.1:** Python — `C:\Python314\python.exe`, перед запуском `$env:PYTHONIOENCODING='utf-8'`. Нет `&&`. UTF-8 файлы не править через `Get-Content`/`Set-Content` (ломают кириллицу, добавляют BOM).
8. **ffmpeg на этом ПК нет.** Части тестов, которым он нужен, должны пропускаться без него (печатать SKIP), остальное должно проверяться и без него. С ffmpeg тесты прогонит Claude внутри Docker-образа при выкладке.
9. **Стиль кода — как в остальном проекте:** одна команда в строке, без =1;b=2 и if x:raise ... в одну строку, пробелы вокруг = и после запятых (в ackup.py, camadmin.py было сжато — при следующей правке этих файлов разверни).
10. Тексты для пользователя — по-русски, коротко и простыми словами. Комментарии в коде — по-английски, как в остальном проекте.

## Возможность целиком: свой сервер и свой интерфейс (с 08.11.2026)
Теперь ты можешь делать функции «от сервера до кнопки», не трогая файлы Claude. Твои файлы — только такие:
- `rackrec/api_<имя>.py` — маршруты API. Сервер подхватывает их сам при запуске:
  ```python
  from . import ext

  @ext.route('GET', r'cameras/([0-9a-f]{8})/video')     # путь после /api/, полное совпадение; вход обязателен (public=True — без входа, только если это правда нужно)
  def video_get(h, app, m):
      cam = app.cfg.camera(m.group(1))
      if not cam:
          return h.err(404, 'Камера не найдена')
      return h.send(200, {...})

  @ext.on_start
  def start(app): ...                                    # один раз при запуске: свои фоновые потоки
  ```
  `h` — обработчик запроса: `h.body()` (JSON-тело запроса), `h.send(code, dict|bytes|str, content_type, headers)`, `h.err(code, текст)`, `h.send_file(путь, тип, имя_для_скачивания)` (с Range).
  `app` — сервер: `app.cfg` (Store: `.cameras`, `.camera(id)`, `.data['settings']`, `.save()`, `.lock`), `app.host(cam)` (IP камеры), `app.recorder`, `app.alarms.events`, `app.alarms.motion`, `app.locks`, `app.shares`, `app.live`, `app.status`, `app.snapshot(cam)`, `app.changed()` (камеры изменились), `app.sys` (health/forecast), `app.problems()`. Пароль камеры — `cam['user']`, `cam['password']` (наружу не отдавать никогда).
  Сломанный файл не уронит регистратор: он попадёт в `GET /api/ext` → `failed` с причиной.
- `web/src/85_<имя>.jsx` — интерфейс. Подключение к готовым местам (в конце твоего файла):
  ```js
  EXT.tabs.push({ id: 'timelapse', label: 'Таймлапс', icon: 'film', Comp: MyTab });   // своя вкладка (перед «Настройками»), Comp({ s, reload })
  EXT.settings.push(MyPanel);     // панель в Настройках: Comp({ s, reload }); s — то, что отдаёт GET /api/state
  EXT.camera.push(MySection);     // раздел в окне настроек камеры: Comp({ cam })
  EXT.viewer.push(MyButton);      // поверх живого просмотра, слева внизу: Comp({ cam })
  EXT.archive.push(MyBlock);      // под плеером архива: Comp({ s, cam, cid, day, data, cur, clip, play })
  ```
  Готовое из ядра: `api(method, path, body)`, `toast(текст, ошибка?)`, `Icon`, `Field`, `Sheet`, `Spinner`, `fmtBytes`, `hms`, `dayOf`, `lsGet/lsSet`, классы `panel`, `sec`, `btn`, `btn sm primary`, `note good|bad`, `kv`, `row`, `chips/chip`, `seg`, `mono`. Свои стили — только через `extCss('имя', 'css…')`, `styles.css` не трогать. Упавший компонент показывается строкой «Эта часть сломалась», остальное работает.
  После правки jsx запусти `python build.py` (нужен Node.js; без него Claude соберёт сам — напиши в отчёте).
- Тест — `tools/<имя>_test.py` через помощника: `from srvtest import TestServer` (поднимает настоящий сервер на временных данных, вход уже выполнен, `s.call(...)`, `s.ffmpeg`). Добавь его в `tools/run_tests.sh`.
- Если для фичи нужно поменять файл Claude (`server.py`, `00_core.jsx`, `30_cameras.jsx`, …) — не меняй, опиши в отчёте, что и где.
## Как сдавать задание
В `TASKS.md` у своей задачи поставь статус `ГОТОВО (Codex)` и допиши под ней короткий отчёт:
- какие файлы создал или изменил;
- какие тесты прогнал и с каким результатом (вывод «ВСЁ OK» или что упало);
- что не проверено;
- что Claude нужно встроить в `server.py` / интерфейс (точные имена функций и маршрутов).
Если что-то в задании неясно или кажется неправильным — не угадывай, напиши вопрос в отчёте со статусом `ВОПРОС`.
