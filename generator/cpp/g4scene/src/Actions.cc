#include "g4scene/Actions.hh"

#include "G4GeneralParticleSource.hh"

#include "g4scene/MeshCommands.hh"

namespace g4scene {

GpsPrimaryGenerator::GpsPrimaryGenerator() : fGps(new G4GeneralParticleSource) {}

GpsPrimaryGenerator::~GpsPrimaryGenerator() { delete fGps; }

void GpsPrimaryGenerator::GeneratePrimaries(G4Event* event) { fGps->GeneratePrimaryVertex(event); }

SceneActions::SceneActions(const ScoringTable& table, const G4String& fileName)
    : fTable(table), fFileName(fileName) {}

void SceneActions::BuildForMaster() const {
  EnableMeshCommands();
  SetUserAction(new ScoringRunAction(fTable, fFileName));
}

void SceneActions::Build() const {
  EnableMeshCommands();  // команды сеток повторяются в каждом рабочем потоке — и наша тоже
  SetUserAction(new GpsPrimaryGenerator);
  SetUserAction(new ScoringRunAction(fTable, fFileName));
}

}  // namespace g4scene
