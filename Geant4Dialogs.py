# -*- coding: utf-8 -*-
"""Editors for material composition and sensitive-volume metadata."""
import json
import FreeCADGui as Gui
try:
    from PySide import QtWidgets
except ImportError:
    from PySide import QtGui as QtWidgets
import CustomMaterials
import Geant4Metadata


class CustomMaterialDialog(QtWidgets.QDialog):
    def __init__(self, targets):
        super().__init__(Gui.getMainWindow())
        self.targets = targets
        self.setWindowTitle('Конструктор материала Geant4')
        self.resize(620, 520)
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.saved = QtWidgets.QComboBox()
        self.saved.addItem('Новый материал…')
        import G4Materials
        self.definitions = G4Materials.load_catalog(targets[0].Document)['custom']
        self.saved.addItems(sorted(self.definitions))
        self.saved.currentTextChanged.connect(self.load_saved)
        form.addRow('Сохранённые в документе', self.saved)
        self.name = QtWidgets.QLineEdit()
        form.addRow('Название', self.name)
        self.identifier = QtWidgets.QLineEdit()
        self.identifier.setPlaceholderText('Автоматически из названия (латиница)')
        form.addRow('ID материала', self.identifier)
        self.name.textChanged.connect(self.suggest_id)
        self.provenance = QtWidgets.QLineEdit()
        form.addRow('Источник состава', self.provenance)
        self.density = QtWidgets.QLineEdit('1')
        form.addRow('Плотность, г/см³', self.density)
        self.state = QtWidgets.QComboBox()
        for title, value in [('Твёрдое', 'solid'), ('Жидкость', 'liquid'), ('Газ', 'gas')]:
            self.state.addItem(title, value)
        form.addRow('Состояние', self.state)
        self.temperature = QtWidgets.QLineEdit()
        self.temperature.setPlaceholderText('Не задана (по умолчанию Geant4)')
        self.temperature_label = QtWidgets.QLabel('Температура, К')
        form.addRow(self.temperature_label, self.temperature)
        self.state.currentIndexChanged.connect(self.update_temperature)
        self.update_temperature()
        self.basis = QtWidgets.QComboBox()
        self.basis.addItem('Массовые доли (сумма = 1)', 'mass')
        self.basis.addItem('Атомное соотношение (например H:2, O:1)', 'atom')
        form.addRow('Состав', self.basis)
        layout.addLayout(form)
        self.table = QtWidgets.QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(['Элемент', 'Доля / число атомов'])
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        row = QtWidgets.QHBoxLayout()
        for title, callback in [('Добавить элемент', self.add_row), ('Убрать строку', self.remove_row), ('Нормировать на 1', self.normalize), ('Удалить материал', self.delete_material)]:
            button = QtWidgets.QPushButton(title)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        self.total_label = QtWidgets.QLabel()
        layout.addWidget(self.total_label)
        label = QtWidgets.QLabel('Материал сохраняется в FCStd и назначается выбранным телам.\nВ режиме атомов коэффициенты переводятся в атомные доли для JSON.')
        label.setWordWrap(True)
        layout.addWidget(label)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.add_row()

    def suggest_id(self, name):
        if self.identifier.isModified() or self.saved.currentText() in self.definitions:
            return
        base = CustomMaterials.material_id(str(name))
        occupied = {value['id'] for value in self.definitions.values()}
        candidate, index = base, 2
        while candidate in occupied:
            suffix = '_' + str(index)
            candidate = base[:64-len(suffix)] + suffix
            index += 1
        self.identifier.setText(candidate)

    def update_temperature(self, *args):
        visible = self.state.currentData() == 'gas'
        self.temperature.setVisible(visible)
        self.temperature_label.setVisible(visible)

    def update_total(self, *args):
        total = sum(self.table.cellWidget(row, 1).value() for row in range(self.table.rowCount())
                    if self.table.cellWidget(row, 1))
        self.total_label.setText('Сумма долей: %.9g' % total)

    def normalize(self):
        total = sum(self.table.cellWidget(row, 1).value() for row in range(self.table.rowCount()))
        if total > 0:
            for row in range(self.table.rowCount()):
                widget = self.table.cellWidget(row, 1)
                widget.setValue(widget.value() / total)

    def delete_material(self):
        try:
            name = str(self.saved.currentText())
            CustomMaterials.delete(self.targets[0].Document, name)
            self.definitions.pop(name, None)
            self.saved.removeItem(self.saved.currentIndex())
        except Exception as error:
            QtWidgets.QMessageBox.warning(self, 'Материал', str(error))

    def add_row(self):
        row = self.table.rowCount()
        self.table.insertRow(row)
        element = QtWidgets.QComboBox()
        element.addItems(CustomMaterials.ELEMENTS)
        amount = QtWidgets.QDoubleSpinBox()
        amount.setDecimals(9)
        amount.setRange(0.000000001, 1000000)
        amount.setValue(1)
        self.table.setCellWidget(row, 0, element)
        self.table.setCellWidget(row, 1, amount)
        amount.valueChanged.connect(self.update_total)
        self.update_total()

    def remove_row(self):
        if self.table.currentRow() >= 0:
            self.table.removeRow(self.table.currentRow())
            self.update_total()

    def load_saved(self, name):
        value = self.definitions.get(str(name))
        if not value:
            self.name.clear()
            self.identifier.clear()
            self.identifier.setModified(False)
            self.provenance.clear()
            self.density.setText('1')
            self.state.setCurrentIndex(0)
            self.temperature.clear()
            self.table.setRowCount(0)
            self.add_row()
            return
        self.name.setText(value['name'])
        self.identifier.setText(value['id'])
        self.identifier.setModified(False)
        self.provenance.setText(value.get('provenance', ''))
        self.density.setText(str(value['density']))
        self.temperature.setText(str(value.get('extensions', {}).get('JINR_gas', {}).get('temperature_K', '')))
        self.state.setCurrentIndex(self.state.findData(value['state']))
        # Stored atom fractions can be edited as mass-independent atom ratios;
        # switching to mass would change their physical interpretation.
        self.basis.setCurrentIndex(self.basis.findData(value['composition']['basis']))
        self.table.setRowCount(0)
        for row, component in enumerate(value['composition']['components']):
            self.add_row()
            self.table.cellWidget(row, 0).setCurrentText(component['element'])
            self.table.cellWidget(row, 1).setValue(component['fraction'])

    def save(self):
        try:
            rows = [{'element': str(self.table.cellWidget(row, 0).currentText()),
                     'fraction': self.table.cellWidget(row, 1).value()} for row in range(self.table.rowCount())]
            basis = str(self.basis.currentData())
            if basis == 'atom':
                total = sum(row['fraction'] for row in rows)
                if total <= 0:
                    raise ValueError('Добавь элементы состава.')
                for row in rows:
                    row['fraction'] /= total
            CustomMaterials.save_and_assign(self.targets, {
                'id': self.identifier.text().strip(), 'name': self.name.text().strip(),
                'density': float(self.density.text()), 'provenance': self.provenance.text().strip(),
                'state': str(self.state.currentData()), 'composition': {'basis': basis, 'components': rows},
                **({'extensions': {'JINR_gas': {'temperature_K': float(self.temperature.text())}}}
                   if self.state.currentData() == 'gas' and self.temperature.text().strip() else {})},
                original_name=str(self.saved.currentText()) if str(self.saved.currentText()) in self.definitions else None)
            self.accept()
        except Exception as error:
            QtWidgets.QMessageBox.warning(self, 'Материал', str(error))


