# Руководство пользователя

Это руководство описывает, что CADGeometryConverter умеет экспортировать из FreeCAD, какие тела и логические операции распознаются, и как запускать сгенерированный проект Geant4.

## 1. Установка

1. Скопируйте папку `CADGeometryConverter` в каталог `Mod` FreeCAD (создайте папку `Mod`, если её нет).
   Открыть консоль Python в FreeCAD: **Вид -> Панели -> Консоль Python**. Затем выполните:

   ```python
   print(App.getUserAppDataDir() + "Mod")
   ```

2. Перезапустите FreeCAD и выберите верстак **CADGeometryConverter**.
3. Нажмите **Собрать recognizer** -> **Собрать** (зависимости OpenCASCADE подтягиваются через Conan).

**Пути к Conan / CMake**
- Автоматически: если `conan` и `cmake` доступны в `PATH` на момент запуска FreeCAD, диалог сборки подставит их сам.
- Вручную: откройте **Собрать recognizer**, укажите полные пути в полях `Conan` / `CMake` (или кнопка **Обзор...**). Выбранные пути сохраняются.

Как узнать пути вручную:

```bash
# Linux / macOS
which conan
which cmake
# пример:
# /home/user/.local/bin/conan
# /usr/bin/cmake
```

```powershell
# Windows (PowerShell)
where.exe conan
where.exe cmake
# пример:
# C:\Users\user\AppData\Local\Programs\Python\Python311\Scripts\conan.exe
# C:\Program Files\CMake\bin\cmake.exe
```

Если автоопределение не сработало, вставьте полный путь к исполняемому файлу в диалог (например `C:\Program Files\CMake\bin\cmake.exe`).

---

## 2. Рабочий процесс

```text
Модель FreeCAD
  -> выбрать тела/группы
  -> назначить материалы / детектор / источник / сетку (опционально)
  -> Export geometry
      -> exchange/ + geant4_scene.json (jinr-mc-scene v0.1)
  -> recognizer (OpenCASCADE / опционально GEOUNED)
      -> нормализованный geant4_scene.json
  -> mcscene generator
      -> geant4/ (проект C++17/CMake)
  -> сборка + check_geometry + scene_app
```

**Что создаёт экспорт:**
- `exchange/` — промежуточные BREP/scene-данные для recognizer.
- `geant4_scene.json` — нормализованное описание сцены (`format: jinr-mc-scene`, `format_version: 0.1`).
- `geant4/` — сгенерированный C++/CMake-проект Geant4.

Единицы в контракте сцены фиксированы: `мм`, `градусы`, `г/см3`.

---

## 3. Поддерживаемые тела

Конвертер работает с твёрдыми телами (solids), выбранными в FreeCAD. Распознаватель пытается представить каждое тело как аналитический примитив или как булево дерево аналитических примитивов. Если форму нельзя представить аналитически, она может быть экспортирована как триангулированный mesh (зависит от backend; см. §4).

### 2.1 Аналитические примитивы

| Форма (`type`) | Параметры | Примечания |
|---|---|---|
| `box` | `size: [x, y, z]` | Полные размеры в мм. Центр в локальных координатах примитива. |
| `cylinder` | `radius`, `height`, опц. `inner_radius` | Ось вдоль локальной Z, центрирован. `inner_radius > 0` — труба. |
| `cone` | `radius_bottom`, `radius_top`, `height`, опц. `inner_radius_bottom`, `inner_radius_top` | Усечённый конус вдоль локальной Z, центрирован. Нижний радиус на `-height/2`, верхний на `+height/2`. Внутренние радиусы задают полый конический объём. |
| `sphere` | `radius`, опц. `inner_radius` | Центр в локальном начале координат. `inner_radius > 0` — полая сфера (оболочка). |
| `torus` | `major_radius`, `minor_radius` | Главная ось — локальная Z. |

Распознавание геометрическое: C++ recognizer сравнивает кандидата-примитив OCCT с исходной формой (допуски по разнице объёма/площади). Положение тела в сцене хранится в `transform` (`translation` + `rotation`).

### 2.2 Что не распознаётся как аналитический примитив

- Частичные примитивы (например, сектор цилиндра/конуса/сферы/тора с углом < 360°) — не поддерживаются контрактом v0.1.
- Свободные/сплайновые поверхности и формы, не совпадающие с поддерживаемыми примитивами.
- Формы, для которых подбор примитива не проходит геометрические допуски.

---

## 4. Логические (булевы) операции

Булевы тела поддерживаются как дерево операций над примитивами/булевыми узлами.

| Операция (вход) | Операция в JSON | Смысл |
|---|---|---|
| Union / Fuse | `union` | Объединение объёмов. |
| Difference / Cut | `subtract` | `left` минус `right` (Base минус Tool). |
| Intersection / Common | `intersect` | Общая часть объёмов. |

Примечания:
- В JSON `subtract` означает `left - right` (та же семантика, что FreeCAD Part Cut: Base - Tool).
- Операндами могут быть примитивы или вложенные `boolean`-узлы.
- `Part::MultiFuse` / `Part::MultiCommon` должны раскладываться в бинарное булево дерево.
- Узел boolean может иметь `transform` для операнда в локальном контексте тела (см. схему).

---

## 5. Mesh-fallback

Схема сцены поддерживает mesh-формы:

```json
{
  "type": "mesh",
  "uri": "meshes/part.stl",
  "encoding": "stl-binary",
  "sha256": "...",
  "n_facets": 1234,
  "fallback_reason": "PRIMITIVE_FIT_FAILED"
}
```

