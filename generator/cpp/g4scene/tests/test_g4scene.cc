// Тесты g4scene. Главное здесь — что наша матрица и Geant4 понимают поворот одинаково:
// без этого на этапе 2 (повороты) любая ошибка будет выглядеть как «тело не там».
//
// Запуск: ctest --test-dir build/g4scene --output-on-failure
// или напрямую: build/g4scene/test_g4scene

#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>

#include "G4Box.hh"
#include "G4Gamma.hh"
#include "G4LogicalVolume.hh"
#include "G4Material.hh"
#include "G4Navigator.hh"
#include "G4PVPlacement.hh"
#include "G4SDManager.hh"
#include "G4Point3D.hh"
#include "G4SystemOfUnits.hh"
#include "G4ios.hh"

#include "g4scene/Conversion.hh"
#include "g4scene/Materials.hh"
#include "g4scene/Registry.hh"
#include "g4scene/Scoring.hh"
#include "g4scene/Transform.hh"

namespace {

int gChecks = 0;
int gFailures = 0;

#define CHECK(cond)                                                                \
  do {                                                                             \
    ++gChecks;                                                                     \
    if (!(cond)) {                                                                 \
      ++gFailures;                                                                 \
      G4cerr << __FILE__ << ":" << __LINE__ << ": НЕ ВЫПОЛНЕНО: " #cond << G4endl; \
    }                                                                              \
  } while (0)

bool Near(double a, double b, double tol = 1e-12) { return std::abs(a - b) <= tol; }

bool Near(const G4Point3D& p, double x, double y, double z, double tol = 1e-9) {
  return Near(p.x(), x, tol) && Near(p.y(), y, tol) && Near(p.z(), z, tol);
}

// Произвольная правильная матрица без симметрий: R = Rz(70°)·Ry(-45°)·Rx(30°),
// как euler_xyz_extrinsic_deg [30, -45, 70] в контракте.
g4scene::Mat3 ArbitraryRotation() {
  const double a = 30 * deg, b = -45 * deg, c = 70 * deg;
  const g4scene::Mat3 rx{{{1, 0, 0}, {0, std::cos(a), -std::sin(a)}, {0, std::sin(a), std::cos(a)}}};
  const g4scene::Mat3 ry{{{std::cos(b), 0, std::sin(b)}, {0, 1, 0}, {-std::sin(b), 0, std::cos(b)}}};
  const g4scene::Mat3 rz{{{std::cos(c), -std::sin(c), 0}, {std::sin(c), std::cos(c), 0}, {0, 0, 1}}};
  auto mul = [](const g4scene::Mat3& p, const g4scene::Mat3& q) {
    g4scene::Mat3 r{};
    for (int i = 0; i < 3; ++i)
      for (int j = 0; j < 3; ++j)
        for (int k = 0; k < 3; ++k) r[i][j] += p[i][k] * q[k][j];
    return r;
  };
  return mul(rz, mul(ry, rx));
}

const g4scene::Mat3 kRz90{{{0, -1, 0}, {1, 0, 0}, {0, 0, 1}}};

// --- повороты -------------------------------------------------------------------

void TestRz90TurnsXIntoY() {
  const G4Transform3D t = g4scene::Transform(kRz90, G4ThreeVector());
  CHECK(Near(t * G4Point3D(1, 0, 0), 0, 1, 0));
  CHECK(Near(t * G4Point3D(0, 1, 0), -1, 0, 0));
  CHECK(Near(t * G4Point3D(0, 0, 1), 0, 0, 1));
}

void TestRotateThenShift() {
  // сначала поворот, потом сдвиг: (1,0,0) -> (0,1,0) -> (100,1,0).
  // Если бы сдвиг шёл первым, получилось бы (0,101,0).
  const G4Transform3D t = g4scene::Transform(kRz90, G4ThreeVector(100, 0, 0));
  CHECK(Near(t * G4Point3D(1, 0, 0), 100, 1, 0));
  CHECK(Near(t * G4Point3D(0, 0, 0), 100, 0, 0));
}

void TestElementsAreKeptAsIs() {
  const g4scene::Mat3 m = ArbitraryRotation();
  const G4RotationMatrix r = g4scene::ToRotation(m);
  for (int i = 0; i < 3; ++i)
    for (int j = 0; j < 3; ++j) CHECK(Near(r(i, j), m[i][j]));

  // и точка переводится как m·p + t
  const G4ThreeVector shift(10, -20, 30);
  const G4Transform3D t = g4scene::Transform(m, shift);
  const double p[3] = {1.5, -2.0, 7.0};
  double q[3];
  for (int i = 0; i < 3; ++i) q[i] = m[i][0] * p[0] + m[i][1] * p[1] + m[i][2] * p[2] + shift[i];
  CHECK(Near(t * G4Point3D(p[0], p[1], p[2]), q[0], q[1], q[2]));
}

void TestRowsKeepsRowOrder() {
  // Rows — та же матрица по строкам: первая скобка — первая строка
  constexpr g4scene::Mat3 m = g4scene::Rows({1, 2, 3}, {4, 5, 6}, {7, 8, 9});
  static_assert(m[0][1] == 2 && m[1][0] == 4 && m[2][2] == 9, "Rows: строки не на своих местах");
  CHECK(m[0][2] == 3 && m[2][0] == 7);

  // так генератор пишет поворот на 90° вокруг z: столбцы выровнены пробелами
  const g4scene::Mat3 rz = g4scene::Rows({0, -1, 0},
                                         {1,  0, 0},
                                         {0,  0, 1});
  for (int i = 0; i < 3; ++i)
    for (int j = 0; j < 3; ++j) CHECK(rz[i][j] == kRz90[i][j]);

  // и Transform понимает её так же: ось x тела смотрит вдоль +y родителя
  const G4Transform3D t = g4scene::Transform(rz, G4ThreeVector());
  CHECK(Near(t * G4Point3D(1, 0, 0), 0, 1, 0));
}

void TestRotationProblem() {
  CHECK(g4scene::RotationProblem(g4scene::kIdentity).empty());
  CHECK(g4scene::RotationProblem(kRz90).empty());
  CHECK(g4scene::RotationProblem(ArbitraryRotation()).empty());

  const g4scene::Mat3 mirror{{{1, 0, 0}, {0, 1, 0}, {0, 0, -1}}};               // det = -1
  CHECK(g4scene::RotationProblem(mirror).find("det") != std::string::npos);

  const g4scene::Mat3 scaled{{{2, 0, 0}, {0, 1, 0}, {0, 0, 1}}};                // масштаб
  CHECK(g4scene::RotationProblem(scaled).find("ортонорм") != std::string::npos);

  const g4scene::Mat3 rough{{{1, 1e-6, 0}, {0, 1, 0}, {0, 0, 1}}};              // грубее допуска
  CHECK(!g4scene::RotationProblem(rough).empty());

  const g4scene::Mat3 nan{{{NAN, 0, 0}, {0, 1, 0}, {0, 0, 1}}};
  CHECK(!g4scene::RotationProblem(nan).empty());
}

// --- размещение -----------------------------------------------------------------

// Geant4 должен понять наш поворот как активный «тело -> родитель».
// Родитель повёрнут на 90° вокруг z, ребёнок сдвинут внутри него на (30, 0, 0).
// Правильно: ребёнок в мире в (0, 30, 0). Если поворот понят как обратный — в (0, -30, 0).
void TestPlaceUsesActiveRotation() {
  g4scene::Registry reg;
  reg.AddMaterial("air", g4scene::Nist("G4_AIR"));
  reg.AddMaterial("iron", g4scene::Nist("G4_Fe"));

  auto* worldLV = new G4LogicalVolume(new G4Box("t_world", 200 * mm, 200 * mm, 200 * mm),
                                      reg.GetMaterial("air"), "t_world");
  auto* worldPV = new G4PVPlacement(nullptr, G4ThreeVector(), worldLV, "t_world", nullptr, false, 0);

  auto* parentLV = new G4LogicalVolume(new G4Box("t_parent", 50 * mm, 50 * mm, 10 * mm),
                                       reg.GetMaterial("air"), "t_parent");
  auto* parentPV = g4scene::Place(parentLV, worldLV, "t_parent",
                                  g4scene::Transform(kRz90, G4ThreeVector()));

  auto* childLV = new G4LogicalVolume(new G4Box("t_child", 5 * mm, 5 * mm, 5 * mm),
                                      reg.GetMaterial("iron"), "t_child");
  g4scene::Place(childLV, parentLV, "t_child",
                 g4scene::Transform(g4scene::kIdentity, G4ThreeVector(30 * mm, 0, 0)));

  // Geant4 хранит у размещения тот же поворот, что мы дали
  const G4RotationMatrix stored = parentPV->GetObjectRotationValue();
  for (int i = 0; i < 3; ++i)
    for (int j = 0; j < 3; ++j) CHECK(Near(stored(i, j), kRz90[i][j]));

  G4Navigator nav;
  nav.SetWorldVolume(worldPV);
  auto where = [&nav](double x, double y, double z) {
    const G4VPhysicalVolume* pv =
        nav.LocateGlobalPointAndSetup(G4ThreeVector(x, y, z), nullptr, false, true);
    return pv ? std::string(pv->GetName()) : std::string("<снаружи>");
  };
  CHECK(where(0, 30 * mm, 0) == "t_child");
  CHECK(where(0, -30 * mm, 0) == "t_parent");
  CHECK(where(30 * mm, 0, 0) == "t_parent");
  CHECK(where(150 * mm, 0, 0) == "t_world");

  const G4VPhysicalVolume* inChild =
      nav.LocateGlobalPointAndSetup(G4ThreeVector(0, 33 * mm, 2 * mm), nullptr, false, true);
  CHECK(inChild != nullptr && inChild->GetLogicalVolume()->GetMaterial()->GetName() == "G4_Fe");
}

// --- реестр и материалы ---------------------------------------------------------

void TestRegistryAndNist() {
  g4scene::Registry reg;
  G4Material* fe = g4scene::Nist("G4_Fe");
  CHECK(fe != nullptr && fe->GetName() == "G4_Fe");
  CHECK(g4scene::Nist("G4_Fe") == fe);                       // второй раз — тот же объект

  reg.AddMaterial("iron", fe);
  CHECK(reg.GetMaterial("iron") == fe);
  CHECK(reg.FindMaterial("steel") == nullptr);
  CHECK(reg.NumMaterials() == 1);

  auto* lv = new G4LogicalVolume(new G4Box("r_box", 1 * mm, 1 * mm, 1 * mm), fe, "r_box");
  reg.AddVolume("Body", lv);
  CHECK(reg.GetVolume("Body") == lv);
  CHECK(reg.FindVolume("world") == nullptr);
}

}  // namespace

