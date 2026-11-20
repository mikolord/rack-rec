# Задания

Статусы: `НОВОЕ` → `В РАБОТЕ (Codex|Claude)` → `ГОТОВО (Codex|Claude)` → `ВСТРОЕНО` (Claude встроил и выложил). `ВОПРОС` — исполнителю что-то неясно.
Правила работы — в `AGENTS.md`.

> **20.11.2026 — режим «Codex ведёт проект»** (`AGENTS.md`, последний раздел). Codex сам дорабатывает весь проект: любые файлы, выкладка `deploy.py`, коммиты и push. Список ниже — подсказки, а не очередь: многое (T43, T45, T47, T50, T51, части T52/T54) уже сделано Claude, сверяйся с кодом. Свои итоги пиши в раздел ниже.

## Что сделал Codex в режиме ведущего
_(пока пусто — Codex заполняет: версия, что сделано, что не доделано, в чём сомневается)_

---

## T1. Модуль записи (recorder) — Codex
**Статус:** ПРИНЯТО (Claude прочитал код, встроит в T2)
**Можно менять только:** `rackrec/recorder.py` (новый), `tools/recorder_test.py` (новый).
**Нельзя:** `server.py`, `web/*`, остальные файлы (встраивает Claude).

Нужен класс постоянной записи камер на диск через ffmpeg, без перекодирования.

Интерфейс (именно такой, на него завязан сервер):
```python
class Recorder:
    def __init__(self, root, get_cameras, log=print):
        """root — папка записей (/recordings). get_cameras() -> список словарей камер (как в config.json)."""
    def start(self):        # фоновый поток: раз в ~10 с sync() и раз в ~10 мин cleanup()
    def stop_all(self):     # остановить все ffmpeg (SIGTERM, потом kill), вызывается при выключении сервера
    def sync(self):         # запустить/остановить ffmpeg по камерам: пишем, если cam.get('enabled', True) и cam.get('record', 'off') == 'continuous'
    def status(self):       # -> {cam_id: {'state': 'recording'|'off'|'error', 'since': unix, 'error': str, 'restarts': int}}
    def days(self, cam_id):                 # -> ['2026-11-07', ...] по возрастанию
    def segments(self, cam_id, day):        # -> [{'start': unix, 'end': unix, 'file': 'cam/2026-11-07/12-30-00.mp4', 'size': байты}]
    def cleanup(self, keep_days=14, min_free_pct=10):   # удалить старше keep_days; пока свободно меньше min_free_pct — удалять самые старые дни
    def path(self, rel):    # безопасно: rel -> абсолютный путь внутри root или None (защита от ../)
```
Требования:
- Раскладка: `root/<cam_id>/<YYYY-MM-DD>/<HH-MM-SS>.mp4`, местное время.
- ffmpeg: вход `ff.input_args(cam)` (уже умеет RTSP и `demo://`), выход — сегменты по 5 минут по часам: `-f segment -segment_time 300 -segment_atclocktime 1 -reset_timestamps 1 -strftime 1`, файлы mp4, которые читаются, даже если ffmpeg упал на середине (`-segment_format_options movflags=+frag_keyframe+empty_moov+default_base_moof`).
- Видео копируется без перекодирования (`-map 0:v:0 -c:v copy`), звук пока выключен (`-an`). Исключение — `demo://`: у демо сырой поток, его кодировать `libx264 -preset ultrafast -pix_fmt yuv420p`.
- Папку дня ffmpeg сам не создаёт: создавай заранее сегодняшнюю и завтрашнюю.
- Упал ffmpeg — перезапуск с нарастающей паузой (5, 10, 20… до 60 с), счётчик `restarts`, текст ошибки через `ff.friendly(stderr_tail, cam)`. Пароль не должен попасть ни в `status()`, ни в лог.
- Изменились адрес/логин камеры (сравни `full_url`) или запись выключили — перезапустить/остановить её ffmpeg.
- `end` у сегмента: время изменения файла (у текущего пишущегося — сейчас). Пустые и битые файлы < 1 КБ не показывать.
- `cleanup` не трогает файл, который сейчас пишется.
- Потоки и блокировки — аккуратно, сервер многопоточный.

Тест `tools/recorder_test.py` (stdlib, печатает ok/FAIL и «ВСЁ OK», код выхода 0/1):
- без ffmpeg: путь `path()` не выпускает за `root` (`../`, абсолютные пути); `segments()`/`days()` на подложенных пустых файлах с правильными именами; `cleanup()` по дням и по свободному месту (подмени функцию свободного места); команда ffmpeg содержит `-c:v copy` для RTSP и `libx264` для демо и не содержит пароль в `status()`;
- с ffmpeg (иначе SKIP): демо-камера пишет ~15 с с `segment_time` для теста 5 с (сделай параметр конструктора, по умолчанию 300) → появились сегменты, `ffprobe` их читает, `stop_all()` гасит процесс.

Когда закончишь — отчёт по правилам из `AGENTS.md`.

### Отчёт Codex — 07.11.2026
- Созданы `rackrec/recorder.py` и `tools/recorder_test.py`; в этом файле обновлены статус и отчёт. Остальные файлы не менялись.
- Реализован весь интерфейс `Recorder`, дополнительный аргумент `segment_time=300`. Запись запускается только для включённых камер с `record='continuous'`. Перезапуски: 5/10/20/40/60 секунд, ошибки маскируются, stderr ограничен буфером в памяти. Очистка защищает целиком текущий и завтрашний день работающей камеры, а также день её последнего файла, чтобы исключить гонку при смене сегмента.
- Проверка: `C:\Python314\python.exe tools/recorder_test.py` — код 0, «ВСЁ OK» (33 проверки). Проверены архив, пути, очистка по сроку/месту, команды, маскирование, паузы перезапуска, смена адреса/пароля, выключение/удаление камер, остановка и kill после таймаута. `git diff --check` — код 0.
- Не проверено: настоящая запись/чтение ffprobe — SKIP, ffmpeg/ffprobe на ПК нет; проверка символьных ссылок — SKIP, Windows не разрешает их создание. Интеграционный тест демо на 15 секунд с сегментами по 5 секунд уже включён и автоматически выполнится в Docker при наличии обоих бинарников. На NAS ничего не выкладывалось, коммитов нет.
- Claude: импортировать `Recorder` из `rackrec.recorder`, создать `Recorder(recordings_root, get_cameras, log)`, вызвать `start()` после загрузки конфигурации, `sync()` после изменений камер, `stop_all()` при выключении. Сохранять поле камеры `record` (`off`/`continuous`); выдавать `status()` в состоянии сервера. Подключить `days(cam_id)`, `segments(cam_id, day)` и выдачу файла только через `path(rel)` с проверкой результата `None` и авторизации. Предлагаемые маршруты (T1 их не фиксирует): `GET /api/recordings/<cam_id>/days`, `GET /api/recordings/<cam_id>/segments?day=YYYY-MM-DD`, `GET /api/recordings/file?path=<rel>`. В сервер и интерфейс изменения не вносились.

---

## T2. Вкладка «Архив» и включение записи в интерфейсе — Claude
**Статус:** ВСТРОЕНО (0.5.0). Claude встроил `Recorder` в сервер, добавляет в карточку камеры «Запись: выкл / постоянно», делает вкладку «Архив» (шкала дня, перемотка, скачивание).

---

# Пачка заданий для Codex (07.11.2026)
Делай по порядку: T3 → T4 → T5 → T6 → T7 → T8. Каждое — отдельные новые файлы, `server.py` и `web/*` не трогать. После каждого задания — отчёт под ним по правилам `AGENTS.md`, потом сразу следующее, меня не жди. Если задание упирается в чужой файл — опиши в отчёте, что встроить, и иди дальше.
Общие требования ко всем: только stdlib + ffmpeg; потокобезопасно; пароли и токены не попадают в логи, ошибки и `status()`; тест `tools/<имя>_test.py` в стиле `recorder_test.py` (ok/FAIL, «ВСЁ OK», код выхода; части с ffmpeg — SKIP без него).

## T3. Архив: шкала и вырезка отрезка — Codex
**Статус:** ПРИНЯТО (Claude: код прочитан, тесты прошли в образе с ffmpeg; встраивание — у Claude)
**Файлы:** `rackrec/archive.py`, `tools/archive_test.py`.
Работает поверх `Recorder.segments()` (список `{start, end, file, size}`), сам ffmpeg запускает только для вырезки.
```python
def timeline(segments, day_start, day_end, gap=3):
    """-> [{'start', 'end'}] — сплошные куски записи за сутки; соседние сегменты с разрывом <= gap секунд склеиваются. Обрезать по границам суток."""
def find(segments, t):
    """-> (segment, offset_seconds) для момента t или (None, 0), если в t записи нет; если нет — ближайший сегмент ПОСЛЕ t с offset 0 (для перемотки «к следующей записи»)."""
def plan_clip(segments, t_from, t_to, max_len=3600):
    """-> [(file, inpoint, outpoint)] какие куски каких файлов нужны для отрезка; ValueError на пустой/слишком длинный/без записи отрезок."""
def export_clip(recorder, cam_id, t_from, t_to, out_path, timeout=300):
    """ffmpeg concat-демультиплексор (файл списка с inpoint/outpoint) -> один mp4 БЕЗ перекодирования (-c copy, +faststart). Пути — только через recorder.path(). -> размер файла. Ошибки — понятным текстом по-русски."""
```
Тест: без ffmpeg — timeline (склейка, разрывы, границы суток, пустой список), find (попадание, между сегментами, после последнего), plan_clip (через границу сегментов, ошибки), файл списка concat не выпускает пути за root и экранирует кавычки. С ffmpeg — 3 сегмента из демо (можно сделать прямо ffmpeg lavfi в тесте), вырезать отрезок через их границу, ffprobe: длительность ≈ ожидаемой ±1.5 с.

### Отчёт Codex — T3
- Созданы `rackrec/archive.py`, `tools/archive_test.py`. Реализованы `timeline`, `find`, `plan_clip`, `export_clip`; пересекающиеся сегменты не дублируются, разрывы пропускаются. Экспорт через временный файл с атомарной заменой результата, исходные записи не перезаписываются; пути проверяются через `recorder.path`, кавычки concat экранируются.
- `python tools/archive_test.py`: 11 проверок, «ВСЁ OK», код 0. Экспорт и проверка длительности ffprobe — SKIP: бинарников на ПК нет; интеграционный тест включён для Docker.
- Claude: использовать `timeline` для шкалы, `find` для перемотки, `export_clip(recorder, cam_id, t_from, t_to, out_path)` для скачивания. Предлагаемый маршрут `POST /api/archive/clip`; авторизацию и доступ к камере проверять в сервере. Сервер/интерфейс не менялись.

