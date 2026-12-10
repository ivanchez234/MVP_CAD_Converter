# -*- coding: utf-8 -*-
"""Material chooser; uses FreeCAD's bundled PySide, no external Qt dependency."""
import FreeCADGui as Gui
try:
    from PySide import QtCore, QtWidgets
except ImportError:
    from PySide import QtCore, QtGui as QtWidgets
import G4Materials as Materials

_dialog = None


class MaterialDialog(QtWidgets.QDialog):
    def __init__(self, selected):
        super().__init__(Gui.getMainWindow())
        self.setWindowTitle("Материалы Geant4")
        self.resize(860, 650)
        self.catalog = Materials.load_catalog(selected[0].Document if selected else None)
        self.targets = []
        seen = set()
        for obj in selected:
            target = Materials.assignment_target(obj)
            key = (target.Document.Name, target.Name)
            if key not in seen:
                seen.add(key)
                self.targets.append(target)
        if len({o.Document.Name for o in self.targets}) > 1:
            raise ValueError("Выдели объекты одного документа.")
        layout = QtWidgets.QVBoxLayout(self)
        note = QtWidgets.QLabel(
            "Для каждой детали выбери материал в таблице. Для Pad/Pocket материал назначается всему Body.\n"
            "Назначение появится в свойствах объекта: Geant4 → G4Material.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.table = QtWidgets.QTableWidget(len(self.targets), 2)
        self.table.setHorizontalHeaderLabels(["Объект", "Материал Geant4"])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 320)
        self.combos = []
        for row, obj in enumerate(self.targets):
            item = QtWidgets.QTableWidgetItem("%s (%s)" % (obj.Label, obj.Name))
            item.setFlags(item.flags() & ~QtCore.Qt.ItemIsEditable)
            self.table.setItem(row, 0, item)
            combo = QtWidgets.QComboBox()
            combo.setEditable(True)
            combo.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
            combo.setMaxVisibleItems(18)
            self._fill_combo(combo, Materials.effective_material(obj) or str(getattr(obj, 'Material', '')).strip() or Materials.UNASSIGNED)
            combo.currentTextChanged.connect(self._mark_pending)
            self.table.setCellWidget(row, 1, combo)
            self.combos.append(combo)
        if self.targets:
            self.table.selectRow(0)
        layout.addWidget(self.table, 2)
        self.catalog_info = QtWidgets.QLabel()
        self.catalog_info.setWordWrap(True)
        layout.addWidget(self.catalog_info)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Поиск: алюминий, медь, steel, vacuum, G4_…")
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        self.list = QtWidgets.QListWidget()
        self.list.itemDoubleClicked.connect(lambda item: self._use_found())
        layout.addWidget(self.list, 1)
        row = QtWidgets.QHBoxLayout()
        use = QtWidgets.QPushButton("Выбранный материал → отмеченным строкам")
        use.clicked.connect(self._use_found)
        row.addWidget(use)
        layout.addLayout(row)
        hint = QtWidgets.QLabel(
            "«Не задан» не заменяется воздухом автоматически. G4_Fe — железо; "
            "G4_STAINLESS-STEEL — нержавеющая сталь. Отверстие заполняется материалом окружающего объёма Geant4.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        buttons = QtWidgets.QHBoxLayout()
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        buttons.addWidget(self.status, 1)
        apply_button = QtWidgets.QPushButton("Применить")
        apply_button.clicked.connect(self._apply)
        buttons.addWidget(apply_button)
        close_button = QtWidgets.QPushButton("Закрыть")
        close_button.clicked.connect(self.reject)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)
        self._refresh_catalog()

    def _fill_combo(self, combo, current):
        combo.clear()
        combo.addItems([Materials.UNASSIGNED] + self.catalog["names"])
        if current not in [Materials.UNASSIGNED] + self.catalog["names"]:
            combo.addItem(current)  # never silently replace a saved assignment
        for index in range(combo.count()):
            if combo.itemText(index) in self.catalog.get('custom', {}):
                combo.setItemData(index, 'Свой материал документа', QtCore.Qt.ToolTipRole)
        combo.setCurrentIndex(combo.findText(current))
        completer = QtWidgets.QCompleter(combo.model(), combo)
        completer.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
        completer.setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        if hasattr(completer, "setFilterMode"):
            completer.setFilterMode(QtCore.Qt.MatchContains)
        combo.setCompleter(completer)

    def _mark_pending(self, text):
        if hasattr(self, "status"):
            self.status.setText("Есть несохранённые назначения. Нажми «Применить».")

    def _refresh_catalog(self):
        self.catalog_info.setText("NIST Geant4 %s и материалы документа · всего: %d. "
                                  "Поиск ниже учитывает русские названия основных материалов."
                                  % (self.catalog.get("geant4_version", "(версия не указана)"),
                                     len(self.catalog["names"])))
        self._filter(self.search.text())

    def _filter(self, text):
        query = str(text).casefold().strip()
        self.list.clear()
        for name in self.catalog["names"]:
            alias = Materials.ALIASES.get(name, "")
            if query and query not in (name + " " + alias).casefold():
                continue
            item = QtWidgets.QListWidgetItem(name + (" [свой]" if name in self.catalog.get("custom", {}) else "") + (" — " + alias if alias else ""))
            item.setData(QtCore.Qt.UserRole, name)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _use_found(self):
        item = self.list.currentItem()
        rows = {index.row() for index in self.table.selectionModel().selectedRows()}
        if item is None or not rows:
            self.status.setText("Выбери материал в списке и строки объектов в таблице.")
            return
        name = str(item.data(QtCore.Qt.UserRole))
        for row in rows:
            self.combos[row].setCurrentIndex(self.combos[row].findText(name))
        self.status.setText("Нажми «Применить», чтобы сохранить назначения.")

    def _apply(self):
        try:
            assignments = [(obj, str(combo.currentText()).strip())
                           for obj, combo in zip(self.targets, self.combos)]
            count = Materials.assign_materials(assignments, self.catalog)
            self.status.setText("Сохранено объектов: %d. Сохрани документ FreeCAD для сохранения в FCStd." % count)
        except Exception as exc:
            self.status.setText("Назначения не сохранены: " + str(exc))
            QtWidgets.QMessageBox.warning(self, "Материалы Geant4", str(exc))


def show_material_dialog(selected):
    global _dialog
    # Modal lifetime prevents editing the selection/document behind a stale table.
    _dialog = MaterialDialog(selected)
    try:
        execute = getattr(_dialog, "exec", None) or _dialog.exec_
        return execute()
    finally:
        _dialog.deleteLater()
        _dialog = None
