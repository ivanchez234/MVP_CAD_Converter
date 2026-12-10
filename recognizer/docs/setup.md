# Установка, сборка и запуск

Все команды ниже выполняются из каталога `CADGeometryConverter/recognizer/`.
Для запуска через интерфейс FreeCAD используйте кнопки аддона; здесь описан
отдельный запуск распознавателя для уже подготовленного обменного файла.

## Зависимости

| Компонент | Для чего нужен |
|---|---|
| Компилятор C++17 и CMake 3.23+ | Сборка исполняемого файла |
| Conan 2 | OpenCASCADE 7.9.1, nlohmann_json 3.12.0 и их зависимости |
| Python 3.11+ | Обёртка запуска и совместимость со встроенным mcscene |
| Python FreeCAD: FreeCAD, Part, BOPTools, NumPy | Только для внешнего разложения GEOUNED |
| Jinja2 3.1+ | Только при вызове встроенного генератора |
| Geant4 | Сборка и расчёт полученного C++-проекта; самому распознавателю не нужен |

Conan и CMake должны находиться в PATH. Компилятор и системные заголовки
устанавливаются заранее; недостающие системные зависимости OpenCASCADE Conan
перечислит в сообщении об ошибке. Распознаватель не устанавливает их через sudo.

## Собрать

Проверьте инструменты и существующие профили:

```bash
conan --version
cmake --version
conan profile list
```

Если профиль `default` отсутствует, выполните `conan profile detect`.
Затем установите зависимости и соберите программу:

```bash
conan install . --output-folder=build -s build_type=Release -s compiler.cppstd=gnu17 --build=missing
cmake -S . -B build -DCMAKE_TOOLCHAIN_FILE=conan_toolchain.cmake -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 2
./run.sh --help
```

Готовый бинарник — `build/recognizer`. Запускайте его через `run.sh`:
динамические библиотеки находятся в кэше Conan, и для них нужно окружение
`build/conanrun.sh`. Готовую папку `build/` нельзя переносить на другой компьютер
как независимый дистрибутив.

При смене компилятора пересоздайте локальную сборку и повторите команды выше.
Удаление `build/` не затрагивает исходники и кэш зависимостей Conan.

## Распознать экспорт FreeCAD

Нужны `scene.json` и BREP по указанным в нём относительным путям:

```bash
./run.sh --input /path/to/exchange/scene.json --output /path/to/geant4_scene.json
python3 standard/validate.py --strict /path/to/geant4_scene.json
```

Обычный запуск проверяет результат валидатором; предупреждения не блокируют
запись. Отдельная команда с `--strict` позволяет проверить сцену строже.
Не указывайте один файл одновременно как входной и выходной.
Используйте явные пути: значения по умолчанию относятся к `exchange/scene.json`
и `geant4_scene.json` в корне всего аддона, а не к текущему каталогу терминала.

## Настроить GEOUNED

GEOUNED запускается автоматически, если C++ не смог получить проверенное
представление. Для официального FreeCAD AppImage:

```bash
./run.sh --input /path/to/exchange/scene.json --output /path/to/geant4_scene.json \
  --freecad-python /path/to/FreeCAD.AppImage
```

Также можно передать путь к Python, в котором доступны модули FreeCAD.
Порядок выбора: `--freecad-python`, `CADCONVERTER_FREECAD_PYTHON`, `APPIMAGE`,
затем импорт FreeCAD текущим Python. Поиска AppImage по всему диску нет.
Обычный исполняемый файл GUI FreeCAD или FreeCADCmd вместо Python не подходит.

`--no-geouned` отключает внешнее разложение. `--decomposition-timeout 300`
задаёт время работы процесса в секундах; по умолчанию — 300.

## Получить проект Geant4

```bash
./run.sh --input /path/to/exchange/scene.json --output /path/to/geant4_scene.json \
  --freecad-python /path/to/FreeCAD.AppImage --generate-dir /path/to/geant4
```

Без `--generate-dir` генератор не запускается. Значение `--mcscene mcscene`
использует соседний `generator/python/mcscene`; полный путь в `--mcscene`
позволяет вызвать другую установку. Для встроенной версии нужны Python 3.11+
и Jinja2 в окружении системного Python.

Для первого экспорта выбирайте пустую папку. При наличии `.mcscene` обёртка
добавляет `--force`; сохранением `user/` управляет генератор.
Если генератор завершился с ошибкой, уже проверенный JSON остаётся на месте.
Дальнейшие команды сборки и запуска описаны в [документации генератора](../../generator/README.md).

## Частые ошибки

| Сообщение | Что проверить |
|---|---|
| `Recognizer is not built` | Наличие `build/recognizer` и `build/conanrun.sh`; выполнить сборку |
| Не найдены библиотеки OpenCASCADE | Запускать через `run.sh`, проверить кэш Conan |
| Нужен Python FreeCAD | Передать `--freecad-python` с путём к AppImage или совместимому Python |
| `no material assigned` | Назначить материал телу; `--default-material G4_Al` задаёт явный резервный материал |
| `BREP is outside input directory` | BREP должен находиться внутри папки входного JSON |
| `Recognition error` | Проверить ID объекта и типы поверхностей; форма может быть неподдерживаемой |
| Ошибка `mcscene` | Проверить Python, Jinja2 и папку назначения; JSON уже может быть создан |

Подготовлена Windows-ветка запуска через `python run.py` и окружение Conan `.bat`.
Инструкции сборки выше проверялись на Linux; перенос на Windows требует отдельного прогона.