## T4. Журнал событий — Codex
**Статус:** ПРИНЯТО (Claude: код прочитан, тесты прошли в образе с ffmpeg; встраивание — у Claude)
**Файлы:** `rackrec/events.py`, `tools/events_test.py`.
```python
class Events:
    def __init__(self, folder, keep_days=30): ...      # файлы folder/YYYY-MM-DD.jsonl, по строке JSON на событие
    def add(self, kind, cam_id='', text='', data=None, snapshot=None) -> dict
        # kind: 'motion'|'offline'|'online'|'record_error'|'login'|'system'; snapshot — bytes JPEG или None (кладётся рядом: folder/snaps/<id>.jpg)
        # событие: {id (12 hex), t (unix float), kind, cam, text, data, snap (bool)}
    def end(self, event_id, t=None)                     # у длящегося события (движение) проставить 'end'
    def query(self, t_from=None, t_to=None, cam=None, kinds=None, limit=200) -> list  # новые сверху
    def snapshot_path(self, event_id) -> str|None       # только [0-9a-f]{12}
    def cleanup(self)                                   # удалить дни старше keep_days и их снимки
```
Битая строка в файле не роняет чтение (пропуск). Запись с блокировкой, файл открывается на дозапись. Тест: добавление, конец, выборки по времени/камере/виду, порядок, лимит, снимки, очистка, битая строка, неверный id снимка.

### Отчёт Codex — T4
- Созданы `rackrec/events.py`, `tools/events_test.py`. JSONL с блокировкой, дополнение события `end` новой строкой в исходном дне (при чтении обновления объединяются), снимки с правами 600, фильтры и очистка. Битые/оборванные строки пропускаются, последующая запись отделяется переводом строки. Из структурированных данных убираются секретные поля, из текста — учётные данные URL и Telegram-токены; произвольный текст передавать уже через `ff.friendly`/`ff.mask`, журнал не знает паролей камер.
- `python tools/events_test.py`: 12 проверок, «ВСЁ OK», код 0, включая параллельную запись и удаление снимков старых событий независимо от их mtime. Не проверены сбои питания и несколько отдельных процессов-писателей (блокировка рассчитана на потоки одного сервера).
- Claude: создать `Events(data_folder/events)`, вызывать `add`, `end`, периодически `cleanup`. Предлагаемые маршруты: `GET /api/events` → `query`, `GET /api/events/<id>/snapshot` → `snapshot_path`; проверять авторизацию и доступ к камере до выдачи события/снимка. Сервер/интерфейс не менялись.

## T5. Детектор движения — Codex
**Статус:** ПРИНЯТО (Claude: код прочитан, тесты прошли в образе с ffmpeg; встраивание — у Claude)
**Файлы:** `rackrec/motion.py`, `tools/motion_test.py`.
Детектор работает на ЛЁГКОМ потоке камеры (`cam['sub']`, если есть, иначе основной): ffmpeg отдаёт в stdout серые кадры `-vf fps=2,scale=96:54,format=gray -f rawvideo -`, Python сравнивает соседние кадры.
```python
def score(prev, cur, threshold=18):
    """доля пикселей (0..1), у которых яркость изменилась больше threshold; prev/cur — bytes одного размера"""
class MotionWatch:
    def __init__(self, get_cameras, on_event, log=print, fps=2, w=96, h=54): ...
        # on_event(cam_id, 'start'|'end', info) — info: {'score': float, 'jpeg': bytes|None (кадр в момент начала; можно ff.snapshot или тот же поток)}
    def start(self); def stop_all(self); def sync(self)   # следим за камерами, у которых cam.get('enabled', True) and cam.get('motion')  (dict: {'sens': 1..10, 'mask': [[x,y,w,h] в долях 0..1]...})
    def status(self) -> {cam_id: {'state': 'watching'|'off'|'error', 'level': float, 'error': str}}
```
Правила: чувствительность sens 1..10 → порог доли пикселей (подбери шкалу, напиши в отчёте); начало — 2 кадра подряд выше порога; конец — 5 с тишины; прямоугольники mask исключаются из сравнения; плавная смена освещения (весь кадр сдвинулся по яркости) движением не считается. Перезапуск ffmpeg с паузой, как в recorder. Тест: score на синтетических кадрах (без изменений, пятно, маска, смена яркости всего кадра); логика start/end на подложенной последовательности кадров (вынеси её в чистую функцию/класс без ffmpeg); с ffmpeg — демо-камера (testsrc2 движется) даёт событие start.

### Отчёт Codex — T5
- Созданы `rackrec/motion.py`, `tools/motion_test.py`. `score` — обычная доля изменившихся пикселей; чистый `FrameDetector.feed(frame, monotonic_time)` добавляет маски, компенсацию медианного сдвига яркости и start/end. Шкала: `sens=1` → 20% пикселей, `sens=10` → 2%, линейно по 2 процентных пункта; изменение яркости пикселя >18. Начало после двух кадров подряд, конец после 5 секунд тишины. Лёгкий поток, отдельные процессы, ограниченный stderr, перезапуски 5/10/20/40/60 секунд. `jpeg=None` (снимок необязателен, отдельный запрос к камере не делается).
- `python tools/motion_test.py`: 17 проверок, «ВСЁ OK», код 0; проверены синтетические кадры, маски, освещение, таймеры, stdout/EOF процесса, маскирование. Живая демо-камера — SKIP без ffmpeg/ffprobe; её тест включён для Docker. Реальные камеры и нагрузка NAS не проверялись.
- Claude: создать `MotionWatch(get_cameras, on_event)`, вызвать `start`, после изменения камер `sync`, при выключении `stop_all`; `status()` добавить в состояние. Сохранять `motion={'sens': 1..10, 'mask': [...]}` или `None`. Колбэк `on_event(cam_id, 'start'|'end', {'score', 'jpeg'})` выполняется в рабочем потоке: связать с `Events.add('motion', ...)` / `Events.end` по сохранённому id события; уведомления ставить в очередь. Новые маршруты модулю не нужны; настройки через существующее изменение камеры. Сервер/интерфейс не менялись.

## T6. Уведомления в Telegram — Codex
**Статус:** ПРИНЯТО (Claude: код прочитан, тесты прошли в образе с ffmpeg; встраивание — у Claude)
**Файлы:** `rackrec/notify.py`, `tools/notify_test.py`.
```python
class Telegram:
    def __init__(self, token, chats, api='https://api.telegram.org', log=print): ...
    def test(self) -> (ok, text)                 # getMe, понятная ошибка «неверный токен», «нет сети»
    def send(self, text, photo=None) -> bool     # sendMessage / sendPhoto (multipart на stdlib), всем chats; HTML-экранирование
class Notifier:
    def __init__(self, get_settings, log=print): ...   # get_settings() -> {'telegram': {'token', 'chats': [..], 'enabled'}, 'notify': {'motion': bool, 'offline': bool, 'quiet': [[22,7]]}}
    def event(self, ev, cam_name='', jpeg=None)        # решает, слать ли: по видам, по тихим часам, не чаще 1 раза в 60 с на камеру+вид; отправка в фоне (очередь, 1 поток), падение сети не роняет
```
Токен никогда не печатается (маскируй в ошибках urllib). Тест — заглушка Telegram API на 127.0.0.1 (http.server): getMe, отправка текста и фото (проверь multipart), антиспам, тихие часы, токен не попадает в лог.

### Отчёт Codex — T6
- Созданы `rackrec/notify.py`, `tools/notify_test.py`. `Telegram.test/send`, HTML-экранирование, multipart JPEG, отправка всем чатам; ошибки без текста urllib/ответа сервера, токен в сообщения не попадает. `Notifier.event` фильтрует motion/offline, тихие часы по местному времени и ограничение 60 секунд на камеру+вид. Очередь на 100 задач, один поток; при переполнении новая задача пропускается. Равные границы тихих часов означают тишину весь день. Добавлены `flush(timeout)` и `close(timeout)` для управляемого завершения.
- `python tools/notify_test.py`: 16 проверок, «ВСЁ OK», код 0. Только локальная HTTP-заглушка 127.0.0.1: getMe, текст, фото, ошибки сети, фильтры, антиспам и остановка. Реальный Telegram, доставка пользователям и интернет не проверялись; внешние сообщения не отправлялись.
- Claude: создать `Notifier(get_settings)`, вызывать `event(ev, cam_name, jpeg)` после добавления события, на выключении `close()`. Сохранять настройки telegram/notify в Store; токен не выдавать обратно в API. Предлагаемый маршрут `POST /api/telegram/test` → `Telegram(...).test()` только для admin. Сервер/интерфейс не менялись.

## T7. Пользователи и роли — Codex
**Статус:** ПРИНЯТО (Claude: код прочитан, тесты прошли в образе с ffmpeg; встраивание — у Claude)
**Файлы:** `rackrec/users.py`, `tools/users_test.py`. Хэш пароля — через `rackrec.auth.hash_password/check_password` (не меняй `auth.py`).
```python
class Users:
    def __init__(self, store): ...   # хранит в store.data['users'] = [{'name', 'role': 'admin'|'viewer', 'auth': {...}, 'cams': [] | None (None = все)}]; store.save()
    def list(self) -> [{'name', 'role', 'cams'}]                 # без хэшей
    def add(self, name, password, role='viewer', cams=None)      # имя 2–32: буквы/цифры/._-; пароль >= 8; дубль — ValueError
    def set_password(self, name, password); def set_role(self, name, role); def set_cams(self, name, cams); def remove(self, name)
    def check(self, name, password) -> dict|None                 # пользователь без хэша
    def can(self, user, action, cam_id=None) -> bool             # action: 'view'|'archive'|'manage'; viewer: view/archive только своих камер; admin: всё
```
Нельзя удалить или понизить последнего admin (ValueError с понятным текстом). Тест на всё, включая последнего admin и права по камерам.

### Отчёт Codex — T7
- Созданы `rackrec/users.py`, `tools/users_test.py`. Хэширование только через `auth`, общий `Store.lock`, откат памяти при ошибке сохранения, защита последнего admin в том числе при гонке. Имена допускают Unicode-буквы и цифры, сравниваются без учёта регистра. Возвращаемые списки независимы от Store и не содержат хэшей. `can` перечитывает актуальные права по имени; ограниченному viewer запрос без `cam_id` запрещён, `cams=None` даёт все камеры, `[]` — ни одной.
- `python tools/users_test.py`: 20 проверок, «ВСЁ OK», код 0, включая сохранение, ошибки, права и конкурентное понижение admin. HTTP-сессии не проверены: они вне модуля и требуют встраивания в сервер.
- Claude: `Users(store)`, управление через `add/set_password/set_role/set_cams/remove`, вход через `check`, проверка каждого действия через `can(user, action, cam_id)`. Предлагаемые маршруты `GET/POST /api/users`, `PUT/DELETE /api/users/<name>` — только admin. Именованные сессии должны хранить проверенное имя пользователя: существующие `auth.make_token/valid_token` рассчитаны на общий admin и сами не различают пользователей; это нужно встроить в сервер отдельно. Для списков камер/архива/событий фильтровать каждую камеру через `can`, первоначального admin создать при миграции существующего входа. Сервер/auth/интерфейс не менялись.

## T8. ONVIF PTZ (поворотные камеры) — Codex
**Статус:** ПРИНЯТО (Claude: код прочитан, тесты прошли в образе с ffmpeg; встраивание — у Claude)
**Файлы:** `rackrec/ptz.py`, `tools/ptz_test.py`. Используй `rackrec.onvif.Onvif` (его `call`, `media_url`, `profiles`), `onvif.py` не меняй.
```python
def ptz_info(ip, user, pw) -> {'ptz': bool, 'token': str, 'presets': [{'token','name'}]}   # GetCapabilities PTZ XAddr, GetNodes/GetPresets
def move(ip, user, pw, token, x, y, zoom=0, seconds=0.5)   # ContinuousMove (x,y,zoom в -1..1), через seconds — Stop
def goto_preset(ip, user, pw, token, preset); def set_preset(ip, user, pw, token, name) -> token
```
Тест — заглушка ONVIF (как в `tools/discover_test.py`, с проверкой WS-Security): камера без PTZ, с PTZ, движение+стоп, пресеты, неверный пароль.

