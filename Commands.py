# -*- coding: utf-8 -*-
import FreeCAD as App
import FreeCADGui as Gui
import Converter
import BuildRecognizer


class BuildRecognizerCommand:
    def GetResources(self):
        return {"MenuText": "Собрать распознаватель",
                "ToolTip": "Сборка C++ через Conan и CMake; сообщения в отдельном окне"}

    def IsActive(self):
        return not BuildRecognizer.is_building() and not Converter.is_recognizer_running()

    def Activated(self):
        if self.IsActive():
            BuildRecognizer.show_build_dialog()


class ExportGeometryCommand:
    def GetResources(self):
        return {"MenuText": "Экспортировать геометрию",
                "ToolTip": "Выбор папки, экспорт BREP, стандартный JSON и генерация проекта через mcscene"}

    def IsActive(self):
        return (App.ActiveDocument is not None and not BuildRecognizer.is_building()
                and not Converter.is_recognizer_running())

    def Activated(self):
        if BuildRecognizer.is_building():
            App.Console.PrintWarning("Дождись завершения сборки распознавателя.\n")
            return
        selected = Gui.Selection.getSelection()
        if not selected:
            App.Console.PrintWarning("Выдели тело или группу для экспорта.\n")
            return
        Converter.inspect_geometry(selected)


class SetMaterialCommand:
    def GetResources(self):
        return {"MenuText": "Материал Geant4…",
                "ToolTip": "Назначить материалы выделенным объектам; сохранить в свойствах Geant4"}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        selected = Gui.Selection.getSelection()
        if not selected:
            App.Console.PrintWarning("Выдели одну или несколько деталей для назначения материала.\n")
            return
        try:
            from MaterialDialog import show_material_dialog
            show_material_dialog(selected)
        except Exception as exc:
            App.Console.PrintError("Материалы Geant4: %s\n" % exc)


class MetadataCommand:
    def __init__(self, kind):
        self.kind = kind

    def GetResources(self):
        return {"MenuText": {"material": "Создать материал…", "detector": "Назначить детектор…"}[self.kind],
                "ToolTip": "Настроить свойства Geant4 выбранных тел"}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        try:
            from Geant4Dialogs import show_dialog
            show_dialog(self.kind, Gui.Selection.getSelection())
        except Exception as error:
            App.Console.PrintError(str(error) + "\n")

Gui.addCommand("CADConverter_CreateMaterial", MetadataCommand("material"))
Gui.addCommand("CADConverter_SetDetector", MetadataCommand("detector"))

Gui.addCommand("CADConverter_ExportGeometry", ExportGeometryCommand())
Gui.addCommand("CADConverter_SetMaterial", SetMaterialCommand())
Gui.addCommand("CADConverter_BuildRecognizer", BuildRecognizerCommand())


class SceneSettingsCommand:
    def GetResources(self):
        return {"MenuText": "Сцена и источник…", "ToolTip": "Материал мира, команды источника и программа mcscene"}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        from Geant4Dialogs import show_scene_settings
        show_scene_settings(App.ActiveDocument)


Gui.addCommand("CADConverter_SceneSettings", SceneSettingsCommand())


class GridCommand:
    def GetResources(self):
        return {"MenuText": "Сетка…", "ToolTip": "Задать шаг сетки детекторов, величины и частицы на весь мир"}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        try:
            from GridDialog import show_grid_dialog
            show_grid_dialog(App.ActiveDocument)
        except Exception as error:
            App.Console.PrintError('Сетка детекторов: ' + str(error) + '\n')


Gui.addCommand("CADConverter_ScoringGrid", GridCommand())
