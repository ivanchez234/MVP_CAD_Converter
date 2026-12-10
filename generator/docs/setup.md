# Установка, сборка и проверка

## Установить генератор

Команды выполняются из папки `CADGeometryConverter/generator/`. Нужен Python 3.11+ с модулем venv. Пакет читает контракт и исходники C++ из каталогов рядом с `python/`, поэтому установите его в редактируемом режиме и сохраните дерево проекта.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
mcscene --version
mcscene targets
```

Цель в выводе — `geant4`. Для установки только генератора достаточно `python -m pip install -e .`. Зависимость времени выполнения — Jinja2. Набор `dev` добавляет pytest и jsonschema. Если на машине несколько окружений, `command -v mcscene` должен указывать на выбранное.

## Из JSON в C++

```bash
scene=tests/fixtures/freecad/01_kub/scene.json
mcscene validate --strict "$scene"
mcscene check "$scene" --plan
mcscene generate "$scene" -o out/cube
```

Для параллелепипеда возьмите `tests/fixtures/freecad/02_box_20x40x70/scene.json` и каталог `out/box`. При осознанной повторной генерации в собственный каталог добавьте `--force`. Генератор узнаёт такой каталог по файлу `.mcscene`. Свои дополнения к геометрии храните в `user/DetectorConstruction.hh`, поскольку файлы в `generated/` и макросы в `app/` обновляются из шаблонов.

## Запустить Geant4

Требуются компилятор C++17, CMake 3.16+ и установка Geant4 с поддержкой интерфейса и визуализации. В проекте зафиксированы прежние прогоны с Geant4 11.4.2. Подключите окружение вашей установки. Например, если Geant4 установлен в `~/geant4/install`:

```bash
source ~/geant4/install/bin/geant4.sh
cmake -S out/cube -B out/cube/build
cmake --build out/cube/build --parallel 2
(cd out/cube/build && ./check_geometry)
(cd out/cube/build && ./scene_app batch.mac)
```

Для интерактивного просмотра выполните `(cd out/cube/build && ./scene_app)` в графическом сеансе. CMake копирует туда макросы из `app/`. Если CMake не находит Geant4, укажите при конфигурации `-DGeant4_DIR=/путь/к/каталогу`, где лежит `Geant4Config.cmake`.

## Проверить изменения

| Команда из корня | Что проверяет |
|---|---|
| `python -m pytest -q` | Контракт и схему, модель Python, построение плана и совпадение результата с эталонными файлами. Работает без Geant4. |
| `python -m pytest -q tests/golden` | Только сравнение сгенерированных файлов с эталонами. |
| `tools/e2e.sh tests/scenes/boolean_wall.json` | Генерация, сборка и проверка одной геометрии в установленном Geant4. |
| `tools/e2e.sh` | Полный сквозной прогон, включая намеренное перекрытие, неверную матрицу, сборку двух сцен в одной программе, регистрацию детекторов и расчёты с известным ответом в однопоточном и многопоточном режимах. |

Скрипт пишет журналы в `build/e2e/`. Если `geant4-config` отсутствует в PATH, укажите расположение скрипта окружения переменной `G4_SETUP`. Справочник по [смыслу геометрических проверок](notes.md).

Отдельно можно собрать тест библиотеки C++:

```bash
cmake -S cpp/g4scene -B build/g4scene
cmake --build build/g4scene --parallel 2
(cd build/g4scene && ctest --output-on-failure)
```