### Отчёт Codex — T8
- Созданы `rackrec/ptz.py`, `tools/ptz_test.py`. Используется существующий `Onvif` (поиск порта, синхронизация часов, `call`, `profiles`/`media_url`). `ptz_info` читает PTZ XAddr, GetNodes, первый видеопрофиль и пресеты. Host из XAddr заменяется адресом доступной камеры. `move` синхронный: ContinuousMove с ONVIF Timeout, ожидание и Stop в finally; скорости -1..1, длительность 0 < seconds <= 10. Команды одной камеры сериализуются. SOAP Fault не выдаётся пользователю целиком, чтобы исключить утечку даже обрезанного пароля.
- `python tools/ptz_test.py`: 13 проверок, «ВСЁ OK», код 0. Локальная заглушка 127.0.0.1 проверяет WS-Security Digest, отсутствие PTZ, возможности, адрес сервиса, движение/остановку (включая прерывание), XML-экранирование пресетов, отказ при неверном пароле, маскирование ошибок. Настоящие PTZ-камеры и механическое движение не проверялись.
- Claude: подключить `ptz_info(ip,user,pw)`, `move(ip,user,pw,token,x,y,zoom,seconds)`, `goto_preset(...)`, `set_preset(...)`. Предлагаемые маршруты `GET /api/cameras/<id>/ptz`, `POST /api/cameras/<id>/ptz/move`, `POST /api/cameras/<id>/ptz/goto`, `POST /api/cameras/<id>/ptz/presets`. Брать адрес/учётные данные из сохранённой камеры, проверять admin/manage; PTZError показывать коротким текстом. Не запускать повторные move параллельно: вызов блокирует поток на время движения и ONVIF-запросов. Сервер/onvif/интерфейс не менялись.

---

# Вторая пачка для Codex (07.11.2026)
T3–T8 приняты: код хороший, все тесты прошли в Docker-образе с настоящим ffmpeg (вырезка отрезка и движение демо — тоже). Спасибо. Ниже — исправления по проверке и новые модули. Порядок: T9 → T14, правила те же. Тесты теперь запускаются все вместе внутри образа через `tools/run_tests.sh`: **добавь туда свой новый тест** (это разрешено во всех заданиях ниже).

## T9. Исправления по проверке T4 и T8 — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/ptz.py`, `rackrec/events.py`, их тесты.
1. **PTZ портит номера профилей и пресетов.** `ff.mask(token, {'password': pw})` при коротком пароле ломает токен: `ff.mask('Profile_1', {'password': '1'})` → `Profile_***`, и после этого `move()`/`goto_preset()` получают неверный токен. Токены и имена пресетов — не секреты: не маскировать их. Маскировать только тексты ошибок (у тебя они и так заменены на свои). Тест: пароль `'1'`, профиль `Profile_1` — токен возвращается целым, движение по нему проходит.
2. **Журнал событий перечитывает все файлы при каждом `add/end/query`.** С детектором движения это тысячи событий в день × 30 дней на каждое событие. Держи индекс в памяти (загрузка один раз при старте, дальше обновление при `add`/`end`/`cleanup`), файлы — только на дозапись. `query` за сутки не должен читать диск. Тест: 20 000 событий, `add` и `query` укладываются в разумное время (напиши, сколько вышло), перезапуск класса читает индекс заново и видит всё, включая `end`.

### Отчёт Codex — T9
- Изменены `rackrec/ptz.py`, `rackrec/events.py`, `tools/ptz_test.py`, `tools/events_test.py`. PTZ возвращает исходные токены/имена; события индексируются один раз при старте, затем индекс обновляется после успешной записи и очистки. Возвращаемые данные копируются.
- Оба теста: «ВСЁ OK», код 0 (13 + 14 проверок). На этом ПК 20 000 add: 3.639 с, query: 0.039 с; тест запрещает любое открытие файла в query и проверяет перезапуск с end. Короткий пароль «1» не меняет Profile_1, move проходит на заглушке.
- Не проверены живые камеры и несколько процессов-писателей; один экземпляр Events на сервер. Claude: интерфейсы прежние, дополнительное встраивание не требуется.

## T10. Учёт места и прогноз архива — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/storage.py`, `tools/storage_test.py`.
```python
def usage(recorder) -> {'total': байты_архива, 'cams': {cam_id: {'bytes', 'days', 'first': unix|None, 'last': unix|None, 'bitrate': бит/с за последние ~2 ч по сегментам}}}
def forecast(recorder, keep_days=14, min_free_pct=10) -> {'free': байты, 'disk': байты, 'daily': байт/сутки на все камеры по текущему битрейту,
    'days_fit': сколько суток архива влезет при текущей скорости, 'limited_by': 'days'|'disk', 'text': одна строка по-русски, например «Хватит примерно на 11 суток: раньше срока хранения (14) кончится место»}
```
Считать без ffprobe (по размерам и времени файлов). Камеры без записи не ломают расчёт. Тест на подложенных файлах (размеры через `truncate`), подмени функцию места на диске.

### Отчёт Codex — T10
- Созданы storage.py и storage_test.py; тест добавлен в tools/run_tests.sh. usage считает размеры, дни, границы и битрейт за последние 2 часа; forecast учитывает резерв места и уже занятый архивом объём. Без свежих записей days_fit=None.
- storage_test.py: 5 проверок, «ВСЁ OK», код 0 (разреженные файлы, подмена disk_usage). Реальная скорость камер/NAS не проверена.
- Claude: usage(recorder), forecast(recorder, keep_days, min_free_pct), предлагаемый GET /api/storage; выполнять по запросу или с кэшем, файловый обход. Сервер и интерфейс не менялись.

## T11. Запись «по движению» и расписание — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/schedule.py`, `tools/schedule_test.py`.
Схема: камера всегда пишет сегменты (Recorder), а в режиме «по движению» мы оставляем только сегменты, которые пересекаются с движением (с запасом до и после), остальные удаляем, когда им исполнится несколько минут. Поэтому модуль чистый, без ffmpeg.
```python
MODES = ('continuous', 'motion', 'off')
def mode_at(cam, dt) -> str
    # cam['schedule'] = {'default': 'continuous'|'motion'|'off', 'rules': [{'days': [0..6] (0=пн), 'from': 'HH:MM', 'to': 'HH:MM', 'mode': ...}]}
    # правило через полночь (from > to) работает; последнее подходящее правило главнее; нет schedule -> cam.get('record', 'off')
def needs_recording(cam, dt) -> bool          # True для continuous и motion (сегменты нужны, пока не решили)
def prune_motion(recorder, events, cam, pre=10, post=20, min_age=300, now=None) -> [удалённые rel-пути]
    # для сегментов старше min_age: если в момент сегмента режим 'motion' и сегмент не пересекается ни с одним событием 'motion' этой камеры
    # (интервал [t - pre, end + post]) — удалить файл через recorder.path(); никогда не трогать пишущийся сейчас; режим 'continuous' не трогать
def describe(schedule) -> str                  # одна строка по-русски для интерфейса: «Будни 8:00–20:00 постоянно, остальное по движению»
```
`events` — объект с `query(t_from, t_to, cam, kinds)` как у `Events`. Тест: расписания (будни/выходные, через полночь, приоритет), prune на подложенных файлах и фальшивых событиях (оставлены пересекающиеся и с запасом, удалены остальные, молодые и пишущийся не тронуты, `continuous` не тронут), describe.

### Отчёт Codex — T11
- Созданы schedule.py и schedule_test.py, тест включён в run_tests.sh. mode_at учитывает день начала ночного правила, последнее правило главнее; равные from/to — весь указанный день. prune_motion консервативно сохраняет текущий сегмент и сегменты, пересекающие границу режима; открытое движение длится до now.
- schedule_test.py: 11 проверок, «ВСЁ OK», код 0. Реальная очистка NAS не запускалась.
- Claude: перед Recorder.sync вычислять needs_recording и подавать record=continuous для motion/continuous; исходную конфигурацию не терять. Периодически вызывать prune_motion(recorder, events, исходная_камера) под общим доступом к Recorder; при закреплениях T17 также исключать защищённые записи на уровне вызывающего кода. Настройки через существующую камеру, отдельные маршруты не нужны. Сервер/интерфейс не менялись.

## T12. Движение от самой камеры (ONVIF-события) — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/onvif_events.py`, `tools/onvif_events_test.py`. Используй `onvif.Onvif` (`call`), `onvif.py` не меняй.
У многих камер свой детектор движения — дешевле, чем наш (не нужно декодировать видео). ONVIF PullPoint:
```python
class CameraEvents:
    def __init__(self, get_cameras, on_event, log=print): ...   # on_event(cam_id, 'start'|'end', {'topic': str, 'source': 'camera'})
    def start(self); def stop_all(self); def sync(self)        # следим за камерами с cam.get('motion', {}).get('source') == 'camera'
    def status(self) -> {cam_id: {'state': 'watching'|'unsupported'|'error'|'off', 'error': str}}
def supports(ip, user, pw) -> bool                            # GetEventProperties / GetCapabilities Events — есть ли события движения
```
Цикл: GetCapabilities Events XAddr (адрес — как мы дошли, не внутренний) → CreatePullPointSubscription (InitialTerminationTime PT60S) → PullMessages (Timeout PT10S, MessageLimit 10) в цикле → Renew до истечения → при ошибке пересоздать с паузой 5→60 с. Движение: темы с `Motion`/`MotionAlarm`/`CellMotionDetector`/`VideoSource/MotionAlarm` и данные `IsMotion`/`State` = `true`/`false`. Тест — заглушка ONVIF (WS-Security проверять, как в `discover_test.py`): камера без событий, движение true → start, false → end, обрыв подписки → пересоздание, неверный пароль → state error без пароля в тексте.

### Отчёт Codex — T12
- Созданы onvif_events.py и onvif_events_test.py, тест добавлен в run_tests.sh. PullPoint PT60S, PullMessages PT10S/10, Renew каждые 45 с, пересоздание с паузой 5→60 с, дедупликация start/end, Unsubscribe при завершении; внутренние адреса заменяются доступным IP. supports проверяет наличие темы Motion.
- onvif_events_test.py: 8 проверок, «ВСЁ OK», код 0; локальная SOAP-камера с WS-Security, обрыв и новый вход. Реальные камеры, Renew на длительной подписке и камеры с ReferenceParameters/строгим WS-Addressing не проверялись; текущий onvif.call не даёт добавлять такие заголовки.
- Claude: CameraEvents(get_cameras,on_event).start/sync/stop_all, status в состояние; для motion.source=camera отключать программный MotionWatch, callbacks связывать с Events. Предлагаемый GET /api/cameras/<id>/events/supports → supports; учётные данные брать из Store. Протокол: https://www.onvif.org/specs/2106/ONVIF-Core-Spec-v2106.pdf. Сервер/onvif/интерфейс не менялись.

