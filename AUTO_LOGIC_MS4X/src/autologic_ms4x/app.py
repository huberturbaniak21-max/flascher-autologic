from __future__ import annotations

import ctypes
import subprocess
import sys
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path

import pyqtgraph as pg
from PySide6.QtCore import QThread, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from autologic_ms4x.domain.models import EcuType, Parameter
from autologic_ms4x.ecu.simulator import SIMULATED_CHANNELS, SimulatorAdapter
from autologic_ms4x.services.adx import AdxDefinition
from autologic_ms4x.services.adx_catalog import (
    MS4X_LOGGER_PAGE,
    AdxFamilyResult,
    DownloadedAdx,
    catalog_entries,
    default_adx_cache_directory,
    download_adx,
    ensure_family_adx,
    get_catalog_entry,
    load_cached_adx,
)
from autologic_ms4x.services.live_logger import LiveLoggerWorker
from autologic_ms4x.services.direct_read_worker import DirectReadWorker
from autologic_ms4x.services.ds2_identity import Ds2Identity, identify_ecu
from autologic_ms4x.services.ms4x_direct import ReadProgress
from autologic_ms4x.services.official_definitions import bundled_xdf_path, detect_firmware_version
from autologic_ms4x.services.logger import ParameterLogger
from autologic_ms4x.services.quickmods import QuickModsWorkspace
from autologic_ms4x.services.ds2 import available_serial_ports
from autologic_ms4x.services.xdf import sha256_file


def _hide_private_console() -> None:
    """Hide a console created for a Windows GUI launch, but keep shared terminals visible."""
    if sys.platform != "win32":
        return
    try:
        from ctypes import wintypes

        console = ctypes.windll.kernel32.GetConsoleWindow()
        if not console:
            return
        process_ids = (wintypes.DWORD * 16)()
        process_count = ctypes.windll.kernel32.GetConsoleProcessList(process_ids, len(process_ids))
        if process_count == 1:
            ctypes.windll.user32.ShowWindow(console, 0)
    except Exception:
        return


_hide_private_console()


MS4X_PAGES = {
    "logger": "https://www.ms4x.net/wiki/Logger_Definition_Files",
    "ms42": "https://github.com/ms4x-net/ms42/tree/main/definitions",
    "ms43": "https://github.com/ms4x-net/ms43/tree/main/definitions",
    "flasher": "https://www.ms4x.net/wiki/MS4X_Dev_Group_Flasher",
    "ms42_wiki": "https://www.ms4x.net/wiki/Siemens_MS42",
    "ms43_wiki": "https://www.ms4x.net/wiki/Siemens_MS43",
}


class PortDiscoveryWorker(QThread):
    ports_ready = Signal(object)

    def run(self) -> None:
        try:
            ports = available_serial_ports()
        except Exception:
            ports = []
        self.ports_ready.emit(ports)


class EcuIdentifyWorker(QThread):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, port_name: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.port_name = port_name

    def run(self) -> None:
        try:
            identity = identify_ecu(self.port_name)
        except Exception as error:
            self.failed.emit(str(error))
        else:
            self.completed.emit(identity)


class AdxDownloadWorker(QThread):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, key: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.key = key

    def run(self) -> None:
        try:
            result = download_adx(self.key)
        except Exception as error:
            self.failed.emit(str(error))
        else:
            self.completed.emit(result)


