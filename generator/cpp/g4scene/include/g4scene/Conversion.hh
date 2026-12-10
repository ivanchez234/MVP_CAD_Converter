// Коэффициенты «флюенс -> эффективная доза» (ICRP-116): таблица из CSV и интерполяция.
//
// Таблица — файл conversion_coefficients.csv рядом с программой (CMake кладёт его в папку
// сборки из g4scene/data/): по строке на точку «частица, энергия, коэффициенты для геометрий
// облучения», пЗв·см². Эффективная доза = флюенс (1/см²) × коэффициент при энергии частицы.
#pragma once

#include <atomic>
#include <istream>
#include <map>
#include <vector>

#include "G4String.hh"
#include "G4Types.hh"

namespace g4scene {

// Геометрия облучения ICRP-116; kWorst — наибольший из AP, PA, ISO (как в модели фотоинжектора).
enum class Geometry { kAP, kPA, kLLAT, kRLAT, kROT, kISO, kWorst };

// "AP", "PA", "LLAT", "RLAT", "ROT", "ISO", "WORST" -> Geometry; другое имя — G4Exception.
Geometry ParseGeometry(const G4String& name);

class ConversionTable {
 public:
  // Таблица программы: читается один раз из conversion_coefficients.csv в текущей папке.
  // Нет файла — G4Exception; тестовая таблица (слово TEST в первой строке) — предупреждение.
  static const ConversionTable& Get();

  // Разобрать таблицу из потока (source — для сообщений). Для тестов и для Get().
  ConversionTable(std::istream& in, const G4String& source);

  // Коэффициент, пЗв·см²: частица — имя Geant4, энергия — кинетическая, МэВ.
  // Между точками — линейно в логарифмах; частицы нет в таблице или энергия ниже первой
  // точки — 0; выше последней — последнее значение (один раз предупреждение).
  G4double Value(const G4String& particle, G4double energyMeV, Geometry g) const;

  G4bool Has(const G4String& particle) const { return fTable.count(particle) != 0; }
  G4bool IsTest() const { return fTest; }

 private:
  struct Point {
    G4double e;     // МэВ
    G4double h[6];  // AP, PA, LLAT, RLAT, ROT, ISO
  };
  static G4double At(const Point& p, Geometry g);

  std::map<G4String, std::vector<Point>> fTable;
  G4bool fTest = false;
  G4String fSource;
  mutable std::atomic<bool> fWarnedAbove{false};
};

}  // namespace g4scene