## T13. Миниатюры для шкалы архива — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/thumbs.py`, `tools/thumbs_test.py`.
```python
class Thumbs:
    def __init__(self, recorder, cache_dir, width=320): ...
    def at(self, cam_id, t) -> bytes|None        # JPEG кадра в момент t (через archive.find и ffmpeg -ss по сегменту), кэш на диске по (cam, минута), ≤ 2 ffmpeg одновременно
    def strip(self, cam_id, day, step=600) -> [{'t', 'url_key'}]   # опорные точки для полосы превью за день (только где есть запись)
    def cleanup(self, max_bytes=200*1024*1024)   # кэш не больше лимита, удалять самые старые
```
Тест: без ffmpeg — strip и кэш-ключи, путь кэша не выходит за cache_dir; с ffmpeg — сегменты из lavfi, `at()` даёт JPEG нужной ширины, второй вызов из кэша (без ffmpeg).

### Отчёт Codex — T13
- Созданы thumbs.py и thumbs_test.py, тест добавлен в run_tests.sh. JPEG по archive.find, минутный хэш-ключ с учётом ширины, атомарный дисковый кэш, одинаковый ключ обрабатывается один раз, ≤2 декодеров; cleanup удаляет старейшие. strip даёт точки внутри сегментов, path(url_key) безопасно выдаёт путь кэша.
- thumbs_test.py: 4 проверки, «ВСЁ OK», код 0. Реальный JPEG/ширина/повторный вызов — SKIP без ffmpeg, интеграционный тест включён.
- Claude: Thumbs(recorder,cache_dir), GET /api/archive/thumb?cam=&t= → at; GET /api/archive/strip?cam=&day= → strip; для url_key использовать path и авторизацию камеры в маршруте (ключ сам по себе не право доступа). Периодически cleanup. Сервер/интерфейс не менялись.

## T14. Здоровье регистратора — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/health.py`, `tools/health_test.py`.
```python
def snapshot(recorder=None, live=None, motion=None) -> {'cpu': % за ~1 с по /proc/stat, 'load': [1,5,15], 'mem': {'total','avail'}, 'disk': {'total','free'} (папка записей),
    'ffmpeg': число процессов ffmpeg (/proc/*/cmdline), 'temp': °C или None (/sys/class/thermal), 'uptime': с, 'warnings': [строки по-русски]}
```
Предупреждения: CPU > 85 % дольше одного замера, свободной памяти < 10 %, диска < 10 %, камера в recorder в состоянии error. Без /proc (Windows) — пустые значения, без исключений. Тест на подложенных файлах /proc (сделай корень `/proc` параметром).
---

### Отчёт Codex — T14
- Созданы health.py и health_test.py, тест добавлен в run_tests.sh. snapshot принимает proc_root, thermal_root, sample_s; CPU по двум чтениям, предупреждение при двух последовательных высоких замерах. Остальные показатели читаются без внешних программ, ошибки камер выводятся количеством без сырых ошибок. Windows возвращает None/пустые значения для Linux-метрик.
- health_test.py: 4 проверки, «ВСЁ OK», код 0, синтетические proc/sys и отсутствие /proc. Реальный Linux/NAS не проверен.
- Claude: предлагаемый GET /api/health → snapshot(recorder,live,motion), только admin; запрос по умолчанию занимает ~1 с, кэшировать на несколько секунд. Сервер/интерфейс не менялись.

# Третья пачка для Codex (07.11.2026)
Делай после T9–T14, по порядку T15 → T24, меня не жди, после каждого — отчёт. Правила прежние; новый тест добавляй в `tools/run_tests.sh`. Где задание разрешает менять твой же прежний модуль — меняй только его и его тест.
Пока ты работаешь, Claude встраивает в сервер запись, архив, события, движение и Telegram (`server.py`, `web/*`) — эти файлы не трогай.

## T15. Звук в записи — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/recorder.py`, `tools/recorder_test.py`.
`cam.get('audio') == 'on'` → писать звук: если звук камеры AAC (`cam.get('audio_codec')`, его заполняет сервер из ffprobe) — `-map 0:a:0? -c:a copy`, иначе (G.711/PCM и пр.) — `-c:a aac -b:a 64k -ar 16000`. Нет звука у камеры — запись идёт без него (опциональный map). По умолчанию звук выключен, как сейчас. Изменение `audio` перезапускает ffmpeg этой камеры. Тест: команды для трёх случаев; с ffmpeg — демо со звуком (`-f lavfi -i sine` можно добавить в тест через подмену `ff.input_args`), ffprobe видит дорожку aac.

### Отчёт Codex — T15
- Изменены recorder.py и recorder_test.py: audio=on включает опциональную дорожку, AAC copy, прочие кодеки → AAC 64k/16000; audio и audio_codec входят в ключ перезапуска.
- recorder_test.py: «ВСЁ OK», код 0, добавлены 4 проверки команд/перезапуска. Реальный AAC — SKIP без ffmpeg; тест lavfi video+sine и ffprobe включён для Docker.
- Claude: сохранять поля audio и audio_codec, последнее брать из ffprobe; дополнительных маршрутов нет. Сервер/ff/интерфейс не менялись.

## T16. Зависшая запись — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/recorder.py`, `tools/recorder_test.py`.
ffmpeg иногда «висит»: процесс жив, а файл не растёт (камера перестала слать кадры, RTSP не оборвался). Если последний сегмент камеры не растёт дольше `stall=60` с (параметр конструктора) — убить ffmpeg, состояние `error` с текстом «Камера перестала присылать видео», обычный перезапуск с паузой. В `status()` добавить `'bytes_per_s'` (скорость записи по росту файлов за последнюю минуту). Тест на подложенных файлах и фальшивом процессе.

### Отчёт Codex — T16
- Изменены recorder.py/recorder_test.py. stall=60 — параметр конструктора; отслеживается рост последнего файла, включая смену сегмента, при остановке роста процесс завершается и уходит в обычный backoff. status дополнен bytes_per_s по окну до минуты.
- recorder_test.py: «ВСЁ OK», код 0; 5 новых проверок с файлами, часами и заглушкой процесса. Реальное зависание RTSP не проверено, ffmpeg-тесты SKIP.
- Claude: показывать bytes_per_s и понятную ошибку в карточке камеры; интерфейс вызовов совместим, маршруты прежние. Сервер/интерфейс не менялись.

## T17. Защищённые отрезки архива — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/locks.py`, `tools/locks_test.py`, `rackrec/recorder.py` (только параметр в `cleanup`), `tools/recorder_test.py`.
Владелец может «закрепить» отрезок (кража, ДТП), чтобы очистка его не удалила.
```python
class Locks:
    def __init__(self, path): ...   # JSON-файл
    def add(self, cam_id, t_from, t_to, note='') -> dict   # {id, cam, from, to, note, t}
    def remove(self, lock_id); def list(self, cam_id=None) -> list
    def covers(self, cam_id, t_from, t_to) -> bool         # пересекается ли интервал с закреплённым
```
`Recorder.cleanup(keep_days, min_free_pct, protected=None)`: `protected(cam_id, start, end) -> bool`; день с защищёнными сегментами не удаляется папкой целиком — удаляются только незащищённые файлы этого дня. Тест: закреплённое переживает очистку по сроку и по месту, остальное удаляется.

### Отчёт Codex — T17
- Созданы locks.py/locks_test.py, изменена только cleanup в recorder.py, тест добавлен в run_tests.sh. JSON атомарно, covers проверяет пересечение; cleanup(...,protected=locks.covers) удаляет незакреплённые файлы поштучно и сохраняет закреплённые. Текущие дни работающих камер по-прежнему защищены целиком.
- locks_test.py: 7 проверок, «ВСЁ OK», код 0; recorder_test.py также «ВСЁ OK». Реальные записи NAS не трогались.
- Claude: создать Locks(data/locks.json); перед recorder.start привязать callback также к фоновой очистке, например recorder.cleanup = functools.partial(recorder.cleanup, protected=locks.covers), иначе внутренняя периодическая cleanup вызовется без защиты. Предлагаемые GET/POST /api/archive/locks и DELETE /api/archive/locks/<id>, только manage. При prune_motion тоже проверять covers в вызывающем коде — schedule.py в T17 менять нельзя. Сервер/интерфейс не менялись.

## T18. Время на камерах — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/camtime.py`, `tools/camtime_test.py`. `onvif.Onvif`, `onvif.py` не менять.
```python
def check(ip, user, pw) -> {'camera': unix, 'drift': секунд (камера - сервер), 'ntp': bool, 'tz': str}
def set_ntp(ip, user, pw, server='pool.ntp.org') -> None          # SetNTP + SetSystemDateAndTime DateTimeType=NTP
def set_now(ip, user, pw, tz='MSK-3') -> None                     # Manual: время сервера (UTC) + TZ (POSIX)
```
Расхождение больше 30 с — важно: время в архиве и событиях будет врать (отметь в отчёте, как показывать). Тест — заглушка ONVIF с проверкой WS-Security.

### Отчёт Codex — T18
- Созданы camtime.py/camtime_test.py, тест включён в run_tests.sh. check возвращает UTC, drift относительно середины запроса, NTP/TZ; SetNTP поддерживает DNS/IPv4/IPv6, set_now отправляет UTC и POSIX TZ. Ошибки без текста SOAP Fault.
- camtime_test.py: 5 проверок, «ВСЁ OK», код 0; локальная заглушка проверяет WS-Security для изменений. Реальное изменение времени камеры не выполнялось.
- Claude: GET /api/cameras/<id>/time → check, POST .../time/ntp → set_ntp, POST .../time/now → set_now, только manage. При abs(drift)>30 показывать предупреждение «Время камеры отличается: архив и события могут показывать неверное время». Сервер/onvif/интерфейс не менялись.

## T19. Настройки видео камеры (ONVIF) — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/camconfig.py`, `tools/camconfig_test.py`. `onvif.py` не менять.
Как в настоящем регистраторе: поменять разрешение, частоту кадров, битрейт, кодек основного и дополнительного потока.
```python
def get(ip, user, pw) -> [{'token', 'name', 'codec', 'width', 'height', 'fps', 'bitrate' (кбит/с), 'gop',
                           'options': {'resolutions': [[w,h]..], 'fps': [min,max], 'bitrate': [min,max], 'codecs': [...]}}]
    # GetVideoEncoderConfigurations + GetVideoEncoderConfigurationOptions (Media1; если камера умеет Media2 — по возможности тоже)
def set(ip, user, pw, token, width=None, height=None, fps=None, bitrate=None, codec=None, gop=None) -> None
    # проверять по options до отправки (понятная ошибка «камера так не умеет: …»), ForcePersistence=true
```
Тест — заглушка: чтение, изменение, отказ на значение вне options, неверный пароль.

### Отчёт Codex — T19
- Созданы camconfig.py/camconfig_test.py, тест включён в run_tests.sh. Media1 GetVideoEncoderConfigurations/Options, наборы разрешений/кодеков и диапазоны, проверка до Set; исходные поля профиля сохраняются, ForcePersistence=true. Если камера не сообщает диапазон параметра, изменение этого параметра отклоняется. Media2 отдельно не реализован.
- camconfig_test.py: 9 проверок, «ВСЁ OK», код 0; WS-Security, сохранение полей, недопустимые значения не отправляются. Реальное переконфигурирование камеры не выполнялось.
- Claude: GET/PUT /api/cameras/<id>/video → get/set, только manage; после изменения заново опросить ffprobe и перезапустить соответствующие потоки. Сервер/onvif/интерфейс не менялись.

