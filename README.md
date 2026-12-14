# CADGeometryConverter

**Из модели FreeCAD — в готовый проект Geant4.**  
**From a FreeCAD model to a ready-to-build Geant4 project.**

[Русский](#русский) · [English](#english) · [Docs](#documentation--документация) · [License](#license--лицензия)

---

## Русский

CADGeometryConverter — аддон FreeCAD, который переносит геометрию, материалы,
источник частиц и настройки детекторов в самостоятельный проект C++/CMake для
Geant4.

```text
FreeCAD → BREP → OpenCASCADE / GEOUNED → JSON → mcscene → Geant4
```

### Возможности

- Экспорт выделенных тел/групп из FreeCAD в проверенный JSON-сцену `jinr-mc-scene`.
- Распознавание примитивов и булевых операций (OpenCASCADE C++ recognizer, опционально GEOUNED).
- Генерация Geant4-проекта (`mcscene`): геометрия, материалы, детекторы, scoring-сетки, макросы источника.
- Пользовательские материалы и NIST-материалы.
- Проверка геометрии (`check_geometry`) перед запуском расчёта.

### Требования

- Linux (основная платформа; Windows требует отдельной проверки).
- FreeCAD с Python.
- Python 3.11+ с `Jinja2` (для генератора).
- Conan 2, CMake 3.23+, компилятор C++17 (для сборки распознавателя).
- Geant4 с данными и визуализацией (для сборки/запуска сгенерированного проекта).

### Установка аддона

1. Скопируйте папку `CADGeometryConverter` в каталог `Mod` FreeCAD (создайте папку `Mod`, если её нет).
   Открыть консоль Python в FreeCAD: **Вид -> Панели -> Консоль Python**. Затем выполните:

   ```python
   print(App.getUserAppDataDir() + "Mod")
   ```

2. Перезапустите FreeCAD и выберите верстак **CADGeometryConverter**.
3. Нажмите **Собрать распознаватель** → **Собрать** (OpenCASCADE и зависимости подтянутся через Conan).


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

   Если автоопределение не сработало, вставьте полный путь к исполняемому файлу в диалог, например `C:\Program Files\CMake\bin\cmake.exe` и `C:\Users\user\AppData\Local\Programs\Python\Python311\Scripts\conan.exe`.
### Экспорт модели

1. Откройте модель и выделите тела или группы.
2. Назначьте материалы (**Материал Geant4…** / **Создать материал…**).
3. При необходимости настройте сцену/источник (**Сцена и источник…**), детекторы (**Назначить детектор…**) и сетку (**Сетка…**).
4. Нажмите **Экспортировать геометрию** и выберите папку.

В папке экспорта появятся `exchange/`, `geant4_scene.json` и готовый проект `geant4/`.

### Сборка и запуск Geant4-проекта

```bash
source /path/to/geant4/install/bin/geant4.sh
cd /path/to/export

cmake -S geant4 -B geant4/build -DCMAKE_BUILD_TYPE=Release
cmake --build geant4/build --parallel 2
./geant4/build/check_geometry

cd geant4/build
./scene_app            # интерактивно
./scene_app run.mac    # пакетный режим
```

> Если CMake не находит Geant4, добавьте `-DGeant4_DIR=/path/to/install/lib/cmake/Geant4`.

### Ограничения

- Поддерживаются аналитические примитивы и булевы операции; произвольные сплайны/меши могут не поддерживаться.
- Перед расчётом устраните ошибки `check_geometry`.
- Таблица коэффициентов эффективной дозы содержит демонстрационные значения — замените для физических расчётов.

---

## English

CADGeometryConverter is a FreeCAD workbench that exports geometry, materials,
particle source settings, and detector configuration into a standalone
C++/CMake Geant4 project.

```text
FreeCAD → BREP → OpenCASCADE / GEOUNED → JSON → mcscene → Geant4
```

### Features

- Export selected FreeCAD bodies/groups into a validated `jinr-mc-scene` JSON.
- Recognize primitives and boolean operations (OpenCASCADE C++ recognizer, optional GEOUNED fallback).
- Generate a ready-to-build Geant4 project (`mcscene`): geometry, materials, detectors, scoring grids, source macros.
- Custom materials and NIST material catalog.
- Geometry sanity check (`check_geometry`) before the simulation run.

### Requirements

- Linux (primary platform; Windows needs separate verification).
- FreeCAD with Python.
- Python 3.11+ with `Jinja2` (generator).
- Conan 2, CMake 3.23+, C++17 compiler (recognizer build).
- Geant4 with datasets and visualization (to build/run the generated project).

### Install the add-on

1. Copy the `CADGeometryConverter` folder into the FreeCAD `Mod` directory (create the `Mod` folder if it does not exist).
   You can find it from the FreeCAD Python console (open it in FreeCAD: **View -> Panels -> Python console**):

   ```python
   print(App.getUserAppDataDir() + "Mod")
   ```

2. Restart FreeCAD and select the **CADGeometryConverter** workbench.
3. Click **Build recognizer** → **Build** (OpenCASCADE dependencies are fetched via Conan).

   **Conan / CMake paths**
   - Auto-detect: if `conan` and `cmake` are available in your `PATH` when FreeCAD starts, the Build dialog pre-fills them automatically.
   - Manual: open **Build recognizer**, paste full paths into the `Conan` / `CMake` fields (or use **Browse...**). The selected paths are saved for the next run.

   How to find paths manually:

   ```bash
   # Linux / macOS
   which conan
   which cmake
   # example:
   # /home/user/.local/bin/conan
   # /usr/bin/cmake
   ```

   ```powershell
   # Windows (PowerShell)
   where.exe conan
   where.exe cmake
   # example:
   # C:\Users\user\AppData\Local\Programs\Python\Python311\Scripts\conan.exe
   # C:\Program Files\CMake\bin\cmake.exe
   ```

   If auto-detect does not work, paste the full executable path into the dialog, e.g. `C:\Program Files\CMake\bin\cmake.exe` and `C:\Users\user\AppData\Local\Programs\Python\Python311\Scripts\conan.exe`.

### Export a model

1. Open a model and select bodies or groups.
2. Assign materials (**Geant4 material…** / **Create material…**).
3. Optionally configure scene/source (**Scene and source…**), detectors (**Assign detector…**), and grid (**Grid…**).
4. Click **Export geometry** and choose an output folder.

The export folder will contain `exchange/`, `geant4_scene.json`, and a ready `geant4/` project.

### Build and run the Geant4 project

```bash
source /path/to/geant4/install/bin/geant4.sh
cd /path/to/export

cmake -S geant4 -B geant4/build -DCMAKE_BUILD_TYPE=Release
cmake --build geant4/build --parallel 2
./geant4/build/check_geometry

cd geant4/build
./scene_app            # interactive
./scene_app run.mac    # batch mode
```

> If CMake cannot find Geant4, pass `-DGeant4_DIR=/path/to/install/lib/cmake/Geant4`.

### Limitations

- Analytic primitives and boolean operations are supported; arbitrary splines/meshes may not be supported.
- Resolve `check_geometry` errors before simulation.
- The bundled effective-dose coefficient table contains demo values and must be replaced for real physics calculations.

---

## Documentation / Документация

- [User guide (EN)](docs/USER_GUIDE_EN.md)
- [Руководство пользователя (RU)](docs/USER_GUIDE_RU.md)
- [Generator / Генератор](generator/README.md)
- [Recognizer / Распознаватель](recognizer/README.md)
- [Materials & detectors / Материалы и детекторы](GEANT4_METADATA.md)
- [GEOUNED notes](recognizer/GEOUNED.md)
- [Scoring grid / Сетка](recognizer/standard/SCORING_GRID.md)
- [Contributing / Как внести вклад](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Citation](CITATION.cff)
- [Changelog](CHANGELOG.md)
- [Authors / Авторы](AUTHORS.md)

## Tests / Тесты

Generator tests (Python):

```bash
cd generator
python -m pip install -e ".[dev]"
python -m pytest -q
```

Repository smoke tests (from repo root, no FreeCAD/Geant4 required):

```bash
python -m pytest -q tests
```

## License / Лицензия

This project's own code is distributed under the [MIT License](LICENSE).
Vendored third-party components keep their original licenses (notably
`recognizer/third_party/GEOUNED/` under EUPL-1.2).

Собственный код проекта распространяется по [лицензии MIT](LICENSE).
Сторонние компоненты сохраняют свои лицензии (в частности
`recognizer/third_party/GEOUNED/` — EUPL-1.2).
