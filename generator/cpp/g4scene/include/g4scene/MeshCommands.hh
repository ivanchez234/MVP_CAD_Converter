// Своя величина для встроенных сеток Geant4: эффективная доза в каждой ячейке.
//
//   /mcscene/score/effectiveDose <имя> [AP|PA|LLAT|RLAT|ROT|ISO|WORST]
//
// Работает как встроенные /score/quantity/…: подключает счётчик PSEffectiveDose к текущей
// сетке (после /score/create/boxMesh, до /score/close); фильтры /score/filter/… — к нему же.
// Команды встроенных сеток выполняются в каждом рабочем потоке — эта тоже, поэтому
// EnableMeshCommands() вызывается и для главного потока, и для каждого рабочего (SceneActions).
#pragma once

namespace g4scene {

void EnableMeshCommands();

}  // namespace g4scene