## T20. Обслуживание камеры: сеть и пароли (ONVIF) — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/camadmin.py`, `tools/camadmin_test.py`. Пример есть в Rack Live: `C:\Users\Admin\network-tools\rack-live-v2\rackd\cameras.py` (класс `Onvif`: network/set_network/users/set_password/create_user, `dahua_set_password`) — только читать, переписать под наш `onvif.Onvif`.
```python
def info(ip, user, pw) -> {'manufacturer','model','firmware','serial','mac'}
def network(ip, user, pw) -> {'dhcp', 'ip', 'prefix', 'gateway', 'mac'}
def set_network(ip, user, pw, dhcp, ip_new='', prefix=24, gateway='') -> {'reboot': bool}   # перед статическим адресом — проверить, что он свободен (TCP/ARP-стук), шлюз в той же сети
def users(ip, user, pw) -> [{'name', 'level'}]
def set_password(ip, user, pw, name, new, family='') -> None   # ONVIF SetUser; для family='dahua' при отказе — userManager.cgi
def reboot(ip, user, pw) -> None
```
Только частные адреса. Пароли нигде не печатать. Тест — заглушка.

### Отчёт Codex — T20
- Созданы camadmin.py/camadmin_test.py, тест включён в run_tests.sh. Справочник Rack Live прочитан только по нужным методам. ONVIF info/network/users/SetUser/reboot; Dahua CGI через Digest/Basic при отказе SetUser. Сеть только частная IPv4, проверка маски/шлюза и занятости TCP (отказ соединения тоже означает занято) + Linux ARP-кэш. Отсутствие ответа не гарантирует свободный адрес.
- camadmin_test.py: 11 проверок, «ВСЁ OK», код 0, локальная SOAP/HTTP-заглушка с WS-Security и Basic для CGI. Реальные настройки/пароли/сеть камер не менялись; проверка ARP на NAS не проводилась.
- Claude: GET /api/cameras/<id>/device и .../network/users; POST .../network/password/reboot, только manage и явные действия пользователя. IP/пароль брать из Store, после смены текущего пароля обновлять Store; после сетевой смены — новый адрес/поиск. Перед применением предупредить о потере связи/перезагрузке. Сервер/onvif/интерфейс и Rack Live не менялись.

## T21. Таймлапс за день — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/timelapse.py`, `tools/timelapse_test.py`.
```python
class Timelapse:
    def __init__(self, recorder, out_dir): ...
    def start(self, cam_id, day, every=60, fps=25) -> job_id        # кадр раз в `every` секунд записи → mp4 H.264; фоном, по одному заданию
    def status(self, job_id) -> {'state': 'work'|'done'|'error', 'progress': 0..1, 'file': rel|None, 'error': str}
    def path(self, rel) -> str|None
```
ffmpeg: по сегментам дня (`-skip_frame nokey` + `select`/`fps` фильтр), прогресс по числу обработанных сегментов. Тест с сегментами из lavfi.

### Отчёт Codex — T21
- Созданы timelapse.py/timelapse_test.py, тест включён в run_tests.sh. Одно фоновое задание, извлечение ключевых кадров с select и учётом накопленного времени сегментов, промежуточные JPEG в временной папке, итог H.264/+faststart, progress по сегментам. Параллельный start отклоняется понятной ошибкой, путь результата только hex-id.mp4.
- timelapse_test.py: 3 проверки, «ВСЁ OK», код 0; заглушка кодировщика, путь, ошибка без ffmpeg. Lavfi/ffprobe — SKIP, тест включён для Docker. Реальный суточный объём/нагрузка не проверены.
- Claude: Timelapse(recorder,out_dir), POST /api/archive/timelapse → start; GET .../timelapse/<job> → status; выдача результата через path, с проверкой прав камеры/владельца задания на сервере. Результаты хранить/чистить отдельно от архива. Сервер/интерфейс не менялись.

## T22. Ежедневная сводка — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/report.py`, `tools/report_test.py`.
```python
def daily(day, cameras, events, recorder, storage_forecast=None) -> {'text': str (по-русски, для Telegram, ≤ 1500 знаков), 'cams': [...]}
```
По каждой камере: сколько была на связи (по событиям offline/online), сколько записано (часы по сегментам), сколько срабатываний движения, ошибки записи; в конце — место на диске (из T10, если передан). Камеры без проблем — одной строкой «всё в порядке». Тест на фальшивых событиях и сегментах.

### Отчёт Codex — T22
- Созданы report.py/report_test.py, тест включён в run_tests.sh. daily возвращает текст ≤1500 знаков и полные строки cams с online_s/recorded_s/motion/record_errors; связь учитывает состояние до суток, запись объединяется без двойного счёта, здоровые камеры одной строкой.
- report_test.py: 7 проверок, «ВСЁ OK», код 0, фальшивые события и записи. Реальная ежедневная рассылка не запускалась.
- Claude: daily(day,cameras,events,recorder,storage.forecast(recorder)); предлагаемый GET /api/report/daily?day=, только admin. Планировщик ежедневной отправки подключить отдельно через Telegram.send; текст уже простой, Telegram сам экранирует. При отсутствии событий до суток связь предполагается рабочей. Сервер/интерфейс не менялись.

## T23. Резервная копия настроек — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/backup.py`, `tools/backup_test.py`.
```python
def export(store, with_passwords=False) -> bytes        # JSON: камеры, настройки, пользователи (без хэшей), сохранённые пароли — только если with_passwords
def preview(data) -> {'cameras': N, 'users': N, 'creds': N, 'version': str, 'warnings': [...]}   # строгая проверка формата
def restore(store, data, replace=False) -> {'added': N, 'skipped': N}   # слить (по адресу камеры) или заменить; секрет сессий и пароль администратора не трогать
```
Тест: экспорт без паролей не содержит паролей (поиск строк), с паролями — содержит; кривой/чужой JSON отклоняется понятной ошибкой; слияние без дублей.

### Отчёт Codex — T23
- Созданы backup.py/backup_test.py, тест включён в run_tests.sh. Версионированный JSON rack-rec-backup/1, строгая проверка контейнера, типов и URL, запрет дублей ключей JSON. По умолчанию пароли/токены и встроенные URL-доступы исключаются; хэши, secret/epoch/admin auth не экспортируются никогда. restore сливает камеры по адресу или заменяет список, сохраняет пропущенные пароли известных камер и настройки доступа.
- Пользователи восстанавливаются безопасно: существующие учётные записи/роли/пароли сохраняются; новые viewer импортируются с auth=None до задания пароля; новые admin из копии не создаются. preview предупреждает о необходимости настройки пользователей отдельно. added/skipped относятся к камерам.
- backup_test.py: 16 проверок, «ВСЁ OK», код 0; поиск секретов в байтах, повреждённый/чужой формат, слияние, замена и откат при save. Настоящая конфигурация не экспортировалась/не восстанавливалась.
- Claude: GET /api/backup?with_passwords= → export, POST /api/backup/preview → preview, POST /api/backup/restore → restore, только manage/admin, для включения паролей отдельное явное действие пользователя. После восстановления sync всех менеджеров; новых viewer показать как требующих пароль. Сервер/интерфейс не менялись.

## T24. Ещё способы найти камеры: SSDP и XMEye — Codex
**Статус:** ПРИНЯТО (Claude 08.11: код проверен, 23 набора тестов в образе с ffmpeg проходят)
**Файлы:** `rackrec/discover_extra.py`, `tools/discover_extra_test.py`. `discover.py` не менять — Claude встроит.
```python
def ssdp(ips, wait=3.0) -> [{'ip', 'model', 'brand', 'source': 'ssdp'}]      # M-SEARCH 239.255.255.250:1900, ST ssdp:all; брать только то, что похоже на камеры/регистраторы (по SERVER/описанию)
def xmeye(ips, wait=3.0) -> [{'ip', 'mac', 'model', 'source': 'xmeye', 'brand': 'Xiongmai (XMEye)'}]   # широковещательный поиск DVRIP на UDP 34569
```
Формат результата — как у `discover.parse_sadp` (только частные адреса). Протокол XMEye проверь по открытым описаниям; если не уверен в формате пакета — так и напиши в отчёте. Тест — заглушки UDP на 127.0.0.1 (сделай адрес/порт параметрами).
### Отчёт Codex — T24
- Созданы discover_extra.py/discover_extra_test.py, тест включён в run_tests.sh. SSDP M-SEARCH, фильтр камер/регистраторов, чтение bounded XML LOCATION только с того же частного IP без редиректов. XMEye broadcast UDP/34569: 20-байтовый LE-заголовок, запрос 1530 без тела, ответ 1531 и NetWork.NetCommon; HostIP hex little-endian, проверка совпадения с отправителем и дедупликация. Дополнительные address/port/local_port/version — для тестов и вариантов прошивок.
- discover_extra_test.py: 8 проверок, «ВСЁ OK», код 0, только 127.0.0.1 HTTP/UDP. Реальный multicast/broadcast и камеры XMEye не проверены; пакет основан на открытой рабочей реализации, а не на измерении камеры владельца. По умолчанию version=1 как у alexshpilkin/dvrip, вариант version=0 поддержан параметром.
- Источники формата: https://github.com/alexshpilkin/dvrip/blob/master/dvrip/io.py, packet.py и discover.py в том же репозитории; https://github.com/OpenIPC/python-dvr/blob/master/dvrip.py — общий заголовок.
- Claude: добавить ssdp(local_ips) и xmeye(local_ips) в Discover рядом с sadp/dhip, результаты объединять по ip. ips — локальные интерфейсы, не адреса для перебора. Новые маршруты не нужны. discover.py, сервер и интерфейс не менялись.

### Общая проверка Codex — T9–T24
- Все 23 теста из списка tools/run_tests.sh выполнены локально через C:\Python314\python.exe: 325 успешных проверок, все процессы завершились кодом 0 и «ВСЁ OK». После усиления проверки резервной копии повторно прогнан backup_test.py (16 проверок). Блоки с ffmpeg/ffprobe и создание symlink — SKIP по окружению.
- Новые тесты зарегистрированы в tools/run_tests.sh; файл сохранён с LF для Docker. Синтаксис изменённых/новых Python-файлов проверен на совместимость с Python 3.12, git diff --check — код 0.
- Сервер, интерфейс, onvif.py и Rack Live не менялись; NAS/Docker/deploy не запускались, коммитов и push нет. Встраивание и прогон с настоящим ffmpeg остаются у Claude.

---

# Четвёртая пачка для Codex (08.11.2026)
Claude проверяет T9–T24 и встраивает в сервер события, движение, Telegram, расписание. Ты — дальше по порядку T25 → T33, меня не жди, отчёт после каждого. Правила прежние, новый тест — в `tools/run_tests.sh`. `server.py`, `web/*`, `discover.py`, `live.py`, `onvif.py` не трогать.

## T25. Каналы видеорегистратора (NVR/DVR) — Codex
**Статус:** ПРИНЯТО (Claude 08.11: тесты в образе проходят)
**Файлы:** `rackrec/channels.py`, `tools/channels_test.py`.
Подключить регистратор = подключить каждый его канал отдельной камерой.
```python
def channels(ip, user, pw) -> [{'ch': 1.., 'name': str, 'main': rtsp_url, 'sub': rtsp_url|'', 'width', 'height', 'codec'}]
    # ONVIF GetProfiles: профили группируются по VideoSourceConfiguration/SourceToken (один источник = один канал), в канале основной = самый большой, лёгкий = самый маленький;
    # GetStreamUri для каждого (адрес — тот, по которому дошли, как в onvif.Onvif._fix); каналы без видео (пустой источник/отключённые) пропускать
def guess(ip, brand, family, count=16) -> [{'ch', 'main', 'sub'}]   # без ONVIF: пути марки по каналам через brands.candidates(..., ch)
```
Тест — заглушка ONVIF с 4 каналами (2 профиля на канал) + один пустой канал.

