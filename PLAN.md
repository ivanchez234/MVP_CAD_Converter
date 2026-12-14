# PLAN — улучшения MVP CAD Converter

План работ по развитию `CADGeometryConverter` (FreeCAD → `jinr-mc-scene` JSON → Geant4 C++/CMake).  
Основан на текущем состоянии репозитория (релиз `v0.1.1`) и на ревью связанных локальных проектов:
- `D:\code\g4_photoinjector` — реестр моделей/инструментов Geant4 (конвертеры, `freecad_to_g4.py`, `convert_geometry.py`, `compare_gdml.py`).
- `D:\code\mctool` — веб-платформа MC (конвертация GDML/STEP/STL/OBJ/IFC, job/report pipeline, валидация, vendored `g4_tools`).

## 0. Текущее состояние (база)

**Что уже есть**
- FreeCAD workbench: экспорт геометрии, материалы, источник, детекторы, scoring grid.
- Экспорт в `exchange/scene.json` + BREP (`Converter.py`) и запуск recognizer.
- C++ OpenCASCADE recognizer: аналитические примитивы `box/cylinder/cone/sphere/torus` и boolean (`union/subtract/intersect`).
- GEOUNED Python backend присутствует как отдельный путь/fallback-направление.
- `mcscene` generator: JSON → Geant4 C++/CMake проект.
- Контракт сцены `jinr-mc-scene v0.1` (schema/validate/examples).
- Базовая документация: README, user guide EN/RU, GEANT4_METADATA, recognizer/generator docs.
- CI: smoke tests (`tests/test_repo_smoke.py`), ruff.

**Ключевые ограничения**
- C++ recognizer не делает tessellation/mesh fallback (при нераспознанном примитиве ошибка).
- Поддержка примитивов ограничена 5 типами + boolean; частичные примитивы (`angle < 360°`) не поддерживаются.
- `Converter.py` — монолит (экспорт, BREP, граф зависимостей, PartDesign delta, запуск recognizer, UI-coupling).
- Мало автоматических тестов для ядра экспорта/распознавания (в основном smoke/контрактные).
- Нет headless CLI полного пайплайна и нет GDML/других MC-экспортов.

---

## 1. Цели

1. Повысить долю геометрии, которая конвертируется автоматически (без ручной доработки модели).
2. Сделать пайплайн диагностируемым и воспроизводимым (понятные ошибки, тесты, CI).
3. Добавить практичные форматы конвертации (в первую очередь GDML и headless STEP/BREP).
4. Упростить поддержку кода (модульная структура, единый источник версии, стабильные интерфейсы).

---

## 2. Приоритеты

- **P0** — надёжность/диагностика/тесты (без этого новые конвертеры будут хрупкими).
- **P1** — mesh fallback + расширение распознавания геометрии.
- **P2** — новые конвертеры/экспорты (GDML, headless import).
- **P3** — UX, производительность, дополнительные MC backend’ы.

---

## 3. Наблюдения из связанных проектов (что переиспользовать)

### g4_photoinjector (`tools/`)
- **`convert_geometry.py`** — единый диспетчер конвертаций (`stl/obj->gdml`, `gdml->stl/obj/fcstd/step`, `step/iges/brep->gdml/stl`, `ifc->gdml`, `--tool-cmd`). Подходит как референс для CLI/диспетчера в MVP.
- **`freecad_to_g4.py`** — прямой FCStd → Geant4 C++ проект. Полезные паттерны: `--dry-run`, `--strict`, `--report` (JSON+MD), авто-расчёт world bbox/margin, CLI-переопределения источника/сетки, сохранение цветовой палитры материалов. Это пересекается с MVP по цели, но MVP использует IR (`jinr-mc-scene`) — его надо сохранить как основной путь.
- **`compare_gdml.py`, `gdml_inspect.py`, `geometry_capabilities.py`** — полезные инструменты QA/диагностики (diff геометрии, capabilities среды, inspection).
- **`mesh_to_gdml.py` / `cad_to_gdml.py` / `ifc_to_gdml.py`** — готовые направления для mesh/CAD/IFC импорта.

