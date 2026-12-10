# -*- coding: utf-8 -*-
"""World scoring grid editor. No FreeCAD geometry is created."""
import FreeCADGui as Gui
try:
    from PySide import QtWidgets
except ImportError:
    from PySide import QtGui as QtWidgets
import Geant4Metadata as Metadata
import ScoringGrid


class GridDialog(QtWidgets.QDialog):
    def __init__(self, doc):
        super().__init__(Gui.getMainWindow())
        self.doc = doc
        self.setWindowTitle('Сетка детекторов Geant4')
        self.resize(660, 560)
        saved = ScoringGrid.read(doc)
        value = saved or ScoringGrid.DEFAULT
        layout = QtWidgets.QVBoxLayout(self)
        self.enabled = QtWidgets.QCheckBox('Включить сетку детекторов')
        self.enabled.setChecked(saved is not None)
        layout.addWidget(self.enabled)
        self.fields = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(self.fields)
        form.setContentsMargins(0, 0, 0, 0)
        self.name = QtWidgets.QLineEdit(value['name'])
        form.addRow('Имя сетки', self.name)
        self.whole_world = QtWidgets.QCheckBox('Весь мир Geant4')
        region = value.get('region')
        self.whole_world.setChecked(not isinstance(region, dict))
        form.addRow('Область', self.whole_world)
        self.region_fields = QtWidgets.QGroupBox('Область в мировых координатах')
        region_form = QtWidgets.QFormLayout(self.region_fields)
        region = region if isinstance(region, dict) else {}
        self.region_center, self.region_size = [], []
        for title, values, widgets in [('Центр', region.get('center', [0, 0, 0]), self.region_center),
                                       ('Полный размер', region.get('size', [1000, 1000, 1000]), self.region_size)]:
            for axis, number in zip('XYZ', values):
                widget = QtWidgets.QLineEdit(str(number))
                widgets.append(widget)
                region_form.addRow(title + ' ' + axis + ', мм', widget)
        form.addRow(self.region_fields)
        self.whole_world.toggled.connect(self.update_fields)
        self.steps = []
        for axis, number in zip('XYZ', value['step_mm']):
            widget = QtWidgets.QLineEdit(str(number))
            self.steps.append(widget)
            form.addRow('Шаг ' + axis + ', мм', widget)
        note = QtWidgets.QLabel('Сетка накладывается на геометрию и не требует рисовать отдельные тела. '
                                'Число ячеек определяется генератором по размеру мира и заданному шагу.')
        note.setWordWrap(True)
        form.addRow(note)
        self.quantities = {}
        for key, label in Metadata.QUANTITY_LABELS:
            check = QtWidgets.QCheckBox(label + ' (' + key + ')')
            check.setChecked(key in value['quantities'])
            self.quantities[key] = check
            form.addRow(check)
        from ConversionWidget import ConversionWidget
        self.conversion = ConversionWidget(value.get('conversion'))
        form.addRow(self.conversion)
        self.particles = {}
        particles = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(particles)
        row.setContentsMargins(0, 0, 0, 0)
        for key in Metadata.PARTICLES:
            check = QtWidgets.QCheckBox(key)
            check.setChecked(key in value['particles'])
            self.particles[key] = check
            row.addWidget(check)
        form.addRow('Частицы', particles)
        self.other_particles = QtWidgets.QLineEdit(', '.join(p for p in value['particles'] if p not in Metadata.PARTICLES))
        self.other_particles.setPlaceholderText('Другие имена Geant4 через запятую')
        form.addRow('Другие частицы', self.other_particles)
        self.spectrum = QtWidgets.QGroupBox('Параметры спектра')
        spectrum_form = QtWidgets.QFormLayout(self.spectrum)
        spectrum = value.get('spectrum', Metadata.DEFAULT_SPECTRUM)
        self.minimum = QtWidgets.QLineEdit(str(spectrum['min_MeV']))
        self.maximum = QtWidgets.QLineEdit(str(spectrum['max_MeV']))
        self.bins = QtWidgets.QSpinBox()
        self.bins.setRange(1, 2147483647)
        self.bins.setValue(spectrum['bins'])
        self.scale = QtWidgets.QComboBox()
        self.scale.addItems(['log', 'linear'])
        self.scale.setCurrentText(spectrum['scale'])
        spectrum_form.addRow('min_MeV', self.minimum)
        spectrum_form.addRow('max_MeV', self.maximum)
        spectrum_form.addRow('Число бинов', self.bins)
        spectrum_form.addRow('Шкала', self.scale)
        form.addRow(self.spectrum)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.fields)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        layout.addWidget(scroll, 1)
        self.enabled.toggled.connect(self.update_fields)
        self.quantities['spectrum'].toggled.connect(self.update_fields)
        self.quantities['effective_dose'].toggled.connect(self.update_fields)
        self.update_fields()
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def update_fields(self, *args):
        self.fields.setEnabled(self.enabled.isChecked())
        self.spectrum.setEnabled(self.quantities['spectrum'].isChecked())
        self.conversion.setVisible(self.quantities['effective_dose'].isChecked())
        self.region_fields.setVisible(not self.whole_world.isChecked())

    def definition(self):
        result = {
            'name': self.name.text().strip(),
            'step_mm': [float(field.text()) for field in self.steps],
            'quantities': [key for key, widget in self.quantities.items() if widget.isChecked()],
            'particles': [key for key, widget in self.particles.items() if widget.isChecked()]
                         + [p.strip() for p in self.other_particles.text().split(',') if p.strip()],
        }
        if 'spectrum' in result['quantities']:
            result['spectrum'] = {'min_MeV': float(self.minimum.text()), 'max_MeV': float(self.maximum.text()),
                                  'bins': self.bins.value(), 'scale': self.scale.currentText()}
        if 'effective_dose' in result['quantities']:
            result['conversion'] = self.conversion.definition()
        if not self.whole_world.isChecked():
            result['region'] = {'center': [float(w.text()) for w in self.region_center],
                                'size': [float(w.text()) for w in self.region_size]}
        return ScoringGrid.validate(result)

    def save(self):
        try:
            ScoringGrid.save(self.doc, self.enabled.isChecked(), self.definition() if self.enabled.isChecked() else None)
            self.accept()
        except Exception as error:
            QtWidgets.QMessageBox.warning(self, 'Сетка детекторов', str(error))


def show_grid_dialog(doc):
    dialog = GridDialog(doc)
    execute = getattr(dialog, 'exec', None) or dialog.exec_
    try:
        return execute()
    finally:
        dialog.deleteLater()
