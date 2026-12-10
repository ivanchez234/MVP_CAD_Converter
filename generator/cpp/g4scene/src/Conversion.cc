#include "g4scene/Conversion.hh"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <sstream>

#include "G4Exception.hh"

namespace g4scene {

namespace {
const char* const kGeometryNames[] = {"AP", "PA", "LLAT", "RLAT", "ROT", "ISO", "WORST"};
const char* const kFile = "conversion_coefficients.csv";
}  // namespace

Geometry ParseGeometry(const G4String& name) {
  for (int i = 0; i < 7; ++i)
    if (name == kGeometryNames[i]) return static_cast<Geometry>(i);
  G4ExceptionDescription ed;
  ed << "геометрия облучения «" << name << "» неизвестна (можно: AP, PA, LLAT, RLAT, ROT, ISO, WORST)";
  G4Exception("g4scene::ParseGeometry", "g4scene020", FatalException, ed);
  return Geometry::kWorst;
}

const ConversionTable& ConversionTable::Get() {
  static const ConversionTable table = [] {
    std::ifstream in(kFile);
    if (!in) {
      G4ExceptionDescription ed;
      ed << "нет файла " << kFile << " (коэффициенты «флюенс -> эффективная доза») в текущей папке. "
         << "Его кладёт в папку сборки CMake: запускайте программу из папки сборки; если файл удалён — "
         << "снова cmake -S <проект> -B <папка сборки> (копия берётся из g4scene/data/)";
      G4Exception("g4scene::ConversionTable", "g4scene021", FatalException, ed);
    }
    return ConversionTable(in, kFile);
  }();
  return table;
}

ConversionTable::ConversionTable(std::istream& in, const G4String& source) : fSource(source) {
  std::string line;
  G4bool first = true, header = false;
  while (std::getline(in, line)) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    if (line.empty()) continue;
    if (line[0] == '#') {
      if (first && line.find("TEST") != std::string::npos) fTest = true;
      first = false;
      continue;
    }
    first = false;
    if (!header) {  // particle,energy_MeV,AP,PA,LLAT,RLAT,ROT,ISO
      header = true;
      continue;
    }
    std::stringstream ss(line);
    std::string cell;
    std::vector<std::string> cells;
    while (std::getline(ss, cell, ',')) cells.push_back(cell);
    if (cells.size() != 8) {
      G4ExceptionDescription ed;
      ed << source << ": строка «" << line << "» — нужно 8 столбцов (частица, энергия, AP … ISO)";
      G4Exception("g4scene::ConversionTable", "g4scene022", FatalException, ed);
      continue;
    }
    Point p{};
    p.e = std::stod(cells[1]);
    for (int i = 0; i < 6; ++i) p.h[i] = std::stod(cells[2 + i]);
    fTable[cells[0]].push_back(p);
  }
  for (auto& kv : fTable)
    std::sort(kv.second.begin(), kv.second.end(), [](const Point& a, const Point& b) { return a.e < b.e; });
  if (fTest) {
    G4ExceptionDescription ed;
    ed << source << " — ТЕСТОВАЯ таблица коэффициентов (числа не из ICRP-116): "
       << "эффективная доза годится только для проверки программы";
    G4Exception("g4scene::ConversionTable", "g4scene023", JustWarning, ed);
  }
}

G4double ConversionTable::At(const Point& p, Geometry g) {
  if (g == Geometry::kWorst) return std::max({p.h[0], p.h[1], p.h[5]});
  return p.h[static_cast<int>(g)];
}

G4double ConversionTable::Value(const G4String& particle, G4double e, Geometry g) const {
  const auto it = fTable.find(particle);
  if (it == fTable.end() || it->second.empty()) return 0.;
  const std::vector<Point>& pts = it->second;
  if (e < pts.front().e) return 0.;
  if (e >= pts.back().e) {
    if (e > pts.back().e && !fWarnedAbove.exchange(true)) {
      G4ExceptionDescription ed;
      ed << fSource << ": энергия " << e << " МэВ (" << particle << ") выше последней точки таблицы "
         << pts.back().e << " МэВ — берётся последнее значение (сообщение одно на прогон)";
      G4Exception("g4scene::ConversionTable", "g4scene024", JustWarning, ed);
    }
    return At(pts.back(), g);
  }
  const auto hi = std::upper_bound(pts.begin(), pts.end(), e, [](G4double v, const Point& p) { return v < p.e; });
  const Point& b = *hi;
  const Point& a = *(hi - 1);
  const G4double ha = At(a, g), hb = At(b, g);
  if (ha > 0. && hb > 0.) return ha * std::pow(hb / ha, std::log(e / a.e) / std::log(b.e / a.e));
  return ha + (hb - ha) * (e - a.e) / (b.e - a.e);
}

}  // namespace g4scene