class DetectorDialog(QtWidgets.QDialog):
    def __init__(self, targets):
        super().__init__(Gui.getMainWindow())
        self.targets = targets
        self.setWindowTitle('Детектор Geant4 — выбранные тела')
        layout = QtWidgets.QFormLayout(self)
        self.enabled = QtWidgets.QCheckBox('Чувствительный объём')
        self.enabled.setChecked(bool(getattr(targets[0], 'Geant4Sensitive', True)))
        layout.addRow(self.enabled)
        self.name = QtWidgets.QLineEdit(str(getattr(targets[0], 'Geant4DetectorName', 'Detector_' + targets[0].Name)))
        layout.addRow('Имя детектора', self.name)
        existing = list(getattr(targets[0], 'Geant4DetectorQuantities', ['energy_deposit', 'dose']))
        self.quantity_checks = {}
        for key, label in Geant4Metadata.QUANTITY_LABELS:
            check = QtWidgets.QCheckBox(label + ' (' + key + ')')
            check.setChecked(key in existing)
            self.quantity_checks[key] = check
            layout.addRow(check)
        from ConversionWidget import ConversionWidget
        saved_conversion = json.loads(str(getattr(targets[0], 'Geant4DetectorConversion', json.dumps(Geant4Metadata.DEFAULT_CONVERSION))))
        self.conversion = ConversionWidget(saved_conversion)
        layout.addRow(self.conversion)
        self.quantity_checks['effective_dose'].toggled.connect(self.update_spectrum)
        self.particle_checks = {}
        selected = list(getattr(targets[0], 'Geant4DetectorParticles', ['all']))
        particles_widget = QtWidgets.QWidget()
        particles_layout = QtWidgets.QHBoxLayout(particles_widget)
        particles_layout.setContentsMargins(0, 0, 0, 0)
        for particle in Geant4Metadata.PARTICLES:
            check = QtWidgets.QCheckBox(particle)
            check.setChecked(particle in selected)
            self.particle_checks[particle] = check
            particles_layout.addWidget(check)
            check.toggled.connect(lambda checked, p=particle: self.particle_changed(p, checked))
        layout.addRow('Частицы', particles_widget)
        self.other_particles = QtWidgets.QLineEdit(', '.join(p for p in selected if p not in Geant4Metadata.PARTICLES))
        self.other_particles.setPlaceholderText('Имена Geant4 через запятую')
        layout.addRow('Другие частицы', self.other_particles)
        note = QtWidgets.QLabel('Каждая выбранная величина считается отдельно для каждой выбранной частицы. all — все частицы.')
        note.setWordWrap(True)
        layout.addRow(note)
        self.spectrum_widget = QtWidgets.QGroupBox('Параметры спектра')
        spectrum_layout = QtWidgets.QFormLayout(self.spectrum_widget)
        saved = json.loads(str(getattr(targets[0], 'Geant4DetectorSpectrum', json.dumps(Geant4Metadata.DEFAULT_SPECTRUM))))
        self.minimum = QtWidgets.QLineEdit(str(saved['min_MeV']))
        self.maximum = QtWidgets.QLineEdit(str(saved['max_MeV']))
        self.bins = QtWidgets.QSpinBox()
        self.bins.setRange(1, 2147483647)
        self.bins.setValue(saved['bins'])
        self.scale = QtWidgets.QComboBox()
        self.scale.addItems(['log', 'linear'])
        self.scale.setCurrentText(saved['scale'])
        spectrum_layout.addRow('min_MeV', self.minimum)
        spectrum_layout.addRow('max_MeV', self.maximum)
        spectrum_layout.addRow('Число бинов', self.bins)
        spectrum_layout.addRow('Шкала', self.scale)
        layout.addRow(self.spectrum_widget)
        self.quantity_checks['spectrum'].toggled.connect(self.update_spectrum)
        self.enabled.toggled.connect(self.update_spectrum)
        self.update_spectrum()
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def particle_changed(self, particle, checked):
        pass

    def update_spectrum(self, *args):
        self.spectrum_widget.setEnabled(self.enabled.isChecked() and self.quantity_checks['spectrum'].isChecked())
        self.conversion.setVisible(self.quantity_checks['effective_dose'].isChecked())
        self.conversion.setEnabled(self.enabled.isChecked())

    def save(self):
        try:
            quantities = [key for key, widget in self.quantity_checks.items() if widget.isChecked()]
            particles = [key for key, widget in self.particle_checks.items() if widget.isChecked()]
            particles += [p.strip() for p in self.other_particles.text().split(',') if p.strip()]
            spectrum = None
            if 'spectrum' in quantities:
                spectrum = {'min_MeV': float(self.minimum.text()), 'max_MeV': float(self.maximum.text()),
                            'bins': self.bins.value(), 'scale': self.scale.currentText()}
            Geant4Metadata.assign_detector(self.targets, self.enabled.isChecked(), self.name.text().strip(),
                                           quantities, particles, spectrum,
                                           self.conversion.definition() if 'effective_dose' in quantities else None)
            self.accept()
        except Exception as error:
            QtWidgets.QMessageBox.warning(self, 'Детектор', str(error))


