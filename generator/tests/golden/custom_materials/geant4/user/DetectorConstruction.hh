// Этот файл mcscene создал один раз, и дальше он ваш: генератор его не
// перезаписывает, даже с --force. Здесь удобно дописывать то, чего нет в
// scene.json: цвета, свои объёмы, свои детекторы.
//
// Детекторы из scene.json (свойство тела во FreeCAD) подключаются сами —
// generated/GeneratedScoring.hh, результаты в detectors.csv. Здесь — только добавки.
#pragma once

#include "GeneratedDetectorConstruction.hh"

// Пример: свой детектор, в котором Geant4 считает дозу (в detectors.csv он не попадёт —
// для чисел нужен свой RunAction, как в примере B3a; проще задать детектор в scene.json).
// Чтобы включить, поставьте 1 вместо 0 в строке #define ниже и пересоберите.
#ifndef MCSCENE_EXAMPLE_DETECTOR
#define MCSCENE_EXAMPLE_DETECTOR 0
#endif

#if MCSCENE_EXAMPLE_DETECTOR
#include "G4MultiFunctionalDetector.hh"
#include "G4PSDoseDeposit.hh"
#include "G4SDManager.hh"
#endif

namespace custom_materials {   // как в generated/: классы сцены — в пространстве имён сцены

class DetectorConstruction : public GeneratedDetectorConstruction {
 protected:
#if MCSCENE_EXAMPLE_DETECTOR
  // Вызывается после детекторов сцены (в многопоточном режиме — в каждом рабочем потоке).
  // Если у тела уже есть детектор из scene.json, Geant4 подключит оба.
  void ConfigureSD() override {
    // Тело "b_Asphalt_Concrete" — «Кубик 100 мм: Асфальтобетон»; материал: Асфальтобетон, Asphalt_Concrete
    // становится детектором: G4PSDoseDeposit суммирует дозу (энерговыделение / масса) за событие.
    auto* detector = new G4MultiFunctionalDetector("dose_b_Asphalt_Concrete");
    G4SDManager::GetSDMpointer()->AddNewDetector(detector);
    detector->RegisterPrimitive(new G4PSDoseDeposit("dose"));
    SetSensitiveDetector(LV("b_Asphalt_Concrete"), detector);
  }
#endif

  // Вызывается сразу после того, как построены материалы сцены:
  // можно поменять свойства материалов или добавить свои через fReg.AddMaterial.
  void ConfigureMaterials() override {}

  // Вызывается, когда вся геометрия сцены построена. Объёмы сцены доступны
  // по id из scene.json: LV("Body"), материалы — Mat("iron").
  void PostConstruct(G4LogicalVolume* /*world*/) override {}
};

}  // namespace custom_materials
