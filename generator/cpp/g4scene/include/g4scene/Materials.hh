// Материалы.
//
// Nist   — материал из базы NIST Geant4 (G4_AIR, G4_Fe, G4_CONCRETE, ...);
// Custom — свой материал: плотность и состав по элементам (доли по массе или по
//          числу атомов), как в поле composition файла scene.json.
#pragma once

#include <initializer_list>

#include "G4Material.hh"
#include "G4String.hh"

namespace g4scene {

// G4NistManager::FindOrBuildMaterial(name); если такого имени нет — G4Exception.
G4Material* Nist(const G4String& name);

// Как заданы доли в составе.
enum Basis {
  kMassFractions,  // доли по массе
  kAtomFractions   // доли по числу атомов (как в химической формуле: CH2 -> C 1/3, H 2/3)
};

// Одна строка состава: символ элемента (Fe, H, ...) и его доля.
struct Component {
  const char* element;
  G4double fraction;
};

// Свой материал. density — с единицами Geant4 (например, 2.3*g/cm3).
// Атомные доли переводятся в массовые по атомным массам элементов Geant4:
// w_i = x_i * A_i / sum(x_j * A_j). Доли нормируются, так что их сумма ровно 1
// (в scene.json допускается расхождение до 1e-3).
// temperature — с единицами Geant4 (373.15*kelvin), по умолчанию комнатная, как в Geant4
// (NTP_Temperature, 293.15 К); давление — по умолчанию Geant4. Плотность от температуры
// не пересчитывается: берётся та, что задана. Температуру использует физика нейтронов
// (сечения _HP с учётом теплового движения ядер).
// Если материал с таким именем уже построен (вторая сцена в той же программе),
// возвращается он; если у него другая плотность или температура — G4Exception.
// Неизвестный символ элемента — G4Exception.
G4Material* Custom(const G4String& name, G4double density, G4State state, Basis basis,
                   std::initializer_list<Component> components, G4double temperature = NTP_Temperature);

}  // namespace g4scene