def show_dialog(kind, selected):
    import G4Materials
    targets = list({(o.Document.Name, o.Name): o for o in map(G4Materials.assignment_target, selected)}.values())
    if not targets or len({o.Document.Name for o in targets}) != 1:
        raise ValueError('Выдели тела одного документа.')
    dialog = {'material': CustomMaterialDialog, 'detector': DetectorDialog}[kind](targets)
    execute = getattr(dialog, 'exec', None) or dialog.exec_
    try:
        return execute()
    finally:
        dialog.deleteLater()


class SceneSettingsDialog(QtWidgets.QDialog):
    def __init__(self, doc):
        super().__init__(Gui.getMainWindow())
        import SceneSettings
        import G4Materials
        self.doc = doc
        self.setWindowTitle('Сцена и источник Geant4')
        self.resize(700, 500)
        value = SceneSettings.read(doc)
        layout = QtWidgets.QFormLayout(self)
        self.world = QtWidgets.QComboBox()
        catalog = G4Materials.load_catalog(doc)
        for name in catalog['names']:
            self.world.addItem(name + (' [свой]' if name in catalog.get('custom', {}) else ''), name)
        self.world.setCurrentIndex(self.world.findData(value.get('world_material', 'G4_AIR')))
        layout.addRow('Материал мира', self.world)
        self.source = QtWidgets.QPlainTextEdit(value.get('source_commands', ''))
        self.source.setPlaceholderText('/gps/particle neutron\n/gps/energy 1 MeV')
        layout.addRow('Источник частиц (команды Geant4)', self.source)
        self.mcscene = QtWidgets.QLineEdit(value.get('mcscene', 'mcscene'))
        self.mcscene.setPlaceholderText('mcscene или полный путь к исполняемому файлу')
        layout.addRow('Программа mcscene', self.mcscene)
        self.freecad_python = QtWidgets.QLineEdit(value.get('freecad_python', ''))
        self.freecad_python.setPlaceholderText('Автоматически для AppImage; иначе Python с FreeCAD')
        layout.addRow('Python FreeCAD / AppImage', self.freecad_python)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def save(self):
        import SceneSettings
        SceneSettings.save(self.doc, {'world_material': self.world.currentData(),
                                     'source_commands': self.source.toPlainText(),
                                     'mcscene': self.mcscene.text().strip() or 'mcscene',
                                     'freecad_python': self.freecad_python.text().strip()})
        self.accept()


def show_scene_settings(doc):
    dialog = SceneSettingsDialog(doc)
    execute = getattr(dialog, 'exec', None) or dialog.exec_
    try:
        return execute()
    finally:
        dialog.deleteLater()
