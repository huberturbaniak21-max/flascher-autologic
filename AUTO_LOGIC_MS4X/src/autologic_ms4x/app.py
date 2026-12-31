import sys
from collections import deque
from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTabWidget, QTableWidget, QTableWidgetItem, QCheckBox,
    QFileDialog, QMessageBox, QComboBox, QGroupBox, QFormLayout, QHeaderView
)
import pyqtgraph as pg

from autologic_ms4x.domain.models import EcuType
from autologic_ms4x.ecu.simulator import SimulatorAdapter
from autologic_ms4x.services.logger import ParameterLogger


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AUTO_LOGIC MS4X | Offline development build")
        self.resize(1120, 760)
        self.adapter = SimulatorAdapter(EcuType.MS43)
        self.logger = ParameterLogger()
        self.latest = {}
        self.history = {key: deque(maxlen=180) for key in ("rpm", "coolant", "load")}
        self.recording = False

        root = QWidget()
        layout = QVBoxLayout(root)
        banner = QLabel("AUTO_LOGIC MS4X    •    TRYB SYMULACJI OFFLINE")
        banner.setStyleSheet("font-size:20px;font-weight:700;padding:12px;background:#202936;color:#ffffff;")
        layout.addWidget(banner)
        warning = QLabel("DEMO: brak połączenia z samochodem. Wszystkie dane i operacje są symulowane.")
        warning.setStyleSheet("color:#a33;font-weight:700;padding:6px;")
        layout.addWidget(warning)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._logger_tab(), "ECU Logger")
        self.tabs.addTab(self._diagnostics_tab(), "ECU Diagnostics")
        self.tabs.addTab(self._adaptations_tab(), "Adaptations")
        layout.addWidget(self.tabs)
        self.setCentralWidget(root)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(500)
        self.refresh()

    def _logger_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        controls = QHBoxLayout()
        self.ecu_label = QLabel("Sterownik: MS43 (symulacja)")
        controls.addWidget(self.ecu_label)
        self.record_button = QPushButton("Rozpocznij rejestrację")
        self.record_button.clicked.connect(self.toggle_recording)
        controls.addWidget(self.record_button)
        export = QPushButton("Eksport CSV")
        export.clicked.connect(self.export_csv)
        controls.addWidget(export)
        clear = QPushButton("Wyczyść zapis")
        clear.clicked.connect(self.clear_log)
        controls.addWidget(clear)
        controls.addStretch()
        layout.addLayout(controls)

        selector = QGroupBox("Parametry")
        checks = QHBoxLayout(selector)
        self.parameter_checks = {}
        for key, label in [
            ("rpm", "Obroty"), ("coolant", "Temperatura"), ("load", "Obciążenie"),
            ("throttle", "Przepustnica"), ("maf", "MAF"), ("voltage", "Napięcie")
        ]:
            cb = QCheckBox(label)
            cb.setChecked(key in {"rpm", "coolant", "load"})
            self.parameter_checks[key] = cb
            checks.addWidget(cb)
        layout.addWidget(selector)

        self.value_table = QTableWidget(6, 4)
        self.value_table.setHorizontalHeaderLabels(["Parametr", "Bieżąca", "Min", "Max"])
        self.value_table.verticalHeader().setVisible(False)
        self.value_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.value_table)

        self.plot = pg.PlotWidget()
        self.plot.setBackground("#111820")
        self.plot.showGrid(x=True, y=True, alpha=0.25)
        self.plot.addLegend()
        self.plot.setLabel("left", "Wartość")
        self.plot.setLabel("bottom", "Próbka")
        self.curves = {
            "rpm": self.plot.plot(pen=pg.mkPen("#4da3ff", width=2), name="Obroty"),
            "coolant": self.plot.plot(pen=pg.mkPen("#ff9f43", width=2), name="Temperatura"),
            "load": self.plot.plot(pen=pg.mkPen("#2ecc71", width=2), name="Obciążenie"),
        }
        layout.addWidget(self.plot, 1)
        self.record_status = QLabel("Rejestracja zatrzymana")
        layout.addWidget(self.record_status)
        return page

    def _diagnostics_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel("Przykładowe kody DTC. Opisy są demonstracyjne, nie stanowią dekodera BMW.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.dtc_table = QTableWidget(0, 3)
        self.dtc_table.setHorizontalHeaderLabels(["Kod", "Opis demonstracyjny", "Status"])
        self.dtc_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.dtc_table.verticalHeader().setVisible(False)
        layout.addWidget(self.dtc_table)
        refresh = QPushButton("Odczytaj DTC z symulatora")
        refresh.clicked.connect(self.refresh_dtcs)
        layout.addWidget(refresh)
        self.refresh_dtcs()
        return page

    def _adaptations_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        notice = QLabel(
            "Dostępne pozycje są wyłącznie demonstracją interfejsu. "
            "Nie są potwierdzeniem obsługi danej procedury przez MS42 lub MS43."
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)
        group = QGroupBox("Operacje symulacyjne")
        form = QFormLayout(group)
        self.adaptation_choice = QComboBox()
        self.adaptation_choice.addItem("Reset przepustnicy (DEMO)", "demo_throttle_reset")
        self.adaptation_choice.addItem("Reset biegu jałowego (DEMO)", "demo_idle_reset")
        form.addRow("Procedura:", self.adaptation_choice)
        button = QPushButton("Wykonaj w symulatorze")
        button.clicked.connect(self.run_adaptation)
        form.addRow(button)
        layout.addWidget(group)
        self.adaptation_status = QLabel("Brak wykonanych operacji.")
        layout.addWidget(self.adaptation_status)
        layout.addStretch()
        return page

    def refresh(self):
        params = self.adapter.read_parameters()
        self.latest = {p.key: p for p in params}
        keys = list(self.parameter_checks)
        for row, key in enumerate(keys):
            p = self.latest[key]
            self.value_table.setItem(row, 0, QTableWidgetItem(p.label))
            self.value_table.setItem(row, 1, QTableWidgetItem(f"{p.value:.2f} {p.unit}"))
            mn = self.logger.minimum.get(key)
            mx = self.logger.maximum.get(key)
            self.value_table.setItem(row, 2, QTableWidgetItem("—" if mn is None else f"{mn:.2f}"))
            self.value_table.setItem(row, 3, QTableWidgetItem("—" if mx is None else f"{mx:.2f}"))
        for key in self.history:
            self.history[key].append(self.latest[key].value)
            self.curves[key].setData(list(self.history[key]))
        if self.recording:
            selected = {k for k, cb in self.parameter_checks.items() if cb.isChecked()}
            self.logger.add(params, selected)
            self.record_status.setText(f"Rejestracja aktywna: {len(self.logger.rows)} próbek")

    def refresh_dtcs(self):
        dtcs = self.adapter.read_dtcs()
        self.dtc_table.setRowCount(len(dtcs))
        for row, dtc in enumerate(dtcs):
            for col, value in enumerate((dtc.code, dtc.description, dtc.status)):
                self.dtc_table.setItem(row, col, QTableWidgetItem(value))

    def toggle_recording(self):
        self.recording = not self.recording
        self.record_button.setText("Zatrzymaj rejestrację" if self.recording else "Rozpocznij rejestrację")
        if not self.recording:
            self.record_status.setText(f"Rejestracja zatrzymana: {len(self.logger.rows)} próbek")

    def export_csv(self):
        if not self.logger.rows:
            QMessageBox.information(self, "Brak danych", "Najpierw rozpocznij rejestrację.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Zapis CSV", f"ms4x_log_{datetime.now():%Y%m%d_%H%M%S}.csv", "CSV (*.csv)")
        if path:
            try:
                self.logger.export_csv(path)
                QMessageBox.information(self, "Eksport zakończony", f"Zapisano plik:\n{path}")
            except Exception as exc:
                QMessageBox.critical(self, "Błąd eksportu", str(exc))

    def clear_log(self):
        self.logger.clear()
        self.record_status.setText("Zapis wyczyszczony")

    def run_adaptation(self):
        key = self.adaptation_choice.currentData()
        answer = QMessageBox.question(
            self, "Potwierdzenie symulacji",
            "Wykonać wyłącznie operację demonstracyjną w symulatorze?\n"
            "Żadne polecenie nie zostanie wysłane do ECU.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if answer != QMessageBox.Yes:
            return
        self.adapter.execute_adaptation(key)
        self.adaptation_status.setText(f"Wykonano symulację: {self.adaptation_choice.currentText()}")

def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
