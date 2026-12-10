# CADGeometryConverter

**Из модели FreeCAD — в проект Geant4.**

Аддон переносит геометрию, материалы, источник частиц и настройки детекторов
в самостоятельный проект C++/CMake.

```text
FreeCAD → BREP → OpenCASCADE / GEOUNED → JSON → mcscene → Geant4
```

## Что потребуется

**Linux · FreeCAD · Python 3.11+ с Jinja2 · Conan 2 · CMake 3.23+ · компилятор C++17**

Для сборки и запуска результата нужен **Geant4 с наборами данных и визуализацией**.
Для GEOUNED — Python FreeCAD с Part, BOPTools и NumPy, например из официального AppImage.

## 1. Установить аддон

1. Поместите папку `CADGeometryConverter` в пользовательский каталог `Mod` FreeCAD.
   Его путь можно узнать в консоли Python FreeCAD:

   ```python
   print(App.getUserAppDataDir() + "Mod")
   ```

2. Перезапустите FreeCAD и выберите верстак **CADGeometryConverter**.
3. Нажмите **Собрать распознаватель** → **Собрать**. Дождитесь завершения.
   OpenCASCADE и остальные C++-зависимости загрузятся через Conan.

## 2. Экспортировать модель

1. Откройте модель и выделите тела или группы с телами.
2. Нажмите **Материал Geant4…** и назначьте материалы.
3. При необходимости настройте:

   | Кнопка | Назначение |
   |---|---|
   | **Создать материал…** | Собственный состав, плотность и температура газа |
   | **Сцена и источник…** | Материал мира и команды источника Geant4 |
   | **Назначить детектор…** | Чувствительный объём и измеряемые величины |
   | **Сетка…** | Пространственная сетка счёта |

4. Нажмите **Экспортировать геометрию**, выберите папку и дождитесь завершения.

В папке результата появятся `exchange/` с BREP, `geant4_scene.json`
и **`geant4/` с готовыми исходниками**. Сохраните документ FCStd, чтобы сохранить настройки.

## 3. Собрать и запустить

Подставьте пути к своей установке Geant4 и папке экспорта:

```bash
source /path/to/geant4/install/bin/geant4.sh
cd /path/to/export

cmake -S geant4 -B geant4/build -DCMAKE_BUILD_TYPE=Release
cmake --build geant4/build --parallel 2
./geant4/build/check_geometry

cd geant4/build
./scene_app
```

**Расчёт без окна:** `./scene_app run.mac` из папки сборки.
Источник и число событий задаются в `run.mac`. Ручные изменения проекта
размещайте в `user/` — эта папка сохраняется при повторном экспорте.

> Если CMake не находит Geant4, добавьте при конфигурации
> `-DGeant4_DIR=/path/to/install/lib/cmake/Geant4`.

## Ограничения

- Поддерживаются примитивы и булевы операции. GEOUNED помогает разбирать BREP без истории построения; произвольные сплайны могут не поддерживаться. Меши не создаются.
- Перед расчётом необходимо устранить ошибки `check_geometry`.
- Таблица коэффициентов **эффективной дозы содержит тестовые значения** и требует замены для физических расчётов.
- Основная платформа — Linux; Windows требует отдельной проверки.

## Документация

[Материалы и детекторы](GEANT4_METADATA.md) ·
[Распознаватель](recognizer/README.md) ·
[GEOUNED](recognizer/GEOUNED.md) ·
[Сетка](recognizer/standard/SCORING_GRID.md) ·
[Генератор](generator/README.md)

Происхождение компонентов: [mcscene](generator/UPSTREAM.txt),
[GEOUNED](recognizer/third_party/GEOUNED/UPSTREAM.md).
GEOUNED распространяется по [лицензии EUPL-1.2](recognizer/third_party/GEOUNED/LICENSE.txt).
