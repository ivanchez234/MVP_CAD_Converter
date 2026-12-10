# recognizer — входной модуль FreeCAD → Geant4

Распознаватель получает BREP и описание построений от экспортёра FreeCAD,
определяет примитивы и булевы операции и записывает проверенную сцену
**`jinr-mc-scene 0.1`**. Материалы, вложенность, источник и настройки детекторов
передаются выходному модулю [mcscene](../generator/README.md).

```text
Экспорт FreeCAD → scene.json + BREP → recognizer → geant4_scene.json → mcscene
```

**Основная платформа — Linux.** Для C++ нужны Conan 2, CMake 3.23+ и компилятор
C++17. GEOUNED дополнительно использует Python FreeCAD с Part, BOPTools и NumPy.
Для встроенного генератора нужен системный Python 3.11+ с Jinja2.

## Собрать распознаватель

Команды выполняются из папки `CADGeometryConverter/recognizer/`:

```bash
# Только если профиль default ещё не создан:
conan profile detect

conan install . --output-folder=build -s build_type=Release -s compiler.cppstd=gnu17 --build=missing
cmake -S . -B build -DCMAKE_TOOLCHAIN_FILE=conan_toolchain.cmake -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 2
```

OpenCASCADE 7.9.1 и nlohmann_json 3.12.0 загружаются через Conan.
В установленном аддоне те же действия выполняет кнопка **Собрать распознаватель**.

## Получить JSON

```bash
./run.sh --input /path/to/exchange/scene.json --output /path/to/geant4_scene.json
```

Для сложного BREP без истории при необходимости укажите FreeCAD AppImage:

```bash
./run.sh --input /path/to/exchange/scene.json --output /path/to/geant4_scene.json \
  --freecad-python /path/to/FreeCAD.AppImage
```

`run.sh` запускает системный Python, `run.py` подключает окружение Conan,
выполняет распознавание и проверяет результат через `standard/validate.py`.
Итоговый файл обновляется только после успешной проверки.

## Передать результат генератору

Добавьте `--generate-dir /path/to/geant4`, чтобы после JSON получить проект C++/CMake.
По умолчанию используется соседний каталог `generator/`.
Повторная генерация проекта с маркером `.mcscene` сохраняет каталог `user/`.
Распознаватель не собирает и не запускает расчёт Geant4.

## Что находится в модуле

| Каталог или файл | Назначение |
|---|---|
| `include/recognizer/`, `src/`, `main.cpp` | C++-классы чтения, геометрии, распознавания и преобразования |
| `run.py`, `run.sh` | Запуск C++, проверка JSON и вызов генератора |
| `geouned_backend.py`, `geouned_worker.py` | Разложение BREP в отдельном процессе FreeCAD |
| `standard/` | Схема JSON, валидатор и описание сетки |
| `third_party/GEOUNED/` | Используемые модули GEOUNED и их лицензия |
| `docs/` | Сборка, формат обмена, устройство и ограничения |

**Границы версии.** Поддерживаются примитивы и булевы представления аналитической
геометрии. Произвольные сплайны могут не поддерживаться; меши не создаются.
Проверка CAD-эквивалентности не заменяет проверку построенной модели в Geant4.

## Документация

- [Установка, запуск и устранение ошибок](docs/setup.md)
- [Входной формат и результат](docs/scene-format.md)
- [Устройство модуля и классы](docs/architecture.md)
- [Алгоритм распознавания и GEOUNED](docs/geouned.md)
- [Проверка перед публикацией и ограничения](docs/verification.md)
- [Сетка и эффективная доза](standard/SCORING_GRID.md)

GEOUNED включён с [лицензией EUPL-1.2](third_party/GEOUNED/LICENSE.txt)
и [описанием происхождения исходников](third_party/GEOUNED/UPSTREAM.md).
