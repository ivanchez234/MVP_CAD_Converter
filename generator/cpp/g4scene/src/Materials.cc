#include "g4scene/Materials.hh"

#include <cmath>
#include <utility>
#include <vector>

#include "G4Element.hh"
#include "G4Exception.hh"
#include "G4Material.hh"
#include "G4NistManager.hh"
#include "G4SystemOfUnits.hh"

namespace g4scene {

G4Material* Nist(const G4String& name) {
  G4Material* m = G4NistManager::Instance()->FindOrBuildMaterial(name);
  if (m == nullptr) {
    G4ExceptionDescription ed;
    ed << "материала '" << name << "' нет в базе NIST Geant4 "
       << "(список имён: /material/nist/listMaterials all)";
    G4Exception("g4scene::Nist", "g4scene003", FatalException, ed);
  }
  return m;
}

G4Material* Custom(const G4String& name, G4double density, G4State state, Basis basis,
                   std::initializer_list<Component> components, G4double temperature) {
  if (G4Material* old = G4Material::GetMaterial(name, false)) {
    if (std::abs(old->GetDensity() - density) > 1e-9 * density) {
      G4ExceptionDescription ed;
      ed << "материал '" << name << "' уже построен с плотностью "
         << old->GetDensity() / (g / cm3) << " г/см3, а сейчас задана "
         << density / (g / cm3) << " г/см3 (две сцены в одной программе?)";
      G4Exception("g4scene::Custom", "g4scene005", FatalException, ed);
    }
    if (std::abs(old->GetTemperature() - temperature) > 1e-9 * temperature) {
      G4ExceptionDescription ed;
      ed << "материал '" << name << "' уже построен с температурой "
         << old->GetTemperature() / kelvin << " К, а сейчас задана "
         << temperature / kelvin << " К (две сцены в одной программе?)";
      G4Exception("g4scene::Custom", "g4scene007", FatalException, ed);
    }
    return old;
  }

  // элемент и его вес: доля по массе или (доля по атомам) * (атомная масса)
  std::vector<std::pair<G4Element*, G4double>> parts;
  G4double sum = 0.;
  G4NistManager* nist = G4NistManager::Instance();
  for (const Component& c : components) {
    G4Element* el = nist->FindOrBuildElement(c.element);
    if (el == nullptr) {
      G4ExceptionDescription ed;
      ed << "материал '" << name << "': элемента '" << c.element << "' нет в базе Geant4";
      G4Exception("g4scene::Custom", "g4scene004", FatalException, ed);
      return nullptr;
    }
    const G4double w = basis == kAtomFractions ? c.fraction * el->GetA() : c.fraction;
    parts.emplace_back(el, w);
    sum += w;
  }
  if (parts.empty() || sum <= 0.) {
    G4ExceptionDescription ed;
    ed << "материал '" << name << "': пустой состав";
    G4Exception("g4scene::Custom", "g4scene006", FatalException, ed);
    return nullptr;
  }

  auto* m = new G4Material(name, density, static_cast<G4int>(parts.size()), state, temperature);
  for (const auto& [el, w] : parts) m->AddElement(el, w / sum);  // массовые доли, сумма 1
  return m;
}

}  // namespace g4scene
