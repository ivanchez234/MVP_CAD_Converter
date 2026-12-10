#!/usr/bin/env bash
# Сквозной прогон: для каждой сцены mcscene generate -> cmake -> сборка -> check_geometry
# -> scene_app batch.mac (приложение строит геометрию без окна); у сцен с детекторами ещё
# короткий расчёт (run.mac на 200 событий) и проверка detectors.csv: все строки на месте.
# Запускать из корня репозитория перед коммитом и перед встречей с руководителем:
#
#   source .venv/bin/activate
#   tools/e2e.sh                 # все сцены + проверка, что стенд ловит ошибки
#   tools/e2e.sh tests/scenes/kub.json      # только указанные
#
# Три части:
#   1. Хорошие сцены (tests/scenes, tests/fixtures/freecad): всё должно пройти.
#   2. Отладочные сцены с нарочными ошибками (tests/debug, только при запуске без
#      аргументов): генерируются с --unsafe-skip-checks, и стенд ОБЯЗАН упасть.
#      Если стенд сказал OK на сцене с перекрытием — это FAIL: стенд ничего не ловит.
#   3. Сломанная матрица (только при запуске без аргументов): tools/break_matrix.sh
#      транспонирует матрицу в копии g4scene, и на ловушке поворотов и на коробке
#      30°/45° стенд ОБЯЗАН упасть. Проекты — в build/break/, build/e2e/ не трогается.
#   4. Пример детектора (только при запуске без аргументов): в user/DetectorConstruction.hh
#      включается пример (0 -> 1 в #define MCSCENE_EXAMPLE_DETECTOR), проект собирается,
#      scene_app строит геометрию и печатает /hits/list — там должен быть детектор dose_<объём>.
#      Здесь scene_app идёт в один поток (G4RUN_MANAGER_TYPE=Serial): в многопоточном
#      режиме детекторы есть только у рабочих потоков, а /hits/list печатает главный.
#   5. Сцена в чужом проекте (только при запуске без аргументов): tools/dropin собирает
#      в одну программу две сцены и свой DetectorConstruction «физика». Если имена классов
#      пересекаются, сборка падает (поэтому классы сцены — в namespace по имени сцены).
#   6. Детекторы на расчёте с известным ответом (tests/physics, только при запуске без
#      аргументов): scene_app run.mac в один поток и в несколько, затем
#      tools/check_detectors.py сверяет detectors.csv с формулами из expect.json
#      (джеантино через шар — флюенс N·2R/V; гамма в воде — доза = энергия / масса; фильтр;
#      сетки: флюенс джеантино по ячейкам на пути, сумма энерговыделения по ячейкам = шару).
#
# user/ каждой сцены здесь создаётся заново: это проверка генератора, а не ваших правок.
#
# Geant4 подключается сам: если geant4-config не найден, берётся
# $G4_SETUP (по умолчанию $HOME/geant4/install/bin/geant4.sh).
# Результаты сборки — в build/e2e/<сцена>/ (папка build/ в git не попадает),
# лог каждой сцены — build/e2e/<сцена>.log.

set -eo pipefail
cd "$(dirname "$0")/.."

if ! command -v geant4-config >/dev/null 2>&1; then
  G4_SETUP="${G4_SETUP:-$HOME/geant4/install/bin/geant4.sh}"
  if [ ! -f "$G4_SETUP" ]; then
    echo "Geant4 не найден: нет geant4-config в PATH и нет $G4_SETUP (задайте G4_SETUP=/путь/к/geant4.sh)"
    exit 2
  fi
  # shellcheck disable=SC1090
  source "$G4_SETUP"
fi
if ! command -v mcscene >/dev/null 2>&1; then
  echo "mcscene не найден: сначала source .venv/bin/activate"
  exit 2
fi