### Отчёт Codex — T25
- Созданы channels.py/channels_test.py; тест включён в run_tests.sh. Группировка по SourceToken с естественной сортировкой, main/sub по площади кадра; пустые/выключенные источники пропускаются, URL без встроенных доступов и с адресом доступного NVR. guess не дублирует одинаковый URL для марок без канального шаблона.
- channels_test.py: 7 проверок, «ВСЁ OK», код 0; SOAP-заглушка с WS-Security, 4×2 профиля + пустой источник. Реальный NVR не проверен; ch — порядковый номер источника в естественной сортировке, ONVIF не гарантирует совпадения SourceToken с физической нумерацией.
- Claude: POST /api/discover/channels → channels(ip,user,pw), при отсутствии ONVIF — guess; выбранные каналы создавать отдельными камерами с общими учётными данными NVR. Сервер/onvif/brands/интерфейс не менялись.

## T26. Кадр из записи без нового подключения к камере — Codex
**Статус:** ВЕРНУТО → T34 (в образе с ffmpeg тест падает)
**Файлы:** `rackrec/snapgrab.py`, `tools/snapgrab_test.py`.
Для событий и превью: камера уже пишется — кадр берём из последнего куска записи, а не открываем ещё одну RTSP-сессию (у камер их мало).
```python
def latest(recorder, cam_id, width=640) -> bytes|None   # JPEG последнего кадра пишущегося сегмента (ffmpeg -sseof -2 … -frames:v 1 / -update), None если записи нет или файл слишком свежий
def at(recorder, cam_id, t, width=640) -> bytes|None    # кадр в момент t из архива (можно переиспользовать thumbs/archive.find)
```
Тест с сегментами из lavfi; растущий файл (ffmpeg ещё пишет) — тоже.

### Отчёт Codex — T26
- Созданы snapgrab.py/snapgrab_test.py, тест включён в run_tests.sh. latest использует -sseof -2 с запасным -ss для fragmented MP4; at ищет точное попадание в сегмент. Только файлы через recorder.path, максимум 2 декодера, None при отсутствии/свежем файле, ошибки не выводятся.
- snapgrab_test.py: 5 проверок, «ВСЁ OK», код 0. Готовый и растущий lavfi MP4/ширина JPEG — SKIP без ffmpeg; тест включён для Docker. Реальная камера не подключалась.
- Claude: в обработчике события сначала snapgrab.latest(recorder,cid), для архива at; если None, снимок необязателен, не открывать новую RTSP-сессию автоматически. Возможный GET /api/archive/snapshot?cam=&t= с авторизацией камеры. Сервер/ff/live/интерфейс не менялись.

## T27. Умный поиск движения в архиве — Codex
**Статус:** ПРИНЯТО (Claude 08.11: тесты в образе проходят)
**Файлы:** `rackrec/smartsearch.py`, `tools/smartsearch_test.py`. Используй `motion.FrameDetector` (не меняя его, если можно).
Как в регистраторах: «где за этот час что-то двигалось в этой области (калитка, машина)».
```python
class SmartSearch:
    def __init__(self, recorder): ...
    def start(self, cam_id, t_from, t_to, region=None, sens=5) -> job_id   # region [x,y,w,h] в долях; всё остальное — маска; фоном, одно задание на камеру, ≤ 6 ч
    def status(self, job_id) -> {'state': 'work'|'done'|'error', 'progress': 0..1, 'hits': [{'start','end','score'}], 'error': str}
    def cancel(self, job_id)
```
Декодировать сегменты ffmpeg'ом серым 96×54 при 2–4 к/с (быстрее реального времени: `-skip_frame nokey` не годится — нужны все кадры при низком fps; подбери и напиши скорость в отчёте). Тест: lavfi с движущимся квадратом в одной части кадра — находка в области, тишина вне её.

### Отчёт Codex — T27
- Созданы smartsearch.py/smartsearch_test.py, тест включён в run_tests.sh. FrameDetector без изменений, маска вне ROI, 96×54/2 fps, полный декод без -re и без skip_frame nokey. Одно задание на камеру, максимум 2 декодера всего, ≤6 часов, отмена завершает процесс. Разрывы сбрасывают сравнение кадров, пересечения сегментов не дублируются; частичные hits доступны в status.
- smartsearch_test.py: 9 проверок, «ВСЁ OK», код 0 (ROI, границы, лимиты, отмена и блокировка второго поиска). Lavfi-квадрат и измерение скорости — SKIP без ffmpeg; тест печатает фактическое ускорение в Docker. Честного измерения скорости декодирования на этом ПК нет.
- Claude: POST /api/archive/search → start, GET .../search/<id> → status, DELETE .../search/<id> → cancel; проверять права и привязку job к камере/пользователю в сервере. Отмена обозначается state=error, текст «Поиск отменён». Сервер/motion/интерфейс не менялись.