// --- свои материалы -----------------------------------------------------------------

// Доля элемента по массе и по числу атомов — так, как их видит сам Geant4.
double MassFraction(const G4Material* m, const char* symbol) {
  for (size_t i = 0; i < m->GetNumberOfElements(); ++i)
    if (m->GetElement(static_cast<G4int>(i))->GetSymbol() == symbol) return m->GetFractionVector()[i];
  return -1;
}

double AtomFraction(const G4Material* m, const char* symbol) {
  double total = 0, mine = -1;
  for (size_t i = 0; i < m->GetNumberOfElements(); ++i) {
    const double n = m->GetVecNbOfAtomsPerVolume()[i];
    total += n;
    if (m->GetElement(static_cast<G4int>(i))->GetSymbol() == symbol) mine = n;
  }
  return mine < 0 ? -1 : mine / total;
}

void TestCustomByMass() {
  // кирпич из модели фотоинжектора: Ca 0.15, O 0.5, Si 0.35; 1.8 г/см3
  G4Material* m = g4scene::Custom("test_brick", 1.8 * g / cm3, kStateSolid, g4scene::kMassFractions,
                                  {{"Ca", 0.15}, {"O", 0.5}, {"Si", 0.35}});
  CHECK(m != nullptr && m->GetName() == "test_brick");
  CHECK(Near(m->GetDensity() / (g / cm3), 1.8, 1e-12));
  CHECK(m->GetState() == kStateSolid);
  CHECK(m->GetNumberOfElements() == 3);
  CHECK(Near(MassFraction(m, "Ca"), 0.15, 1e-12));
  CHECK(Near(MassFraction(m, "O"), 0.5, 1e-12));
  CHECK(Near(MassFraction(m, "Si"), 0.35, 1e-12));
}