class AdxFamilyDownloadWorker(QThread):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, family: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.family = family

    def run(self) -> None:
        try:
            result = ensure_family_adx(self.family)
        except Exception as error:
            self.failed.emit(str(error))
        else:
            self.completed.emit(result)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AUTO_LOGIC MS4X | Workbench")
        self.setMinimumSize(1024, 650)
        screen = QApplication.primaryScreen()
        if screen is None:
            self.resize(1360, 860)
        else:
            available = screen.availableGeometry()
            width = min(1700, max(1024, available.width() - 34))
            height = min(940, max(650, available.height() - 34))
            self.resize(width, height)
            self.move(
                available.x() + max(0, (available.width() - width) // 2),
                available.y() + max(0, (available.height() - height) // 2),
            )

        self.ecu_type = EcuType.UNKNOWN
        self.adx_definition: AdxDefinition | None = None
        self.live_worker: LiveLoggerWorker | None = None
        self.adx_download_worker: AdxDownloadWorker | None = None
        self.adx_family_worker: AdxFamilyDownloadWorker | None = None
        self.adx_families_ready: set[str] = set()
        self.read_worker: DirectReadWorker | None = None
        self.identity_worker: EcuIdentifyWorker | None = None
        self.logger = ParameterLogger()
        self.recording = False
        self.live_parameters: dict[str, Parameter] = {}
        self.live_history: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=400))
        self.curves: dict[str, object] = {}
        self.quickmods = QuickModsWorkspace()
        self.port_discovery_worker: PortDiscoveryWorker | None = None
        self.simulator = SimulatorAdapter(EcuType.MS43)
        self.simulation_tick = 0
        self.simulator_timer = QTimer(self)
        self.simulator_timer.timeout.connect(self._refresh_simulator)

        root = QWidget()
        root.setObjectName("appRoot")
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        shell.addWidget(self._build_sidebar())

        workspace = QWidget()
        root_layout = QVBoxLayout(workspace)
        root_layout.setContentsMargins(26, 20, 26, 10)
        root_layout.setSpacing(13)
        root_layout.addWidget(self._build_header())
        root_layout.addWidget(self._build_top_controls())

        self.tabs = QStackedWidget()
        for builder in (
            self._build_dashboard,
            self._build_logger,
            self._build_diagnostics,
            self._build_quickmods,
            self._build_adaptations,
            self._build_flasher,
            self._build_simulator,
        ):
            self.tabs.addWidget(self._scroll_page(builder()))
        self.port_selector.currentIndexChanged.connect(self._sync_dashboard_port)
        root_layout.addWidget(self.tabs, 1)
        self.tabs.currentChanged.connect(self._on_page_changed)
        shell.addWidget(workspace, 1)
        self.setCentralWidget(root)

        self.statusBar().showMessage("Gotowy. Kabel COM jest skanowany; kliknij „Identyfikuj ECU po kablu”.")
        self._refresh_flasher_summary()
        self._refresh_simulator()

    @staticmethod
    def _scroll_page(page: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(page)
        return scroll

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(226)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(17, 22, 15, 17)
        layout.setSpacing(7)

        brand = QLabel("AUTO<span style='color:#f28b25'>_</span>LOGIC")
        brand.setObjectName("sideBrand")
        brand.setTextFormat(Qt.TextFormat.RichText)
        subtitle = QLabel("ENGINE CONTROL SOLUTIONS")
        subtitle.setObjectName("sideSubtitle")
        layout.addWidget(brand)
        layout.addWidget(subtitle)
        layout.addSpacing(23)

        self.navigation_buttons: list[QPushButton] = []
        navigation = (
            ("01", "Panel główny"),
            ("02", "Datalogger"),
            ("03", "Diagnostyka"),
            ("04", "Quick Mods"),
            ("05", "Adaptacje"),
            ("06", "Odczyt ECU"),
            ("07", "Testy offline"),
        )
        for index, (number, title) in enumerate(navigation):
            button = QPushButton(f"{number}   {title}")
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _checked=False, page=index: self._select_page(page))
            self.navigation_buttons.append(button)
            layout.addWidget(button)

        layout.addStretch(1)
        footer = QLabel("AUTO_LOGIC MS4X\nMS42 / MS43 · DS2 / K-Line")
        footer.setObjectName("sideFooter")
        footer.setWordWrap(True)
        layout.addWidget(footer)
        return sidebar

    def _select_page(self, index: int) -> None:
        self.tabs.setCurrentIndex(index)

    def _on_page_changed(self, index: int) -> None:
        titles = ("Panel główny", "Datalogger", "Diagnostyka", "Quick Mods", "Adaptacje", "Odczyt ECU", "Testy offline")
        if hasattr(self, "page_heading") and 0 <= index < len(titles):
            self.page_heading.setText(titles[index])
        for button_index, button in enumerate(getattr(self, "navigation_buttons", [])):
            button.setChecked(button_index == index)

    def _build_header(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("hero")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(5, 6, 5, 6)
        left = QVBoxLayout()
        self.page_heading = QLabel("Panel główny")
        self.page_heading.setObjectName("heroTitle")
        subtitle = QLabel("AUTO LOGIC SOFTWARE  ·  Programator sterowników Siemens DME")
        subtitle.setObjectName("heroSubtitle")
        left.addWidget(self.page_heading)
        left.addWidget(subtitle)
        layout.addLayout(left)
        layout.addStretch(1)
        self.connection_badge = QLabel("●  ECU ROZŁĄCZONE")
        self.connection_badge.setObjectName("statusBadge")
        layout.addWidget(self.connection_badge)
        local_badge = QLabel("APLIKACJA WINDOWS")
        local_badge.setObjectName("localBadge")
        layout.addWidget(local_badge)
        return frame

    def _build_top_controls(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("toolbar")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.addWidget(QLabel("Sterownik"))
        self.ecu_selector = QComboBox()
        self.ecu_selector.addItem("Wybierz ECU…", EcuType.UNKNOWN)
        self.ecu_selector.addItem("MS42", EcuType.MS42)
        self.ecu_selector.addItem("MS43", EcuType.MS43)
        self.ecu_selector.currentIndexChanged.connect(self._change_ecu)
        layout.addWidget(self.ecu_selector)
        layout.addSpacing(15)
        self.active_adx_label = QLabel("ADX: nie wczytano")
        self.active_xdf_label = QLabel("XDF: nie wczytano")
        self.active_bin_label = QLabel("BIN: nie wczytano")
        self.active_adx_label.setObjectName("mutedLabel")
        self.active_xdf_label.setObjectName("mutedLabel")
        self.active_bin_label.setObjectName("mutedLabel")
        layout.addWidget(self.active_adx_label)
        layout.addWidget(self._separator())
        layout.addWidget(self.active_xdf_label)
        layout.addWidget(self._separator())
        layout.addWidget(self.active_bin_label)
        layout.addStretch(1)
        self.header_help = QPushButton("Dokumentacja MS4X ↗")
        self.header_help.setObjectName("secondaryButton")
        self.header_help.clicked.connect(self.open_ms4x_docs)
        layout.addWidget(self.header_help)
        return frame

    def _build_dashboard(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 7, 0, 0)
        layout.setSpacing(13)

        banner = QFrame()
        banner.setObjectName("localBanner")
        banner_layout = QHBoxLayout(banner)
        banner_layout.setContentsMargins(16, 11, 16, 11)
        banner_text = QLabel(
            "AUTO_LOGIC LOCAL MODE  ·  Odczyt ECU i identyfikacja DS2 są dostępne. "
            "Quick Mods zapisują wyłącznie nową kopię lokalnego pliku BIN."
        )
        banner_text.setWordWrap(True)
        banner_text.setObjectName("bannerText")
        banner_layout.addWidget(banner_text, 1)
        banner_tag = QLabel("MS42 / MS43")
        banner_tag.setObjectName("bannerTag")
        banner_layout.addWidget(banner_tag)
        layout.addWidget(banner)

        columns = QGridLayout()
        columns.setSpacing(13)
        left = QVBoxLayout()
        left.setSpacing(13)
        right = QVBoxLayout()
        right.setSpacing(13)

        ecu_card = QFrame()
        ecu_card.setObjectName("surface")
        ecu_layout = QVBoxLayout(ecu_card)
        ecu_layout.setContentsMargins(17, 15, 17, 16)
        ecu_head = QHBoxLayout()
        ecu_title = QLabel("Wybór sterownika")
        ecu_title.setObjectName("sectionTitle")
        ecu_head.addWidget(ecu_title)
        ecu_head.addStretch(1)
        ecu_mode = QLabel("MS42 / MS43")
        ecu_mode.setObjectName("greenTag")
        ecu_head.addWidget(ecu_mode)
        ecu_layout.addLayout(ecu_head)
        ecu_choices = QHBoxLayout()
        ecu_choices.setSpacing(9)
        for label, family, detail in (
            ("MS42", EcuType.MS42, "M52TU"),
            ("MS43", EcuType.MS43, "M54"),
        ):
            choice = QPushButton(f"{label}\n{detail} · wybierz profil")
            choice.setObjectName("ecuChoice")
            choice.setCheckable(True)
            choice.setChecked(self.ecu_type == family)
            choice.clicked.connect(lambda _checked=False, selected=family: self._select_ecu_profile(selected))
            ecu_choices.addWidget(choice)
            if family == EcuType.MS42:
                self.ms42_choice = choice
            else:
                self.ms43_choice = choice
        ecu_layout.addLayout(ecu_choices)
        left.addWidget(ecu_card)

        cable_card = QFrame()
        cable_card.setObjectName("surface")
        cable_layout = QVBoxLayout(cable_card)
        cable_layout.setContentsMargins(17, 15, 17, 16)
        cable_head = QHBoxLayout()
        cable_title = QLabel("Wykrywanie interfejsu K+DCAN")
        cable_title.setObjectName("sectionTitle")
        cable_head.addWidget(cable_title)
        cable_head.addStretch(1)
        self.dashboard_cable_tag = QLabel("SZUKAM PORTU")
        self.dashboard_cable_tag.setObjectName("amberTag")
        cable_head.addWidget(self.dashboard_cable_tag)
        cable_layout.addLayout(cable_head)
        self.dashboard_cable_status = QLabel("Skanuję porty COM…")
        self.dashboard_cable_status.setObjectName("cardValueSmall")
        cable_layout.addWidget(self.dashboard_cable_status)
        self.dashboard_cable_detail = QLabel("Wykrycie kabla nie oznacza jeszcze odpowiedzi ECU.")
        self.dashboard_cable_detail.setObjectName("mutedLabel")
        self.dashboard_cable_detail.setWordWrap(True)
        cable_layout.addWidget(self.dashboard_cable_detail)
        cable_buttons = QHBoxLayout()
        self.dashboard_scan_button = QPushButton("Skanuj ponownie")
        self.dashboard_scan_button.setObjectName("secondaryButton")
        self.dashboard_scan_button.clicked.connect(self._refresh_ports)
        cable_buttons.addWidget(self.dashboard_scan_button)
        self.dashboard_identify_button = QPushButton("Identyfikuj ECU po kablu")
        self.dashboard_identify_button.setObjectName("primaryButton")
        self.dashboard_identify_button.clicked.connect(self._identify_ecu)
        cable_buttons.addWidget(self.dashboard_identify_button)
        cable_layout.addLayout(cable_buttons)
        left.addWidget(cable_card)

        ops_card = QFrame()
        ops_card.setObjectName("surface")
        ops_layout = QVBoxLayout(ops_card)
        ops_layout.setContentsMargins(17, 15, 17, 16)
        ops_title = QLabel("Operacje stanowiska")
        ops_title.setObjectName("sectionTitle")
        ops_layout.addWidget(ops_title)
        ops_grid = QGridLayout()
        ops_grid.setSpacing(9)
        for index, (title, detail, page_index) in enumerate((
            ("Odczyt ECU", "Identyfikacja i kopia flash", 5),
            ("Datalogger", "ADX, próbki i CSV", 1),
            ("Quick Mods", "XDF i lokalny BIN", 3),
            ("Diagnostyka", "Status ECU i narzędzia", 2),
        )):
            action = QPushButton(f"{title}\n{detail}")
            action.setObjectName("actionCard")
            action.clicked.connect(lambda _checked=False, target=page_index: self._select_page(target))
            ops_grid.addWidget(action, index // 2, index % 2)
        ops_layout.addLayout(ops_grid)
        left.addWidget(ops_card)

        status_card = QFrame()
        status_card.setObjectName("surface")
        status_layout = QVBoxLayout(status_card)
        status_layout.setContentsMargins(17, 15, 17, 16)
        status_heading = QHBoxLayout()
        status_title = QLabel("Stan połączenia")
        status_title.setObjectName("sectionTitle")
        status_heading.addWidget(status_title)
        status_heading.addStretch(1)
        self.dashboard_ecu_tag = QLabel("ECU OFFLINE")
        self.dashboard_ecu_tag.setObjectName("amberTag")
        status_heading.addWidget(self.dashboard_ecu_tag)
        status_layout.addLayout(status_heading)
        status_layout.addWidget(QLabel("Interfejs USB / port COM"))
        self.dashboard_port_value = QLabel("Nie znaleziono portu")
        self.dashboard_port_value.setObjectName("codeNote")
        status_layout.addWidget(self.dashboard_port_value)
        status_layout.addWidget(QLabel("Identyfikacja sterownika"))
        self.dashboard_ecu_value = QLabel("Oczekiwanie na identyfikację")
        self.dashboard_ecu_value.setObjectName("codeNote")
        status_layout.addWidget(self.dashboard_ecu_value)
        self.dashboard_id_detail = QLabel("Kliknij „Identyfikuj ECU po kablu”, aby wysłać bezpieczne zapytanie DS2.")
        self.dashboard_id_detail.setObjectName("mutedLabel")
        self.dashboard_id_detail.setWordWrap(True)
        status_layout.addWidget(self.dashboard_id_detail)
        right.addWidget(status_card)

        info_card = QFrame()
        info_card.setObjectName("infoBanner")
        info_layout = QVBoxLayout(info_card)
        info_layout.setContentsMargins(16, 13, 16, 14)
        safety_title = QLabel("Bezpieczeństwo")
        safety_title.setObjectName("infoTitle")
        safety_text = QLabel(
            "Identyfikacja i odczyt nie zmieniają ECU. Zapis, kasowanie błędów i reset adaptacji "
            "nie są uruchamiane przez tę aplikację."
        )
        safety_text.setWordWrap(True)
        info_layout.addWidget(safety_title)
        info_layout.addWidget(safety_text)
        right.addWidget(info_card)

        definitions = QFrame()
        definitions.setObjectName("surface")
        definitions_layout = QVBoxLayout(definitions)
        definitions_layout.setContentsMargins(16, 13, 16, 14)
        definitions_title = QLabel("Automatyczne dopasowanie definicji")
        definitions_title.setObjectName("sectionTitle")
        definitions_layout.addWidget(definitions_title)
        definitions_text = QLabel(
            "Po odczycie pełnego BIN program dopasowuje XDF do rozpoznanej wersji. "
            "ADX pobiera z MS4X; wersja silnika musi być potwierdzona, bo sam OSID nie zawsze ją określa."
        )
        definitions_text.setWordWrap(True)
        definitions_text.setObjectName("mutedLabel")
        definitions_layout.addWidget(definitions_text)
        right.addWidget(definitions)
        right.addStretch(1)

        columns.addLayout(left, 0, 0)
        columns.addLayout(right, 0, 1)
        columns.setColumnStretch(0, 3)
        columns.setColumnStretch(1, 2)
        self.dashboard_columns = columns
        self.dashboard_left = left
        self.dashboard_right = right
        self.dashboard_compact = None
        self._layout_dashboard_columns()
        layout.addLayout(columns, 1)
        return page

    def _layout_dashboard_columns(self) -> None:
        if not hasattr(self, "dashboard_columns"):
            return
        compact = self.width() < 1600
        if compact == self.dashboard_compact:
            return
        while self.dashboard_columns.count():
            self.dashboard_columns.takeAt(0)
        if compact:
            self.dashboard_columns.addLayout(self.dashboard_left, 0, 0, 1, 2)
            self.dashboard_columns.addLayout(self.dashboard_right, 1, 0, 1, 2)
            self.dashboard_columns.setColumnStretch(0, 1)
            self.dashboard_columns.setColumnStretch(1, 0)
        else:
            self.dashboard_columns.addLayout(self.dashboard_left, 0, 0)
            self.dashboard_columns.addLayout(self.dashboard_right, 0, 1)
            self.dashboard_columns.setColumnStretch(0, 3)
            self.dashboard_columns.setColumnStretch(1, 2)
        self.dashboard_compact = compact

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout_dashboard_columns()

    def _select_ecu_profile(self, family: EcuType) -> None:
        index = self.ecu_selector.findData(family)
        if index >= 0:
            self.ecu_selector.setCurrentIndex(index)
        self.ms42_choice.setChecked(family == EcuType.MS42)
        self.ms43_choice.setChecked(family == EcuType.MS43)

    def _build_logger(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 13, 8, 8)
        layout.setSpacing(12)

        connect_group = QGroupBox("Połączenie DS2 / K-line")
        connect_layout = QGridLayout(connect_group)
        connect_layout.setContentsMargins(14, 18, 14, 14)
        connect_layout.addWidget(QLabel("Definicja loggera"), 0, 0)
        self.adx_file_label = QLabel("Nie wybrano ADX")
        self.adx_file_label.setObjectName("mutedLabel")
        connect_layout.addWidget(self.adx_file_label, 0, 1)
        self.load_adx_button = QPushButton("Wczytaj ADX…")
        self.load_adx_button.clicked.connect(self._load_adx)
        connect_layout.addWidget(self.load_adx_button, 0, 2)
        docs_button = QPushButton("Źródło MS4X ↗")
        docs_button.setObjectName("secondaryButton")
        docs_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(MS4X_LOGGER_PAGE)))
        connect_layout.addWidget(docs_button, 0, 3)

        connect_layout.addWidget(QLabel("Profil silnika"), 1, 0)
        self.adx_catalog_selector = QComboBox()
        self.adx_catalog_selector.setMinimumWidth(390)
        self.adx_catalog_selector.currentIndexChanged.connect(self._update_adx_cache_button)
        connect_layout.addWidget(self.adx_catalog_selector, 1, 1)
        self.download_adx_button = QPushButton("Pobierz i wczytaj")
        self.download_adx_button.setObjectName("primaryButton")
        self.download_adx_button.clicked.connect(self._download_selected_adx)
        connect_layout.addWidget(self.download_adx_button, 1, 2)
        self.cached_adx_button = QPushButton("Użyj pamięci offline")
        self.cached_adx_button.setObjectName("secondaryButton")
        self.cached_adx_button.clicked.connect(self._load_cached_selected_adx)
        connect_layout.addWidget(self.cached_adx_button, 1, 3)

        self.adx_catalog_note = QLabel(
            "Wybierz rodzinę silnika. MS4X nie potwierdza jej przez sam OSID; rozszerzone ADX wymagają zgodnego patcha w ECU."
        )
        self.adx_catalog_note.setWordWrap(True)
        self.adx_catalog_note.setObjectName("mutedLabel")
        connect_layout.addWidget(self.adx_catalog_note, 2, 0, 1, 4)

        connect_layout.addWidget(QLabel("Port K-line"), 3, 0)
        self.port_selector = QComboBox()
        self.port_selector.setMinimumWidth(220)
        connect_layout.addWidget(self.port_selector, 3, 1)
        refresh_ports = QPushButton("Odśwież porty")
        refresh_ports.setObjectName("secondaryButton")
        refresh_ports.clicked.connect(self._refresh_ports)
        connect_layout.addWidget(refresh_ports, 3, 2)
        self.connect_button = QPushButton("Połącz i loguj")
        self.connect_button.setObjectName("primaryButton")
        self.connect_button.clicked.connect(self._toggle_connection)
        connect_layout.addWidget(self.connect_button, 3, 3)

        self.logger_status = QLabel("Wczytaj definicję ADX i wybierz port K-line.")
        self.logger_status.setObjectName("mutedLabel")
        connect_layout.addWidget(self.logger_status, 4, 0, 1, 4)
        self.adx_command_summary = QLabel("Komendy loggera zostaną pokazane po wczytaniu ADX.")
        self.adx_command_summary.setWordWrap(True)
        self.adx_command_summary.setObjectName("codeNote")
        connect_layout.addWidget(self.adx_command_summary, 5, 0, 1, 4)
        self._refresh_adx_catalog()
        layout.addWidget(connect_group)

        controls = QHBoxLayout()
        self.record_button = QPushButton("Rozpocznij zapis CSV")
        self.record_button.clicked.connect(self._toggle_recording)
        controls.addWidget(self.record_button)
        export_button = QPushButton("Zapisz CSV…")
        export_button.setObjectName("secondaryButton")
        export_button.clicked.connect(self._export_csv)
        controls.addWidget(export_button)
        clear_button = QPushButton("Wyczyść sesję")
        clear_button.setObjectName("secondaryButton")
        clear_button.clicked.connect(self._clear_logger)
        controls.addWidget(clear_button)
        controls.addStretch(1)
        self.sample_status = QLabel("0 próbek")
        self.sample_status.setObjectName("mutedLabel")
        controls.addWidget(self.sample_status)
        layout.addLayout(controls)

        split = QGridLayout()
        split.setSpacing(12)
        channel_group = QGroupBox("Kanały z ADX")
        channel_layout = QVBoxLayout(channel_group)
        self.channel_filter = QComboBox()
        self.channel_filter.addItems(["Wszystkie kanały", "Wybrane do CSV"])
        self.channel_filter.currentIndexChanged.connect(self._refresh_parameter_table)
        channel_layout.addWidget(self.channel_filter)
        self.parameter_table = QTableWidget(0, 5)
        self.parameter_table.setHorizontalHeaderLabels(["Kanał / CSV", "Bieżąca wartość", "Jednostka", "Min", "Max"])
        self.parameter_table.setAlternatingRowColors(True)
        self.parameter_table.verticalHeader().setVisible(False)
        self.parameter_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 5):
            self.parameter_table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        channel_layout.addWidget(self.parameter_table)
        split.addWidget(channel_group, 0, 0)

        plot_group = QGroupBox("Podgląd na żywo")
        plot_layout = QVBoxLayout(plot_group)
        self.live_plot = pg.PlotWidget()
        self.live_plot.setBackground("#101927")
        self.live_plot.showGrid(x=True, y=True, alpha=0.25)
        self.live_plot.addLegend()
        self.live_plot.setLabel("bottom", "Próbka")
        plot_layout.addWidget(self.live_plot)
        split.addWidget(plot_group, 0, 1)
        split.setColumnStretch(0, 1)
        split.setColumnStretch(1, 1)
        layout.addLayout(split, 1)
        return page

    def _build_diagnostics(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 13, 8, 8)
        layout.setSpacing(13)

        intro = QFrame()
        intro.setObjectName("surface")
        intro_layout = QVBoxLayout(intro)
        intro_layout.setContentsMargins(18, 16, 18, 16)
        title = QLabel("Diagnostyka ECU")
        title.setObjectName("sectionTitle")
        description = QLabel(
            "AUTO_LOGIC sam identyfikuje sterownik i odczytuje BIN przez DS2. Odczyt/kasowanie "
            "DTC oraz reset adaptacji są odrębnymi funkcjami serwisowymi i mogą otworzyć "
            "opcjonalny MS4X Flasher; AUTO_LOGIC nie wysyła ich komend."
        )
        description.setWordWrap(True)
        intro_layout.addWidget(title)
        intro_layout.addWidget(description)
        layout.addWidget(intro)

        cards = QGridLayout()
        cards.setSpacing(12)
        cards.addWidget(self._feature_card("DTC", "Odczyt i kasowanie", "MS4X Flasher · opcjonalne narzędzie serwisowe"), 0, 0)
        cards.addWidget(self._feature_card("DS2", "Polecenia ECU", "Komunikacja przez K-line"), 0, 1)
        cards.addWidget(self._feature_card("Identyfikacja", "HW / SW / wersja", "AUTO_LOGIC · bezpośrednio przez DS2"), 0, 2)
        layout.addLayout(cards)

        self.diagnostic_action = QPushButton("Otwórz opcjonalny MS4X Flasher")
        self.diagnostic_action.setObjectName("primaryButton")
        self.diagnostic_action.clicked.connect(self._launch_flasher)
        layout.addWidget(self.diagnostic_action)

        information = QGroupBox("Zakres w AUTO_LOGIC")
        information_layout = QFormLayout(information)
        information_layout.addRow("Identyfikacja ECU:", QLabel("AUTO_LOGIC: zakładka Flasher → Identyfikuj i odczytaj ECU"))
        information_layout.addRow("Historia DTC:", QLabel("Nie zawiera wpisów syntetycznych. Raport zapisuj w narzędziu diagnostycznym."))
        information_layout.addRow("Statusy wejść/wyjść:", QLabel("Dostęp zależy od danych udostępnionych przez sterownik."))
        layout.addWidget(information)
        layout.addStretch(1)
        return page

    def _build_quickmods(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 13, 8, 8)
        layout.setSpacing(12)

        file_group = QGroupBox("Pliki robocze")
        file_layout = QGridLayout(file_group)
        file_layout.addWidget(QLabel("BIN"), 0, 0)
        self.quick_bin_label = QLabel("Nie wczytano pliku BIN")
        self.quick_bin_label.setObjectName("mutedLabel")
        file_layout.addWidget(self.quick_bin_label, 0, 1)
        load_bin_button = QPushButton("Wczytaj BIN…")
        load_bin_button.clicked.connect(self._load_bin)
        file_layout.addWidget(load_bin_button, 0, 2)
        file_layout.addWidget(QLabel("XDF"), 1, 0)
        self.quick_xdf_label = QLabel("Nie wczytano definicji XDF")
        self.quick_xdf_label.setObjectName("mutedLabel")
        file_layout.addWidget(self.quick_xdf_label, 1, 1)
        load_xdf_button = QPushButton("Wczytaj XDF…")
        load_xdf_button.clicked.connect(self._load_xdf)
        file_layout.addWidget(load_xdf_button, 1, 2)
        open_definitions = QPushButton("Otwórz oficjalne XDF-y MS4X ↗")
        open_definitions.setObjectName("secondaryButton")
        open_definitions.clicked.connect(self._open_selected_xdf_repo)
        file_layout.addWidget(open_definitions, 0, 3, 2, 1)
        layout.addWidget(file_group)

        caution = QFrame()
        caution.setObjectName("infoBanner")
        caution_layout = QVBoxLayout(caution)
        caution_layout.setContentsMargins(14, 10, 14, 10)
        caution_label = QLabel(
            "Opcje pochodzą z opisu stałej w wczytanym XDF. Zmiany trafiają wyłącznie do lokalnej kopii BIN. "
            "Dopasuj XDF do ECU, wersji SW i rozmiaru odczytu."
        )
        caution_label.setWordWrap(True)
        caution_layout.addWidget(caution_label)
        layout.addWidget(caution)

        buttons = QHBoxLayout()
        self.reset_quickmods_button = QPushButton("Odrzuć zmiany")
        self.reset_quickmods_button.setObjectName("secondaryButton")
        self.reset_quickmods_button.clicked.connect(self._reset_quickmods)
        buttons.addWidget(self.reset_quickmods_button)
        save_quickmods_button = QPushButton("Zapisz nowy BIN…")
        save_quickmods_button.setObjectName("primaryButton")
        save_quickmods_button.clicked.connect(self._save_quickmods)
        buttons.addWidget(save_quickmods_button)
        buttons.addStretch(1)
        self.quickmods_summary = QLabel("Wczytaj BIN oraz pasujący XDF.")
        self.quickmods_summary.setObjectName("mutedLabel")
        buttons.addWidget(self.quickmods_summary)
        layout.addLayout(buttons)

        self.quickmods_table = QTableWidget(0, 4)
        self.quickmods_table.setHorizontalHeaderLabels(["Przełącznik z XDF", "Aktualna wartość", "Nowa wartość", "Opis źródłowy"])
        self.quickmods_table.verticalHeader().setVisible(False)
        self.quickmods_table.setAlternatingRowColors(True)
        self.quickmods_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.quickmods_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.quickmods_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.quickmods_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.quickmods_table, 1)
        return page

    def _build_adaptations(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 13, 8, 8)
        layout.setSpacing(13)

        intro = QFrame()
        intro.setObjectName("surface")
        intro_layout = QVBoxLayout(intro)
        intro_layout.setContentsMargins(18, 16, 18, 16)
        heading = QLabel("Adaptacje i funkcje serwisowe")
        heading.setObjectName("sectionTitle")
        text = QLabel(
            "MS4X Flasher dokumentuje reset adaptacji. Konkretne procedury przepustnicy, "
            "biegu jałowego, sond i MAF nie są włączane automatycznie: dostępność zależy od ECU, "
            "wersji oprogramowania i potwierdzonych warunków."
        )
        text.setWordWrap(True)
        intro_layout.addWidget(heading)
        intro_layout.addWidget(text)
        layout.addWidget(intro)

        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["Funkcja", "MS42", "MS43", "Źródło / sposób wykonania"])
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        entries = [
            ("Reset adaptacji ECU", "Dostępny w MS4X Flasher", "Dostępny w MS4X Flasher", "MS4X Flasher · akcja zmieniająca stan ECU"),
            ("Adaptacja przepustnicy", "Niepotwierdzona tutaj", "Niepotwierdzona tutaj", "Nie wywołujemy niezweryfikowanej procedury"),
            ("Bieg jałowy / MAF / lambda", "Zależne od ECU", "Zależne od ECU", "Wymaga wersji SW i źródłowej procedury"),
        ]
        table.setRowCount(len(entries))
        for row, values in enumerate(entries):
            for col, value in enumerate(values):
                table.setItem(row, col, QTableWidgetItem(value))
        layout.addWidget(table)

        conditions = QFrame()
        conditions.setObjectName("infoBanner")
        conditions_layout = QVBoxLayout(conditions)
        conditions_layout.setContentsMargins(15, 11, 15, 11)
        conditions_layout.addWidget(QLabel(
            "Żaden reset ani adaptacja nie zostanie wykonana przez AUTO_LOGIC. Użycie funkcji "
            "zmieniającej dane ECU wymaga Twojej osobnej decyzji w narzędziu serwisowym."
        ))
        layout.addWidget(conditions)
        action = QPushButton("Otwórz MS4X Flasher")
        action.setObjectName("primaryButton")
        action.clicked.connect(self._launch_flasher)
        layout.addWidget(action)
        layout.addStretch(1)
        return page

    def _build_flasher(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 13, 8, 8)
        layout.setSpacing(12)

        intro = QFrame()
        intro.setObjectName("surface")
        intro_layout = QVBoxLayout(intro)
        intro_layout.setContentsMargins(18, 16, 18, 16)
        heading = QLabel("Odczyt ECU i kontrola BIN")
        heading.setObjectName("sectionTitle")
        description = QLabel(
            "Identyfikacja ECU i pełny odczyt BIN działają bezpośrednio w AUTO_LOGIC przez "
            "K+DCAN/FTDI i DS2. Kopia oraz raport są zapisywane lokalnie; interfejs nie zawiera "
            "żadnej komendy zapisu do ECU."
        )
        description.setWordWrap(True)
        intro_layout.addWidget(heading)
        intro_layout.addWidget(description)
        layout.addWidget(intro)

        read_group = QGroupBox("Identyfikacja i pełny odczyt MS42 / MS43")
        read_layout = QVBoxLayout(read_group)
        read_layout.setContentsMargins(14, 18, 14, 14)
        read_controls = QHBoxLayout()
        read_controls.addWidget(QLabel("Port K-line:"))
        self.direct_port_label = QLabel("Wybierz wykryty port w zakładce Logger")
        self.direct_port_label.setObjectName("mutedLabel")
        read_controls.addWidget(self.direct_port_label, 1)
        self.port_selector.currentIndexChanged.connect(
            lambda _index: self.direct_port_label.setText(
                self.port_selector.currentData() or "Nie wykryto portu COM"
            )
        )
        self.direct_read_button = QPushButton("Identyfikuj i odczytaj ECU")
        self.direct_read_button.setObjectName("primaryButton")
        self.direct_read_button.clicked.connect(self._start_direct_read)
        read_controls.addWidget(self.direct_read_button)
        read_layout.addLayout(read_controls)
        self.direct_identity_label = QLabel("ECU: nie zidentyfikowano")
        self.direct_identity_label.setWordWrap(True)
        self.direct_identity_label.setObjectName("codeNote")
        read_layout.addWidget(self.direct_identity_label)
        self.direct_read_status = QLabel("Odczyt jest tylko do odczytu. Pełny obraz ma 512 KiB.")
        self.direct_read_status.setObjectName("mutedLabel")
        read_layout.addWidget(self.direct_read_status)
        self.direct_read_progress = QProgressBar()
        self.direct_read_progress.setRange(0, 100)
        self.direct_read_progress.setValue(0)
        read_layout.addWidget(self.direct_read_progress)
        layout.addWidget(read_group)

        check_group = QGroupBox("Kontrola pliku")
        form = QFormLayout(check_group)
        self.flash_file_value = QLabel("Brak BIN")
        self.flash_file_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.flash_size_value = QLabel("—")
        self.flash_hash_value = QLabel("—")
        self.flash_xdf_value = QLabel("Brak XDF")
        self.flash_match_value = QLabel("Wczytaj BIN i XDF, aby sprawdzić rozmiar")
        self.flash_match_value.setWordWrap(True)
        form.addRow("BIN:", self.flash_file_value)
        form.addRow("Rozmiar:", self.flash_size_value)
        form.addRow("SHA-256:", self.flash_hash_value)
        form.addRow("XDF:", self.flash_xdf_value)
        form.addRow("Zgodność rozmiaru:", self.flash_match_value)
        layout.addWidget(check_group)

        actions = QHBoxLayout()
        open_flasher = QPushButton("MS4X Flasher: DTC / serwis")
        open_flasher.setObjectName("primaryButton")
        open_flasher.clicked.connect(self._launch_flasher)
        actions.addWidget(open_flasher)
        load_bin = QPushButton("Wczytaj BIN do kontroli…")
        load_bin.setObjectName("secondaryButton")
        load_bin.clicked.connect(self._load_bin)
        actions.addWidget(load_bin)
        load_xdf = QPushButton("Wczytaj XDF…")
        load_xdf.setObjectName("secondaryButton")
        load_xdf.clicked.connect(self._load_xdf)
        actions.addWidget(load_xdf)
        actions.addStretch(1)
        layout.addLayout(actions)

        warning = QFrame()
        warning.setObjectName("infoBanner")
        warning_layout = QVBoxLayout(warning)
        warning_layout.setContentsMargins(15, 11, 15, 11)
        warning_layout.addWidget(QLabel(
            "Nie uruchamiamy zapisu ECU z AUTO_LOGIC. Przed zapisem użyj MS4X Flasher, "
            "zachowaj pełny odczyt i potwierdź zgodność ECU, wersji software oraz obrazu BIN."
        ))
        layout.addWidget(warning)
        layout.addStretch(1)
        return page

    def _build_simulator(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 13, 8, 8)
        layout.setSpacing(12)
        info = QFrame()
        info.setObjectName("infoBanner")
        info_layout = QVBoxLayout(info)
        info_layout.setContentsMargins(14, 10, 14, 10)
        info_layout.addWidget(QLabel(
            "Wyłącznie test offline. Wartości poniżej są syntetyczne, nie są parametrami ECU "
            "i nigdy nie są wysyłane do samochodu."
        ))
        layout.addWidget(info)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Profil testowy"))
        self.simulator_selector = QComboBox()
        self.simulator_selector.addItem("MS42", EcuType.MS42)
        self.simulator_selector.addItem("MS43", EcuType.MS43)
        self.simulator_selector.currentIndexChanged.connect(self._change_simulator)
        controls.addWidget(self.simulator_selector)
        self.simulator_button = QPushButton("Rozpocznij test")
        self.simulator_button.setObjectName("secondaryButton")
        self.simulator_button.clicked.connect(self._toggle_simulator)
        controls.addWidget(self.simulator_button)
        controls.addStretch(1)
        layout.addLayout(controls)
        self.simulator_table = QTableWidget(len(SIMULATED_CHANNELS), 3)
        self.simulator_table.setHorizontalHeaderLabels(["Kanał syntetyczny", "Wartość", "Jednostka"])
        self.simulator_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.simulator_table.verticalHeader().setVisible(False)
        layout.addWidget(self.simulator_table)
        self.simulator_status = QLabel("Test zatrzymany.")
        layout.addWidget(self.simulator_status)
        return page

    def _metric_card(self, heading: str, value: str, detail: str) -> QWidget:
        frame = QFrame()
        frame.setObjectName("metricCard")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(14, 14, 14, 14)
        title = QLabel(heading.upper())
        title.setObjectName("cardHeading")
        primary = QLabel(value)
        primary.setObjectName("cardValue")
        note = QLabel(detail)
        note.setObjectName("mutedLabel")
        note.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(primary)
        layout.addWidget(note)
        return frame

    def _feature_card(self, heading: str, value: str, detail: str) -> QWidget:
        return self._metric_card(heading, value, detail)

    @staticmethod
    def _separator() -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setObjectName("separator")
        return line

    def _refresh_ports(self) -> None:
        if not hasattr(self, "port_selector"):
            return
        if self.port_discovery_worker and self.port_discovery_worker.isRunning():
            return
        self.logger_status.setText("Wyszukuję dostępne porty COM…")
        self.port_discovery_worker = PortDiscoveryWorker(self)
        self.port_discovery_worker.ports_ready.connect(self._apply_ports)
        self.port_discovery_worker.start()

    def _apply_ports(self, ports: list[tuple[str, str]]) -> None:
        selected = self.port_selector.currentData()
        self.port_selector.clear()
        for name, description in ports:
            self.port_selector.addItem(f"{name} — {description}", name)
        if selected:
            index = self.port_selector.findData(selected)
            if index >= 0:
                self.port_selector.setCurrentIndex(index)
        elif ports:
            preferred = next(
                (
                    index
                    for index, (_, description) in enumerate(ports)
                    if "FTDI" in description.upper() or "K+DCAN" in description.upper()
                ),
                0,
            )
            self.port_selector.setCurrentIndex(preferred)
        if not ports:
            self.port_selector.addItem("Nie wykryto portu COM", None)
        if hasattr(self, "direct_port_label"):
            self.direct_port_label.setText(self.port_selector.currentData() or "Nie wykryto portu COM")
        if hasattr(self, "dashboard_cable_status"):
            if ports:
                name = self.port_selector.currentData()
                description = self.port_selector.currentText().partition(" — ")[2]
                self.dashboard_cable_status.setText(f"Kabel wykryty · {name}")
                self.dashboard_cable_detail.setText(
                    f"{description or 'Port szeregowy dostępny'}. Sprawdź ECU osobnym zapytaniem DS2."
                )
                self.dashboard_cable_tag.setText("KABEL WYKRYTY")
                self.dashboard_cable_tag.setObjectName("greenTag")
            else:
                self.dashboard_cable_status.setText("Nie wykryto portu COM")
                self.dashboard_cable_detail.setText(
                    "Podłącz interfejs USB i kliknij „Skanuj ponownie”."
                )
                self.dashboard_cable_tag.setText("BRAK KABLA")
                self.dashboard_cable_tag.setObjectName("amberTag")
            self.dashboard_cable_tag.style().unpolish(self.dashboard_cable_tag)
            self.dashboard_cable_tag.style().polish(self.dashboard_cable_tag)
            self.dashboard_port_value.setText(
                self.port_selector.currentText() if self.port_selector.currentData() else "Nie znaleziono portu"
            )
        self.logger_status.setText(
            "Wczytaj definicję ADX i wybierz port K-line."
            if ports
            else "Nie znaleziono portu COM. Podłącz interfejs i odśwież porty."
        )

    def _sync_dashboard_port(self, _index: int = -1) -> None:
        if not hasattr(self, "port_selector") or not hasattr(self, "dashboard_port_value"):
            return
        port_name = self.port_selector.currentData()
        self.dashboard_port_value.setText(
            self.port_selector.currentText() if port_name else "Nie znaleziono portu"
        )
        if hasattr(self, "direct_port_label"):
            self.direct_port_label.setText(port_name or "Nie wykryto portu COM")
        if port_name and not self.dashboard_cable_status.text().startswith("Kabel wykryty"):
            description = self.port_selector.currentText().partition(" — ")[2]
            self.dashboard_cable_status.setText(f"Kabel wykryty · {port_name}")
            self.dashboard_cable_detail.setText(
                f"{description or 'Port szeregowy dostępny'}. Sprawdź ECU osobnym zapytaniem DS2."
            )

    def _identify_ecu(self) -> None:
        if self.identity_worker and self.identity_worker.isRunning():
            return
        if self.read_worker and self.read_worker.isRunning():
            QMessageBox.information(self, "Odczyt w toku", "Poczekaj na zakończenie odczytu pamięci ECU.")
            return
        if self.live_worker and self.live_worker.isRunning():
            QMessageBox.information(self, "Port jest zajęty", "Zatrzymaj logger przed identyfikacją ECU.")
            return
        port_name = self.port_selector.currentData()
        if not port_name:
            self.dashboard_id_detail.setText("Nie ma portu COM. Najpierw kliknij „Skanuj ponownie”.")
            self._refresh_ports()
            return

        self.dashboard_identify_button.setEnabled(False)
        self.dashboard_identify_button.setText("Odpytuję ECU…")
        self.dashboard_ecu_tag.setText("IDENTYFIKACJA")
        self.dashboard_ecu_tag.setObjectName("amberTag")
        self.dashboard_ecu_tag.style().unpolish(self.dashboard_ecu_tag)
        self.dashboard_ecu_tag.style().polish(self.dashboard_ecu_tag)
        self.dashboard_id_detail.setText(f"Zapytanie DS2 9600 8E1 przez {port_name}. Bez zapisu do ECU.")
        self.direct_identity_label.setText(f"Test identyfikacji DS2 · {port_name} · zapytanie tylko do odczytu")
        self.identity_worker = EcuIdentifyWorker(port_name, self)
        self.identity_worker.completed.connect(self._on_identity_result)
        self.identity_worker.failed.connect(self._on_identity_failed)
        self.identity_worker.finished.connect(self._on_identity_finished)
        self.identity_worker.start()

    def _on_identity_result(self, identity: Ds2Identity) -> None:
        raw_fields = " · ".join(identity.fields) if identity.fields else "brak pól tekstowych"
        if not identity.accepted:
            message = f"ECU odpowiedziało kodem 0x{identity.acknowledgement:02X}; identyfikacja nie została zaakceptowana."
            self.connection_badge.setText("●  ECU ODRZUCIŁO ID")
            self.connection_badge.setProperty("connected", False)
            self.dashboard_ecu_tag.setText("ECU ODRZUCIŁO")
            self.dashboard_ecu_tag.setObjectName("amberTag")
            self.dashboard_ecu_value.setText(message)
            self.dashboard_id_detail.setText(f"Dane odpowiedzi: {raw_fields}")
            self.direct_identity_label.setText(message)
        else:
            family = identity.ecu_family or "DME · rodzina nieustalona"
            version = identity.firmware_version or "Wersja do potwierdzenia z BIN"
            self.connection_badge.setText("●  ECU ODPOWIEDZIAŁO")
            self.connection_badge.setProperty("connected", True)
            self.dashboard_ecu_tag.setText("ECU ODPOWIEDZIAŁO")
            self.dashboard_ecu_tag.setObjectName("greenTag")
            self.dashboard_ecu_value.setText(f"{family} · {version}")
            self.dashboard_id_detail.setText(
                f"DS2 ACK i XOR poprawne · ECU ID {identity.ecu_number or '—'} · pola: {raw_fields}"
            )
            self.direct_identity_label.setText(
                f"DS2 ECU-ID: {family} · {version} · ECU number {identity.ecu_number or 'nieznany'}\n"
                f"Odpowiedź: {identity.raw_frame.hex(' ').upper()}\nPola: {raw_fields}"
            )
            if identity.ecu_family:
                family_type = EcuType(identity.ecu_family)
                index = self.ecu_selector.findData(family_type)
                if index >= 0:
                    self.ecu_selector.setCurrentIndex(index)
                self.ms42_choice.setChecked(family_type == EcuType.MS42)
                self.ms43_choice.setChecked(family_type == EcuType.MS43)
            if identity.ecu_family and identity.firmware_version:
                xdf_path = bundled_xdf_path(identity.ecu_family, identity.firmware_version)
                if xdf_path is not None:
                    try:
                        definition = self.quickmods.load_definition(xdf_path)
                    except (OSError, ValueError) as error:
                        self.active_xdf_label.setText("XDF: błąd dopasowania")
                        self.quick_xdf_label.setText(f"Nie udało się wczytać dopasowanego XDF: {error}")
                    else:
                        self.active_xdf_label.setText(f"XDF: {xdf_path.name}")
                        self.quick_xdf_label.setText(
                            f"{definition.title} · {len(definition.quick_mods)} przełączników · oczekiwanie na BIN"
                        )
                        self._refresh_quickmods()
        self.dashboard_ecu_tag.style().unpolish(self.dashboard_ecu_tag)
        self.dashboard_ecu_tag.style().polish(self.dashboard_ecu_tag)
        self.connection_badge.style().unpolish(self.connection_badge)
        self.connection_badge.style().polish(self.connection_badge)
        self.statusBar().showMessage("Zakończono identyfikacyjne zapytanie DS2. Nie zapisano danych do ECU.")
        if identity.accepted and identity.ecu_family:
            self._ensure_family_adx(identity.ecu_family)

    def _on_identity_failed(self, message: str) -> None:
        self.connection_badge.setText("●  ECU NIE ODPOWIADA")
        self.connection_badge.setProperty("connected", False)
        self.connection_badge.style().unpolish(self.connection_badge)
        self.connection_badge.style().polish(self.connection_badge)
        self.dashboard_ecu_tag.setText("ECU NIE ODPOWIADA")
        self.dashboard_ecu_tag.setObjectName("amberTag")
        self.dashboard_ecu_tag.style().unpolish(self.dashboard_ecu_tag)
        self.dashboard_ecu_tag.style().polish(self.dashboard_ecu_tag)
        self.dashboard_ecu_value.setText("Nie uzyskano odpowiedzi identyfikacyjnej")
        self.dashboard_id_detail.setText(message)
        self.direct_identity_label.setText(message)
        self.statusBar().showMessage("Test DS2 zakończony: interfejs i odpowiedź ECU są raportowane osobno.")

    def _on_identity_finished(self) -> None:
        self.dashboard_identify_button.setEnabled(True)
        self.dashboard_identify_button.setText("Identyfikuj ECU po kablu")

    def _ensure_family_adx(self, family: str) -> None:
        if family in self.adx_families_ready:
            return
        if self.adx_family_worker and self.adx_family_worker.isRunning():
            return
        if not hasattr(self, "logger_status"):
            return
        self.logger_status.setText(f"Przygotowuję oficjalne ADX MS4X dla {family}…")
        self.adx_family_worker = AdxFamilyDownloadWorker(family, self)
        self.adx_family_worker.completed.connect(self._on_family_adx_ready)
        self.adx_family_worker.failed.connect(self._on_family_adx_failed)
        self.adx_family_worker.start()

    def _on_family_adx_ready(self, result: AdxFamilyResult) -> None:
        if result.available:
            self.adx_families_ready.add(result.ecu_family)
        ready = len(result.available)
        total = ready + len(result.failures)
        if result.failures:
            self.logger_status.setText(
                f"ADX {result.ecu_family}: dostępne {ready}/{total}. Wybierz pobraną definicję; "
                "braki można ponowić w zakładce Datalogger."
            )
        else:
            self.logger_status.setText(
                f"ADX {result.ecu_family}: przygotowano {ready} oficjalne profile. "
                "W Dataloggerze wybierz potwierdzony silnik i użyj pamięci offline."
            )

    def _on_family_adx_failed(self, message: str) -> None:
        self.logger_status.setText(f"Nie udało się przygotować ADX z MS4X: {message}")

    def _start_direct_read(self) -> None:
        if self.read_worker and self.read_worker.isRunning():
            self.direct_read_status.setText("Przerywam po zakończeniu bieżącej ramki…")
            self.read_worker.request_cancel()
            self.direct_read_button.setEnabled(False)
            return
        if self.live_worker and self.live_worker.isRunning():
            QMessageBox.information(
                self,
                "Port jest zajęty",
                "Zatrzymaj logger przed identyfikacją i pełnym odczytem ECU.",
            )
            return
        port_name = self.port_selector.currentData()
        if not port_name:
            self._refresh_ports()
            port_name = self.port_selector.currentData()
        if not port_name:
            QMessageBox.information(
                self,
                "Nie wykryto kabla",
                "Podłącz interfejs K+DCAN, włącz zapłon i odśwież porty COM.",
            )
            return

        self.direct_port_label.setText(port_name)
        self.direct_read_status.setText("Otwieram port i wysyłam wyłącznie zapytania identyfikacyjne DS2.")
        self.direct_read_progress.setRange(0, 0)
        self.direct_read_button.setText("Przerwij odczyt")
        self.direct_read_button.setEnabled(True)
        self.read_worker = DirectReadWorker(port_name, self)
        self.read_worker.progress.connect(self._on_direct_read_progress)
        self.read_worker.identity_ready.connect(self._on_direct_identity)
        self.read_worker.completed.connect(self._on_direct_read_completed)
        self.read_worker.failed.connect(self._on_direct_read_failed)
        self.read_worker.finished.connect(self._on_direct_read_finished)
        self.read_worker.start()

    def _on_direct_read_progress(self, progress: ReadProgress) -> None:
        self.direct_read_status.setText(progress.message)
        if progress.total > 0:
            self.direct_read_progress.setRange(0, progress.total)
            self.direct_read_progress.setValue(progress.completed)

    def _on_direct_identity(self, identity) -> None:
        self.ecu_type = EcuType(identity.ecu)
        index = self.ecu_selector.findData(self.ecu_type)
        if index >= 0:
            previous = self.ecu_selector.blockSignals(True)
            self.ecu_selector.setCurrentIndex(index)
            self.ecu_selector.blockSignals(previous)
        self.direct_identity_label.setText(
            f"ECU: {identity.ecu} · HW {identity.hardware_number} · SW {identity.software_number} · "
            f"klucz DS2 {identity.dispatch_id} · BMW {identity.bmw_number}"
        )
        self.dashboard_ecu_tag.setText("ECU ZIDENTYFIKOWANE")
        self.dashboard_ecu_tag.setObjectName("greenTag")
        self.dashboard_ecu_tag.style().unpolish(self.dashboard_ecu_tag)
        self.dashboard_ecu_tag.style().polish(self.dashboard_ecu_tag)
        self.dashboard_ecu_value.setText(
            f"{identity.ecu} · HW {identity.hardware_number} · SW {identity.software_number}"
        )
        self.dashboard_id_detail.setText(f"BMW {identity.bmw_number} · klucz DS2 {identity.dispatch_id}")
        self.connection_badge.setText("●  ECU ODPOWIEDZIAŁO")
        self.connection_badge.setProperty("connected", True)
        self.connection_badge.style().unpolish(self.connection_badge)
        self.connection_badge.style().polish(self.connection_badge)
        self.statusBar().showMessage(f"Zidentyfikowano {identity.ecu}; rozpoczynam bezpieczny odczyt pamięci.")

    def _on_direct_read_completed(self, identity, binary_path: str, report_path: str) -> None:
        # A previous ECU's XDF must never be reused after a new direct read.
        self.quickmods.clear_definition()
        try:
            image = self.quickmods.load_bin(binary_path)
        except (OSError, ValueError) as error:
            self.direct_read_status.setText(f"Odczyt zapisano, ale nie można wczytać BIN: {error}")
            return
        self.quick_bin_label.setText(binary_path)
        self.active_bin_label.setText(f"BIN: {Path(binary_path).name}")
        firmware_version = detect_firmware_version(identity.ecu, image)
        matching_xdf = bundled_xdf_path(identity.ecu, firmware_version)
        xdf_loaded = False
        xdf_issue: str | None = None
        if matching_xdf is not None:
            try:
                definition = self.quickmods.load_definition(matching_xdf)
            except (OSError, ValueError) as error:
                xdf_issue = str(error)
                self.active_xdf_label.setText("XDF: błąd ładowania")
            else:
                xdf_loaded = True
                self.quick_xdf_label.setText(
                    f"{definition.title} · {len(definition.quick_mods)} przełączników"
                )
                self.active_xdf_label.setText(f"XDF: {matching_xdf.name}")
        else:
            self.quick_xdf_label.setText(
                f"Firmware {firmware_version or 'nierozpoznany'} · brak potwierdzonego XDF"
            )
            self.active_xdf_label.setText("XDF: nie dopasowano")
            self.direct_read_status.setText(
                f"Odczyt zapisany. Dla {identity.ecu} firmware {firmware_version or 'nierozpoznanego'} "
                "brakuje dokładnego, potwierdzonego XDF."
            )
        self.direct_identity_label.setText(
            f"ECU: {identity.ecu} · HW {identity.hardware_number} · SW {identity.software_number} · "
            f"firmware {firmware_version or 'niepotwierdzony'} · klucz DS2 {identity.dispatch_id}"
        )
        if self.quickmods.definition:
            self.quick_xdf_label.setText(
                f"{self.quickmods.definition.title} · {len(self.quickmods.definition.quick_mods)} przełączników"
            )
        self._refresh_quickmods()
        self._refresh_flasher_summary(image)
        self.direct_read_progress.setRange(0, 100)
        self.direct_read_progress.setValue(100)
        if xdf_loaded:
            self.direct_read_status.setText(
                f"Pełny odczyt {identity.ecu} · firmware {firmware_version}; dokładny XDF załadowany. "
                f"Raport: {report_path}"
            )
        elif xdf_issue:
            self.direct_read_status.setText(f"BIN zapisano; pasujący XDF nie został wczytany: {xdf_issue}")
        else:
            self.direct_read_status.setText(
                f"Pełny odczyt zapisany; firmware {firmware_version or 'nierozpoznany'} nie ma wbudowanego XDF. "
                f"Raport: {report_path}"
            )
        self.tabs.setCurrentIndex(3)
        self.statusBar().showMessage(f"Odczyt {identity.ecu} zakończony; BIN wczytany do Quick Mods.")

    def _on_direct_read_failed(self, message: str) -> None:
        self.direct_read_status.setText(message)
        self.direct_read_progress.setRange(0, 100)
        if "przerwany przez użytkownika" not in message.lower():
            QMessageBox.warning(self, "Odczyt ECU", message)

    def _on_direct_read_finished(self) -> None:
        self.direct_read_button.setEnabled(True)
        self.direct_read_button.setText("Identyfikuj i odczytaj ECU")

    def _change_ecu(self, index: int) -> None:
        selected = self.ecu_selector.itemData(index)
        try:
            self.ecu_type = EcuType(selected)
        except (TypeError, ValueError):
            self.ecu_type = EcuType.UNKNOWN
        if hasattr(self, "ms42_choice"):
            self.ms42_choice.setChecked(self.ecu_type == EcuType.MS42)
            self.ms43_choice.setChecked(self.ecu_type == EcuType.MS43)
        self._refresh_adx_catalog()
        if self.ecu_type == EcuType.UNKNOWN:
            self.statusBar().showMessage("Wybierz MS42 albo MS43 przed połączeniem.")
        else:
            self.statusBar().showMessage(f"Wybrany profil: {self.ecu_type.value}. Zweryfikuj zgodność ADX/XDF.")

    def _refresh_adx_catalog(self) -> None:
        if not hasattr(self, "adx_catalog_selector"):
            return
        selected_key = self.adx_catalog_selector.currentData()
        family = None if self.ecu_type == EcuType.UNKNOWN else self.ecu_type.value
        entries = catalog_entries(family)
        self.adx_catalog_selector.blockSignals(True)
        self.adx_catalog_selector.clear()
        self.adx_catalog_selector.addItem("Wybierz silnik i definicję…", None)
        for entry in entries:
            self.adx_catalog_selector.addItem(entry.label, entry.key)
        if selected_key:
            index = self.adx_catalog_selector.findData(selected_key)
            if index >= 0:
                self.adx_catalog_selector.setCurrentIndex(index)
        self.adx_catalog_selector.blockSignals(False)
        self._update_adx_cache_button()

    def _update_adx_cache_button(self) -> None:
        if not hasattr(self, "cached_adx_button"):
            return
        key = self.adx_catalog_selector.currentData()
        if not key:
            self.cached_adx_button.setEnabled(False)
            self.cached_adx_button.setToolTip("Najpierw wybierz profil silnika.")
            return
        entry = get_catalog_entry(key)
        path = default_adx_cache_directory() / entry.file_name
        self.cached_adx_button.setEnabled(path.is_file())
        self.cached_adx_button.setToolTip(
            f"{path}" if path.is_file() else "Ta definicja nie została jeszcze pobrana na tym komputerze."
        )

    def _download_selected_adx(self) -> None:
        key = self.adx_catalog_selector.currentData()
        if not key:
            QMessageBox.information(self, "Wybierz profil", "Wybierz rodzinę silnika dla definicji ADX.")
            return
        if self.ecu_type == EcuType.UNKNOWN:
            QMessageBox.information(self, "Wybierz sterownik", "Najpierw wybierz MS42 albo MS43 w pasku sterownika.")
            return
        entry = get_catalog_entry(key)
        if entry.ecu_family != self.ecu_type.value:
            QMessageBox.warning(self, "Niezgodna rodzina ECU", "Wybrana definicja ADX nie jest przeznaczona dla bieżącego profilu ECU.")
            return
        if self.adx_download_worker and self.adx_download_worker.isRunning():
            return

        self.download_adx_button.setEnabled(False)
        self.cached_adx_button.setEnabled(False)
        self.logger_status.setText(f"Pobieram {entry.file_name} z oficjalnej strony MS4X… {entry.patch_requirement}")
        self.adx_download_worker = AdxDownloadWorker(key, self)
        self.adx_download_worker.completed.connect(self._on_adx_downloaded)
        self.adx_download_worker.failed.connect(self._on_adx_download_failed)
        self.adx_download_worker.start()

    def _load_cached_selected_adx(self) -> None:
        key = self.adx_catalog_selector.currentData()
        if not key:
            return
        try:
            result = load_cached_adx(key)
        except (OSError, ValueError) as error:
            QMessageBox.information(self, "Brak definicji offline", str(error))
            self._update_adx_cache_button()
            return
        self._activate_adx(result.path)
        self.logger_status.setText(
            f"ADX z pamięci offline · SHA-256 {result.sha256[:16]}… · {result.entry.patch_requirement}"
        )

    def _on_adx_downloaded(self, result: DownloadedAdx) -> None:
        self.download_adx_button.setEnabled(True)
        self._update_adx_cache_button()
        if self.ecu_type == EcuType.UNKNOWN or result.entry.ecu_family != self.ecu_type.value:
            self.logger_status.setText(
                f"ADX zapisano w pamięci aplikacji, ale nie wczytano: zmienił się profil ECU. Plik: {result.path}"
            )
            return
        if self._activate_adx(result.path):
            self.logger_status.setText(
                f"Pobrano z MS4X · {result.size_bytes:,} B · SHA-256 {result.sha256[:16]}… · "
                f"{result.entry.patch_requirement}"
            )

    def _on_adx_download_failed(self, message: str) -> None:
        self.download_adx_button.setEnabled(True)
        self._update_adx_cache_button()
        self.logger_status.setText("Pobieranie ADX nie powiodło się. Jeśli plik jest w pamięci, użyj trybu offline.")
        QMessageBox.warning(self, "Nie udało się pobrać ADX z MS4X", message)

    def _load_adx(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Wybierz definicję loggera TunerPro", "", "Definicje ADX (*.adx);;Wszystkie pliki (*.*)")
        if not path:
            return
        self._activate_adx(Path(path))

    def _activate_adx(self, path: str | Path) -> bool:
        try:
            definition = AdxDefinition.load(path)
        except (ValueError, OSError) as error:
            QMessageBox.critical(self, "Nie można wczytać ADX", str(error))
            return False
        if self.live_worker and self.live_worker.isRunning():
            QMessageBox.warning(self, "Logger połączony", "Najpierw rozłącz aktywną sesję DS2.")
            return False
        self.adx_definition = definition
        self.logger.clear()
        self.live_parameters.clear()
        self.live_history.clear()
        self.curves.clear()
        self.live_plot.clear()
        self.adx_file_label.setText(str(definition.path))
        self.active_adx_label.setText(f"ADX: {definition.path.name}")
        self.adx_command_summary.setText(
            f"{definition.description}\n"
            f"Łączenie: {definition.connect.request.data.hex(' ').upper()} → {definition.connect.response.header.hex(' ').upper()} · "
            f"Odczyt: {definition.monitor.request.data.hex(' ').upper()} → {definition.monitor.response.header.hex(' ').upper()} · "
            f"Rozłączenie: {definition.disconnect.request.data.hex(' ').upper()}"
        )
        self.parameter_table.setRowCount(len(definition.values) + len(definition.bitmasks))
        self.curves.clear()
        palette = ["#58a6ff", "#f2a65a", "#5ad6a0", "#c792ea", "#f07178", "#e4d76b", "#6cd7d0", "#ff7ac6"]
        for row, value in enumerate(definition.values):
            self._set_table_item(self.parameter_table, row, 0, value.title, checkable=True, checked=row < 8)
            self._set_table_item(self.parameter_table, row, 1, "—")
            self._set_table_item(self.parameter_table, row, 2, value.units)
            self._set_table_item(self.parameter_table, row, 3, "—")
            self._set_table_item(self.parameter_table, row, 4, "—")
            self.curves[value.identifier] = self.live_plot.plot(
                pen=pg.mkPen(palette[row % len(palette)], width=2), name=value.title
            )
        for index, value in enumerate(definition.bitmasks, start=len(definition.values)):
            self._set_table_item(self.parameter_table, index, 0, value.title, checkable=True, checked=False)
            self._set_table_item(self.parameter_table, index, 1, "—")
            self._set_table_item(self.parameter_table, index, 2, "on/off")
            self._set_table_item(self.parameter_table, index, 3, "—")
            self._set_table_item(self.parameter_table, index, 4, "—")
        self.statusBar().showMessage(f"ADX gotowy: {len(definition.values)} kanałów; sprawdź wersję ECU i wymagany patch.")
        return True

    def _toggle_connection(self) -> None:
        if self.live_worker and self.live_worker.isRunning():
            self._stop_live_logger()
            return
        if self.adx_definition is None:
            QMessageBox.information(self, "Brak ADX", "Wczytaj definicję loggera z MS4X.")
            return
        port_name = self.port_selector.currentData()
        if not port_name:
            QMessageBox.information(self, "Brak portu", "Podłącz interfejs K-line/K+DCAN i odśwież listę portów COM.")
            return
        if self.ecu_type == EcuType.UNKNOWN:
            QMessageBox.information(self, "Wybierz ECU", "Wybierz MS42 albo MS43 i upewnij się, że ADX jest do niego przeznaczony.")
            return
        answer = QMessageBox.question(
            self,
            "Rozpocząć odczyt DS2?",
            "AUTO_LOGIC wyśle wyłącznie ramki z makr connect/monitor/disconnect w wybranym ADX.\n\n"
            f"ECU: {self.ecu_type.value}\nPort: {port_name}\nADX: {self.adx_definition.path.name}\n"
            f"Connect: {self.adx_definition.connect.request.data.hex(' ').upper()}\n"
            f"Monitor: {self.adx_definition.monitor.request.data.hex(' ').upper()}\n\n"
            "Potwierdź, że ADX pasuje do sterownika i jego wersji software.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.live_worker = LiveLoggerWorker(self.adx_definition, port_name, self.ecu_type.value, self)
        self.live_worker.sample_ready.connect(self._on_live_sample)
        self.live_worker.status_changed.connect(self._on_live_status)
        self.live_worker.failed.connect(self._on_live_error)
        self.live_worker.finished.connect(self._on_worker_finished)
        self.connect_button.setText("Rozłącz")
        self.live_worker.start()

    def _stop_live_logger(self) -> None:
        worker = self.live_worker
        if worker is None or not worker.isRunning():
            return
        worker.request_stop()
        self.logger_status.setText("Zamykanie sesji DS2…")
        worker.wait(1200)
        if worker.isRunning():
            self.logger_status.setText("Oczekiwanie na zakończenie odpowiedzi DS2…")

    def _on_live_status(self, message: str) -> None:
        self.logger_status.setText(message)
        self.connection_badge.setText("●  ŁĄCZENIE" if message.startswith("Łączę") else "●  POŁĄCZONO")
        self.connection_badge.setProperty("connected", message.startswith("Połączono z ECU"))
        self.connection_badge.style().unpolish(self.connection_badge)
        self.connection_badge.style().polish(self.connection_badge)

    def _on_live_error(self, message: str) -> None:
        self.logger_status.setText(f"Błąd DS2: {message}")
        self.connection_badge.setText("●  BŁĄD POŁĄCZENIA")
        self.statusBar().showMessage("Sesja loggera została zatrzymana.")

    def _on_worker_finished(self) -> None:
        self.connect_button.setText("Połącz i loguj")
        self.connection_badge.setText("●  ROZŁĄCZONO")
        self.connection_badge.setProperty("connected", False)
        self.connection_badge.style().unpolish(self.connection_badge)
        self.connection_badge.style().polish(self.connection_badge)

    def _on_live_sample(self, parameters: list[Parameter]) -> None:
        self.live_parameters = {item.key: item for item in parameters}
        selected = self._selected_channel_keys()
        self.logger.capture(parameters, selected, self.ecu_type.value, recording=self.recording)
        self._refresh_parameter_table()
        for item in parameters:
            if item.key in selected and item.key in self.curves:
                self.live_history[item.key].append(item.value)
                self.curves[item.key].setData(list(self.live_history[item.key]))
        if self.recording:
            self.sample_status.setText(f"Zapis CSV: {len(self.logger.rows)} próbek")

    def _selected_channel_keys(self) -> set[str]:
        selected = set()
        if self.adx_definition is None:
            return selected
        for row, definition in enumerate(self.adx_definition.values):
            item = self.parameter_table.item(row, 0)
            if item is not None and item.checkState().value == 2:
                selected.add(definition.identifier)
        offset = len(self.adx_definition.values)
        for index, bitmask in enumerate(self.adx_definition.bitmasks):
            item = self.parameter_table.item(offset + index, 0)
            if item is not None and item.checkState().value == 2:
                selected.add(bitmask.identifier)
        return selected

    def _refresh_parameter_table(self, *_args) -> None:
        if self.adx_definition is None:
            return
        selected_only = self.channel_filter.currentIndex() == 1
        selected = self._selected_channel_keys()
        for row, definition in enumerate(self.adx_definition.values):
            item = self.parameter_table.item(row, 0)
            if item is None:
                continue
            self.parameter_table.setRowHidden(row, selected_only and definition.identifier not in selected)
            parameter = self.live_parameters.get(definition.identifier)
            if parameter is None:
                continue
            self._set_table_item(self.parameter_table, row, 1, f"{parameter.value:.3f}")
            self._set_table_item(self.parameter_table, row, 2, parameter.unit)
            minimum = self.logger.minimum.get(parameter.key)
            maximum = self.logger.maximum.get(parameter.key)
            self._set_table_item(self.parameter_table, row, 3, "—" if minimum is None else f"{minimum:.3f}")
            self._set_table_item(self.parameter_table, row, 4, "—" if maximum is None else f"{maximum:.3f}")

    def _toggle_recording(self) -> None:
        if not self.recording:
            if not self.live_worker or not self.live_worker.isRunning():
                QMessageBox.information(self, "Brak danych", "Połącz się z ECU przed rozpoczęciem zapisu CSV.")
                return
            if not self._selected_channel_keys():
                QMessageBox.information(self, "Brak kanałów", "Zaznacz kanały, które mają trafić do CSV.")
                return
            self.logger.clear()
            self.recording = True
            self.record_button.setText("Zatrzymaj zapis CSV")
            self.sample_status.setText("Oczekiwanie na próbki…")
            return
        self.recording = False
        self.record_button.setText("Rozpocznij zapis CSV")
        self.sample_status.setText(f"Zapis zatrzymany: {len(self.logger.rows)} próbek")

    def _export_csv(self) -> None:
        if not self.logger.rows:
            QMessageBox.information(self, "Brak danych", "Rozpocznij zapis CSV podczas sesji loggera.")
            return
        default = f"auto_logic_ms4x_{datetime.now():%Y%m%d_%H%M%S}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Zapis sesji loggera", default, "CSV (*.csv)")
        if not path:
            return
        try:
            self.logger.export_csv(path)
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Błąd zapisu CSV", str(error))
            return
        QMessageBox.information(self, "CSV zapisany", f"Zapisano plik:\n{path}")

    def _clear_logger(self) -> None:
        self.logger.clear()
        self.live_history.clear()
        for curve in self.curves.values():
            curve.setData([])
        self._refresh_parameter_table()
        self.sample_status.setText("Sesja wyczyszczona")

    def _load_bin(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Wybierz lokalny obraz BIN", "", "Pliki BIN (*.bin *.rom);;Wszystkie pliki (*.*)")
        if not path:
            return
        try:
            image = self.quickmods.load_bin(path)
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Nie można wczytać BIN", str(error))
            return
        self.quick_bin_label.setText(str(Path(path)))
        self.active_bin_label.setText(f"BIN: {Path(path).name}")
        if self.quickmods.definition:
            self.quick_xdf_label.setText(
                f"{self.quickmods.definition.title} · {len(self.quickmods.definition.quick_mods)} przełączników"
            )
        self._refresh_quickmods()
        self._refresh_flasher_summary(image)
        self.statusBar().showMessage(f"Wczytano BIN: {len(image):,} B. Plik źródłowy nie został zmieniony.")

    def _load_xdf(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Wybierz definicję TunerPro", "", "Definicje XDF (*.xdf);;Wszystkie pliki (*.*)")
        if not path:
            return
        try:
            definition = self.quickmods.load_definition(path)
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Nie można wczytać XDF", str(error))
            return
        self.quick_xdf_label.setText(
            f"{definition.title} · baza 0x{definition.base_offset:X} · "
            f"{len(definition.quick_mods)} przełączników"
        )
        self.active_xdf_label.setText(f"XDF: {definition.path.name}")
        self._refresh_quickmods()
        self._refresh_flasher_summary()
        self.statusBar().showMessage(f"Wczytano XDF: {definition.title}.")

    def _refresh_quickmods(self) -> None:
        states = self.quickmods.switches()
        self.quickmods_table.setRowCount(len(states))
        for row, state in enumerate(states):
            current_desc = state.selected_option.description if state.selected_option else "Wartość nieopisana w XDF"
            self._set_table_item(self.quickmods_table, row, 0, state.constant.title)
            self._set_table_item(
                self.quickmods_table,
                row,
                1,
                f"{state.raw_value} · {current_desc}" if current_desc else str(state.raw_value),
            )
            combo = QComboBox()
            combo.setMinimumWidth(280)
            if state.selected_option is None:
                combo.addItem(f"Bieżąca wartość: {state.raw_value} (brak opisu)", state.raw_value)
            for choice in state.constant.choices:
                combo.addItem(f"{choice.raw_value} · {choice.description}", choice.raw_value)
            index = combo.findData(state.raw_value)
            combo.setCurrentIndex(max(0, index))
            combo.currentIndexChanged.connect(
                lambda _index, key=state.constant.title, control=combo: self._apply_quickmod_selection(key, control)
            )
            self.quickmods_table.setCellWidget(row, 2, combo)
            description = state.constant.description or "Opis w XDF nie został podany."
            self._set_table_item(self.quickmods_table, row, 3, description)
            self.quickmods_table.item(row, 3).setToolTip(description)
        if states:
            self.quickmods_summary.setText(
                f"{len(states)} przełączników z XDF · {len(self.quickmods.edits)} lokalnych zmian"
            )
        elif self.quickmods.ready:
            self.quickmods_summary.setText("W XDF nie znaleziono stałych c_conf_* z opisanymi wartościami.")
        else:
            self.quickmods_summary.setText("Wczytaj BIN oraz pasujący XDF.")
        self._refresh_flasher_summary()

    def _apply_quickmod_selection(self, key: str, control: QComboBox) -> None:
        value = control.currentData()
        if value is None:
            return
        try:
            self.quickmods.apply_switch(key, int(value))
        except ValueError as error:
            QMessageBox.warning(self, "Zmiana zablokowana", str(error))
            self._refresh_quickmods()
            return
        self._refresh_quickmods()

    def _reset_quickmods(self) -> None:
        if self.quickmods.bin_path is None:
            return
        if self.quickmods.edits:
            answer = QMessageBox.question(
                self,
                "Odrzucić zmiany?",
                "Wszystkie zmiany w pamięci zostaną odrzucone. Oryginalny plik BIN pozostanie bez zmian.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.quickmods.load_bin(self.quickmods.bin_path)
        self._refresh_quickmods()

    def _save_quickmods(self) -> None:
        if not self.quickmods.ready:
            QMessageBox.information(self, "Brak plików", "Wczytaj BIN oraz pasujący XDF.")
            return
        source = self.quickmods.bin_path
        assert source is not None
        default = str(source.with_name(source.stem + "_AUTO_LOGIC.bin"))
        path, _ = QFileDialog.getSaveFileName(self, "Zapis nowej kopii BIN", default, "Pliki BIN (*.bin)")
        if not path:
            return
        overwrite = False
        if Path(path).exists():
            answer = QMessageBox.question(
                self,
                "Nadpisać plik?",
                f"Plik już istnieje:\n{path}\n\nCzy nadpisać tę kopię?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            overwrite = True
        try:
            target = self.quickmods.save_copy(path, overwrite=overwrite)
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Nie można zapisać kopii BIN", str(error))
            return
        self._refresh_flasher_summary()
        QMessageBox.information(
            self,
            "Kopia BIN zapisana",
            f"Zapisano lokalny plik:\n{target}\n\n"
            "AUTO_LOGIC nie zapisał danych do ECU. Przed użyciem pliku sprawdź zgodność i checksum w MS4X Flasher.",
        )

    def _open_selected_xdf_repo(self) -> None:
        target = MS4X_PAGES["ms42"] if self.ecu_type == EcuType.MS42 else MS4X_PAGES["ms43"]
        QDesktopServices.openUrl(QUrl(target))

    def _refresh_flasher_summary(self, image: bytes | None = None) -> None:
        if self.quickmods.bin_path is None:
            self.flash_file_value.setText("Brak BIN")
            self.flash_size_value.setText("—")
            self.flash_hash_value.setText("—")
            self.flash_xdf_value.setText("Brak XDF")
            self.flash_match_value.setText("Wczytaj BIN i XDF, aby sprawdzić rozmiar")
            return
        path = self.quickmods.bin_path
        self.flash_file_value.setText(str(path))
        self.flash_size_value.setText(f"{self.quickmods.image_size or 0:,} B")
        try:
            self.flash_hash_value.setText(sha256_file(path))
        except OSError:
            self.flash_hash_value.setText("Nie można obliczyć")
        definition = self.quickmods.definition
        self.flash_xdf_value.setText(definition.title if definition else "Brak XDF")
        if definition is None:
            self.flash_match_value.setText("Nie sprawdzono: wczytaj XDF.")
        elif definition.expected_size is None:
            self.flash_match_value.setText("XDF nie deklaruje regionu o znanym rozmiarze.")
        elif self.quickmods.image_size == definition.expected_size:
            self.flash_match_value.setText(f"Rozmiar pasuje: {definition.expected_size:,} B. Wersję SW potwierdź osobno.")
        else:
            self.flash_match_value.setText(
                f"Niezgodność: BIN {self.quickmods.image_size:,} B; XDF {definition.expected_size:,} B."
            )

    def _locate_ms4x_flasher(self) -> Path | None:
        candidates = []
        for root_name in ("ProgramFiles", "ProgramFiles(x86)"):
            root = __import__("os").environ.get(root_name)
            if root:
                candidates.extend(
                    [
                        Path(root) / "MS4x Flasher" / "MS4x Flasher.exe",
                        Path(root) / "MS4X Flasher" / "MS4X Flasher.exe",
                        Path(root) / "MS4x_Flasher" / "MS4x Flasher.exe",
                    ]
                )
        local = Path.home() / "AppData" / "Local" / "Programs"
        candidates.extend(
            [
                local / "MS4x Flasher" / "MS4x Flasher.exe",
                Path.home() / "Desktop" / "MS4x Flasher.exe",
            ]
        )
        return next((candidate for candidate in candidates if candidate.is_file()), None)

    def _launch_flasher(self) -> None:
        executable = self._locate_ms4x_flasher()
        if executable is None:
            answer = QMessageBox.question(
                self,
                "Nie znaleziono MS4X Flasher",
                "Nie wykryłem programu w typowym katalogu instalacji. Otworzyć oficjalną stronę MS4X?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl(MS4X_PAGES["flasher"]))
            return
        try:
            subprocess.Popen([str(executable)], cwd=str(executable.parent))
        except OSError as error:
            QMessageBox.critical(self, "Nie można uruchomić MS4X Flasher", str(error))
            return
        self.statusBar().showMessage(f"Uruchomiono MS4X Flasher: {executable}")

    def _open_docs(self, key: str) -> None:
        QDesktopServices.openUrl(QUrl(MS4X_PAGES[key]))

    def open_ms4x_docs(self) -> None:
        self._open_docs("ms42_wiki" if self.ecu_type == EcuType.MS42 else "ms43_wiki")

    def _change_simulator(self, index: int) -> None:
        self.simulator = SimulatorAdapter(self.simulator_selector.itemData(index))
        self.simulation_tick = 0
        self._refresh_simulator()

    def _toggle_simulator(self) -> None:
        if self.simulator_timer.isActive():
            self.simulator_timer.stop()
            self.simulator_button.setText("Rozpocznij test")
            self.simulator_status.setText("Test zatrzymany.")
        else:
            self.simulator_timer.start(400)
            self.simulator_button.setText("Zatrzymaj test")
            self.simulator_status.setText("Test offline aktywny; dane syntetyczne.")

    def _refresh_simulator(self) -> None:
        values = self.simulator.read_parameters()
        for row, value in enumerate(values):
            self._set_table_item(self.simulator_table, row, 0, value.label)
            self._set_table_item(self.simulator_table, row, 1, f"{value.value:.2f}")
            self._set_table_item(self.simulator_table, row, 2, value.unit)
        if self.simulator_timer.isActive():
            self.simulation_tick += 1

    @staticmethod
    def _set_table_item(
        table: QTableWidget,
        row: int,
        column: int,
        text: str,
        *,
        checkable: bool = False,
        checked: bool = False,
    ) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        if checkable:
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable
            )
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        else:
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        table.setItem(row, column, item)
        return item

    def closeEvent(self, event) -> None:
        if self.identity_worker and self.identity_worker.isRunning():
            self.identity_worker.wait(1800)
        if self.read_worker and self.read_worker.isRunning():
            self.read_worker.request_cancel()
            self.read_worker.wait(6000)
        if self.adx_download_worker and self.adx_download_worker.isRunning():
            self.adx_download_worker.wait(22000)
        if self.adx_family_worker and self.adx_family_worker.isRunning():
            self.adx_family_worker.wait(60000)
        if self.live_worker and self.live_worker.isRunning():
            self.live_worker.request_stop()
            self.live_worker.wait(1200)
        if self.port_discovery_worker and self.port_discovery_worker.isRunning():
            self.port_discovery_worker.wait(2000)
        if self.simulator_timer.isActive():
            self.simulator_timer.stop()
        super().closeEvent(event)


def _apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setStyleSheet(
        "QWidget { background: #0b0e12; color: #edf2f7; font-family: 'Segoe UI'; font-size: 10pt; }"
        "QMainWindow, QWidget#appRoot { background: #0b0e12; }"
        "QLabel { background: transparent; }"
        "QScrollArea#pageScroll { background: transparent; border: none; }"
        "QScrollArea#pageScroll QWidget#qt_scrollarea_viewport { background: transparent; }"
        "QFrame#sidebar { background: #0d1218; border-right: 1px solid #283443; }"
        "QLabel#sideBrand { color: #f3f6fa; font-size: 18pt; font-weight: 900; letter-spacing: 2px; }"
        "QLabel#sideSubtitle { color: #91a0b2; font-size: 7pt; letter-spacing: 2px; }"
        "QLabel#sideFooter { color: #657487; font-size: 8pt; line-height: 1.5; }"
        "QPushButton#navButton { background: transparent; color: #aab7c6; border: 1px solid transparent; border-radius: 8px; text-align: left; padding: 10px 9px; font-size: 9pt; font-weight: 600; }"
        "QPushButton#navButton:hover { background: #18212b; color: #ffffff; }"
        "QPushButton#navButton:checked { background: #202b38; color: #ffffff; border-color: #293747; }"
        "QPushButton#navButton:checked { border-left: 3px solid #f28b25; padding-left: 7px; }"
        "QFrame#hero { background: transparent; border: none; }"
        "QLabel#heroTitle { color: #f2f6fc; font-size: 22pt; font-weight: 750; }"
        "QLabel#heroSubtitle, QLabel#mutedLabel { color: #91a0b2; }"
        "QLabel#statusBadge { color: #e0b778; background: #211b14; border: 1px solid #654a27; border-radius: 14px; padding: 8px 13px; font-size: 8pt; font-weight: 700; }"
        "QLabel#statusBadge[connected='true'] { color: #8ee3b6; background: #153126; border-color: #285d48; }"
        "QLabel#localBadge { color: #73d5a4; background: #153126; border: 1px solid #285d48; border-radius: 13px; padding: 7px 11px; font-size: 8pt; font-weight: 700; }"
        "QFrame#toolbar, QFrame#surface, QGroupBox { background: #131922; border: 1px solid #283443; border-radius: 10px; }"
        "QGroupBox { margin-top: 10px; padding: 10px; font-weight: 650; }"
        "QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #d3dce6; }"
        "QFrame#metricCard { background: #131922; border: 1px solid #283443; border-radius: 10px; }"
        "QLabel#cardHeading { color: #91a0b2; font-size: 8pt; font-weight: 700; letter-spacing: 1px; }"
        "QLabel#cardValue { color: #f2f6fc; font-size: 16pt; font-weight: 700; padding-top: 2px; }"
        "QLabel#cardValueSmall { color: #f2f6fc; font-size: 14pt; font-weight: 700; padding: 5px 0; }"
        "QFrame#infoBanner { background: #17212b; border: 1px solid #334252; border-radius: 9px; }"
        "QLabel#infoTitle { color: #f3a347; font-weight: 700; }"
        "QFrame#localBanner { background: #153126; border: 1px solid #285d48; border-radius: 9px; }"
        "QLabel#bannerText { color: #d8f1e4; }"
        "QLabel#bannerTag, QLabel#greenTag { color: #73d5a4; background: #153126; border: 1px solid #285d48; border-radius: 12px; padding: 4px 9px; font-size: 8pt; font-weight: 700; }"
        "QLabel#amberTag { color: #e8bb6d; background: #2b2318; border: 1px solid #6a5129; border-radius: 12px; padding: 4px 9px; font-size: 8pt; font-weight: 700; }"
        "QLabel#sectionTitle { color: #f2f6fc; font-size: 12pt; font-weight: 700; }"
        "QLabel#codeNote { color: #d5e0eb; background: #080d12; border: 1px solid #26313e; border-radius: 7px; padding: 8px; font-family: Consolas; font-size: 9pt; }"
        "QFrame#separator { color: #283443; max-width: 1px; }"
        "QPushButton { background: #202c39; color: #e6edf6; border: 1px solid #3b4a5b; border-radius: 7px; padding: 8px 13px; font-weight: 600; }"
        "QPushButton:hover { background: #263545; border-color: #62758a; }"
        "QPushButton:pressed { background: #141c25; }"
        "QPushButton#primaryButton { color: #17120c; background: #f28b25; border-color: #f28b25; font-weight: 750; }"
        "QPushButton#primaryButton:hover { background: #ff9f3f; border-color: #ff9f3f; }"
        "QPushButton#secondaryButton { background: #202c39; }"
        "QPushButton#linkButton { background: transparent; color: #f2a04b; border-color: #3b4a5b; }"
        "QPushButton#ecuChoice { text-align: left; white-space: pre-line; background: #0d141c; border: 1px solid #283443; border-radius: 9px; padding: 12px; min-height: 57px; font-size: 10pt; font-weight: 700; }"
        "QPushButton#ecuChoice:hover { border-color: #a9692b; background: #171d23; }"
        "QPushButton#ecuChoice:checked { border-color: #f28b25; background: #241a12; }"
        "QPushButton#actionCard { text-align: left; background: #19222d; border: 1px solid #334252; border-radius: 9px; padding: 13px; min-height: 57px; font-weight: 700; }"
        "QPushButton#actionCard:hover { border-color: #f28b25; background: #202a35; }"
        "QComboBox, QLineEdit { background: #0d141c; color: #eaf0f6; border: 1px solid #334252; border-radius: 6px; padding: 7px 9px; }"
        "QComboBox::drop-down { border: none; width: 22px; }"
        "QComboBox QAbstractItemView { background: #131922; color: #edf2f7; selection-background-color: #35485b; }"
        "QTableWidget { background: #0d141c; alternate-background-color: #131922; border: 1px solid #283443; border-radius: 7px; gridline-color: #222c37; selection-background-color: #2a3947; }"
        "QHeaderView::section { color: #c7d1dc; background: #19222d; border: none; border-bottom: 1px solid #334252; padding: 8px; font-weight: 700; }"
        "QCheckBox { spacing: 8px; }"
        "QCheckBox::indicator { width: 15px; height: 15px; }"
        "QScrollBar:vertical { background: #0b0e12; width: 10px; }"
        "QScrollBar::handle:vertical { background: #3a4653; min-height: 25px; border-radius: 5px; }"
        "QStatusBar { color: #a9b5c2; background: #0b0e12; border-top: 1px solid #202a34; }"
    )


def main() -> int:
    app = QApplication(sys.argv)
    _apply_theme(app)
    window = MainWindow()
    window.show()
    QTimer.singleShot(150, window._refresh_ports)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
