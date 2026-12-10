// Действия запуска для scene_app: источник частиц и накопление результатов детекторов.
//
//   GpsPrimaryGenerator — источник General Particle Source: что, откуда и куда летит,
//                         задаётся командами /gps/... в макрофайле (run.mac);
//   SceneActions        — подключает источник и ScoringRunAction (Scoring.hh) в каждом
//                         рабочем потоке, а на главном — только ScoringRunAction,
//                         который в конце прогона пишет detectors.csv.
#pragma once

#include "G4String.hh"
#include "G4VUserActionInitialization.hh"
#include "G4VUserPrimaryGeneratorAction.hh"

#include "g4scene/Scoring.hh"

class G4Event;
class G4GeneralParticleSource;

namespace g4scene {

class GpsPrimaryGenerator : public G4VUserPrimaryGeneratorAction {
 public:
  GpsPrimaryGenerator();
  ~GpsPrimaryGenerator() override;
  void GeneratePrimaries(G4Event* event) override;

 private:
  G4GeneralParticleSource* fGps = nullptr;
};

class SceneActions : public G4VUserActionInitialization {
 public:
  explicit SceneActions(const ScoringTable& table, const G4String& fileName = "detectors.csv");
  void BuildForMaster() const override;
  void Build() const override;

 private:
  const ScoringTable& fTable;
  G4String fFileName;
};

}  // namespace g4scene