void TestCustomByAtomsAndNormalisation() {
  // вода по атомам, доли округлены (сумма 0.999999): H 2/3, O 1/3.
  // Geant4 должен вернуть те же атомные доли, а по массе — около 0.112 водорода
  G4Material* m = g4scene::Custom("test_water", 1.0 * g / cm3, kStateLiquid, g4scene::kAtomFractions,
                                  {{"H", 0.666666}, {"O", 0.333333}});
  CHECK(Near(AtomFraction(m, "H"), 2. / 3., 1e-6));
  CHECK(Near(AtomFraction(m, "O"), 1. / 3., 1e-6));
  CHECK(Near(MassFraction(m, "H") + MassFraction(m, "O"), 1.0, 1e-12));
  CHECK(Near(MassFraction(m, "H"), 0.1119, 1e-3));
}

void TestGasTemperature() {
  // JINR_gas.temperature_K: горячий воздух 373.15 К; без температуры — комнатная, как в Geant4
  G4Material* hot = g4scene::Custom("test_hot_air", 0.000946 * g / cm3, kStateGas, g4scene::kMassFractions,
                                    {{"N", 0.755}, {"O", 0.232}, {"Ar", 0.013}}, 373.15 * kelvin);
  CHECK(Near(hot->GetTemperature() / kelvin, 373.15, 1e-9));
  CHECK(hot->GetState() == kStateGas);
  CHECK(Near(hot->GetDensity() / (g / cm3), 0.000946, 1e-15));   // плотность не пересчитывается
  G4Material* room = g4scene::Custom("test_room_air", 0.0012 * g / cm3, kStateGas, g4scene::kMassFractions,
                                     {{"N", 0.755}, {"O", 0.232}, {"Ar", 0.013}});
  CHECK(Near(room->GetTemperature() / kelvin, 293.15, 1e-9));
}

