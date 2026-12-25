[![Telegram](https://img.shields.io/badge/Telegram-@fan__world__me-2CA5E0?style=flat-square&logo=telegram)](https://t.me/fan_world_me) [![Discord](https://img.shields.io/badge/Discord-fan__world__me-5865F2?style=flat-square&logo=discord)](https://discord.com/users/1040301536036786248) [![GitHub](https://img.shields.io/badge/GitHub-fan--world--me-181717?style=flat-square&logo=github)](https://github.com/fan-world-me) [![Portfolio](https://img.shields.io/badge/Portfolio-fan--world--me.github.io-00e5ff?style=flat-square&logo=githubpages&logoColor=white)](https://fan-world-me.github.io/)

```
 ███████╗ ██╗    ██╗███╗   ███╗██████╗ ██████╗ ███████╗███████╗
 ██╔════╝ ██║    ██║████╗ ████║██╔══██╗██╔══██╗██╔════╝██╔════╝
 █████╗   ██║    ██║██╔████╔██║██║  ██║██████╔╝█████╗  █████╗
 ██╔══╝   ██║    ██║██║╚██╔╝██║██║  ██║██╔══██╗██╔══╝  ██╔══╝
 ██║      ███████╗██║██║ ╚═╝ ██║██████╔╝██║  ██║███████╗███████╗
 ╚═╝      ╚══════╝╚═╝╚═╝     ╚═╝╚═════╝ ╚═╝  ╚═╝╚══════╝╚══════╝
  exteraGram plugin · v0.6.0 · backup / ECDSA / Shizuku / integrity / i18n
```

Плагин для exteraGram: перенос плагинов с настройками, данными и подписью ECDSA, блокировка рекламы, встроенный терминал Shizuku/rish и API для других плагинов с подтверждением доступа пользователем.

### 💭 Возможности

- 📦 **Экспорт/импорт** — `.fwmCore export` в любом чате, меню с галочками, настройки, данные, кэш, статус ВКЛ/ВЫКЛ.
- 🔏 **Подпись ECDSA P-256** — подпись манифеста с хешами SHA-256; ключ автора вшит в плагин, приватный ключ автора не публикуется.
- 🛡️ **Блокировка рекламы** — движки `Python (AdBlock)` и `DEX (Hide Proxy Sponsor)`, одновременно не включаются.
- 🐚 **Рантайм-терминал** — выполнение shell-команд в настройках через Shizuku/rish, цепочка фоллбэков и лог команд.
- 🔌 **Shizuku API для плагинов** — `fwmcore_shizuku` в `sys.modules`, доступ выдаётся только после диалога подтверждения, отзывается в настройках.
- 🧩 **Совместимость** — переключатели для ZwyLib, Quanta!, Malware Blocker; диагностика Permission Gate Quanta!.
- 🛡️ **Самопроверка** — подписанный манифест всех файлов `.elyx`; при модификации плагин отказывается запускать API/терминал/экспорт.
- 📦 **3 адаптированных модуля** — подписанные версии и хеши `adblock.py`, `sponsor_dex.py`, `backup.py`.
- 🔄 **Готовность к автообновлению** — проверка подписанного `updates.json`, скачивание с проверкой SHA-256, откат и установка через системный диалог.
- 🌐 **RU / EN** — локализация через `strings/strings_*.yml`, переключатель-иконка сверху в настройках.
- 🛟 **Фоллбеки** — снятие всех хуков, обработчиков и очередей при выгрузке, отчёт об ошибках.

---

### 🧰 Tech Stack

**Core** [![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)](#) [![exteraGram SDK](https://img.shields.io/badge/exteraGram_SDK-1.4.4.3-2CA5E0?style=flat-square&logo=telegram&logoColor=white)](#) [![Shizuku](https://img.shields.io/badge/Shizuku-rish-00e5ff?style=flat-square)](#) [![ECDSA](https://img.shields.io/badge/ECDSA-P--256-76B900?style=flat-square)](#)

**APIs used** [![BasePlugin](https://img.shields.io/badge/BasePlugin-lifecycle-00e5ff?style=flat-square)](#) [![FilesController](https://img.shields.io/badge/FilesController-.fwmCore-00e5ff?style=flat-square)](#) [![AlertDialogBuilder](https://img.shields.io/badge/AlertDialog-consent-00e5ff?style=flat-square)](#) [![sys.modules](https://img.shields.io/badge/sys.modules-plugin_API-00e5ff?style=flat-square)](#)

---

### 🗂️ Project Structure

```
fwmCore/
├── src_plugin/                  — содержимое архива .elyx
│   ├── metainfo.yml             — id, версия, иконка fwnCoreIcons/0
│   ├── refmap.yml
│   ├── THIRD_PARTY.txt          — атрибуция и лицензии
│   ├── strings/                 — strings_ru.yml, strings_en.yml
│   └── src/
│       ├── main.py              — жизненный цикл, команды, настройки, терминал
│       ├── integrity.py         — самопроверка файлов и 3 адаптированных модулей
│       ├── integrity_data.py    — подписанный манифест (генерирует tools/build.py)
│       ├── update.py            — проверка подписанных обновлений, загрузка, откат
│       ├── quanta.py            — статус Permission Gate Quanta! (только чтение)
│       ├── i18n.py              — локализация RU/EN + переключение языка
│       ├── backup.py            — скан, экспорт/импорт, меню выбора, данные/кэш
│       ├── pack.py              — формат plugins.fwmCore v2, манифест, фильтр секретов
│       ├── sig.py               — ECDSA P-256 + SHA-256 на чистом Python
│       ├── pubkey.py            — публичный ключ автора (KEY_ID = "fwmCore-1")
│       ├── adblock.py           — порт AdBlock + класс DexSponsor
│       ├── sponsor_dex.py       — DEX из Hide Proxy Sponsor
│       ├── shz.py               — бэкенды Shizuku/rish/su/sh, лог команд
│       ├── api.py               — API fwmcore_shizuku, диалоги согласия, отзыв
│       └── safe.py              — перехват ошибок, буфер отчётов
├── tools/
│   ├── build.py                 — сборка dist/fwmCore.elyx (локальный, gitignored)
│   ├── archive.py               — сборка dist/fwmCore-source.zip без секретов (локальный, gitignored)
│   ├── keygen.py                — генерация пары ключей
│   ├── sign.py                  — sign-backup / sign-hashes / verify-backup
│   └── fwmcore_private.json     — приватный ключ автора, gitignored, НЕ в .elyx и не в архиве
├── dist/fwmCore.elyx            — готовый плагин
├── dist/fwmCore-source.zip      — исходники для публикации (без приватного ключа, .git и examples)
├── examples/                    — чужие плагины для изучения (не публиковать)
├── assets/                      — картинки и стикер
├── PROJECT.md                   — план и чеклист проверки на телефоне
└── README.md
```

---

### 🚀 Как это работает

```
.fwmCore export в чате
        │
        ▼
backup.scan() → AlertDialog с CheckBox (плагины + опции)
        │
        ▼
pack.build() → manifest.json (SHA-256 + ECDSA подпись ключом устройства)
        │
        ▼
plugins.fwmCore → тот же чат / FilesController → меню импорта → статус author|device|foreign|unsigned|invalid

Терминал / API другого плагина
        │
        ▼
api.request(pid) → диалог согласия → shzgrant_<pid> = True
        │
        ▼
api.run(pid, cmd) → shz.run() → SDK shizuku → Java Shizuku → rish → su → sh
        │
        ▼
(code, output) в callback + запись в лог команд
```

---

### 🐚 Терминал и бэкенды Shizuku

В настройках: **Shizuku и терминал → Терминал (rish)**. Вводите команду, жмите «▶ Выполнить»; вывод, код возврата и использованный бэкенд сохраняются в логе (последние 60 команд, копирование и очистка доступны там же).

Порядок бэкендов (`src/shz.py`), каждый с полным перехватом ошибок:

| # | Бэкенд | Когда работает |
|---|---|---|
| 1 | `sdk` | В клиенте есть Python-модуль `shizuku` с `sh()` / `run()` |
| 2 | `java` | Доступен `rikka.shizuku.Shizuku` и выдано разрешение Shizuku |
| 3 | `rish` | `assets/rish` и `assets/rish_shizuku.dex` **только из APK Shizuku** (определяется по разрешению `moe.shizuku.manager.permission.API_V23`), копируются в приватную папку с кэшем по mtime APK, `chmod 400`, запуск через `app_process` с `RISH_APPLICATION_ID` |
| 4 | `su` | Есть root / `su` |
| 5 | `sh` | Последний фоллбэк **без привилегий** — в статусе явно помечается как «без привилегий» |

Для `rish` на Android 14+ dex делается неwritable (`chmod 400`), иначе `app_process` отказывается его загружать. Статус бэкендов копируется пунктом «Статус бэкендов», а `uid` показывается, если его отдаёт SDK-модуль; чтобы узнать uid вручную, выполните `id`.

---

### 🔌 Shizuku API для других плагинов

`fwmCore` при загрузке публикует модуль `fwmcore_shizuku` (также доступен алиас `fwmCore_shizuku`) в `sys.modules`. Плагин может запросить доступ один раз — пользователь увидит диалог с именем плагина и предупреждением о shell-командах. Разрешение сохраняется в настройках `fwmCore` как `shzgrant_<plugin_id>`, **не экспортируется** с бэкапом и отзывается в **Настройки → Shizuku и терминал → Доступы API и лог**. После обновления старые разрешения сброшены — плагины спросят заново.

```python
import sys

api = sys.modules.get("fwmcore_shizuku")
if api:
    def on_result(result):
        code, output = result
        print(code, output)

    api.request("my_plugin_id", lambda ok: ok and api.run("my_plugin_id", "id", on_result))
```

Методы модуля:

| Метод | Описание |
|---|---|
| `request(pid, done)` | Показывает диалог согласия; `done(True/False)` вызывается ровно один раз. Если доступ уже выдан, вызывается `done(True)` без диалога. |
| `run(pid, cmd, done)` | Выполняет команду в отдельном daemon-потоке; `done((code, output))`. Без разрешения → `done((-1, "нет доступа"))`. |
| `is_allowed(pid)` | Проверка выданного разрешения. |
| `status()` | Словарь доступных бэкендов, `backend`, `privileged`, `uid`. |
| `grants()` | Список плагинов с выданным доступом. |
| `NAME`, `VERSION` | `"fwmcore_shizuku"`, `"1.0"`. |

Ограничения: `pid` — латинские буквы, цифры, `_`, `-` (2–64 символа), команда до 4096 байт без NUL, таймаут из настройки `shz_timeout` (1–120 сек, по умолчанию 20). При выгрузке `fwmCore` модуль удаляется из `sys.modules`, а все ожидающие диалоги получают `done(False)`.

> ⚠️ **Это согласие пользователя, а не защита.** Все плагины работают в одном процессе: вредный плагин может назваться чужим `id`, сам записать себе разрешение в настройки или вызвать `rish`/`su` напрямую, особенно если exteraGram в Shizuku разрешён «всегда». Выдавайте доступ только плагинам, которым доверяете.

Разрешения `shzgrant_*` **не попадают** в экспорт `.fwmCore` (фильтр `pack.SECRETS`). Приватный ключ устройства хранится в приватном файле `device.key` в папке плагинов, а не в настройках (в настройках остаётся только публичный `dev_pub`), и также не экспортируется. При первом запуске после обновления существующий `dev_priv` переносится в файл и очищается из настроек.

---

### 🛡️ Самопроверка, 3 модуля и автообновление

`tools/build.py` при сборке считает SHA-256 каждого файла архива (кроме `src/integrity_data.py`) и подписывает манифест приватным ключом автора (`ECDSA P-256`, `KEY_ID = fwmCore-1`). При загрузке `src/integrity.py` сверяет подпись манифеста с `AUTHOR_KEY` и хеши своих файлов с установленным `.elyx`. При расхождении или подмене подписи `on_plugin_load` **не поднимает** API, терминал, экспорт и хуки рекламы, а показывает ошибку — модифицированный файл не может подписывать бэкапы и пользоваться Shizuku API. Это детектор подмены для честного пользователя, а не защита от злонамеренного кода (он уже исполняется в процессе клиента).

Тот же подписанный манифест содержит реестр **3 адаптированных модулей** с версией, источником и хешем:

| Модуль | Версия | Источник |
|---|---|---|
| `src/adblock.py` | 1.0.0 | AdBlock.plugin (@kvucoPlugins) |
| `src/sponsor_dex.py` | 1.0.0 | hide_proxy_sponsor__1_.plugin (@RnPlugins) |
| `src/backup.py` | 1.0.0 | max_cactus_export.plugin |

В настройках пункт «3 адаптированных модуля» показывает `3/3` и копирует список; при правке любого из них статус падает, а самопроверка останавливает плагин. Для проверки «новой версии» при обновлении достаточно пересобрать `.elyx` — `build.py` сам обновит версии и хеши в подписанном манифесте.

**Автообновление (`src/update.py`):** плагин умеет проверять подписанный `updates.json` (`check`), сверять версию, скачивать `.elyx` по HTTPS с проверкой SHA-256 (`download`), сохранять копию текущего файла для отката (`backup_current`) и открывать системный диалог установки (`open_install`). Публикация обновления: сформировать `updates.json` с полем `update: {version, url, sha256, notes, modules}` и подписать его через `tools/sign.py` — без подписи автора файл отвергается. URL манифеста и автопроверка настраиваются в настройках; установка всегда требует подтверждения пользователя.

---

### 🧩 Совместимость с Quanta!

Quanta! при включённом `plugin_permissions_enabled` может выставить `fwmCore` уровень `ISOLATED`, снять хуки через `removeHooksByPluginId` и отключить плагин. `src/quanta.py` **только читает** зеркальные настройки Quanta! (`perm_level_fwmCore`, `perm_fwmCore_*`) и показывает в настройках уровень и недостающие разрешения с инструкцией: Quanta! → Разрешения плагинов → fwmCore → `TRUSTED` и выдать `ui`, `hooks`, `files`, `network`, `messages.send`, `messages.read`, `intents`, `native`. Плагин не пытается сам выдавать себе разрешения (Quanta! блокирует такие вызовы проверкой caller-файла).

---

### 🌐 Локализация

`strings/strings_ru.yml` и `strings/strings_en.yml` содержат каталоги перевода (ключ — русская строка из кода). В самом верху настроек стоит иконка `🌐 RU / EN` для мгновенного переключения и `Selector` «Язык интерфейса» (`Авто / Auto`, `Русский`, `English`). «Авто» берёт язык клиента (`ru`, `uk`, `be` → русский, иначе английский); выбор сохраняется в настройках `fwmCore` как `lang`.

---

### ⌨️ Команды и настройки

| Команда / действие | Что делает |
|---|---|
| `.fwmCore` / `.fwmCore export` | Меню выбора плагинов и опций в любом чате; архив уходит в этот же чат |
| `.fwmCore import` | Меню импорта последнего файла `.fwmCore` в текущем чате |
| `.fwmCore status` | Число плагинов, состояние рекламы, отпечаток ключа автора, бэкенд Shizuku |
| Открыть `.fwmCore` в чате | Меню импорта (`FilesController`) |
| Долгое нажатие на `.fwmCore` | Запасной путь импорта |
| Настройки → «Экспорт» / «Импорт» | Подменю опций экспорта и импорта |

Команда `.fwmCore` фиксирована и не меняется в настройках.

---

### 🔏 Подпись и формат `.fwmCore`

- ECDSA P-256 + SHA-256 на чистом Python, без внешних библиотек.
- `src/pubkey.py` — публичный ключ автора, `KEY_ID = "fwmCore-1"`, отпечаток `5c9bfb88aeffb0b1`.
- Экспорт с телефона подписывается ключом устройства (генерируется один раз, хранится в приватном файле `device.key`, не в настройках и не экспортируется). Экспортный файл остаётся в приватной папке до следующего экспорта.
- Авторские архивы и списки хешей подписываются офлайн: `python tools/sign.py sign-backup ...`, `sign-hashes ...`, `verify-backup ...`.
- ZIP: `README.md`, `manifest.json` (SHA-256 всех файлов + подпись + публичный ключ), `plugins/<id>/…`, `settings/<id>.b64`, `data/<id>.json`, `info.json`. Лимит 64 МБ.
- При импорте: `author` / `device` / `foreign` / `unsigned` / `invalid`. Любая правка файла внутри архива ломает хеш → `invalid` (такие файлы не импортируются). Данные и кэш восстанавливаются только из архивов `author` или `device`; при `foreign` и `unsigned` восстанавливаются только код и настройки. Восстановление данных ограничено файлами и preferences самого плагина (`RESERVED` защищает служебные store клиента).

---

### 📦 Build

```powershell
python tools/build.py
```

Скрипты `tools/build.py` и `tools/archive.py` лежат в git и входят в `dist/fwmCore-source.zip`. Приватный ключ не коммитится: для подписанной сборки через GitHub Actions он хранится в секрете репозитория `FWMCORE_PRIVATE_JSON`, а workflow `.github/workflows/release.yml` собирает, проверяет подпись и прикрепляет `dist/fwmCore.elyx` и `dist/fwmCore-source.zip` к релизу по тегу `v*` (или вручную через `workflow_dispatch`). Результат: `dist/fwmCore.elyx`. Архив исходников без секретов: `python tools/archive.py` → `dist/fwmCore-source.zip` (явный список файлов, исключены `.git`, `examples/`, `__pycache__`, `tools/fwmcore_private.json`; скрипт сверяет содержимое на наличие приватного ключа). Проверки на ПК: `python tools/sign.py verify-backup dist/fwmCore.elyx` не применим к `.elyx` (это другой формат); для проверки модулей и подписи используйте локальные тесты из `AppData/Local/Temp/opencode/test_core.py` и `test_shz.py`.

Установка на телефон: скопируйте `dist/fwmCore.elyx` в `Android/media/com.exteragram.messenger/exteraGram/plugins/` и перезапустите exteraGram. Иконка `fwnCoreIcons/0` требует стикерпак с коротким именем `fwnCoreIcons` (создать через `@Stickers`, первым стикером загрузить `dist/fwnCoreIcons_0.png`, установить пак).

---

### 🔒 Security note

> Приватный ключ автора хранится только в `tools/fwmcore_private.json` (в `.gitignore`) и **не попадает в `.elyx`**. Ключ устройства лежит в приватном файле `device.key`, разрешения `shzgrant_*` не экспортируются.  
> Текущий отпечаток после ротации: `5c9bfb88aeffb0b1`; архивы, подписанные прежним ключом, больше не проходят проверку.  
> Base64 в архиве — не шифрование: `.fwmCore` может содержать личные данные, отправляйте его только доверенным людям.  
> Shizuku/rish даёт shell-привилегии; диалог согласия — удобство для пользователя, а не изоляция процессов.

---

### 📄 License

[GPL-3.0](LICENSE) © [fan-world-me](https://github.com/fan-world-me). Адаптированные части: см. [THIRD_PARTY.txt](src_plugin/THIRD_PARTY.txt). Персонажи на аватарке принадлежат Team Cherry.

---

### 🔗 Other projects by the author

| Project | Description |
|---|---|
| [🧠 Quiz AI Analyzer](https://github.com/fan-world-me/quaz_ai) | Квиз-панель с автоанализом и фоллбэком между 4 AI-провайдерами |
| [🛡️ Vseosvita Focus Guard](https://github.com/fan-world-me/vseosvita-focus-guard) | Нейтрализует отслеживание фокуса на vseosvita.ua |
| [⚡ Moodle Auto Relogin](https://github.com/fan-world-me/moodle-autoreconnect) | Автоматически перелогинивается в Moodle |

---

Made with 🩵 in Ukraine 🇺🇦

[![Telegram](https://img.shields.io/badge/Telegram-@fan__world__me-2CA5E0?style=flat-square&logo=telegram)](https://t.me/fan_world_me) [![Discord](https://img.shields.io/badge/Discord-fan__world__me-5865F2?style=flat-square&logo=discord)](https://discord.com/users/1040301536036786248) [![GitHub](https://img.shields.io/badge/GitHub-fan--world--me-181717?style=flat-square&logo=github)](https://github.com/fan-world-me) [![Portfolio](https://img.shields.io/badge/Portfolio-fan--world--me.github.io-00e5ff?style=flat-square&logo=githubpages&logoColor=white)](https://fan-world-me.github.io/)