### mctool
- **Конвертерный слой** (`mctool/converters/*`, vendored `g4_tools`) — изоляция внешних инструментов/команд, явные ошибки, нет silent fallback.
- **Job/report pipeline** — нормализация результатов, статусы, артефакты, логи; полезно для `export_report.json` и будущего headless CLI.
- **Проверки окружения/capabilities** — явная проверка наличия FreeCAD/Geant4/IfcOpenShell/toolchain перед запуском.
- **Валидация/acceptance** — сравнение полей/результатов по допускам (паттерн для регрессионных тестов конвертации).

### Решение по переиспользованию
- Не заменять MVP pipeline (`FreeCAD -> scene.json -> recognizer -> mcscene -> Geant4`) прямым кодогенератором.
- Взять из `g4_photoinjector` паттерны: `dry-run/strict/report/capabilities/compare`.
- Переиспользовать/вендорить проверенные конвертеры там, где это не ломает лицензию и зависимости (с сохранением attribution).
- Для новых экспортов (GDML/mesh/CAD import) ориентироваться на интерфейс диспетчера `convert_geometry`.

---

## 4. Дорожная карта (фазы)

## Фаза A (P0): стабилизация и наблюдаемость

### A1. Структурировать экспортный код
**Задачи**
- Разбить `Converter.py` на модули (без изменения поведения):
  - `export_core/ids.py` — ID/хеши/пути.
  - `export_core/brep.py` — запись BREP, дедупликация, atomic JSON.
  - `export_core/graph.py` — обход зависимостей, topo-sort, цикл-детекты.
  - `export_core/partdesign.py` — delta/pad/pocket/basefeature логика.
  - `export_core/materials_meta.py` — материалы/metadata/hierarchy.
  - `export_core/runner.py` — запуск recognizer (QProcess/CLI).
- Оставить `Converter.py` тонкой обёрткой для обратной совместимости.

**Файлы**
- `Converter.py`, новые `export_core/*.py`, точечно `Commands.py`.

**Критерии готовности**
- Поведение CLI/GUI не меняется.
- Smoke-тесты проходят.
- Основные функции покрыты unit-тестами без FreeCAD GUI.

### A2. Единый формат ошибок и логов
**Задачи**
- Ввести структурированные ошибки (код + объект + причина + рекомендация).
- Нормализовать сообщения (EN/RU, без mojibake).
- Сохранить `export.log`, но добавить machine-readable `export_report.json` (статус, warnings, unsupported, тайминги).
- Добавить режимы в духе g4_photoinjector: `--dry-run`, `--strict`, `--report`.

**Файлы**
- `Converter.py`/`export_core/*`, `recognizer/run.py`, `recognizer/src/*` (формат отчёта).

**Критерии готовности**
- На каждую типовую ошибку есть код и понятное действие пользователя.
- Отчёт можно читать CI/скриптом.

### A3. Тесты и CI
**Задачи**
- Добавить unit-тесты для: topo-sort, циклы, synthetic IDs, boolean tree flattening, material validation, BREP hash reuse.
- Добавить проверку консистентности версий (`CITATION.cff`, `generator/pyproject.toml`, changelog tag).
- В CI запускать: `ruff check/format --check`, smoke tests, generator tests (где возможно).
- Добавить `geometry_capabilities`-подобную проверку окружения (conan/cmake/freecad/python/geant4).

**Файлы**
- `tests/`, `.github/workflows/ci.yml`, `pytest.ini`, `generator/pyproject.toml`.

**Критерии готовности**
- CI ловит регрессии формата/версий/контракта.
- Есть тесты на ключевые алгоритмы экспорта.

---

## Фаза B (P1): геометрия и mesh fallback

