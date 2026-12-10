# -*- coding: utf-8 -*-
import FreeCADGui as Gui


class CADGeometryConverter(Gui.Workbench):
    def __init__(self):
        self.MenuText = "CADGeometryConverter"
        self.ToolTip = "Экспорт геометрии и материалов в Geant4"

    def Initialize(self):
        import Commands
        commands = ["CADConverter_BuildRecognizer", "CADConverter_SetMaterial", "CADConverter_CreateMaterial", "CADConverter_SetDetector", "CADConverter_SceneSettings", "CADConverter_ScoringGrid", "CADConverter_ExportGeometry"]
        self.appendToolbar("CAD Converter", commands)
        self.appendMenu("CAD Converter", commands)

    def ContextMenu(self, recipient):
        self.appendContextMenu("CAD Converter", ["CADConverter_SetMaterial", "CADConverter_CreateMaterial", "CADConverter_SetDetector"])


Gui.addWorkbench(CADGeometryConverter())