void TestCustomTwiceGivesSameMaterial() {
  G4Material* a = g4scene::Custom("test_twice", 2.0 * g / cm3, kStateSolid, g4scene::kMassFractions,
                                  {{"Fe", 1.0}});
  G4Material* b = g4scene::Custom("test_twice", 2.0 * g / cm3, kStateSolid, g4scene::kMassFractions,
                                  {{"Fe", 1.0}});
  CHECK(a == b);
}

// --- детекторы ----------------------------------------------------------------------
void TestLogBins() {
  // как у Никиты в образце 13: 1e-9…1e3 МэВ, 60 бинов, по 5 на декаду
  const g4scene::Bins b{1e-9, 1e3, 60, true};
  CHECK(b.Index(1e-9) == 0);
  CHECK(b.Index(1e3) == 59);                    // верхняя граница — в последний бин
  CHECK(b.Index(5e-10) == -1 && b.Index(2e3) == -1);
  CHECK(b.Index(0.99e-8) == 4 && b.Index(1.01e-8) == 5);
  CHECK(b.Edge(0) == 1e-9 && b.Edge(60) == 1e3);
  CHECK(Near(b.Edge(5), 1e-8, 1e-22) && Near(b.Edge(30), 1e-3, 1e-17));
}

void TestLinearBins() {
  const g4scene::Bins b{0, 10, 4, false};
  CHECK(b.Index(0) == 0 && b.Index(2.5) == 1 && b.Index(10) == 3 && b.Index(-1) == -1);
  CHECK(b.Edge(2) == 5);
}

const g4scene::ScoringTable kTable = {
    {"D", "V", {1, 100, 2, true},
     {{"edep_all", g4scene::Quantity::kEnergyDeposit, "all"}, {"spectrum_gamma", g4scene::Quantity::kSpectrum, "gamma"}}}};

void TestCsv() {
  // два события: энерговыделение 2 и 2 МэВ; флюенс гамм 3/см2 во втором бине — только в первом
  g4scene::ScoringSums sums(kTable);
  sums.Add(0, 0, 0, 2 * MeV);
  sums.Add(0, 0, 0, 2 * MeV);
  sums.Add(0, 1, 1, 3 / cm2);
  sums.Add(0, 1, 7, 1.);                        // такого бина нет — пропускается
  std::ostringstream out;
  g4scene::WriteCsv(out, kTable, sums, 2);
  CHECK(out.str() ==
        "detector,quantity,particle,bin,e_low_MeV,e_high_MeV,value,error,unit,events\n"
        "D,energy_deposit,all,,,,4,0,MeV,2\n"
        "D,spectrum,gamma,0,1,10,0,0,1/cm2,2\n"
        "D,spectrum,gamma,1,10,100,3,2.121320344,1/cm2,2\n");   // sqrt(9 - 3*3/2)
}

