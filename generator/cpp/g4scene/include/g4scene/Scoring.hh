// Детекторы: что считать, как копить и куда писать результат.
//
// Таблицу детекторов (ScoringTable) генератор строит из scene.json и кладёт в
// generated/GeneratedScoring.hh — одно место для имён, величин, частиц и бинов.
// Здесь — неизменный код, одинаковый для всех сцен:
//   MakeDetector       — G4MultiFunctionalDetector со счётчиками и фильтрами по частице;
//   PSFluenceSpectrum  — счётчик спектра флюенса (длина шага / объём, по бинам энергии);
//   PSEffectiveDose    — эффективная доза: флюенс × коэффициент ICRP-116 при энергии частицы
//                        (тело-детектор и ячейки встроенной сетки, см. MeshCommands.hh);
//   ScoringSums        — суммы значений за событие и их квадратов по всем счётчикам;
//   ScoringRun         — G4Run прогона: после каждого события пополняет ScoringSums,
//                        в конце складывает суммы рабочих потоков;
//   ScoringRunAction   — в конце прогона главный поток пишет run.json (число событий — для
//                        таблиц сеток) и detectors.csv (WriteCsv).
#pragma once

#include <cstddef>
#include <iosfwd>
#include <vector>

#include "G4Run.hh"
#include "G4String.hh"
#include "G4THitsMap.hh"
#include "G4UserRunAction.hh"
#include "G4VPrimitiveScorer.hh"

#include "g4scene/Conversion.hh"

class G4Event;
class G4HCofThisEvent;
class G4MultiFunctionalDetector;
class G4Step;
class G4TouchableHistory;

namespace g4scene {

enum class Quantity {
  kEnergyDeposit,  // энерговыделение, МэВ (G4PSEnergyDeposit)
  kDose,           // доза, Гр (G4PSDoseDeposit)
  kSpectrum,       // спектр флюенса, 1/см2 на бин (PSFluenceSpectrum)
  kEffectiveDose   // эффективная доза, пЗв (PSEffectiveDose, коэффициенты ICRP-116)
};

// Бины спектра: от minMeV до maxMeV, n штук; log — равные отношения границ.
struct Bins {
  G4double minMeV = 0.;
  G4double maxMeV = 0.;
  G4int n = 0;  // 0 — у детектора нет спектра
  G4bool log = true;

  // Номер бина для кинетической энергии в МэВ; -1 — вне диапазона.
  G4int Index(G4double energyMeV) const;
  // Нижняя граница бина i (i = n — верхняя граница последнего).
  G4double Edge(G4int i) const;
};

// Один счётчик: величина для одной частицы («all» — все частицы).
struct Counter {
  const char* primitive;  // имя счётчика в Geant4: edep_gamma
  Quantity quantity;
  const char* particle;
};

// Один детектор — одно тело сцены.
struct DetectorSpec {
  const char* name;    // имя G4MultiFunctionalDetector; коллекции — «name/primitive»
  const char* volume;  // логический объём
  Bins bins;
  std::vector<Counter> counters;
  const char* geometry = "";  // геометрия облучения для эффективной дозы: AP … WORST
};

using ScoringTable = std::vector<DetectorSpec>;

// Имя коллекции счётчика: «детектор/счётчик». Одна функция на всё —
// и при создании детекторов, и при чтении результатов.
G4String CollectionName(const DetectorSpec& d, const Counter& c);

// Детектор со счётчиками и фильтрами; регистрируется в G4SDManager.
// Вызывать из ConstructSDandField() и подключать через SetSensitiveDetector.
G4MultiFunctionalDetector* MakeDetector(const DetectorSpec& d);

// Спектр флюенса: на каждом шаге в объёме — длина шага / объём объёма, в бин по
// кинетической энергии частицы в начале шага. За прогон — флюенс по бинам (1/длина^2).
class PSFluenceSpectrum : public G4VPrimitiveScorer {
 public:
  PSFluenceSpectrum(const G4String& name, const Bins& bins);
  void Initialize(G4HCofThisEvent* hce) override;
  void clear() override;

 protected:
  G4bool ProcessHits(G4Step* step, G4TouchableHistory*) override;

 private:
  Bins fBins;
  G4int fHCID = -1;
  G4double fVolume = -1.;  // объём формы, считается при первом шаге
  G4THitsMap<G4double>* fMap = nullptr;
};

// Эффективная доза: на каждом шаге — длина шага / объём (флюенс, 1/см²) × коэффициент
// ICRP-116 при кинетической энергии частицы в начале шага (пЗв·см²), значение в пЗв.
// threeD — для ячеек встроенной сетки: номер ячейки ix·ny·nz + iy·nz + iz (как у G4PSCellFlux3D);
// иначе — один номер 0 (тело-детектор).
class PSEffectiveDose : public G4VPrimitiveScorer {
 public:
  PSEffectiveDose(const G4String& name, Geometry geometry, G4bool threeD = false);
  void Initialize(G4HCofThisEvent* hce) override;
  void clear() override;

 protected:
  G4bool ProcessHits(G4Step* step, G4TouchableHistory*) override;
  G4int GetIndex(G4Step* step) override;

 private:
  Geometry fGeometry;
  G4bool f3D;
  const ConversionTable& fTable;
  G4int fHCID = -1;
  G4double fVolume = -1.;
  G4THitsMap<G4double>* fMap = nullptr;
};

// Суммы по всем счётчикам таблицы: значения за событие и их квадраты (для погрешности).
// Обычный класс без Geant4 — его можно проверять отдельно от запуска.
class ScoringSums {
 public:
  explicit ScoringSums(const ScoringTable& table);

  struct Sums {
    std::vector<G4double> sum, sum2;  // по бинам; у энергии и дозы — один элемент
  };
  const Sums& Get(std::size_t detector, std::size_t counter) const { return fSums[detector][counter]; }
  // Значение одного события в бин счётчика (внутренние единицы Geant4).
  void Add(std::size_t detector, std::size_t counter, std::size_t bin, G4double value);
  // Прибавить суммы другого потока (таблица та же).
  void Merge(const ScoringSums& other);

 private:
  std::vector<std::vector<Sums>> fSums;
};

// Прогон Geant4: после каждого события берёт значения из коллекций детекторов.
// Создаёт его Geant4 (ScoringRunAction::GenerateRun), в каждом потоке свой.
class ScoringRun : public G4Run {
 public:
  explicit ScoringRun(const ScoringTable& table);
  void RecordEvent(const G4Event* event) override;
  void Merge(const G4Run* other) override;
  const ScoringSums& GetSums() const { return fSums; }

 private:
  const ScoringTable& fTable;
  std::vector<std::vector<G4int>> fIds;   // номера коллекций; -1 — ещё не искали
  ScoringSums fSums;
};

// detectors.csv: строка на счётчик (у спектра — на бин). Значение — сумма за все events
// событий в единицах столбца unit (MeV, Gy, 1/cm2); error — её статистическая погрешность.
void WriteCsv(std::ostream& out, const ScoringTable& table, const ScoringSums& sums, G4int events);

// RunAction сцены: свой Run в каждом потоке, в конце главный поток пишет run.json и,
// если детекторы есть, detectors.csv.
class ScoringRunAction : public G4UserRunAction {
 public:
  explicit ScoringRunAction(const ScoringTable& table, const G4String& fileName = "detectors.csv");
  G4Run* GenerateRun() override;
  void EndOfRunAction(const G4Run* run) override;

 private:
  const ScoringTable& fTable;
  G4String fFileName;
};

}  // namespace g4scene
