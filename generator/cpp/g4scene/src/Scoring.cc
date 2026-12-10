#include "g4scene/Scoring.hh"

#include <cmath>
#include <fstream>
#include <ostream>

#include "G4Event.hh"
#include "G4Exception.hh"
#include "G4HCofThisEvent.hh"
#include "G4MultiFunctionalDetector.hh"
#include "G4ParticleTable.hh"
#include "G4PSDoseDeposit.hh"
#include "G4PSEnergyDeposit.hh"
#include "G4SDManager.hh"
#include "G4SDParticleFilter.hh"
#include "G4ParticleDefinition.hh"
#include "G4Step.hh"
#include "G4SystemOfUnits.hh"
#include "G4Track.hh"
#include "G4VSolid.hh"
#include "G4VTouchable.hh"
#include "G4ios.hh"

namespace g4scene {

// --- бины -------------------------------------------------------------------------
G4int Bins::Index(G4double e) const {
  if (n <= 0 || e < minMeV || e > maxMeV) return -1;
  const G4double x = log ? std::log(e / minMeV) / std::log(maxMeV / minMeV)
                         : (e - minMeV) / (maxMeV - minMeV);
  const G4int i = static_cast<G4int>(std::floor(x * n));
  return i < 0 ? 0 : (i >= n ? n - 1 : i);  // e == maxMeV — в последний бин
}

// Как Spectrum.edges() в mcscene: логарифмические — через показатель степени 10,
// чтобы у 1e-9…1e3 на 60 бинов границы были ровными (1e-08, а не 9.999999999999997e-09).
G4double Bins::Edge(G4int i) const {
  if (i <= 0) return minMeV;
  if (i >= n) return maxMeV;
  if (log) {
    const G4double a = std::log10(minMeV), b = std::log10(maxMeV);
    return std::pow(10., a + (b - a) * i / n);
  }
  return minMeV + (maxMeV - minMeV) * i / n;
}

// --- детектор ---------------------------------------------------------------------
G4String CollectionName(const DetectorSpec& d, const Counter& c) {
  return G4String(d.name) + "/" + c.primitive;
}

G4MultiFunctionalDetector* MakeDetector(const DetectorSpec& d) {
  auto* det = new G4MultiFunctionalDetector(d.name);
  G4SDManager::GetSDMpointer()->AddNewDetector(det);
  for (const Counter& c : d.counters) {
    G4VPrimitiveScorer* p = nullptr;
    switch (c.quantity) {
      case Quantity::kEnergyDeposit: p = new G4PSEnergyDeposit(c.primitive); break;
      case Quantity::kDose:          p = new G4PSDoseDeposit(c.primitive); break;
      case Quantity::kSpectrum:      p = new PSFluenceSpectrum(c.primitive, d.bins); break;
      case Quantity::kEffectiveDose: p = new PSEffectiveDose(c.primitive, ParseGeometry(d.geometry)); break;
    }
    if (G4String(c.particle) != "all") {
      if (G4ParticleTable::GetParticleTable()->FindParticle(c.particle) == nullptr) {
        G4ExceptionDescription ed;
        ed << "детектор " << d.name << ": частицы «" << c.particle << "» в Geant4 нет "
           << "(имена как в Geant4: gamma, e-, e+, neutron, proton, alpha, mu-, GenericIon; "
           << "список — /particle/list). Исправьте имя в свойствах тела во FreeCAD.";
        G4Exception("g4scene::MakeDetector", "g4scene011", FatalException, ed);
      }
      p->SetFilter(new G4SDParticleFilter(G4String(c.primitive) + "_filter", c.particle));
    }
    det->RegisterPrimitive(p);
  }
  return det;
}

// --- спектр флюенса -----------------------------------------------------------------
PSFluenceSpectrum::PSFluenceSpectrum(const G4String& name, const Bins& bins)
    : G4VPrimitiveScorer(name), fBins(bins) {}

void PSFluenceSpectrum::Initialize(G4HCofThisEvent* hce) {
  fMap = new G4THitsMap<G4double>(GetMultiFunctionalDetector()->GetName(), GetName());
  if (fHCID < 0) fHCID = GetCollectionID(0);
  hce->AddHitsCollection(fHCID, fMap);
}

void PSFluenceSpectrum::clear() {
  if (fMap != nullptr) fMap->clear();
}

G4bool PSFluenceSpectrum::ProcessHits(G4Step* step, G4TouchableHistory*) {
  const G4double length = step->GetStepLength();
  if (length <= 0.) return false;
  const G4StepPoint* pre = step->GetPreStepPoint();
  const G4int bin = fBins.Index(pre->GetKineticEnergy() / MeV);
  if (bin < 0) return false;
  if (fVolume < 0.) fVolume = pre->GetTouchable()->GetSolid()->GetCubicVolume();
  G4double value = pre->GetWeight() * length / fVolume;
  fMap->add(bin, value);
  return true;
}

// --- эффективная доза ---------------------------------------------------------------
PSEffectiveDose::PSEffectiveDose(const G4String& name, Geometry geometry, G4bool threeD)
    : G4VPrimitiveScorer(name), fGeometry(geometry), f3D(threeD), fTable(ConversionTable::Get()) {}

void PSEffectiveDose::Initialize(G4HCofThisEvent* hce) {
  fMap = new G4THitsMap<G4double>(GetMultiFunctionalDetector()->GetName(), GetName());
  if (fHCID < 0) fHCID = GetCollectionID(0);
  hce->AddHitsCollection(fHCID, fMap);
}

void PSEffectiveDose::clear() {
  if (fMap != nullptr) fMap->clear();
}

G4int PSEffectiveDose::GetIndex(G4Step* step) {
  if (!f3D) return 0;
  // ячейка встроенной сетки-коробки: реплики x, y, z — на глубинах 2, 1, 0 (как G4PSCellFlux3D)
  const G4VTouchable* t = step->GetPreStepPoint()->GetTouchable();
  return t->GetReplicaNumber(2) * fNj * fNk + t->GetReplicaNumber(1) * fNk + t->GetReplicaNumber(0);
}

G4bool PSEffectiveDose::ProcessHits(G4Step* step, G4TouchableHistory*) {
  const G4double length = step->GetStepLength();
  if (length <= 0.) return false;
  const G4StepPoint* pre = step->GetPreStepPoint();
  const G4double h = fTable.Value(step->GetTrack()->GetDefinition()->GetParticleName(),
                                  pre->GetKineticEnergy() / MeV, fGeometry);  // пЗв·см2
  if (h <= 0.) return false;
  if (fVolume < 0.) fVolume = pre->GetTouchable()->GetSolid()->GetCubicVolume();
  const G4double fluence = pre->GetWeight() * length / fVolume * cm2;  // 1/см2 (число)
  G4double value = fluence * h;  // пЗв; add() в Geant4 берёт значение только переменной
  fMap->add(GetIndex(step), value);
  return true;
}

// --- накопление -------------------------------------------------------------------
ScoringSums::ScoringSums(const ScoringTable& table) {
  for (const DetectorSpec& d : table) {
    std::vector<Sums> sums;
    for (const Counter& c : d.counters) {
      const std::size_t n = c.quantity == Quantity::kSpectrum ? static_cast<std::size_t>(d.bins.n) : 1;
      sums.push_back({std::vector<G4double>(n, 0.), std::vector<G4double>(n, 0.)});
    }
    fSums.push_back(sums);
  }
}

void ScoringSums::Add(std::size_t detector, std::size_t counter, std::size_t bin, G4double value) {
  Sums& s = fSums[detector][counter];
  if (bin >= s.sum.size()) return;  // ключ бина — номер из Bins::Index, вне таблицы не бывает
  s.sum[bin] += value;
  s.sum2[bin] += value * value;
}

void ScoringSums::Merge(const ScoringSums& other) {
  for (std::size_t i = 0; i < fSums.size(); ++i)
    for (std::size_t j = 0; j < fSums[i].size(); ++j)
      for (std::size_t k = 0; k < fSums[i][j].sum.size(); ++k) {
        fSums[i][j].sum[k] += other.fSums[i][j].sum[k];
        fSums[i][j].sum2[k] += other.fSums[i][j].sum2[k];
      }
}

ScoringRun::ScoringRun(const ScoringTable& table) : fTable(table), fSums(table) {
  for (const DetectorSpec& d : table) fIds.emplace_back(d.counters.size(), -1);
}

void ScoringRun::RecordEvent(const G4Event* event) {
  G4Run::RecordEvent(event);  // считает события
  G4HCofThisEvent* hce = event->GetHCofThisEvent();
  if (hce == nullptr) return;
  for (std::size_t i = 0; i < fTable.size(); ++i) {
    const DetectorSpec& d = fTable[i];
    for (std::size_t j = 0; j < d.counters.size(); ++j) {
      G4int& id = fIds[i][j];
      if (id < 0) id = G4SDManager::GetSDMpointer()->GetCollectionID(CollectionName(d, d.counters[j]));
      if (id < 0) continue;
      auto* map = static_cast<G4THitsMap<G4double>*>(hce->GetHC(id));
      if (map == nullptr) continue;
      if (d.counters[j].quantity == Quantity::kSpectrum) {
        for (const auto& kv : *map->GetMap()) fSums.Add(i, j, static_cast<std::size_t>(kv.first), *kv.second);
      } else {
        G4double v = 0.;  // ключ — номер копии; копий может быть несколько — складываем
        for (const auto& kv : *map->GetMap()) v += *kv.second;
        fSums.Add(i, j, 0, v);
      }
    }
  }
}

void ScoringRun::Merge(const G4Run* other) {
  fSums.Merge(static_cast<const ScoringRun*>(other)->fSums);
  G4Run::Merge(other);
}

// --- запись -----------------------------------------------------------------------
namespace {

const char* QuantityName(Quantity q) {
  switch (q) {
    case Quantity::kEnergyDeposit: return "energy_deposit";
    case Quantity::kDose:          return "dose";
    case Quantity::kSpectrum:      return "spectrum";
    case Quantity::kEffectiveDose: return "effective_dose";
  }
  return "?";
}

// Внутренние единицы Geant4 -> единицы файла.
G4double Unit(Quantity q) {
  switch (q) {
    case Quantity::kEnergyDeposit: return MeV;
    case Quantity::kDose:          return gray;
    case Quantity::kSpectrum:      return 1. / cm2;
    case Quantity::kEffectiveDose: return 1.;  // уже в пЗв
  }
  return 1.;
}

const char* UnitName(Quantity q) {
  switch (q) {
    case Quantity::kEnergyDeposit: return "MeV";
    case Quantity::kDose:          return "Gy";
    case Quantity::kSpectrum:      return "1/cm2";
    case Quantity::kEffectiveDose: return "pSv";
  }
  return "";
}

}  // namespace

ScoringRunAction::ScoringRunAction(const ScoringTable& table, const G4String& fileName)
    : fTable(table), fFileName(fileName) {}

G4Run* ScoringRunAction::GenerateRun() { return new ScoringRun(fTable); }

void WriteCsv(std::ostream& out, const ScoringTable& table, const ScoringSums& sums, G4int events) {
  const auto precision = out.precision(10);
  out << "detector,quantity,particle,bin,e_low_MeV,e_high_MeV,value,error,unit,events\n";
  for (std::size_t i = 0; i < table.size(); ++i) {
    const DetectorSpec& d = table[i];
    for (std::size_t j = 0; j < d.counters.size(); ++j) {
      const Counter& c = d.counters[j];
      const ScoringSums::Sums& s = sums.Get(i, j);
      const G4double unit = Unit(c.quantity);
      for (std::size_t k = 0; k < s.sum.size(); ++k) {
        // погрешность суммы — как в примере B1: sqrt(sum(x^2) - sum(x)^2 / N)
        const G4double var = events > 0 ? s.sum2[k] - s.sum[k] * s.sum[k] / events : 0.;
        const G4double err = var > 0. ? std::sqrt(var) : 0.;
        out << d.name << ',' << QuantityName(c.quantity) << ',' << c.particle << ',';
        if (c.quantity == Quantity::kSpectrum) {
          out << k << ',' << d.bins.Edge(static_cast<G4int>(k)) << ','
              << d.bins.Edge(static_cast<G4int>(k) + 1) << ',';
        } else {
          out << ",,,";
        }
        out << s.sum[k] / unit << ',' << err / unit << ',' << UnitName(c.quantity) << ',' << events << '\n';
      }
    }
  }
  out.precision(precision);
}

void ScoringRunAction::EndOfRunAction(const G4Run* run) {
  if (!IsMaster()) return;  // пишет только главный поток
  const G4int events = run->GetNumberOfEvent();
  // число событий — для погрешностей в таблицах сеток (grids.py)
  if (std::ofstream info("run.json"); info) info << "{\"events\": " << events << "}\n";
  if (fTable.empty()) return;
  std::ofstream out(fFileName);
  if (!out) {
    G4ExceptionDescription ed;
    ed << "не удалось открыть файл " << fFileName << " для записи результатов детекторов";
    G4Exception("g4scene::ScoringRunAction", "g4scene010", JustWarning, ed);
    return;
  }
  WriteCsv(out, fTable, static_cast<const ScoringRun*>(run)->GetSums(), events);
  G4cout << "g4scene: результаты детекторов (" << events << " событий) -> " << fFileName << G4endl;
}

}  // namespace g4scene
