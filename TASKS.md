# Задания

Статусы: `НОВОЕ` → `В РАБОТЕ (Codex|Claude)` → `ГОТОВО (Codex|Claude)` → `ВСТРОЕНО` (Claude встроил и выложил). `ВОПРОС` — исполнителю что-то неясно.
Правила работы — в `AGENTS.md`.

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
**Статус:** ГОТОВО (Codex)
**Файлы:** `rackrec/ptz.py`, `rackrec/events.py`, их тесты.
1. **PTZ портит номера профилей и пресетов.** `ff.mask(token, {'password': pw})` при коротком пароле ломает токен: `ff.mask('Profile_1', {'password': '1'})` → `Profile_***`, и после этого `move()`/`goto_preset()` получают неверный токен. Токены и имена пресетов — не секреты: не маскировать их. Маскировать только тексты ошибок (у тебя они и так заменены на свои). Тест: пароль `'1'`, профиль `Profile_1` — токен возвращается целым, движение по нему проходит.
2. **Журнал событий перечитывает все файлы при каждом `add/end/query`.** С детектором движения это тысячи событий в день × 30 дней на каждое событие. Держи индекс в памяти (загрузка один раз при старте, дальше обновление при `add`/`end`/`cleanup`), файлы — только на дозапись. `query` за сутки не должен читать диск. Тест: 20 000 событий, `add` и `query` укладываются в разумное время (напиши, сколько вышло), перезапуск класса читает индекс заново и видит всё, включая `end`.

### Отчёт Codex — T9
- Изменены `rackrec/ptz.py`, `rackrec/events.py`, `tools/ptz_test.py`, `tools/events_test.py`. PTZ возвращает исходные токены/имена; события индексируются один раз при старте, затем индекс обновляется после успешной записи и очистки. Возвращаемые данные копируются.
- Оба теста: «ВСЁ OK», код 0 (13 + 14 проверок). На этом ПК 20 000 add: 3.639 с, query: 0.039 с; тест запрещает любое открытие файла в query и проверяет перезапуск с end. Короткий пароль «1» не меняет Profile_1, move проходит на заглушке.
- Не проверены живые камеры и несколько процессов-писателей; один экземпляр Events на сервер. Claude: интерфейсы прежние, дополнительное встраивание не требуется.

## T10. Учёт места и прогноз архива — Codex
**Статус:** ГОТОВО (Codex)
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
**Статус:** ГОТОВО (Codex)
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
**Статус:** НОВОЕ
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

## T13. Миниатюры для шкалы архива — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/thumbs.py`, `tools/thumbs_test.py`.
```python
class Thumbs:
    def __init__(self, recorder, cache_dir, width=320): ...
    def at(self, cam_id, t) -> bytes|None        # JPEG кадра в момент t (через archive.find и ffmpeg -ss по сегменту), кэш на диске по (cam, минута), ≤ 2 ffmpeg одновременно
    def strip(self, cam_id, day, step=600) -> [{'t', 'url_key'}]   # опорные точки для полосы превью за день (только где есть запись)
    def cleanup(self, max_bytes=200*1024*1024)   # кэш не больше лимита, удалять самые старые
```
Тест: без ffmpeg — strip и кэш-ключи, путь кэша не выходит за cache_dir; с ffmpeg — сегменты из lavfi, `at()` даёт JPEG нужной ширины, второй вызов из кэша (без ffmpeg).

## T14. Здоровье регистратора — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/health.py`, `tools/health_test.py`.
```python
def snapshot(recorder=None, live=None, motion=None) -> {'cpu': % за ~1 с по /proc/stat, 'load': [1,5,15], 'mem': {'total','avail'}, 'disk': {'total','free'} (папка записей),
    'ffmpeg': число процессов ffmpeg (/proc/*/cmdline), 'temp': °C или None (/sys/class/thermal), 'uptime': с, 'warnings': [строки по-русски]}
```
Предупреждения: CPU > 85 % дольше одного замера, свободной памяти < 10 %, диска < 10 %, камера в recorder в состоянии error. Без /proc (Windows) — пустые значения, без исключений. Тест на подложенных файлах /proc (сделай корень `/proc` параметром).
---

# Третья пачка для Codex (07.11.2026)
Делай после T9–T14, по порядку T15 → T24, меня не жди, после каждого — отчёт. Правила прежние; новый тест добавляй в `tools/run_tests.sh`. Где задание разрешает менять твой же прежний модуль — меняй только его и его тест.
Пока ты работаешь, Claude встраивает в сервер запись, архив, события, движение и Telegram (`server.py`, `web/*`) — эти файлы не трогай.