### B1. Mesh fallback (сквозной)
**Задачи**
- Определить единый путь fallback: если C++ recognizer не распознал примитив → не падать сразу, а возвращать structured unsupported.
- Реализовать tessellation для unsupported shape:
  - вариант 1: OCCT tessellation в C++ recognizer (предпочтительно для единого binary);
  - вариант 2: GEOUNED/FreeCAD Python fallback (быстрее внедрить).
- Генерировать `mesh` узлы по схеме (`uri`, `encoding`, `sha256`, `n_facets`, `fallback_reason`, `tessellation`).

**Файлы**
- `recognizer/src/PrimitiveRecognizer.cpp`, `recognizer/src/SceneConverter.cpp`, `recognizer/run.py`, `recognizer/geouned_*`, схема/валидация при необходимости.

**Критерии готовности**
- Модель с простым unsupported-примитивом экспортируется в mesh без ручного вмешательства.
- В отчёте видно, какие тела стали mesh и почему.

### B2. Расширить набор распознаваемых примитивов
**Задачи (по очереди)**
1. Полные тела с inner radius уже есть — добавить сектора (`angle < 360`) для cylinder/cone/sphere/torus (требует расширения схемы/контракта версии).
2. `trd`/`trap` (box-подобные трапеции), `ellipsoid`, `orb`.
3. `polycone`/`polyhedra` (если исходная геометрия соответствует).

**Файлы**
- `recognizer/src/PrimitiveRecognizer.cpp`, `recognizer/include/recognizer/Geometry.hpp`, `generator/contracts/scene/v0.x/schema/*`, `generator/python/mcscene/*`, тесты.

**Критерии готовности**
- Для каждого нового типа: schema + example + generator support + тест.
- Обратная совместимость с `0.1`.

### B3. Улучшение PartDesign покрытия
**Задачи**
- Явно классифицировать поддерживаемые FreeCAD feature.
- Улучшить delta-extraction для fillet/chamfer/revolve/loft/sweep/pattern (аналитика где возможно, иначе fallback mesh).
- Добавить диагностику “какая feature сломала распознавание”.

**Файлы**
- `Converter.py`/`export_core/partdesign.py`, тестовые `.FCStd`/fixture-экспорты (если добавим).

**Критерии готовности**
- Таблица поддерживаемых FreeCAD feature в docs.
- Набор regression-кейсов на типовые модели.

---

## Фаза C (P2): новые конвертеры

### C1. Экспорт в GDML (приоритет №1)
**Задачи**
- Добавить генератор `scene.json -> GDML` (materials, solids, booleans, structure, setup).
- Поддержать примитивы текущей схемы + mesh (tessellated).
- CLI: `mcscene export-gdml ...` или отдельный `jinr-gdml` инструмент.
- Ориентироваться на паттерны `g4_photoinjector/tools/mesh_to_gdml.py` и dispatcher.

**Файлы**
- `generator/python/mcscene/*` или новый пакет/модуль, тесты `generator/tests/*`, docs.

**Критерии готовности**
- GDML валидируется и открывается в Geant4/ROOT workflow.
- Golden tests на примеры `01_primitive_box`, `03_boolean_wall`, mesh-case.

### C2. Headless STEP/BREP importer
**Задачи**
- CLI: вход `step/stp/brep` → нормализованный `geant4_scene.json`.
- Использовать OpenCASCADE recognizer без FreeCAD GUI.
- Опция backend: `occt` / `geouned` / `hybrid`.
- Взять UX-идеи из `cad_to_gdml.py`/`convert_geometry.py` (tool discovery, явные ошибки).

**Файлы**
- `recognizer/` (CLI), `recognizer/run.py`, docs, CI smoke.

**Критерии готовности**
- Конвертация sample STEP/BREP в CI.
- Понятный отчёт по unsupported телам.

### C3. Единый dispatcher конвертаций
**Задачи**
- Добавить `tools/convert_geometry.py`-подобный CLI для MVP: входы `fcstd/step/brep/stl/obj/gdml/scene.json`, выходы `scene.json/gdml/geant4`.
- Команда `capabilities` (что доступно в окружении).
- Команда `compare` (diff GDML/scene для регрессий).