void TestMergeAddsThreads() {
  // G4Run здесь не создаём: без менеджера запуска Geant4 он падает; суммы — отдельный класс
  g4scene::ScoringSums a(kTable), b(kTable);
  a.Add(0, 0, 0, 2 * MeV);
  b.Add(0, 0, 0, 1 * MeV);
  a.Merge(b);
  CHECK(Near(a.Get(0, 0).sum[0], 3 * MeV) && Near(a.Get(0, 0).sum2[0], 5 * MeV * MeV));
}

void TestDetectorCollections() {
  // имена коллекций, по которым ScoringRun ищет результаты, — те же, что создаёт MakeDetector
  G4Gamma::Definition();                        // фильтру по частице нужна частица в таблице
  const g4scene::ScoringTable table = {
      {"T", "V", {}, {{"dose_all", g4scene::Quantity::kDose, "all"},
                      {"edep_gamma", g4scene::Quantity::kEnergyDeposit, "gamma"}}}};
  g4scene::MakeDetector(table[0]);
  G4SDManager* sd = G4SDManager::GetSDMpointer();
  CHECK(g4scene::CollectionName(table[0], table[0].counters[1]) == "T/edep_gamma");
  CHECK(sd->FindSensitiveDetector("T", false) != nullptr);
  CHECK(sd->GetCollectionID("T/dose_all") >= 0);
  CHECK(sd->GetCollectionID("T/edep_gamma") >= 0);
}

// --- коэффициенты эффективной дозы --------------------------------------------------
void TestConversionTable() {
  std::istringstream in(
      "# TEST — проверка разбора\n"
      "particle,energy_MeV,AP,PA,LLAT,RLAT,ROT,ISO\n"
      "gamma,10,40,30,10,10,20,50\n"          // строки не по порядку — таблица сортирует
      "gamma,1,4,3,1,1,2,5\n"
      "neutron,1,0,0,0,0,0,0\n"
      "neutron,2,6,6,6,6,6,6\n");
  const g4scene::ConversionTable t(in, "test");
  CHECK(t.IsTest() && t.Has("gamma") && !t.Has("e-"));
  CHECK(t.Value("gamma", 1, g4scene::Geometry::kAP) == 4);
  CHECK(t.Value("gamma", 10, g4scene::Geometry::kPA) == 30);
  CHECK(Near(t.Value("gamma", std::sqrt(10.), g4scene::Geometry::kAP), std::sqrt(4. * 40.), 1e-12));  // log-log
  CHECK(t.Value("gamma", 1, g4scene::Geometry::kWorst) == 5);           // max(AP, PA, ISO) = ISO
  CHECK(t.Value("gamma", 0.5, g4scene::Geometry::kAP) == 0);            // ниже таблицы
  CHECK(t.Value("gamma", 100, g4scene::Geometry::kAP) == 40);           // выше — последнее
  CHECK(Near(t.Value("neutron", 1.5, g4scene::Geometry::kISO), 3, 1e-12));  // с нулём — линейно
  CHECK(t.Value("e-", 1, g4scene::Geometry::kAP) == 0);                 // частицы нет
  CHECK(g4scene::ParseGeometry("LLAT") == g4scene::Geometry::kLLAT);
}

// Имя теста — в stderr до запуска: stderr не буферизуется, поэтому при падении видно, на каком тесте.
void Run(const char* name, void (*test)()) {
  std::fprintf(stderr, "  %s\n", name);
  test();
}
#define RUN(test) Run(#test, test)

int main() {
  RUN(TestLogBins);
  RUN(TestLinearBins);
  RUN(TestCsv);
  RUN(TestMergeAddsThreads);
  RUN(TestDetectorCollections);
  RUN(TestConversionTable);
  RUN(TestCustomByMass);
  RUN(TestCustomByAtomsAndNormalisation);
  RUN(TestGasTemperature);
  RUN(TestCustomTwiceGivesSameMaterial);
  RUN(TestRz90TurnsXIntoY);
  RUN(TestRotateThenShift);
  RUN(TestElementsAreKeptAsIs);
  RUN(TestRowsKeepsRowOrder);
  RUN(TestRotationProblem);
  RUN(TestPlaceUsesActiveRotation);
  RUN(TestRegistryAndNist);
  std::fprintf(stderr, "  все тесты выполнены\n");

  if (gFailures != 0) {
    G4cerr << "g4scene: НЕ ПРОШЛО " << gFailures << " из " << gChecks << " проверок" << G4endl;
    return 1;
  }
  G4cout << "g4scene: OK, " << gChecks << " проверок" << G4endl;
  return 0;
}