## T28. Активация новых камер (новые прошивки) — Codex, исследование + код
**Статус:** ГОТОВО (Codex; исследование и доступная часть, AES не поддержан)
**Файлы:** `rackrec/activate.py`, `tools/activate_test.py`.
Сейчас умеем только старый открытый `PUT /ISAPI/System/activate` Hikvision (в `discover.hik_activate`). Новые прошивки Hikvision требуют обмен с шифрованием (`/ISAPI/Security/challenge`, RSA-ключ клиента), Dahua — свой порядок инициализации. Изучи открытые описания/проекты, реализуй на stdlib (RSA PKCS#1 v1.5 можно сделать через `pow()`; AES, если нужен, — напиши в отчёте, без зависимостей мы его не сделаем):
```python
def hikvision(ip, port, password) -> None      # сначала новый способ, при 404/отказе — старый открытый
def dahua(ip, port, password) -> None          # если удастся по открытым описаниям; иначе NotImplementedError с понятным текстом
```
Камер для проверки нет — тест по заглушке, построенной по описанию протокола. В отчёте честно: на чём основано, что не проверено на железе, насколько уверен.

### Отчёт Codex — T28
- Созданы activate.py/activate_test.py, тест включён в run_tests.sh. Приватный IPv4, проверка пароля/статуса, RSA-1024 (secrets + Miller–Rabin + pow), PKCS#1 v1.5 unpad и challenge. При HTTP 400/401/403/404/405/501 — legacy PUT с проверкой результата. Успешный новый challenge НЕ считается активацией и не приводит к отправке открытого пароля: возвращается NotImplementedError про AES128. Dahua также возвращает понятный NotImplementedError, сетевых изменений не делает.
- Основания: Hikvision ISAPI Developer Guide, Direct Activation (https://raw.githubusercontent.com/loozhengyuan/hikvision-sdk/master/resources/isapi.pdf): RSA затем AES128 CBC; рабочий проект https://github.com/xunlbz/hikvision/blob/master/auto_active.py использует AES ECB, то есть есть различия прошивок. Dahua DevInit.account/system.multiSec описаны в https://github.com/H3xano/dahua-rpc-api/blob/main/modules/02-system-magicbox.md, но полного подтверждённого обмена без AES нет. Без зависимостей AES не реализован согласно условию задачи; современная активация целиком НЕ реализована.
- activate_test.py: 6 проверок, «ВСЁ OK», код 0; локальный сервер шифрует RSA-challenge по переданному modulus, legacy/fallback и ограничения проверены. Железа нет: уверенность в формате RSA/legacy средняя (описание + stub), в применимости к конкретным новым прошивкам низкая, проверку активации на железе не заявляю.
- Claude: hikvision/dahua подключать только по явному действию активации, NotImplementedError показывать как предложение SADP/ConfigTool/веб-страницы, не как успех. Предлагаемые POST /api/discover/activate/hikvision и .../dahua, только manage. discover/server/интерфейс не менялись.

## T29. Список проблем регистратора — Codex
**Статус:** ПРИНЯТО (Claude 08.11: тесты в образе проходят)
**Файлы:** `rackrec/problems.py`, `tools/problems_test.py`.
Одна функция для красной плашки в интерфейсе и для Telegram:
```python
def collect(cameras, cam_status, rec_status, health=None, forecast=None, time_drift=None) -> [{'level': 'bad'|'warn', 'cam': id|'', 'text': по-русски, 'fix': что сделать, по-русски}]
```
Случаи: камера не на связи дольше 5 мин; запись включена, но `error`/зависла; место на диске кончается (по forecast/health); время камеры уехало > 30 с; включена камера без пароля и открытая; H.265 у камеры, которую смотрят в браузере (подсказка). Порядок: сначала bad. Тест на всех случаях.

### Отчёт Codex — T29
- Созданы problems.py/problems_test.py, тест включён в run_tests.sh. Единый список bad/warn с действиями, без сырых ошибок. Учитывается текущий режим расписания, зависание по скорости, диск/прогноз, drift и H.265 при live/browser.
- problems_test.py: 9 проверок, «ВСЁ OK», код 0, все случаи и граничные значения. Реальный интерфейс/рассылка не проверялись.
- Claude: collect(cameras,cam_status,rec_status,health,forecast,time_drift) в GET /api/problems или общем состоянии. Для честных 5 минут передавать offline_since (или since); свежий checked сам по себе не хранит длительность отключения. Анонимный доступ сигнализировать только подтверждённым open/anonymous=True либо auth_required=False: TCP online не доказывает открытый RTSP. Для H.265 передавать live/browser. Сервер/интерфейс не менялись.

## T30. Rack Rec как устройство в Rack Live — Codex
**Статус:** ПРИНЯТО (Claude 08.11: тесты в образе проходят)
**Файлы:** `rackrec/racklive.py`, `tools/racklive_test.py`.
Rack Live (`C:\Users\Admin\network-tools\rack-live-v2`, только читать) умеет принимать данные от агентов: посмотри `web/agent.py` (что и в каком виде он шлёт на `POST /api/agent`) и драйвер `agent` в `rackd/drivers/generic.py`.
```python
def summary(app_state) -> dict      # то, что агент Rack Live отправил бы: имя, версия, метрики (камер в сети / всего, пишут, место на диске), сервисы = камеры со статусом
class Pusher:
    def __init__(self, get_settings, get_state, log=print): ...   # settings['racklive'] = {'url', 'token', 'enabled'}; раз в 60 с POST, как agent.py; токен не печатать
    def start(self); def stop(self); def test(self) -> (ok, text)
```
Тест — заглушка Rack Live на 127.0.0.1: формат запроса совпадает с тем, что принимает Rack Live (сверь с его кодом и напиши в отчёте, где именно сверял).

### Отчёт Codex — T30
- Созданы racklive.py/racklive_test.py, тест включён в run_tests.sh. summary выдаёт status/summary/metrics/storage/services/sections, только разрешённые данные без URL/доступов камер. Pusher шлёт POST /api/agent с Authorization: Bearer каждые 60 с; TLS проверяется, редиректы запрещены, ошибки фиксированные без токена.
- Формат сверял в Rack Live: web/agent.py функции collect/send; rackd/drivers/generic.py класс Agent (push=True, poll не нужен); rackd/server.py обработчик POST /api/agent около строки 2248 — allow-list полей и ответ {ok,poll}. Ничего в Rack Live не менялось.
- racklive_test.py: 8 проверок, «ВСЁ OK», код 0; localhost-заглушка повторяет allow-list/defaults настоящего обработчика. Проверены Bearer, JSON, ошибки, запуск/остановка, disabled. Настоящему Rack Live ничего не отправлялось.
- Claude: Pusher(get_settings,get_state).start/stop; POST /api/racklive/test → test, только manage. В get_state можно передавать текущее public-состояние Rack Rec плюс health. URL настройки — базовый адрес Rack Live, токен именно устройства agent; хранить в Store, не выдавать в API. Сервер/интерфейс не менялись.

## T31. Ссылка на отрезок для чужих — Codex
**Статус:** ПРИНЯТО (Claude 08.11: тесты в образе проходят)
**Файлы:** `rackrec/share.py`, `tools/share_test.py`.
Отдать отрезок записи (полиции, соседу) без пароля регистратора: подписанная ссылка со сроком.
```python
class Shares:
    def __init__(self, path, secret): ...
    def create(self, cam_id, t_from, t_to, hours=24, note='') -> {'id', 'token', 'expires'}   # token = HMAC-SHA256(secret, id|cam|from|to|expires), ≤ 1 ч записи, ≤ 7 дней
    def check(self, token) -> dict|None        # постоянное время сравнения, просроченные/отозванные — None
    def revoke(self, share_id); def list(self) -> list; def cleanup(self)
```
Тест: подпись, подделка, срок, отзыв, лимиты.

### Отчёт Codex — T31
- Созданы share.py/share_test.py, тест включён в run_tests.sh. Ссылка id.HMAC-SHA256 с каноническими полями id|cam|from|to|expires, compare_digest, постоянное время сравнения подписи (в том числе неизвестный id через dummy). JSON сохраняется атомарно с правами 600, секрет не сохраняется, отзыв переживает перезапуск. list не выдаёт токены.
- share_test.py: 13 проверок, «ВСЁ OK», код 0, подделка/подмена диапазона, чужой секрет, срок, отзыв и лимиты. Внешние ссылки не публиковались.
- Claude: Shares(data/shares.json, отдельный постоянный секрет); POST /api/shares → create и GET/DELETE /api/shares/<id> для manage. Публичный маршрут GET /share/<token> должен сначала check, затем экспортировать ТОЛЬКО сохранённый диапазон и камеру; игнорировать любые дополнительные параметры диапазона/пути. Токен не логировать и не выдавать исходные сегменты целиком. Периодически cleanup. Сервер/интерфейс не менялись.

## T32. Проверка целостности архива — Codex
**Статус:** ПРИНЯТО (Claude 08.11: тесты в образе проходят)
**Файлы:** `rackrec/fsck.py`, `tools/fsck_test.py`.
После выключения питания бывают битые куски.
```python
def check(recorder, cam_id=None, day=None, deep=False) -> {'checked': N, 'bad': [{'file', 'reason'}], 'empty': [...]}   # быстро: размер/заголовок ftyp/moof; deep: ffprobe длительность
def repair(recorder, rel) -> bool       # попытаться переупаковать (-c copy) во временный файл и заменить; не получилось — оставить как есть
```
Пишущийся сейчас файл не трогать. Тест с целым, обрезанным и пустым файлом.

### Отчёт Codex — T32
- Созданы fsck.py/fsck_test.py, тест включён в run_tests.sh. Быстрый обход видит в том числе пустые файлы, проверяет размеры MP4-box (включая 64-bit), ftyp/moov/mdat и обрезанные данные; deep подтверждает видео/длительность через ffprobe. Текущий файл определяется по всей камере даже при фильтре дня. repair пишет временный файл, проверяет его и атомарно заменяет исходник с сохранением mtime архива; при отказе исходник цел.
- fsck_test.py: 6 проверок, «ВСЁ OK», код 0; целый/обрезанный/пустой/current, фильтр дня и отказ ремонта. Настоящие deep/remux — SKIP без ffmpeg/ffprobe, тесты включены для Docker. Быстрая проверка не доказывает целостность кодированного видеопотока.
- Claude: фоновые GET/POST /api/archive/fsck → check и POST .../repair → repair, только manage, не на основном HTTP-потоке: глубокая проверка/ремонт могут быть долгими. deep без ffprobe явно отказывает. Пользователю сначала список повреждений, ремонт — отдельное явное действие. Сервер/recorder/интерфейс не менялись.


## T33. Лимит места на камеру — Codex
**Статус:** ПРИНЯТО (Claude 08.11: тесты в образе проходят)
**Файлы:** `rackrec/quota.py`, `tools/quota_test.py`.
```python
def enforce(recorder, cameras, protected=None) -> [удалённые rel]   # cam['quota_gb'] (необязательно): пока архив камеры больше квоты — удалять её самые старые файлы; пишущийся и защищённые (locks) не трогать
```
Тест на подложенных файлах.
### Отчёт Codex — T33
- Созданы quota.py/quota_test.py, тест включён в run_tests.sh. Счёт размеров всех MP4 камеры (включая <1КБ), удаление старейших до квоты, текущий и protected сохраняются. quota_gb в ГиБ (1024^3), None означает отсутствие квоты, 0 — удалить всё, что можно; при невыполнимой квоте защита не снимается.
- quota_test.py: 8 проверок, «ВСЁ OK», код 0, разреженные файлы, нулевая/некорректная квота, независимость камер и закрепления. Реальные записи не удалялись.
- Claude: сохранять quota_gb в камере; периодически enforce(recorder,cameras,protected=locks.covers), показывать превышение квоты, если всё оставшееся защищено. Согласовать добавление закреплений и все виды удаления общим порядком блокировок на сервере. Дополнительный маршрут не нужен, настройка через существующую камеру. Сервер/recorder/интерфейс не менялись.

### Общая проверка Codex — T25–T33 (08.11.2026)
- Все 32 теста из tools/run_tests.sh выполнены через C:\Python314\python.exe: 404 успешных проверки, все процессы код 0, «ВСЁ OK». Новые 9 тестов включены в общий список.
- Синтаксис 18 новых Python-файлов проверен на Python 3.12; tools/run_tests.sh сохранён с LF, git diff --check — код 0. Проверки с ffmpeg/ffprobe и symlink — SKIP по окружению.
- T28 намеренно частичный согласно разрешённому в задании ограничению AES: современная активация Hikvision и инициализация Dahua не объявляются рабочими, возвращают NotImplementedError; RSA и legacy проверены только на stub. Скорость T27 требует прогона с ffmpeg в Docker.
- Все изменения ограничены файлами T25–T33, их тестами, TASKS.md и tools/run_tests.sh. Сервер, интерфейс, discover/live/onvif и Rack Live не менялись. Коммитов, push и выкладки на NAS нет.

---

# Пятая пачка для Codex (08.11.2026)
T25–T33 приняты, кроме T26 (см. T34). Пока ты работаешь, Claude встраивает в сервер места на диске, здоровье, проблемы, PTZ, закреплённые отрезки, ссылки, настройки камер и каналы регистратора. Порядок T34 → T42, меня не жди. Правила прежние (и правило 9 про стиль).

**Про ffmpeg.** Его видео-части тестов у тебя пропускаются, и T26 из-за этого ушёл сломанным. Если можешь — поставь себе ffmpeg для Windows **вне папки проекта** (официальные сборки: https://github.com/BtbN/FFmpeg-Builds/releases или https://www.gyan.dev/ffmpeg/builds/ , распаковать, например, в `C:\Tools\ffmpeg`, добавить `bin` в PATH своей сессии) и гоняй тесты с ним. В репозиторий ffmpeg не класть.

## T34. Исправить кадр из записи (T26) — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/snapgrab.py`, `tools/snapgrab_test.py`, `tools/run_tests.sh` (вернуть `snapgrab` в список).
В Docker-образе (ffmpeg 8.1.3) падают «растущий MP4 даёт JPEG» и «готовый сегмент: JPEG». Claude проверил: сам ffmpeg из сегмента кадр даёт, и `snapgrab.at()` на файле, записанном целиком, работает. Подозрения: (1) в тесте файл назван «30 секунд назад», а видео в нём 6 с — запасной путь `latest()` (`-ss` = время по часам − начало − 2) уходит за конец файла; в настоящей записи имя тоже может отставать от содержимого (ffmpeg ждал камеру) — смещение надо брать из содержимого, а не из часов: например `-sseof -1`, а при неудаче — несколько попыток назад/длительность через ffprobe; (2) `-sseof` на растущем фрагментированном MP4 без индекса может не работать. Разберись, исправь, тест должен проходить с ffmpeg. Заодно разверни сжатый стиль в этих файлах.

## T35. AES на чистом Python и активация Hikvision новых прошивок — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/aes.py`, `tools/aes_test.py`, `rackrec/activate.py`, `tools/activate_test.py`.
Сторонних библиотек нельзя, но AES-128 можно написать самому (FIPS-197): `encrypt_block/decrypt_block`, режимы ECB и CBC, PKCS#7. Тест — официальные векторы FIPS-197 (приложение C.1) и NIST SP 800-38A (ECB-AES128, CBC-AES128). Потом доделай `activate.hikvision()` по описаниям, что ты нашёл (учти разницу CBC/ECB между прошивками — пробуй по очереди, без лишних попыток пароля), и Dahua, если хватит описаний. Уверенность и непроверенное — честно в отчёте.

## T36. Тепловая карта движения — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/heatmap.py`, `tools/heatmap_test.py`.
```python
class Heat:
    def __init__(self, folder, w=96, h=54): ...
    def add(self, cam_id, prev, cur, t=None)        # копит, где менялась картинка (те же серые кадры, что у детектора); по часам суток
    def png(self, cam_id, day, base_jpeg=None) -> bytes   # PNG (stdlib: zlib+struct) w*4×h*4, полупрозрачные цвета от синего к красному; base_jpeg пока игнорировать
    def cleanup(self, keep_days=30)
```
Хранение компактное (сумма по клеткам, файл на камеру и день). Тест: PNG корректный (сигнатура, IHDR, CRC), горячая зона там, где было движение.

## T37. Настройки изображения камеры (ONVIF Imaging) — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/imaging.py`, `tools/imaging_test.py`. `onvif.py` не менять.
```python
def get(ip, user, pw) -> {'brightness','contrast','saturation','sharpness', 'ircut': 'ON'|'OFF'|'AUTO', 'wdr': bool|None, 'options': {...диапазоны}}
def set(ip, user, pw, **values)                     # только то, что камера заявила в GetOptions; понятная ошибка иначе
```
Imaging-сервис: адрес из GetCapabilities (Imaging XAddr, адрес — как дошли), токен источника из GetVideoSources. Тест — заглушка с WS-Security.

## T38. Надписи на картинке камеры (ONVIF OSD) — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/osd.py`, `tools/osd_test.py`.
```python
def get(ip, user, pw) -> [{'token', 'type': 'text'|'date'|'image', 'text', 'pos': 'UpperLeft'|...}]
def set_name(ip, user, pw, text)      # надпись с именем камеры (создать или изменить), дата/время — включить
```
Media `GetOSDs/SetOSD/CreateOSD`. Камеры, которые OSD по ONVIF не умеют, — понятная ошибка. Тест — заглушка.

## T39. Скачать день целиком — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/export_day.py`, `tools/export_day_test.py`.
```python
def stream_zip(recorder, cam_id, day, write) -> None   # ZIP без сжатия (stored), файлы дня по порядку, имена «Камера_2026-11-08_12-30-00.mp4»; write(bytes) вызывается кусками — без сборки всего архива в памяти/на диске
def size(recorder, cam_id, day) -> int                 # точный размер ZIP заранее (для Content-Length)
```
ZIP64, если больше 4 ГБ. Тест: размер совпадает с фактическим, архив открывается `zipfile`, содержимое совпадает.

## T40. Выгрузка событий — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/events_export.py`, `tools/events_export_test.py`.
```python
def csv_text(events, cam_names) -> str   # «Дата;Время;Камера;Событие;Длительность, с;Текст», разделитель «;», UTF-8 с BOM (чтобы Excel открыл по-русски)
```
Тест: формат, кириллица, экранирование кавычек и «;».

## T41. Нагрузочный тест регистратора — Codex
**Статус:** НОВОЕ
**Файлы:** `tools/loadtest.py` (не входит в `run_tests.sh`).
Запуск внутри образа: N демо-камер (по умолчанию 6, параметр), у каждой запись + наш детектор движения, 5 минут (параметр); каждые 10 с снимает CPU, память, число ffmpeg (используй `health.snapshot`), в конце — таблица и вывод «на этом железе потянет примерно K камер с записью и детектором». Демо кодируется libx264, а настоящие камеры пишутся без перекодирования — учти это в выводе: отдельно меряй «только запись копированием» (сделай заранее файл h264 и подавай его через `-stream_loop -1 -re`, подменив вход). Тестов к нему не нужно, но он должен запускаться без ошибок.

## T42. Время самого регистратора — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/clock.py`, `tools/clock_test.py`.
```python
def drift(servers=('pool.ntp.org', 'time.google.com'), timeout=2) -> {'drift': секунд (сервер − NTP)|None, 'server': str, 'error': str}   # SNTP по UDP 123 на stdlib
```
Время сервера — основа архива. Расхождение > 5 с — предупреждение (в отчёте предложи текст). Тест — заглушка SNTP на 127.0.0.1 (порт параметром).
---

# Шестая пачка: возможности целиком (08.11.2026)
**Новое:** теперь ты делаешь функции от API до кнопки сам — в своих файлах `rackrec/api_<имя>.py` и `web/src/85_<имя>.jsx`, тест через `tools/srvtest.py`. Как — в `AGENTS.md`, раздел «Возможность целиком». Файлы Claude по-прежнему не трогать. Сначала доделай T34–T42, потом T43 → T56 по порядку, меня не жди, после каждого отчёт.
Общее для всех: все маршруты — только для вошедших (если не сказано иное); действия на камере — с её сохранённым логином (`cam['user']/['password']`), пароль наружу не отдавать; любой запрос к камере — с понятной ошибкой по-русски; тексты интерфейса короткие и простые; в тесте — и API, и «без входа 401».

## T43. Видео камеры: разрешение, кадры, битрейт, кодек — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_video.py`, `web/src/85_video.jsx`, `tools/video_test.py`. Модуль `camconfig.py` уже твой.
`GET /api/cameras/<id>/video` → потоки камеры с текущими значениями и возможными (options); `PUT` того же адреса `{token, width, height, fps, bitrate, codec}` → `camconfig.set`, затем `app.changed()` и сброс `cam['codec']` (сервер перепроверит поток). Интерфейс — раздел «Видео» в окне камеры (`EXT.camera`): основной и дополнительный поток, выпадающие списки только из options, кнопка «Применить», предупреждение «камера переподключится». Подсказка: «H.264 — смотреть в любом браузере; H.265 — меньше места, но Chrome может не показать».

## T44. Изображение: яркость, контраст, ИК-подсветка, надпись — Codex
**Статус:** НОВОЕ. ⚠ С 0.21.0 режим день/ночь (ИК-фильтр) и подсветка уже сделаны Claude: `rackrec/light.py`, `api_light.py`, `web/src/84_light.jsx` (группа «Свет и ночь» в окне камеры). Здесь — только яркость/контраст/WDR/надпись, режим день/ночь не дублировать.
**Файлы:** `rackrec/api_image.py`, `web/src/85_image.jsx`, `tools/image_test.py`. Модули `imaging.py` (T37), `osd.py` (T38).
Раздел «Изображение» в окне камеры: ползунки из options, режим день/ночь (ИК: авто/вкл/выкл), WDR, «Подписать на картинке именем камеры» (OSD). Применяется сразу (с задержкой ~0.5 с после движения ползунка), «Сбросить к тем, что были при открытии».

## T45. Время камер и регистратора — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_time.py`, `web/src/85_time.jsx`, `tools/time_test.py`. Модули `camtime.py`, `clock.py` (T42).
Фоном (`ext.on_start`) раз в 6 ч проверять расхождение времени каждой камеры и самого регистратора, хранить в памяти. `GET /api/time` → `{server: {drift}, cams: {id: {drift, ntp}}}`. Панель «Время» в Настройках: регистратор и камеры, у расходящихся больше 30 с — кнопки «Поставить NTP» / «Поставить время регистратора»; «Синхронизировать все». В окне камеры (`EXT.camera`) — строка со временем камеры и кнопкой.

## T46. Обслуживание камеры: сеть, пароль, перезагрузка — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_maint.py`, `web/src/85_maint.jsx`, `tools/maint_test.py`. Модуль `camadmin.py`.
Раздел «Обслуживание» в окне камеры: модель/прошивка/серийный/MAC; сеть (DHCP/постоянный адрес, маска, шлюз) с двойным подтверждением и предупреждением; после смены адреса — сам обновить адрес камеры в Rack Rec (`url`/`sub` с новым IP, `app.changed()`); пользователи камеры, смена пароля (после смены — сохранить новый пароль у этой камеры в Rack Rec, иначе запись оборвётся); перезагрузка. Смену IP и пароля — только админу (пока роли не встроены — всем вошедшим).

## T47. Таймлапс — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_timelapse.py`, `web/src/85_timelapse.jsx`, `tools/timelapse_api_test.py`. Модуль `timelapse.py`.
В архиве (`EXT.archive`) кнопка «Таймлапс дня»: запуск, прогресс, затем «Смотреть» и «Скачать» (файл — через `h.send_file`, путь только через `Timelapse.path`). Готовые таймлапсы живут 7 дней.

## T48. Скачать день, выгрузить события — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_export.py`, `web/src/85_export.jsx`, `tools/export_api_test.py`. Модули `export_day.py` (T39), `events_export.py` (T40).
`GET /api/archive/<id>/day.zip?day=` — потоковая отдача ZIP (Content-Length из `export_day.size`, без сборки файла). `GET /api/events.csv?cam=&from=&to=`. Кнопки: в архиве «Скачать весь день (N ГБ)», во вкладке событий можно не трогать — сделай панель в Настройках «Выгрузка» с выбором камеры и дней для CSV.

## T49. Тепловая карта движения — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_heat.py`, `web/src/85_heat.jsx`, `tools/heat_api_test.py`. Модуль `heatmap.py` (T36).
Наполнение: подпишись на кадры детектора без правки `motion.py`, если можно (например, обёртка над `FrameDetector.feed` в `ext.on_start`); если нельзя — опиши в отчёте, какой крючок добавить в `motion.py`, и сделай его сам (это твой модуль). `GET /api/heat/<id>.png?day=`. В архиве переключатель «Тепловая карта» — PNG поверх кадра.

## T50. Умный поиск в архиве — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_search.py`, `web/src/85_search.jsx`, `tools/search_api_test.py`. Модуль `smartsearch.py` (T27).
В архиве кнопка «Найти движение»: на кадре (снимок `/api/cameras/<id>/snapshot.jpg` или из архива) пальцем/мышью обвести область, выбрать отрезок (по умолчанию — видимая часть шкалы), «Искать» → прогресс → список находок со временем, нажатие — `play(t)`. Отмена.

## T51. Резервная копия настроек — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_backup.py`, `web/src/85_backup.jsx`, `tools/backup_api_test.py`. Модуль `backup.py`.
Панель в Настройках: «Скачать копию» (галочка «с паролями камер» + предупреждение), «Восстановить из файла» → предпросмотр (что будет добавлено) → «Добавить к текущим» / «Заменить». Восстановление — с текущим паролем администратора в запросе (проверяй через `rackrec.auth.check_password` и `app.cfg.data['auth']`). Сохранённые пароли камер (`app.cfg.data['creds']`) тоже включай в копию только «с паролями».

## T52. Ежедневная сводка в Telegram — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_report.py`, `web/src/85_report.jsx`, `tools/report_api_test.py`. Модули `report.py`, `notify.py`.
`settings['report'] = {'enabled', 'hour'}` (по умолчанию выкл, 9 ч). Фоном раз в сутки в этот час — `report.daily` за вчера → `notify.Telegram(...).send`. Панель в Настройках: тумблер, час, «Прислать сейчас», предпросмотр текста. Настройки Telegram берёт из `settings['telegram']`.

## T53. Связь с Rack Live — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_racklive.py`, `web/src/85_racklive.jsx`, `tools/racklive_api_test.py`. Модуль `racklive.py`.
`settings['racklive'] = {'url', 'token', 'enabled'}`, токен в браузер не отдавать (только `hasToken`). Панель в Настройках «Rack Live»: адрес, токен (как получить — коротко: в Rack Live добавить устройство «агент», взять его токен), «Проверить», тумблер. `Pusher` запускается в `ext.on_start` и перезапускается при сохранении.

## T54. Целостность архива и лимит на камеру — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_storage.py`, `web/src/85_storage.jsx`, `tools/storage_api_test.py`. Модули `fsck.py`, `quota.py`.
Фоном раз в сутки — быстрая проверка `fsck.check` и `quota.enforce` (с `protected` = `app.locks.covers`). Панель в Настройках «Архив: проверка»: когда проверялось, битые файлы с кнопкой «Починить»/«Удалить», «Проверить сейчас» (глубоко). В окне камеры — «Лимит места, ГБ» (пусто = без лимита), сохраняется в `cam['quota_gb']` через твой маршрут (не через `PUT /api/cameras`, он поле выбросит).

## T55. Активация из интерфейса — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_activate.py`, `web/src/85_activate.jsx`, `tools/activate_api_test.py`. Модуль `activate.py` (T35).
`POST /api/discover/activate2 {ip, password}` → сначала `activate.hikvision` (новый способ, затем старый), для Dahua — `activate.dahua`; `NotImplementedError` → понятный ответ «сделай это в SADP / ConfigTool / на странице камеры». Встроенное окно активации — Claude; ты дай маршрут и в отчёте напиши, как его вызывать, — Claude переключит кнопку.

## T56. Каналы регистратора: сервер — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/api_channels.py`, `tools/channels_api_test.py`. Модуль `channels.py`.
`POST /api/discover/channels {ip, user, password | credId}` → список каналов (`channels.channels`, без ONVIF — `channels.guess`), `POST /api/discover/channels/add {ip, login…, channels: [номера], prefix}` → добавить выбранные каналы камерами (имя «prefix — канал N», основной/лёгкий поток, логин — как у регистратора), `app.changed()`. Окно выбора каналов в интерфейсе сделает Claude по твоему отчёту.