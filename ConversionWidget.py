# -*- coding: utf-8 -*-
"""Shared irradiation geometry selector for body and grid effective dose."""
try:
    from PySide import QtWidgets
except ImportError:
    from PySide import QtGui as QtWidgets
import Geant4Metadata as Metadata


class ConversionWidget(QtWidgets.QGroupBox):
    def __init__(self, value=None):
        super().__init__('Эффективная доза — геометрия облучения')
        value = Metadata.validate_conversion(value if value is not None else Metadata.DEFAULT_CONVERSION)
        layout = QtWidgets.QFormLayout(self)
        layout.addRow('Стандарт', QtWidgets.QLabel('ICRP-116'))
        self.geometry = QtWidgets.QComboBox()
        self.geometry.addItems(Metadata.CONVERSION_GEOMETRIES)
        self.geometry.setCurrentText(value['geometry'])
        layout.addRow('Геометрия облучения', self.geometry)

    def definition(self):
        return {'standard': 'ICRP-116', 'geometry': self.geometry.currentText()}