if [ $# -gt 0 ]; then
  scenes=("$@")
  debug_scenes=()
  break_scenes=()
  detector_scenes=()
  dropin_scenes=()
  physics_scenes=()
else
  scenes=(tests/scenes/*.json tests/fixtures/freecad/*/scene.json)
  debug_scenes=(tests/debug/*.json)
  break_scenes=(tests/scenes/rotation_trap.json tests/scenes/box_rot30x_45z.json)
  detector_scenes=(tests/scenes/rotation_trap.json)   # детектор во вложенном маркере M
  dropin_scenes=(tests/scenes/rotation_trap.json tests/scenes/box_rot30x_45z.json)
  physics_scenes=(tests/physics/*/scene.json)
fi

mkdir -p build/e2e
jobs="$(nproc 2>/dev/null || echo 2)"
ok=0
failed=()

scene_name() {
  if [ "$(basename "$1")" = "scene.json" ]; then
    basename "$(dirname "$1")"
  else
    basename "$1" .json
  fi
}

# Короткий расчёт сцены с детекторами: run.mac с /run/beamOn 200 -> detectors.csv,
# в нём должна быть строка на каждый счётчик (у спектра — на бин) и events = 200.
short_run() {
  local out="$1" log="$2" events=200
  sed "s#^/run/beamOn .*#/run/beamOn $events#" "$out/build/run.mac" > "$out/build/short.mac"
  rm -f "$out/build/detectors.csv"
  if ! (cd "$out/build" && ./scene_app short.mac) >>"$log" 2>&1; then
    echo "FAIL  расчёт     (см. $log)"; return 1
  fi
  if ! python3 - "$out/report.json" "$out/build/detectors.csv" "$events" >>"$log" 2>&1 <<'PY'
import csv, json, sys
report, table, events = sys.argv[1], sys.argv[2], int(sys.argv[3])
dets = json.load(open(report, encoding="utf-8"))["detectors"]
want = [(d["name"], c, k) for d in dets for c in d["counters"]
        for k in range(d["spectrum"]["bins"] if c.startswith("spectrum_") else 1)]
rows = list(csv.DictReader(open(table, encoding="utf-8")))
problems = []
if len(rows) != len(want):
    problems.append("строк %d, ожидалось %d" % (len(rows), len(want)))
if {r["detector"] for r in rows} != {d["name"] for d in dets}:
    problems.append("детекторы %s, ожидались %s" % (sorted({r["detector"] for r in rows}),
                                                     sorted(d["name"] for d in dets)))
if any(int(r["events"]) != events for r in rows):
    problems.append("events не %d" % events)
if any(float(r["value"]) < 0 or float(r["error"]) < 0 for r in rows):
    problems.append("отрицательные значения")
print("detectors.csv: %d строк, %d событий%s" % (len(rows), events, "; " + "; ".join(problems) if problems else ""))
sys.exit(1 if problems else 0)
PY
  then
    echo "FAIL  detectors.csv (см. $log)"; return 1
  fi
}

# generate + cmake + сборка; при ошибке печатает FAIL и возвращает 1
build_scene() {
  local scene="$1" out="$2" log="$3"
  shift 3
  rm -rf -- "${out:?}/user"        # user/ — свежий, из текущего шаблона (build/ остаётся)
  if ! mcscene generate "$scene" -o "$out" --force "$@" >>"$log" 2>&1; then
    echo "FAIL  generate   (см. $log)"; return 1
  fi
  if ! cmake -S "$out" -B "$out/build" -DCMAKE_BUILD_TYPE=Release >>"$log" 2>&1; then
    echo "FAIL  cmake      (см. $log)"; return 1
  fi
  if ! cmake --build "$out/build" -j"$jobs" >>"$log" 2>&1; then
    echo "FAIL  сборка     (см. $log)"; return 1
  fi
}

for scene in "${scenes[@]}"; do
  [ -f "$scene" ] || continue
  name="$(scene_name "$scene")"
  out="build/e2e/$name"
  log="build/e2e/$name.log"
  : > "$log"
  printf '%-28s ' "$name"

  build_scene "$scene" "$out" "$log" || { failed+=("$name"); continue; }
  if ! (cd "$out/build" && ./check_geometry) >>"$log" 2>&1; then
    echo "FAIL  стенд      (см. $log)"; failed+=("$name"); continue
  fi
  if ! (cd "$out/build" && ./scene_app batch.mac) >>"$log" 2>&1; then
    echo "FAIL  scene_app  (см. $log)"; failed+=("$name"); continue
  fi
  if grep -q '"detectors"' "$out/report.json"; then
    short_run "$out" "$log" || { failed+=("$name"); continue; }
    echo "OK    детекторы: $(tail -1 "$log")"
  else
    echo "OK"
  fi
  ok=$((ok + 1))
done

if [ ${#debug_scenes[@]} -gt 0 ] && [ -f "${debug_scenes[0]}" ]; then
  echo
  echo "Сцены с нарочными ошибками (стенд должен упасть):"
  for scene in "${debug_scenes[@]}"; do
    name="debug_$(scene_name "$scene")"
    out="build/e2e/$name"
    log="build/e2e/$name.log"
    : > "$log"
    printf '%-28s ' "$name"

    build_scene "$scene" "$out" "$log" --unsafe-skip-checks || { failed+=("$name"); continue; }
    if (cd "$out/build" && ./check_geometry) >>"$log" 2>&1; then
      echo "FAIL  стенд НЕ поймал ошибку (см. $log)"; failed+=("$name"); continue
    fi
    echo "OK    стенд поймал ошибку"
    ok=$((ok + 1))
  done
fi

if [ ${#break_scenes[@]} -gt 0 ]; then
  echo
  echo "Сломанная матрица в g4scene (стенд должен упасть):"
  for scene in "${break_scenes[@]}"; do
    name="break_$(scene_name "$scene")"
    log="build/e2e/$name.log"
    printf '%-28s ' "$name"
    rc=0
    tools/break_matrix.sh "$scene" >"$log" 2>&1 || rc=$?
    case "$rc" in
      0) echo "OK    стенд поймал перепутанную матрицу"; ok=$((ok + 1)) ;;
      1) echo "FAIL  стенд НЕ поймал перепутанную матрицу (см. $log)"; failed+=("$name") ;;
      *) echo "FAIL  до стенда не дошло (см. $log)"; failed+=("$name") ;;
    esac
  done
fi

if [ ${#detector_scenes[@]} -gt 0 ]; then
  echo
  echo "Пример детектора в user/DetectorConstruction.hh (должен собраться и появиться в /hits/list):"
  for scene in "${detector_scenes[@]}"; do
    name="detector_$(scene_name "$scene")"
    out="build/e2e/$name"
    log="build/e2e/$name.log"
    : > "$log"
    printf '%-28s ' "$name"
    rm -rf -- "${out:?}"            # user/ генератор пишет один раз — нужен свежий проект
    if ! mcscene generate "$scene" -o "$out" >>"$log" 2>&1; then
      echo "FAIL  generate   (см. $log)"; failed+=("$name"); continue
    fi
    user_dc="$out/user/DetectorConstruction.hh"
    sed -i 's/^#define MCSCENE_EXAMPLE_DETECTOR 0$/#define MCSCENE_EXAMPLE_DETECTOR 1/' "$user_dc"
    if ! grep -q '^#define MCSCENE_EXAMPLE_DETECTOR 1$' "$user_dc"; then
      echo "FAIL  пример не включился (нет строки #define MCSCENE_EXAMPLE_DETECTOR 0 в $user_dc)"
      failed+=("$name"); continue
    fi
    if ! cmake -S "$out" -B "$out/build" -DCMAKE_BUILD_TYPE=Release >>"$log" 2>&1 \
       || ! cmake --build "$out/build" -j"$jobs" >>"$log" 2>&1; then
      echo "FAIL  сборка с примером (см. $log)"; failed+=("$name"); continue
    fi
    printf '/run/initialize\n/hits/list\n' > "$out/build/detector.mac"
    if ! (cd "$out/build" && G4RUN_MANAGER_TYPE=Serial ./scene_app detector.mac) >"$out/build/detector.out" 2>&1; then
      cat "$out/build/detector.out" >>"$log"
      echo "FAIL  scene_app  (см. $log)"; failed+=("$name"); continue
    fi
    cat "$out/build/detector.out" >>"$log"
    detector="$(grep -o 'MultiFunctionalDetector("[^"]*")' "$user_dc" | head -1 | cut -d'"' -f2)"
    if [ -z "$detector" ] || ! grep -q "$detector" "$out/build/detector.out"; then
      echo "FAIL  детектора «$detector» нет в /hits/list (см. $log)"; failed+=("$name"); continue
    fi
    echo "OK    $detector собран и зарегистрирован"
    ok=$((ok + 1))
  done
fi

if [ ${#dropin_scenes[@]} -eq 2 ]; then
  echo
  echo "Сцена в чужом проекте (две сцены и свой DetectorConstruction в одной программе):"
  name="dropin"
  out="build/e2e/dropin"
  log="build/e2e/dropin.log"
  : > "$log"
  printf '%-28s ' "$name"
  rm -rf -- "${out:?}"
  ns=()
  tops=()
  gen_ok=1
  for i in 0 1; do
    if ! mcscene generate "${dropin_scenes[$i]}" -o "$out/scene$i" >>"$log" 2>&1; then gen_ok=0; break; fi
    ns+=("$(sed -n 's/^namespace \([A-Za-z0-9_]*\) {$/\1/p' "$out/scene$i/generated/GeneratedDetectorConstruction.hh" | head -1)")
    # тела, которые лежат прямо в мире: их имена программа должна напечатать
    tops+=("$(python3 -c 'import json,sys; print(",".join(b["volume"] for b in json.load(open(sys.argv[1]))["bodies"] if b["mother"] == "world"))' "$out/scene$i/report.json")")
  done
  if [ "$gen_ok" != 1 ] || [ -z "${ns[0]}" ] || [ -z "${ns[1]}" ]; then
    echo "FAIL  generate или нет namespace (см. $log)"; failed+=("$name")
  elif ! cmake -S tools/dropin -B "$out/build" -DCMAKE_BUILD_TYPE=Release \
         -DSCENE_A="$PWD/$out/scene0" -DSCENE_B="$PWD/$out/scene1" \
         -DNS_A="${ns[0]}" -DNS_B="${ns[1]}" >>"$log" 2>&1 \
       || ! cmake --build "$out/build" -j"$jobs" >>"$log" 2>&1; then
    echo "FAIL  сборка tools/dropin (см. $log; multiple definition / redefinition — пересеклись имена)"
    failed+=("$name")
  elif ! (cd "$out/build" && ./dropin) >"$out/build/dropin.out" 2>&1; then
    cat "$out/build/dropin.out" >>"$log"
    echo "FAIL  dropin упал (см. $log)"; failed+=("$name")
  elif ! grep -qx "dropin: сцена A: ${tops[0]}" "$out/build/dropin.out" \
       || ! grep -qx "dropin: сцена B: ${tops[1]}" "$out/build/dropin.out"; then
    cat "$out/build/dropin.out" >>"$log"
    echo "FAIL  построилась не та геометрия (см. $log)"; failed+=("$name")
  else
    cat "$out/build/dropin.out" >>"$log"
    echo "OK    ${ns[0]} + ${ns[1]} + свой DetectorConstruction"
    ok=$((ok + 1))
  fi
fi

if [ ${#physics_scenes[@]} -gt 0 ] && [ -f "${physics_scenes[0]}" ]; then
  echo
  echo "Детекторы на расчёте с известным ответом (tests/physics; в один поток и в несколько):"
  for scene in "${physics_scenes[@]}"; do
    name="physics_$(scene_name "$scene")"
    out="build/e2e/$name"
    log="build/e2e/$name.log"
    : > "$log"
    printf '%-28s ' "$name"
    build_scene "$scene" "$out" "$log" || { failed+=("$name"); continue; }
    result=""
    for mode in Serial Default; do
      # Default — как у пользователя: переменной нет (значение «Default» Geant4 не принимает)
      if [ "$mode" = Serial ]; then run_env=(env G4RUN_MANAGER_TYPE=Serial); else run_env=(env -u G4RUN_MANAGER_TYPE); fi
      # только свежие результаты: detectors.csv, сетки, эффективная доза (таблицу коэффициентов не трогать)
      find "$out/build" -maxdepth 1 -name '*.csv' ! -name conversion_coefficients.csv -delete
      rm -f "$out/build/run.json"
      echo "== scene_app run.mac, режим $mode" >>"$log"
      if ! (cd "$out/build" && "${run_env[@]}" ./scene_app run.mac) >>"$log" 2>&1; then
        result="FAIL  расчёт ($mode, см. $log)"; break
      fi
      echo "== tools/check_detectors.py ($mode)" >>"$log"
      if ! tools/check_detectors.py "$scene" "$out/build/detectors.csv" >"$out/build/check_$mode.txt" 2>&1; then
        cat "$out/build/check_$mode.txt" >>"$log"
        result="FAIL  проверки ($mode): $(grep -m1 '^FAIL' "$out/build/check_$mode.txt")"; break
      fi
      cat "$out/build/check_$mode.txt" >>"$log"
    done
    if [ -n "$result" ]; then
      echo "$result"; failed+=("$name"); continue
    fi
    echo "OK    $(grep -c '^OK' "$out/build/check_Default.txt") проверок, оба режима"
    ok=$((ok + 1))
  done
fi

echo
echo "итог: OK ${ok}, FAIL ${#failed[@]}"
[ ${#failed[@]} -eq 0 ]
