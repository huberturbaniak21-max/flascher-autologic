import sys
from collections import deque
from datetime import datetime

import pyqtgraph as pg
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from autologic_ms4x.domain.models import EcuType
from autologic_ms4x.ecu.simulator import SIMULATED_CHANNELS, SimulatorAdapter
from autologic_ms4x.services.diagnostics import DiagnosticHistory
from autologic_ms4x.services.logger import ParameterLogger


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AUTO_LOGIC MS4X | Symulator offline")
        self.resize(1180, 800)
        self.adapter = SimulatorAdapter(EcuType.MS43)
        self.logger = ParameterLogger()
        self.diagnostic_history = DiagnosticHistory()
        self.recording = False
        self.history = {key: deque(maxlen=240) for key, _, _ in SIMULATED_CHANNELS}
        self.sample_number = 0

        root = QWidget()
        layout = QVBoxLayout(root)

        heading = QLabel("AUTO_LOGIC MS4X")
        heading.setStyleSheet(
            "font-size:22px;font-weight:700;padding:12px;background:#202936;color:#ffffff;"
        )
        layout.addWidget(heading)

        safety = QLabel(
            "TRYB SYMULACJI OFFLINE — brak połączenia z samochodem. "
            "Kanały i wpisy SIM-DTC są syntetyczne. Żadna komenda nie jest wysyłana do ECU."
        )
        safety.setWordWrap(True)
        safety.setStyleSheet("color:#8a2c20;font-weight:700;padding:8px;background:#fff2ef;")
        layout.addWidget(safety)

        selector_row = QHBoxLayout()
        selector_row.addWidget(QLabel("Profil symulacji:"))
        self.ecu_selector = QComboBox()
        self.ecu_selector.addItem("MS42 — symulator", EcuType.MS42)
        self.ecu_selector.addItem("MS43 — symulator", EcuType.MS43)
        self.ecu_selector.blockSignals(True)
        self.ecu_selector.setCurrentIndex(1)
        self.ecu_selector.blockSignals(False)
        self.ecu_selector.currentIndexChanged.connect(lambda _index: self.change_ecu())
        selector_row.addWidget(self.ecu_selector)
        selector_row.addStretch()
        mode = QLabel("Interfejsy DS2/K-line i K+DCAN: niezaimplementowane")
        selector_row.addWidget(mode)
        layout.addLayout(selector_row)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._logger_tab(), "Logger")
        self.tabs.addTab(self._diagnostics_tab(), "Diagnostyka")
        self.tabs.addTab(self._adaptations_tab(), "Adaptacje i obsługa ECU")
        layout.addWidget(self.tabs)
        self.setCentralWidget(root)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(500)
        self.refresh()
        self.refresh_diagnostics()

    def _logger_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        controls = QHBoxLayout()
        self.record_button = QPushButton("Rozpocznij sesję")
        self.record_button.clicked.connect(self.toggle_recording)
        controls.addWidget(self.record_button)
        export = QPushButton("Zapisz CSV")
        export.clicked.connect(self.export_csv)
        controls.addWidget(export)
        clear = QPushButton("Wyczyść sesję")
        clear.clicked.connect(self.clear_log)
        controls.addWidget(clear)
        controls.addStretch()
        layout.addLayout(controls)

        selector = QGroupBox("Kanały demonstracyjne — nie są mapowaniem MS42/MS43")
        checks = QHBoxLayout(selector)
        self.parameter_checks: dict[str, QCheckBox] = {}
        for index, (key, label, _unit) in enumerate(SIMULATED_CHANNELS):
            checkbox = QCheckBox(f"{label} ({key})")
            checkbox.setChecked(index < 3)
            self.parameter_checks[key] = checkbox
            checks.addWidget(checkbox)
        layout.addWidget(selector)

        self.value_table = QTableWidget(len(SIMULATED_CHANNELS), 5)
        self.value_table.setHorizontalHeaderLabels(
            ["Kanał", "Bieżąca wartość", "Jednostka", "Min", "Max"]
        )
        self.value_table.verticalHeader().setVisible(False)
        self.value_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.value_table)

        self.plot = pg.PlotWidget()
        self.plot.setBackground("#111820")
        self.plot.showGrid(x=True, y=True, alpha=0.25)
        self.plot.addLegend()
        self.plot.setLabel("left", "Wartość syntetyczna", units="j.u.")
        self.plot.setLabel("bottom", "Próbka")
        palette = ["#4da3ff", "#ff9f43", "#2ecc71", "#bd7bff", "#f15b74", "#d8d85c"]
        self.curves = {
            key: self.plot.plot(pen=pg.mkPen(palette[index], width=2), name=label)
            for index, (key, label, _unit) in enumerate(SIMULATED_CHANNELS)
        }
        layout.addWidget(self.plot, 1)
        self.record_status = QLabel("Sesja zatrzymana; statystyki pojawią się dla wybranych kanałów.")
        layout.addWidget(self.record_status)
        return page

    def _diagnostics_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        note = QLabel(
            "Widok prezentuje tylko syntetyczne dane. Nie zawiera dekodera BMW, "
            "rzeczywistej identyfikacji ECU ani komunikacji DS2/K-line lub K+DCAN."
        )
        note.setWordWrap(True)
        layout.addWidget(note)

        identity_group = QGroupBox("Identyfikacja sterownika")
        identity_form = QFormLayout(identity_group)
        self.identity_ecu = QLabel("—")
        self.identity_hw = QLabel("Brak danych")
        self.identity_sw = QLabel("Brak danych")
        self.identity_version = QLabel("Brak danych")
        self.identity_note = QLabel("—")
        identity_form.addRow("Profil:", self.identity_ecu)
        identity_form.addRow("Numer HW:", self.identity_hw)
        identity_form.addRow("Numer SW:", self.identity_sw)
        identity_form.addRow("Wersja SW:", self.identity_version)
        identity_form.addRow("Uwagi:", self.identity_note)
        layout.addWidget(identity_group)

        self.dtc_table = QTableWidget(0, 4)
        self.dtc_table.setHorizontalHeaderLabels(["Kod demonstracyjny", "Opis", "Status", "Źródło"])
        self.dtc_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.dtc_table.verticalHeader().setVisible(False)
        layout.addWidget(self.dtc_table, 1)

        actions = QHBoxLayout()
        read_button = QPushButton("Odczytaj dane symulatora")
        read_button.clicked.connect(self.refresh_diagnostics)
        actions.addWidget(read_button)
        clear_button = QPushButton("Wyczyść wpisy symulowane")
        clear_button.clicked.connect(self.clear_simulated_dtcs)
        actions.addWidget(clear_button)
        report_button = QPushButton("Zapisz raport JSON")
        report_button.clicked.connect(self.export_diagnostic_report)
        actions.addWidget(report_button)
        actions.addStretch()
        layout.addLayout(actions)

        self.io_status = QLabel("Statusy wejść/wyjść: niedostępne — brak zweryfikowanego mapowania.")
        self.io_status.setWordWrap(True)
        layout.addWidget(self.io_status)
        self.diagnostic_history_label = QLabel("Historia odczytów DTC: 0")
        layout.addWidget(self.diagnostic_history_label)
        self.diagnostic_history_table = QTableWidget(0, 6)
        self.diagnostic_history_table.setHorizontalHeaderLabels(
            ["Czas odczytu", "Profil", "Kod", "Opis", "Status", "Źródło"]
        )
        self.diagnostic_history_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.diagnostic_history_table.verticalHeader().setVisible(False)
        layout.addWidget(self.diagnostic_history_table, 1)
        return page

    def _adaptations_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        notice = QLabel(
            "Nie dodano żadnych procedur adaptacji, ponieważ nie ma jeszcze "
            "zweryfikowanej procedury przypisanej osobno do MS42 lub MS43. "
            "W tym widoku nie ma przycisków wykonujących adaptację."
        )
        notice.setWordWrap(True)
        notice.setStyleSheet("font-weight:700;padding:8px;background:#fff2ef;")
        layout.addWidget(notice)

        self.support_table = QTableWidget(0, 4)
        self.support_table.setHorizontalHeaderLabels(
            ["Funkcja", "ECU", "Status", "Podstawa / uwagi"]
        )
        self.support_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.support_table.verticalHeader().setVisible(False)
        layout.addWidget(self.support_table)

        conditions = QLabel(
            "Warunki adaptacji: brak potwierdzonych procedur i wymagań. "
            "Obsługa rzeczywistego ECU pozostaje wyłączona do czasu weryfikacji dokumentacji."
        )
        conditions.setWordWrap(True)
        layout.addWidget(conditions)
        self.refresh_support()
        return page

    def change_ecu(self):
        ecu_type = self.ecu_selector.currentData()
        self.adapter = SimulatorAdapter(ecu_type)
        self.recording = False
        self.record_button.setText("Rozpocznij sesję")
        self.logger.clear()
        self.diagnostic_history.clear()
        self.history = {key: deque(maxlen=240) for key, _, _ in SIMULATED_CHANNELS}
        self.sample_number = 0
        self.record_status.setText("Zmieniono profil symulacji; rozpocznij nową sesję.")
        self.refresh_diagnostics()
        self.refresh_support()

    def refresh(self):
        parameters = self.adapter.read_parameters()
        selected = {key for key, checkbox in self.parameter_checks.items() if checkbox.isChecked()}
        self.logger.capture(parameters, selected, self.adapter.ecu_type.value, recording=self.recording)
        self.sample_number += 1

        for row, item in enumerate(parameters):
            self.value_table.setItem(row, 0, QTableWidgetItem(item.label))
            self.value_table.setItem(row, 1, QTableWidgetItem(f"{item.value:.2f}"))
            self.value_table.setItem(row, 2, QTableWidgetItem(item.unit))
            minimum = self.logger.minimum.get(item.key) if item.key in selected else None
            maximum = self.logger.maximum.get(item.key) if item.key in selected else None
            self.value_table.setItem(row, 3, QTableWidgetItem("—" if minimum is None else f"{minimum:.2f}"))
            self.value_table.setItem(row, 4, QTableWidgetItem("—" if maximum is None else f"{maximum:.2f}"))

            if item.key in selected:
                self.history[item.key].append(item.value)
                self.curves[item.key].setData(list(self.history[item.key]))
            else:
                self.curves[item.key].setData([])

        if self.recording:
            self.record_status.setText(
                f"Nagrywanie symulacji aktywne: {len(self.logger.rows)} próbek; "
                f"profil {self.adapter.ecu_type.value}."
            )

    def refresh_diagnostics(self):
        snapshot = self.diagnostic_history.capture(self.adapter)
        self.identity_ecu.setText(self.adapter.ecu_type.value + " — symulator")
        identity = snapshot["identity"]
        self.identity_hw.setText(identity["hardware_number"] or "Niedostępny w symulatorze")
        self.identity_sw.setText(identity["software_number"] or "Niedostępny w symulatorze")
        self.identity_version.setText(identity["software_version"] or "Niedostępna w symulatorze")
        self.identity_note.setText(identity["note"])

        dtcs = snapshot["dtcs"]
        self.dtc_table.setRowCount(len(dtcs))
        for row, dtc in enumerate(dtcs):
            values = (dtc["code"], dtc["description"], dtc["status"], dtc["source"])
            for column, value in enumerate(values):
                self.dtc_table.setItem(row, column, QTableWidgetItem(value))

        io_status = snapshot["io_status"]
        if io_status:
            self.io_status.setText("Statusy wejść/wyjść: " + ", ".join(f"{key}: {value}" for key, value in io_status.items()))
        else:
            self.io_status.setText("Statusy wejść/wyjść: niedostępne — brak zweryfikowanego mapowania.")
        history_rows = self.diagnostic_history.history_rows()
        self.diagnostic_history_label.setText(
            f"Historia odczytów DTC: {len(self.diagnostic_history.snapshots)}"
        )
        self.diagnostic_history_table.setRowCount(len(history_rows))
        for row, entry in enumerate(history_rows):
            values = (
                entry["captured_at"],
                entry["ecu_type"],
                entry["code"],
                entry["description"],
                entry["status"],
                entry["source"],
            )
            for column, value in enumerate(values):
                self.diagnostic_history_table.setItem(row, column, QTableWidgetItem(value))

    def refresh_support(self):
        supports = self.adapter.list_feature_support()
        self.support_table.setRowCount(len(supports))
        for row, support in enumerate(supports):
            values = (support.label, support.ecu_type.value, support.status, support.evidence)
            for column, value in enumerate(values):
                self.support_table.setItem(row, column, QTableWidgetItem(value))

    def toggle_recording(self):
        if not self.recording:
            self.logger.clear()
            self.recording = True
            self.record_button.setText("Zatrzymaj sesję")
            self.record_status.setText("Rejestracja syntetycznych danych rozpoczęta.")
            return
        self.recording = False
        self.record_button.setText("Rozpocznij sesję")
        self.record_status.setText(f"Sesja zatrzymana: {len(self.logger.rows)} próbek.")

    def export_csv(self):
        if not self.logger.rows:
            QMessageBox.information(self, "Brak danych", "Najpierw rozpocznij sesję symulacyjną.")
            return
        default_name = f"auto_logic_ms4x_sim_{datetime.now():%Y%m%d_%H%M%S}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Zapis CSV", default_name, "CSV (*.csv)")
        if path:
            try:
                self.logger.export_csv(path)
                QMessageBox.information(self, "Eksport zakończony", f"Zapisano plik:\n{path}")
            except (OSError, ValueError) as error:
                QMessageBox.critical(self, "Błąd eksportu", str(error))

    def clear_log(self):
        self.logger.clear()
        self.record_status.setText("Sesja i statystyki zostały wyczyszczone.")

    def clear_simulated_dtcs(self):
        answer = QMessageBox.question(
            self,
            "Wyczyścić dane demonstracyjne?",
            "Usunąć syntetyczne wpisy SIM-DTC z pamięci symulatora?\n"
            "Żadne polecenie nie zostanie wysłane do ECU.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.adapter.clear_dtcs()
            self.refresh_diagnostics()

    def export_diagnostic_report(self):
        if not self.diagnostic_history.snapshots:
            QMessageBox.information(self, "Brak danych", "Najpierw odczytaj dane symulatora.")
            return
        default_name = f"auto_logic_ms4x_sim_report_{datetime.now():%Y%m%d_%H%M%S}.json"
        path, _ = QFileDialog.getSaveFileName(self, "Zapis raportu", default_name, "JSON (*.json)")
        if path:
            try:
                self.diagnostic_history.export_json(path)
                QMessageBox.information(self, "Raport zapisany", f"Zapisano plik:\n{path}")
            except (OSError, ValueError) as error:
                QMessageBox.critical(self, "Błąd raportu", str(error))


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
