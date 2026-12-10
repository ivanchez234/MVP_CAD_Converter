#include "g4scene/MeshCommands.hh"

#include <sstream>

#include "G4ScoringManager.hh"
#include "G4String.hh"
#include "G4UIcommand.hh"
#include "G4UIdirectory.hh"
#include "G4UImessenger.hh"
#include "G4UIparameter.hh"
#include "G4VScoringMesh.hh"
#include "G4ios.hh"

#include "g4scene/Scoring.hh"

namespace g4scene {

namespace {

class MeshCommands : public G4UImessenger {
 public:
  MeshCommands() {
    fDir = new G4UIdirectory("/mcscene/");
    fDir->SetGuidance("Команды mcscene");
    fScoreDir = new G4UIdirectory("/mcscene/score/");
    fScoreDir->SetGuidance("Свои величины для встроенных сеток (/score/...)");
    fEffectiveDose = new G4UIcommand("/mcscene/score/effectiveDose", this);
    fEffectiveDose->SetGuidance("Эффективная доза в ячейках текущей сетки, пЗв за прогон:");
    fEffectiveDose->SetGuidance("флюенс × коэффициент ICRP-116 (conversion_coefficients.csv).");
    auto* name = new G4UIparameter("name", 's', false);
    fEffectiveDose->SetParameter(name);
    auto* geometry = new G4UIparameter("geometry", 's', true);
    geometry->SetDefaultValue("WORST");
    geometry->SetParameterCandidates("AP PA LLAT RLAT ROT ISO WORST");
    fEffectiveDose->SetParameter(geometry);
  }

  ~MeshCommands() override {
    delete fEffectiveDose;
    delete fScoreDir;
    delete fDir;
  }

  void SetNewValue(G4UIcommand* command, G4String value) override {
    if (command != fEffectiveDose) return;
    std::istringstream in(value);
    G4String name, geometry;
    in >> name >> geometry;
    G4VScoringMesh* mesh = G4ScoringManager::GetScoringManager()->GetCurrentMesh();
    if (mesh == nullptr) {
      G4cerr << "/mcscene/score/effectiveDose: нет открытой сетки — сначала /score/create/boxMesh" << G4endl;
      return;
    }
    if (mesh->FindPrimitiveScorer(name)) {
      G4cerr << "/mcscene/score/effectiveDose: величина " << name << " в этой сетке уже есть" << G4endl;
      return;
    }
    mesh->SetPrimitiveScorer(new PSEffectiveDose(name, ParseGeometry(geometry), true));
  }

 private:
  G4UIdirectory* fDir = nullptr;
  G4UIdirectory* fScoreDir = nullptr;
  G4UIcommand* fEffectiveDose = nullptr;
};

}  // namespace

void EnableMeshCommands() {
  static G4ThreadLocal MeshCommands* commands = nullptr;  // свои команды в каждом потоке
  if (commands == nullptr) commands = new MeshCommands;
}

}  // namespace g4scene