Допустимые причины fallback:
- `SPLINE_SURFACE` — свободная/сплайновая поверхность не представима аналитически.
- `PRIMITIVE_FIT_FAILED` — подходящий поддерживаемый примитив не найден.
- `BOOLEAN_TOO_COMPLEX` — булева форма слишком сложна для безопасного разложения.
- `USER_FORCED` — mesh выбран пользователем принудительно.

Важное примечание по backend:
- **C++ OpenCASCADE recognizer** распознаёт аналитические примитивы и булевы деревья; если примитив не распознан, он возвращает ошибку (в этом пути mesh-экспорт отключён).
- **GEOUNED Python backend** используется для tessellation/fallback-сценариев (см. `recognizer/GEOUNED.md`).

---

## 6. Материалы

Материалы назначаются в FreeCAD до экспорта.

Поддерживаемые варианты:
- NIST-материал Geant4 по имени (например `G4_AIR`, `G4_WATER`, `G4_CONCRETE`).
- Пользовательский материал с `density` (`g/cm3`), `state` (`solid`/`liquid`/`gas`) и составом (`mass` или `atom` fractions, сумма = 1).
- Опциональные метаданные: имя, ID, provenance.

Правила:
- Каждое тело ссылается на ID материала.
- Для пользовательского материала нужны плотность и состав.
- Доли состава должны быть положительными и в сумме давать 1.
- Температуру газа можно передать через расширение `JINR_gas.temperature_K`.

Подробности: [GEANT4_METADATA.md](../GEANT4_METADATA.md).

---

## 7. Источник, детекторы, сетка скоринга

Это необязательные настройки сцены; они экспортируются в JSON и затем попадают в Geant4-макросы/код.

### Источник частиц
- Настраивается через диалог **Scene and source**.
- Сохраняется как команды Geant4 macro (`JINR_source_macro.commands`, обычно `/gps/...`).
- Если источник не задан, генерация возможна, но для запуска симуляции нужен macro/источник.

### Детекторы
- Назначаются через **Assign detector**.
- Величины: `energy_deposit`, `dose`, `spectrum`, `effective_dose`.
- Фильтр частиц: `all`, `gamma`, `neutron`, `e-`, `e+`, `proton`, `alpha` (или конкретное имя частицы Geant4).
- Для `spectrum` нужны настройки гистограммы (`min_MeV`, `max_MeV`, `bins`, `scale=log|linear`).
- Для `effective_dose` нужны параметры конверсии (`ICRP-116`, геометрия `AP/PA/ISO/...`).

### Сетка скоринга
- Настраивается через **Grid**.
- Сохраняется как расширение `JINR_scoring.grids`: имя, область (`center`, `size`), `step_mm [x,y,z]`, quantities/particles/spectrum.
- Сетка независима от детекторов, привязанных к телам.

Подробности: [GEANT4_METADATA.md](../GEANT4_METADATA.md), [SCORING_GRID.md](../recognizer/standard/SCORING_GRID.md).

---

## 8. Проверка и запуск

Перед расчётом:

```bash
# проверка контракта сцены (в окружении generator)
mcscene validate --strict geant4_scene.json
mcscene check geant4_scene.json --plan

# сборка сгенерированного проекта
cmake -S geant4 -B geant4/build -DCMAKE_BUILD_TYPE=Release
cmake --build geant4/build --parallel 2

# проверка геометрии (должна пройти до запуска)
./geant4/build/check_geometry

# запуск
cd geant4/build
./scene_app            # интерактивный режим
./scene_app run.mac    # batch-режим
```

Если CMake не находит Geant4, передайте `-DGeant4_DIR=/path/to/install/lib/cmake/Geant4`.

---

## 9. Ограничения и типовые проблемы

- C++ recognizer гарантированно распознаёт только поддерживаемые аналитические примитивы и булевы деревья.
- Свободные/сплайновые тела могут требовать GEOUNED tessellation-путь; иначе распознавание может завершиться ошибкой.
- Частичные примитивы (угол < 360°) не входят в контракт примитивов v0.1.
- Ошибки `check_geometry` (пересечения/некорректные размещения) нужно исправить до симуляции.
- Пересечения sibling-тел валидатор считает ошибкой.
- Таблица коэффициентов effective dose в демо-данных не предназначена для реальных физических расчётов — замените на сертифицированные коэффициенты.
- Единицы фиксированы: `mm/deg/g/cm3`.

Типовые проблемы:
- Тело не распознано — упростите геометрию до поддерживаемых примитивов/булевых операций или используйте GEOUNED-путь.
- Ошибка валидации материала — проверьте плотность, состав и сумму долей = 1.
- Ошибка boolean/геометрии — убедитесь, что тела являются корректными solids и имеют положительный объём.
- Geant4 не найден CMake — укажите `Geant4_DIR`.

---

## 10. Связанные документы

- [Project README](../README.md)
- [Recognizer README](../recognizer/README.md)
- [Generator README](../generator/README.md)
- [Материалы / детекторы / источник](../GEANT4_METADATA.md)
- [Формат сцены](../recognizer/docs/scene-format.md)
- [GEOUNED notes](../recognizer/GEOUNED.md)
- [Сетка скоринга](../recognizer/standard/SCORING_GRID.md)
- [Контракт сцены (схема + описание)](../generator/contracts/scene/v0.1/��������.md)