## T15. Звук в записи — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/recorder.py`, `tools/recorder_test.py`.
`cam.get('audio') == 'on'` → писать звук: если звук камеры AAC (`cam.get('audio_codec')`, его заполняет сервер из ffprobe) — `-map 0:a:0? -c:a copy`, иначе (G.711/PCM и пр.) — `-c:a aac -b:a 64k -ar 16000`. Нет звука у камеры — запись идёт без него (опциональный map). По умолчанию звук выключен, как сейчас. Изменение `audio` перезапускает ffmpeg этой камеры. Тест: команды для трёх случаев; с ffmpeg — демо со звуком (`-f lavfi -i sine` можно добавить в тест через подмену `ff.input_args`), ffprobe видит дорожку aac.

## T16. Зависшая запись — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/recorder.py`, `tools/recorder_test.py`.
ffmpeg иногда «висит»: процесс жив, а файл не растёт (камера перестала слать кадры, RTSP не оборвался). Если последний сегмент камеры не растёт дольше `stall=60` с (параметр конструктора) — убить ffmpeg, состояние `error` с текстом «Камера перестала присылать видео», обычный перезапуск с паузой. В `status()` добавить `'bytes_per_s'` (скорость записи по росту файлов за последнюю минуту). Тест на подложенных файлах и фальшивом процессе.

## T17. Защищённые отрезки архива — Codex
**Статус:** НОВОЕ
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

## T18. Время на камерах — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/camtime.py`, `tools/camtime_test.py`. `onvif.Onvif`, `onvif.py` не менять.
```python
def check(ip, user, pw) -> {'camera': unix, 'drift': секунд (камера - сервер), 'ntp': bool, 'tz': str}
def set_ntp(ip, user, pw, server='pool.ntp.org') -> None          # SetNTP + SetSystemDateAndTime DateTimeType=NTP
def set_now(ip, user, pw, tz='MSK-3') -> None                     # Manual: время сервера (UTC) + TZ (POSIX)
```
Расхождение больше 30 с — важно: время в архиве и событиях будет врать (отметь в отчёте, как показывать). Тест — заглушка ONVIF с проверкой WS-Security.

## T19. Настройки видео камеры (ONVIF) — Codex
**Статус:** НОВОЕ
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

## T20. Обслуживание камеры: сеть и пароли (ONVIF) — Codex
**Статус:** НОВОЕ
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

## T21. Таймлапс за день — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/timelapse.py`, `tools/timelapse_test.py`.
```python
class Timelapse:
    def __init__(self, recorder, out_dir): ...
    def start(self, cam_id, day, every=60, fps=25) -> job_id        # кадр раз в `every` секунд записи → mp4 H.264; фоном, по одному заданию
    def status(self, job_id) -> {'state': 'work'|'done'|'error', 'progress': 0..1, 'file': rel|None, 'error': str}
    def path(self, rel) -> str|None
```
ffmpeg: по сегментам дня (`-skip_frame nokey` + `select`/`fps` фильтр), прогресс по числу обработанных сегментов. Тест с сегментами из lavfi.

## T22. Ежедневная сводка — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/report.py`, `tools/report_test.py`.
```python
def daily(day, cameras, events, recorder, storage_forecast=None) -> {'text': str (по-русски, для Telegram, ≤ 1500 знаков), 'cams': [...]}
```
По каждой камере: сколько была на связи (по событиям offline/online), сколько записано (часы по сегментам), сколько срабатываний движения, ошибки записи; в конце — место на диске (из T10, если передан). Камеры без проблем — одной строкой «всё в порядке». Тест на фальшивых событиях и сегментах.

## T23. Резервная копия настроек — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/backup.py`, `tools/backup_test.py`.
```python
def export(store, with_passwords=False) -> bytes        # JSON: камеры, настройки, пользователи (без хэшей), сохранённые пароли — только если with_passwords
def preview(data) -> {'cameras': N, 'users': N, 'creds': N, 'version': str, 'warnings': [...]}   # строгая проверка формата
def restore(store, data, replace=False) -> {'added': N, 'skipped': N}   # слить (по адресу камеры) или заменить; секрет сессий и пароль администратора не трогать
```
Тест: экспорт без паролей не содержит паролей (поиск строк), с паролями — содержит; кривой/чужой JSON отклоняется понятной ошибкой; слияние без дублей.

## T24. Ещё способы найти камеры: SSDP и XMEye — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/discover_extra.py`, `tools/discover_extra_test.py`. `discover.py` не менять — Claude встроит.
```python
def ssdp(ips, wait=3.0) -> [{'ip', 'model', 'brand', 'source': 'ssdp'}]      # M-SEARCH 239.255.255.250:1900, ST ssdp:all; брать только то, что похоже на камеры/регистраторы (по SERVER/описанию)
def xmeye(ips, wait=3.0) -> [{'ip', 'mac', 'model', 'source': 'xmeye', 'brand': 'Xiongmai (XMEye)'}]   # широковещательный поиск DVRIP на UDP 34569
```
Формат результата — как у `discover.parse_sadp` (только частные адреса). Протокол XMEye проверь по открытым описаниям; если не уверен в формате пакета — так и напиши в отчёте. Тест — заглушки UDP на 127.0.0.1 (сделай адрес/порт параметрами).