**Файлы**
- `tools/` (новые скрипты), docs.

**Критерии готовности**
- Один входной CLI для локального запуска и CI.
- Машиночитаемый отчёт (`--json`).

### C4. (Исследование/прототип) FLUKA / MCNP экспорт
**Задачи**
- Оценить покрытие текущего IR (примитивы/boolean/materials) для FLUKA и MCNP.
- Сделать прототип для подмножества (box/cylinder/sphere + union/subtract).
- Зафиксировать ограничения маппинга в docs.

**Критерии готовности**
- RFC + prototype на 2-3 примерах.
- Таблица соответствия `scene type -> FLUKA/MCNP primitive`.

---

## Фаза D (P3): UX и эксплуатация

### D1. UX в FreeCAD
- Предпросмотр результата распознавания (сколько primitive/boolean/mesh/unsupported).
- Отдельная кнопка “Validate scene / Check geometry”.
- Понятные настройки путей (`conan/cmake/mcscene/freecad-python`) с проверкой.

### D2. Документация
- Починить mojibake/кодировку в README (историческая проблема строк).
- Добавить таблицу поддержки (FreeCAD feature → export status → recognizer status).
- Добавить troubleshooting по типовым ошибкам (AppImage, Conan profile, missing Geant4 datasets).
- Документировать связь/границы с `g4_photoinjector` и `mctool` (что переиспользуем, что не дублируем).

### D3. Релизы
- Автоматизировать проверку перед релизом (версии, changelog, tests).
- После получения DOI от Zenodo: добавить DOI в `README.md` и `CITATION.cff`.

---

## 5. Предлагаемый порядок выполнения (ближайшие 2-3 итерации)

1. **Итерация 1 (1-2 недели):** A1 частично + A2 + A3 (минимум) — рефакторинг границ, отчёт ошибок, тесты.
2. **Итерация 2 (1-2 недели):** B1 mesh fallback (hybrid через GEOUNED/OCCT tessellation) + docs.
3. **Итерация 3 (1-2 недели):** C1 GDML exporter + golden tests.
4. **Итерация 4:** C2 headless STEP/BREP + B2 расширение примитивов.

---

## 6. Метрики успеха

- % моделей/тел, экспортируемых без ручного вмешательства (до/после).
- Количество “unsupported primitive” ошибок на тестовом наборе CAD.
- Время от выбора модели до валидного `geant4_scene.json`.
- Покрытие тестами ключевых модулей (export graph, recognizer mapping, generator).
- Наличие минимум 2 выходов: **Geant4 C++** и **GDML**.

---

## 7. Риски и зависимости

- **OCCT/FreeCAD API нестабилен** между версиями → изолировать адаптеры, фиксировать версии в CI.
- **Mesh fallback** может ухудшить физическую точность/производительность Geant4 → явно помечать fallback_reason и давать отчёт.
- **FLUKA/MCNP** семантически отличаются от Geant4 CSG → начинать с ограниченного подмножества, не обещать full parity.
- **Zenodo DOI** требует ручного включения репозитория владельцем GitHub/Zenodo аккаунта.
- **Дублирование с g4_photoinjector/mctool** → фиксировать границы: MVP = IR+recognizer+generator; внешние tools переиспользовать через адаптеры/вендоринг с attribution.

---

## 8. Следующий конкретный шаг (рекомендованный)

Начать с **A1 + A2 + B1**:
- оформить structured report (`export_report.json`),
- добавить fallback-путь для unsupported тел в mesh,
- покрыть это тестами на 1-2 моделях (primitive + unsupported surface),
- добавить CLI-флаги `--dry-run/--strict/--report` по образцу `g4_photoinjector`.

Это даст максимальный практический эффект для пользователей уже в следующем релизе (`0.2.0`).
