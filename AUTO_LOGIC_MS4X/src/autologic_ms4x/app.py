from __future__ import annotations

import ctypes
import sys
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path

import pyqtgraph as pg
from PySide6.QtCore import QThread, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter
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
    AdxFamilyResult,
    DownloadedAdx,
    catalog_entries,
    default_adx_cache_directory,
    download_adx,
    ensure_family_adx,
    get_catalog_entry,
    load_cached_adx,
    supported_extended_adx_version,
)
from autologic_ms4x.services.live_logger import LiveLoggerWorker
from autologic_ms4x.services.direct_read_worker import DirectIdentifyWorker, DirectReadWorker, DtcReadWorker
from autologic_ms4x.services.ms4x_direct import ReadProgress
from autologic_ms4x.services.checksum import ChecksumError, correct_checksums, inspect_checksums
from autologic_ms4x.services.official_definitions import (
    bundled_patchlist_path,
    bundled_xdf_path,
    detect_firmware_version,
    detect_identity_firmware,
)
from autologic_ms4x.services.logger import ParameterLogger
from autologic_ms4x.services.quickmods import QuickModsWorkspace
from autologic_ms4x.services.ds2 import available_serial_ports, prioritize_serial_ports
from autologic_ms4x.services.xdf import load_xdf, sha256_file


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


_QUICKMOD_TITLES_PL = {
    "c_conf_aj_maf": "Źródło sygnału obciążenia dla adaptacji",
    "c_conf_bts": "Logika sygnału przełącznika pedału hamulca",
    "c_conf_can_cal": "Kalibracja komunikacji CAN",
    "c_conf_cat": "Konfiguracja sond lambda i katalizatorów",
    "c_conf_cha_cdn_bat": "Kompensacja ładowania alternatora",
    "c_conf_cru_main_swi": "Główny przełącznik tempomatu",
    "c_conf_dmtl": "Diagnostyka szczelności zbiornika paliwa (DMTL)",
    "c_conf_ecf": "Elektryczny wentylator chłodnicy",
    "c_conf_ef": "Klapa wydechu",
    "c_conf_eobd": "Raportowanie dystansu z aktywną kontrolką MIL (EOBD)",
    "c_conf_lam_sav_diag": "Diagnostyka sond lambda dla zaworu układu powietrza wtórnego",
    "c_conf_mil": "Kontrolka silnika (MIL) · konfiguracja z nadzorem sond",
    "c_conf_mil_eu2": "Kontrolka silnika (MIL) · konfiguracja bez nadzoru sond",
    "c_conf_n_hys_puc": "Reakcja odcięcia paliwa · skrzynia manualna",
    "c_conf_n_hys_puc_dri": "Reakcja odcięcia paliwa · skrzynia automatyczna",
    "c_conf_sap": "Pompa powietrza wtórnego (SAP)",
    "c_conf_sav_diag": "Diagnostyka zaworu powietrza wtórnego",
    "c_conf_tco_ex": "Diagnostyka termostatu na podstawie temperatury chłodnicy",
    "c_conf_teg": "Czujniki temperatury spalin",
    "c_conf_tipr_end": "Wtrysk wstępny podczas synchronizacji rozruchu",
    "c_conf_tq_lim_gear": "Ogranicznik momentu na pierwszym biegu",
    "c_conf_vepu": "Pompa Venturiego",
}

_QUICKMOD_OPTIONS_PL = {
    "c_conf_aj_maf": {0: "Sygnał przepływomierza MAF", 1: "Sygnał zastępczy MAF"},
    "c_conf_bts": {0: "Wysoki poziom sygnału oznacza wciśnięty hamulec", 1: "Niski poziom sygnału oznacza wciśnięty hamulec"},
    "c_conf_can_cal": {0: "Nieaktywna", 1: "Aktywna"},
    "c_conf_cat": {
        0: "Automatyczne rozpoznawanie · 1 bank, 1 sonda przed katalizatorem lub CATV",
        1: "Automatyczne rozpoznawanie · 2 banki, 2 sondy przed katalizatorami lub CATV",
        2: "1 bank · 1 sonda przed i 1 sonda za katalizatorem",
        3: "2 banki · 2 sondy przed i 2 sondy za katalizatorami",
        4: "Automatyczne rozpoznawanie · 2 banki, warianty sond przed/za katalizatorem lub CATV",
    },
    "c_conf_cha_cdn_bat": {
        0: "Nieaktywna",
        1: "Aktywna dla skrzyni manualnej",
        2: "Aktywna dla skrzyni automatycznej",
        3: "Aktywna dla obu typów skrzyni",
    },
    "c_conf_cru_main_swi": {0: "Tempomat sterowany przyciskiem na kierownicy", 1: "Tryb Z3 · aktywacja po włączeniu zapłonu"},
    "c_conf_dmtl": {0: "Nieobecny · funkcja i diagnostyka wyłączone", 1: "Obecny · funkcja i diagnostyka włączone"},
    "c_conf_ecf": {0: "Nieobecny · funkcja i diagnostyka wyłączone", 1: "Obecny · funkcja i diagnostyka włączone"},
    "c_conf_ef": {0: "Nieobecna · funkcja i diagnostyka wyłączone", 1: "Obecna · funkcja i diagnostyka włączone"},
    "c_conf_eobd": {0: "Nieaktywne", 1: "Aktywne"},
    "c_conf_lam_sav_diag": {0: "Nieaktywna", 1: "Aktywna"},
    "c_conf_mil": {
        0: "Kontrolka MIL nieaktywna",
        1: "Aktywacja przy błędach zdefiniowanych przez BMW",
        2: "Aktywacja po drugim cyklu jazdy przy błędzie OBD lub podzespołu",
        3: "Natychmiastowa aktywacja przy błędzie OBD lub podzespołu",
    },
    "c_conf_mil_eu2": {
        0: "Kontrolka MIL nieaktywna",
        1: "Aktywacja przy błędach zdefiniowanych przez BMW",
        2: "Aktywacja po drugim cyklu jazdy przy błędzie OBD lub podzespołu",
        3: "Natychmiastowa aktywacja przy błędzie OBD lub podzespołu",
    },
    "c_conf_n_hys_puc": {0: "Konserwatywna reakcja", 1: "Szybsza reakcja"},
    "c_conf_n_hys_puc_dri": {0: "Konserwatywna reakcja", 1: "Szybsza reakcja"},
    "c_conf_sap": {
        0: "Automatyczne rozpoznawanie wariantu",
        1: "Pompa nieobecna",
        2: "Pompa obecna · bez przepływomierza powietrza wtórnego",
        3: "Pompa obecna · z przepływomierzem powietrza wtórnego",
    },
    "c_conf_sav_diag": {0: "Nieaktywna", 1: "Aktywna"},
    "c_conf_tco_ex": {0: "Nieaktywna", 1: "Aktywna"},
    "c_conf_teg": {0: "Automatyczne rozpoznawanie", 1: "Czujniki nieobecne", 2: "Trzy czujniki obecne"},
    "c_conf_tipr_end": {0: "Dopuść wtrysk wstępny", 1: "Przerwij wtrysk wstępny"},
    "c_conf_tq_lim_gear": {0: "Nieaktywny", 1: "Aktywny"},
    "c_conf_vepu": {0: "Nieobecna · funkcja i diagnostyka wyłączone", 1: "Obecna · funkcja i diagnostyka włączone"},
}

_QUICKMOD_DESCRIPTIONS_PL = {
    "c_conf_aj_maf": "Wybiera sygnał MAF lub sygnał zastępczy używany przez tę funkcję adaptacji.",
    "c_conf_bts": "Ustawia polaryzację sygnału czujnika pedału hamulca: poziom wysoki albo niski oznacza wciśnięcie.",
    "c_conf_can_cal": "Włącza logikę kalibracji komunikacji CAN, jeśli jest używana w danej konfiguracji.",
    "c_conf_cat": "Wybierz układ sond i banków zgodny z osprzętem: sondy przed katalizatorem oraz sondy kontrolne za katalizatorem.",
    "c_conf_cha_cdn_bat": "Kompensacja obciążenia alternatora. Wybierz ustawienie zgodne z rodzajem skrzyni.",
    "c_conf_cru_main_swi": "Określa działanie głównego włącznika tempomatu w standardowej instalacji lub w wariancie Z3.",
    "c_conf_dmtl": "Informuje sterownik, czy samochód ma moduł diagnostyki szczelności zbiornika paliwa DMTL.",
    "c_conf_ecf": "Informuje sterownik, czy samochód ma elektryczny wentylator chłodnicy.",
    "c_conf_ef": "Informuje sterownik, czy samochód ma sterowaną klapę wydechu.",
    "c_conf_eobd": "Włącza raportowanie przez OBD dystansu przejechanego przy aktywnej kontrolce MIL.",
    "c_conf_lam_sav_diag": "Włącza diagnostykę sond lambda powiązaną z zaworem układu powietrza wtórnego.",
    "c_conf_mil": "Ustawia sposób zapalania kontrolki MIL przy błędach, z nadzorem sond lambda.",
    "c_conf_mil_eu2": "Ustawia sposób zapalania kontrolki MIL w wariancie bez nadzoru sond lambda.",
    "c_conf_n_hys_puc": "Dobiera reakcję histerezy obrotów przy odcięciu paliwa dla skrzyni manualnej.",
    "c_conf_n_hys_puc_dri": "Dobiera reakcję histerezy obrotów przy odcięciu paliwa dla skrzyni automatycznej.",
    "c_conf_sap": "Wybierz obecność pompy powietrza wtórnego i przepływomierza SAP zgodnie z osprzętem.",
    "c_conf_sav_diag": "Włącza diagnostykę zaworu powietrza wtórnego, jeśli zawór jest zamontowany.",
    "c_conf_tco_ex": "Włącza kontrolę mechaniczną termostatu elektrycznego na podstawie temperatury na wyjściu chłodnicy.",
    "c_conf_teg": "Wybierz automatyczne rozpoznanie, brak albo obecność trzech czujników temperatury spalin.",
    "c_conf_tipr_end": "Określa, czy wtrysk wstępny podczas synchronizacji rozruchu jest dozwolony.",
    "c_conf_tq_lim_gear": "Włącza ograniczenie momentu obrotowego na pierwszym biegu, używane w określonych wariantach E53.",
    "c_conf_vepu": "Informuje sterownik, czy układ pompy Venturiego jest obecny.",
}

_QUICKMOD_BOOLEAN_KEYS = {
    "c_conf_can_cal",
    "c_conf_dmtl",
    "c_conf_ecf",
    "c_conf_ef",
    "c_conf_eobd",
    "c_conf_lam_sav_diag",
    "c_conf_sav_diag",
    "c_conf_tco_ex",
    "c_conf_tq_lim_gear",
    "c_conf_vepu",
}


class ToggleSwitch(QCheckBox):
    """Small phone-style switch with normal keyboard accessibility."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(58, 32)
        self.setMaximumSize(58, 32)

    def hitButton(self, position) -> bool:
        return self.rect().contains(position)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        x, y, width, height = 3, 5, 52, 22
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#e88b31" if self.isChecked() else "#526777"))
        painter.drawRoundedRect(x, y, width, height, 11, 11)
        painter.setBrush(QColor("#f5f7f8"))
        painter.drawEllipse(x + (width - 19 if self.isChecked() else 3), y + 3, 16, 16)


MS4X_PAGES = {
    "ms42_wiki": "https://www.ms4x.net/wiki/Siemens_MS42",
    "ms43_wiki": "https://www.ms4x.net/wiki/Siemens_MS43",
}


class PortDiscoveryWorker(QThread):
    ports_ready = Signal(object)

    def __init__(self, parent: QWidget | None = None, *, silent: bool = False):
        super().__init__(parent)
        self.silent = silent

    def run(self) -> None:
        try:
            ports = available_serial_ports()
        except Exception:
            ports = []
        self.ports_ready.emit(ports)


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
        self.diagnostic_worker: DirectIdentifyWorker | None = None
        self.diagnostic_dtc_worker: DtcReadWorker | None = None
        self.diagnostic_dtc_identity = None
        self.diagnostic_dtc_port: str | None = None
        self.diagnostic_dtc_raw: bytes | None = None
        self.direct_ecu_identity = None
        self.detected_firmware_version: str | None = None
        self.direct_read_bin_path: Path | None = None
        self.identity_worker: DirectIdentifyWorker | None = None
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
        self._known_ports: list[tuple[str, str]] | None = None
        self.port_poll_timer = QTimer(self)
        self.port_poll_timer.setInterval(2000)
        self.port_poll_timer.timeout.connect(self._poll_ports)
        self.port_poll_timer.start()
        root_layout.addWidget(self.tabs, 1)
        self.tabs.currentChanged.connect(self._on_page_changed)
        shell.addWidget(workspace, 1)
        self.setCentralWidget(root)

        self.statusBar().showMessage("Gotowy. Porty USB/COM wykrywają się automatycznie.")
        self._refresh_flasher_summary()
        self._refresh_simulator()
        self._update_logger_button_state()

    @staticmethod
    def _scroll_page(page: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        # Long explanatory labels should wrap inside the available work area.
        # Without this, one unbroken label can make the whole page thousands of
        # pixels wide and push primary actions beyond the visible window.
        for label in page.findChildren(QLabel):
            label.setWordWrap(True)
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
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(7)
        selection_row = QHBoxLayout()
        selection_row.addWidget(QLabel("Sterownik"))
        self.ecu_selector = QComboBox()
        self.ecu_selector.addItem("Wybierz ECU…", EcuType.UNKNOWN)
        self.ecu_selector.addItem("MS42", EcuType.MS42)
        self.ecu_selector.addItem("MS43", EcuType.MS43)
        self.ecu_selector.currentIndexChanged.connect(self._change_ecu)
        selection_row.addWidget(self.ecu_selector)
        selection_row.addStretch(1)
        self.header_help = QPushButton("Dokumentacja MS4X ↗")
        self.header_help.setObjectName("secondaryButton")
        self.header_help.clicked.connect(self.open_ms4x_docs)
        selection_row.addWidget(self.header_help)
        layout.addLayout(selection_row)

        status_row = QHBoxLayout()
        self.active_adx_label = QLabel("ADX: nie wczytano")
        self.active_xdf_label = QLabel("XDF: nie wczytano")
        self.active_bin_label = QLabel("BIN: nie wczytano")
        self.active_adx_label.setObjectName("mutedLabel")
        self.active_xdf_label.setObjectName("mutedLabel")
        self.active_bin_label.setObjectName("mutedLabel")
        for label in (self.active_adx_label, self.active_xdf_label, self.active_bin_label):
            label.setWordWrap(True)
            status_row.addWidget(label, 1)
        layout.addLayout(status_row)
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
        self.dashboard_identify_button = QPushButton("Identyfikuj i odczytaj ECU")
        self.dashboard_identify_button.setObjectName("primaryButton")
        self.dashboard_identify_button.clicked.connect(self._start_direct_read)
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
        connect_layout = QVBoxLayout(connect_group)
        connect_layout.setContentsMargins(14, 18, 14, 14)
        definition_row = QHBoxLayout()
        definition_row.addWidget(QLabel("Definicja loggera"))
        self.adx_file_label = QLabel("Nie wybrano ADX")
        self.adx_file_label.setObjectName("mutedLabel")
        self.adx_file_label.setText("Pobieranie i zapisywanie definicji odbywa się w aplikacji.")
        self.adx_file_label.setWordWrap(True)
        definition_row.addWidget(self.adx_file_label, 1)
        connect_layout.addLayout(definition_row)

        adx_row = QHBoxLayout()
        adx_row.addWidget(QLabel("ADX"))
        self.adx_catalog_selector = QComboBox()
        self.adx_catalog_selector.currentIndexChanged.connect(self._auto_load_selected_adx)
        # Keep the catalog as an internal selector for exact profile matching;
        # users should never have to choose an ADX manually.
        self.adx_catalog_selector.hide()
        self.download_adx_button = QPushButton("Pobierz i wczytaj", connect_group)
        self.download_adx_button.setObjectName("primaryButton")
        self.download_adx_button.clicked.connect(self._download_selected_adx)
        self.cached_adx_button = QPushButton("Użyj pamięci offline", connect_group)
        self.cached_adx_button.setObjectName("secondaryButton")
        self.cached_adx_button.clicked.connect(self._load_cached_selected_adx)
        self.download_adx_button.hide()
        self.cached_adx_button.hide()
        self.adx_auto_status = QLabel("Po identyfikacji ECU aplikacja pobierze i sprawdzi zgodne definicje ADX.")
        self.adx_auto_status.setObjectName("mutedLabel")
        self.adx_auto_status.setWordWrap(True)
        adx_row.addWidget(self.adx_auto_status, 1)
        connect_layout.addLayout(adx_row)

        self.adx_catalog_note = QLabel(
            "Aplikacja dobierze ADX po rodzinie ECU. Jeśli pliki dla wariantów silnika mają identyczne ramki i kanały, "
            "załaduje wspólną definicję bez pytania o pojemność. Rozszerzony logger wymaga zgodnego patcha już obecnego w ECU."
        )
        self.adx_catalog_note.setWordWrap(True)
        self.adx_catalog_note.setObjectName("mutedLabel")
        connect_layout.addWidget(self.adx_catalog_note)

        port_row = QHBoxLayout()
        port_row.addWidget(QLabel("Port K-line"))
        self.port_selector = QComboBox()
        self.port_selector.hide()
        self.port_status_label = QLabel("Wykrywanie portu COM automatycznie…")
        self.port_status_label.setObjectName("mutedLabel")
        self.port_status_label.setWordWrap(True)
        port_row.addWidget(self.port_status_label, 1)
        connect_layout.addLayout(port_row)

        port_controls = QHBoxLayout()
        refresh_ports = QPushButton("Odśwież porty")
        refresh_ports.setObjectName("secondaryButton")
        refresh_ports.clicked.connect(self._refresh_ports)
        port_controls.addWidget(refresh_ports)
        self.connect_button = QPushButton("Połącz i loguj")
        self.connect_button.setObjectName("primaryButton")
        self.connect_button.clicked.connect(self._toggle_connection)
        port_controls.addWidget(self.connect_button)
        port_controls.addStretch(1)
        connect_layout.addLayout(port_controls)

        self.logger_status = QLabel("Po identyfikacji ECU przygotuję zgodną definicję loggera automatycznie.")
        self.logger_status.setObjectName("mutedLabel")
        self.logger_status.setWordWrap(True)
        connect_layout.addWidget(self.logger_status)
        self.adx_command_summary = QLabel("Komendy loggera zostaną pokazane po wczytaniu ADX.")
        self.adx_command_summary.setWordWrap(True)
        self.adx_command_summary.setObjectName("codeNote")
        connect_layout.addWidget(self.adx_command_summary)
        self._refresh_adx_catalog()
        layout.addWidget(connect_group)

        controls = QGridLayout()
        self.record_button = QPushButton("Rozpocznij zapis CSV")
        self.record_button.clicked.connect(self._toggle_recording)
        controls.addWidget(self.record_button, 0, 0)
        export_button = QPushButton("Zapisz CSV…")
        export_button.setObjectName("secondaryButton")
        export_button.clicked.connect(self._export_csv)
        controls.addWidget(export_button, 1, 0)
        clear_button = QPushButton("Wyczyść sesję")
        clear_button.setObjectName("secondaryButton")
        clear_button.clicked.connect(self._clear_logger)
        controls.addWidget(clear_button, 1, 1)
        self.sample_status = QLabel("0 próbek")
        self.sample_status.setObjectName("mutedLabel")
        controls.addWidget(self.sample_status, 0, 1, alignment=Qt.AlignmentFlag.AlignRight)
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
            "Identyfikacja MS42/MS43 działa bezpośrednio przez DS2. Odczyt i kasowanie DTC "
            "pozostają wyłączone, dopóki komendy i odpowiedzi nie zostaną potwierdzone dla tych sterowników."
        )
        description.setWordWrap(True)
        intro_layout.addWidget(title)
        intro_layout.addWidget(description)
        layout.addWidget(intro)

        connection = QGroupBox("Połączenie i identyfikacja")
        connection_layout = QVBoxLayout(connection)
        self.diagnostic_identity_label = QLabel("ECU nie zostało jeszcze zidentyfikowane.")
        self.diagnostic_identity_label.setWordWrap(True)
        self.diagnostic_identity_label.setObjectName("codeNote")
        connection_layout.addWidget(self.diagnostic_identity_label)
        self.diagnostic_identify_button = QPushButton("Połącz i zidentyfikuj ECU")
        self.diagnostic_identify_button.setObjectName("primaryButton")
        self.diagnostic_identify_button.clicked.connect(self._start_diagnostic_identify)
        connection_layout.addWidget(self.diagnostic_identify_button)
        layout.addWidget(connection)

        dtc_group = QGroupBox("Kody usterek")
        dtc_layout = QVBoxLayout(dtc_group)
        dtc_layout.addWidget(QLabel(
            "Odczyt surowej odpowiedzi DTC działa dla MS43 przez potwierdzoną ramkę DS2 04 01. "
            "Opisów i statusów nie zgadujemy: bajty są pokazane bez dekodowania. Kasowanie DTC "
            "pozostaje zablokowane, bo nie ma potwierdzonej komendy kasowania dla tego profilu."
        ))
        dtc_buttons = QHBoxLayout()
        self.diagnostic_dtc_read_button = QPushButton("Odczytaj DTC · MS43")
        self.diagnostic_dtc_read_button.setObjectName("primaryButton")
        self.diagnostic_dtc_read_button.setEnabled(False)
        self.diagnostic_dtc_read_button.clicked.connect(self._start_diagnostic_dtc_read)
        dtc_buttons.addWidget(self.diagnostic_dtc_read_button)
        self.diagnostic_dtc_clear_button = QPushButton("Kasuj DTC")
        self.diagnostic_dtc_clear_button.setEnabled(False)
        self.diagnostic_dtc_clear_button.setToolTip("Komenda kasowania nie jest potwierdzona dla tego ECU.")
        dtc_buttons.addWidget(self.diagnostic_dtc_clear_button)
        self.diagnostic_report_button = QPushButton("Zapisz raport…")
        self.diagnostic_report_button.setObjectName("secondaryButton")
        self.diagnostic_report_button.setEnabled(False)
        self.diagnostic_report_button.clicked.connect(self._save_diagnostic_report)
        dtc_buttons.addWidget(self.diagnostic_report_button)
        dtc_buttons.addStretch(1)
        dtc_layout.addLayout(dtc_buttons)
        self.diagnostic_dtc_raw_label = QLabel("Po odczycie pojawi się surowa odpowiedź ECU DS2.")
        self.diagnostic_dtc_raw_label.setObjectName("codeNote")
        self.diagnostic_dtc_raw_label.setWordWrap(True)
        self.diagnostic_dtc_raw_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dtc_layout.addWidget(self.diagnostic_dtc_raw_label)
        layout.addWidget(dtc_group)
        self.diagnostic_status_label = QLabel("Podłącz interfejs i kliknij identyfikację; port COM zostanie wykryty automatycznie.")
        self.diagnostic_status_label.setWordWrap(True)
        self.diagnostic_status_label.setObjectName("mutedLabel")
        layout.addWidget(self.diagnostic_status_label)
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
        file_layout.addWidget(
            QLabel("Aplikacja dobierze wbudowany XDF po identyfikacji ECU lub wersji BIN."),
            1, 2, 1, 2,
        )
        layout.addWidget(file_group)

        caution = QFrame()
        caution.setObjectName("infoBanner")
        caution_layout = QVBoxLayout(caution)
        caution_layout.setContentsMargins(14, 10, 14, 10)
        caution_label = QLabel(
            "Wbudowany XDF jest dobierany wyłącznie do potwierdzonej wersji MS42/MS43. "
            "Zmiany trafiają do nowej lokalnej kopii BIN; oryginalny plik pozostaje bez zmian. "
            "Konfiguracja sond, katalizatorów, MIL i osprzętu musi odpowiadać rzeczywistemu samochodowi."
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
        self.quickmods_summary = QLabel("Wczytaj BIN albo wykonaj odczyt ECU; aplikacja dobierze wbudowany XDF.")
        self.quickmods_summary.setObjectName("mutedLabel")
        buttons.addWidget(self.quickmods_summary)
        layout.addLayout(buttons)

        self.quickmods_cards = QWidget()
        self.quickmods_cards_layout = QGridLayout(self.quickmods_cards)
        self.quickmods_cards_layout.setContentsMargins(0, 0, 0, 0)
        self.quickmods_cards_layout.setHorizontalSpacing(12)
        self.quickmods_cards_layout.setVerticalSpacing(12)
        self.quickmods_cards_layout.setColumnStretch(0, 1)
        self.quickmods_cards_layout.setColumnStretch(1, 1)
        layout.addWidget(self.quickmods_cards, 1)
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
            "W tej wersji AUTO_LOGIC nie ma zweryfikowanych komend adaptacji dla MS42/MS43. "
            "Moduł nie wywołuje zewnętrznego Flashera i nie wysyła nieznanych poleceń do ECU."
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
            ("Reset adaptacji ECU", "Niedostępny", "Niedostępny", "Brak potwierdzonej sekwencji DS2 w projekcie"),
            ("Adaptacja przepustnicy", "Niedostępna", "Niedostępna", "Brak potwierdzonej procedury ECU"),
            ("Bieg jałowy / MAF / lambda", "Niedostępne", "Niedostępne", "Brak potwierdzonych procedur ECU"),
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
            "Żaden reset ani adaptacja nie zostanie wykonana przez AUTO_LOGIC. Moduł stanie się aktywny "
            "po dodaniu potwierdzonej procedury osobno dla obsługiwanego ECU."
        ))
        layout.addWidget(conditions)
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
        read_controls = QVBoxLayout()
        port_row = QHBoxLayout()
        port_row.addWidget(QLabel("Port K-line:"))
        self.direct_port_label = QLabel("Port zostanie wykryty automatycznie")
        self.direct_port_label.setObjectName("mutedLabel")
        self.direct_port_label.setWordWrap(True)
        port_row.addWidget(self.direct_port_label, 1)
        self.port_selector.currentIndexChanged.connect(
            lambda _index: self.direct_port_label.setText(
                self.port_selector.currentData() or "Nie wykryto portu COM"
            )
        )
        read_controls.addLayout(port_row)
        self.direct_read_button = QPushButton("Identyfikuj i odczytaj ECU")
        self.direct_read_button.setObjectName("primaryButton")
        self.direct_read_button.clicked.connect(self._start_direct_read)
        read_controls.addWidget(self.direct_read_button, alignment=Qt.AlignmentFlag.AlignLeft)
        read_layout.addLayout(read_controls)
        self.direct_identity_label = QLabel("ECU: nie zidentyfikowano")
        self.direct_identity_label.setWordWrap(True)
        self.direct_identity_label.setObjectName("codeNote")
        read_layout.addWidget(self.direct_identity_label)
        self.direct_read_status = QLabel("Odczyt jest tylko do odczytu. Pełny obraz ma 512 KiB.")
        self.direct_read_status.setObjectName("mutedLabel")
        self.direct_read_status.setWordWrap(True)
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
        self.flash_match_value = QLabel("Wczytaj BIN lub wykonaj odczyt ECU.")
        self.flash_match_value.setWordWrap(True)
        form.addRow("BIN:", self.flash_file_value)
        form.addRow("Rozmiar:", self.flash_size_value)
        form.addRow("SHA-256:", self.flash_hash_value)
        form.addRow("XDF:", self.flash_xdf_value)
        form.addRow("Zgodność rozmiaru:", self.flash_match_value)
        layout.addWidget(check_group)

        checksum_group = QGroupBox("Checksum · korekta wyłącznie lokalnego BIN")
        checksum_layout = QVBoxLayout(checksum_group)
        self.flash_checksum_value = QLabel("Wczytaj pełny BIN 512 KiB, aby sprawdzić obsługiwany profil.")
        self.flash_checksum_value.setWordWrap(True)
        checksum_layout.addWidget(self.flash_checksum_value)
        correct_checksum_button = QPushButton("Sprawdź i zapisz poprawioną kopię…")
        correct_checksum_button.setObjectName("secondaryButton")
        correct_checksum_button.clicked.connect(self._correct_checksum_copy)
        checksum_layout.addWidget(correct_checksum_button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(checksum_group)

        actions = QHBoxLayout()
        load_bin = QPushButton("Wczytaj BIN do kontroli…")
        load_bin.setObjectName("secondaryButton")
        load_bin.clicked.connect(self._load_bin)
        actions.addWidget(load_bin)
        actions.addStretch(1)
        layout.addLayout(actions)

        warning = QFrame()
        warning.setObjectName("infoBanner")
        warning_layout = QVBoxLayout(warning)
        warning_layout.setContentsMargins(15, 11, 15, 11)
        warning_text = QLabel(
            "Zapis do ECU pozostaje zablokowany do czasu weryfikacji kompletnej procedury flash dla danego ECU. "
            "Korekta checksum działa wyłącznie offline, na nowej kopii pełnego BIN; źródłowy odczyt pozostaje bez zmian. "
            "Nieznany firmware i częściowy odczyt nie są korygowane."
        )
        warning_text.setWordWrap(True)
        warning_layout.addWidget(warning_text)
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

    def _refresh_ports(self, *, silent: bool = False) -> None:
        if not hasattr(self, "port_selector"):
            return
        if self.port_discovery_worker and self.port_discovery_worker.isRunning():
            return
        if not silent:
            self.logger_status.setText("Wyszukuję dostępne porty USB/COM…")
        self.port_discovery_worker = PortDiscoveryWorker(self, silent=silent)
        self.port_discovery_worker.ports_ready.connect(self._apply_ports)
        self.port_discovery_worker.start()

    def _poll_ports(self) -> None:
        self._refresh_ports(silent=True)

    def _apply_ports(self, ports: list[tuple[str, str]]) -> None:
        worker = self.port_discovery_worker
        silent = bool(worker and worker.silent)
        ports = prioritize_serial_ports(ports)
        if silent and self._known_ports == ports:
            return
        self._known_ports = list(ports)
        selected = self.port_selector.currentData()
        self.port_selector.clear()
        for name, description in ports:
            self.port_selector.addItem(f"{name} — {description}", name)
        selected_index = self.port_selector.findData(selected) if selected else -1
        if selected_index >= 0:
            self.port_selector.setCurrentIndex(selected_index)
        elif ports:
            self.port_selector.setCurrentIndex(0)
        if not ports:
            self.port_selector.addItem("Nie wykryto portu COM", None)
        if hasattr(self, "direct_port_label"):
            self.direct_port_label.setText(self.port_selector.currentData() or "Nie wykryto portu COM")
        if hasattr(self, "port_status_label"):
            if self.port_selector.currentData():
                description = self.port_selector.currentText().partition(" — ")[2]
                self.port_status_label.setText(
                    f"Wykryto automatycznie: {self.port_selector.currentData()}"
                    + (f" · {description}" if description else "")
                )
            else:
                self.port_status_label.setText("Nie wykryto portu COM. Podłącz interfejs USB.")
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
        if not silent:
            self.logger_status.setText(
                "Port wykryty automatycznie. Przy identyfikacji aplikacja sprawdzi dostępne interfejsy."
                if ports
                else "Nie znaleziono portu COM. Podłącz interfejs USB."
            )

    def _port_candidates(self) -> list[str]:
        try:
            ports = available_serial_ports()
        except Exception as error:
            self.statusBar().showMessage(f"Nie udało się odczytać listy portów USB/COM: {error}")
            return []
        self._apply_ports(ports)
        ordered = prioritize_serial_ports(ports, self.port_selector.currentData())
        return [name for name, _description in ordered]

    def _set_detected_port(self, port_name: str) -> None:
        index = self.port_selector.findData(port_name)
        if index >= 0:
            self.port_selector.setCurrentIndex(index)
        if hasattr(self, "direct_port_label"):
            self.direct_port_label.setText(port_name)
        if hasattr(self, "port_status_label"):
            self.port_status_label.setText(f"ECU odpowiedziało przez {port_name}.")
        self.statusBar().showMessage(f"Kabel diagnostyczny i ECU odpowiedziały przez {port_name}.")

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
        port_names = self._port_candidates()
        if not port_names:
            self.dashboard_id_detail.setText("Nie ma portu COM. Najpierw kliknij „Skanuj ponownie”.")
            self._refresh_ports()
            return
        port_name = port_names[0]

        self.dashboard_identify_button.setEnabled(False)
        self.dashboard_identify_button.setText("Odpytuję ECU…")
        self.dashboard_ecu_tag.setText("IDENTYFIKACJA")
        self.dashboard_ecu_tag.setObjectName("amberTag")
        self.dashboard_ecu_tag.style().unpolish(self.dashboard_ecu_tag)
        self.dashboard_ecu_tag.style().polish(self.dashboard_ecu_tag)
        self.dashboard_id_detail.setText(f"Zapytanie DS2 9600 8E1 przez {port_name}. Bez zapisu do ECU.")
        self.direct_identity_label.setText(f"Test identyfikacji DS2 · {port_name} · zapytanie tylko do odczytu")
        self.identity_worker = DirectIdentifyWorker(port_names, self)
        self.identity_worker.port_selected.connect(self._set_detected_port)
        self.identity_worker.completed.connect(self._on_identity_result)
        self.identity_worker.failed.connect(self._on_identity_failed)
        self.identity_worker.finished.connect(self._on_identity_finished)
        self.identity_worker.start()

    def _on_identity_result(self, identity) -> None:
        self._on_direct_identity(identity)
        self.diagnostic_identity_label.setText(
            f"{identity.ecu} · HW {identity.hardware_number} · SW {identity.software_number}\n"
            f"BMW {identity.bmw_number} · dispatch {identity.dispatch_id}"
        )
        self.diagnostic_status_label.setText(
            "ECU odpowiedziało przez DS2. Nie wykonano żadnej operacji zmieniającej dane."
        )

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
        self.diagnostic_status_label.setText(message)
        self.statusBar().showMessage("Test DS2 zakończony: interfejs i odpowiedź ECU są raportowane osobno.")

    def _on_identity_finished(self) -> None:
        self.dashboard_identify_button.setEnabled(True)
        self.dashboard_identify_button.setText("Identyfikuj i odczytaj ECU")

    def _ensure_family_adx(self, family: str, software_number: str | None) -> None:
        expected_version = supported_extended_adx_version(family, software_number)
        if expected_version is None:
            message = (
                f"MS4X nie potwierdza wbudowanego rozszerzonego ADX dla {family} · "
                f"SW {software_number or 'nieznany'}. Logowanie pozostaje zablokowane, "
                "żeby nie wysyłać komend z definicji dla innego firmware."
            )
            self.adx_definition = None
            self.adx_file_label.setText("Brak zgodnego ADX dla wykrytej wersji SW")
            self.adx_catalog_selector.blockSignals(True)
            self.adx_catalog_selector.clear()
            self.adx_catalog_selector.addItem("Brak zweryfikowanego ADX dla tego software", None)
            self.adx_catalog_selector.setEnabled(False)
            self.adx_catalog_selector.blockSignals(False)
            self.logger_status.setText(message)
            self.adx_auto_status.setText(message)
            return
        if family in self.adx_families_ready:
            return
        if self.adx_family_worker and self.adx_family_worker.isRunning():
            return
        if not hasattr(self, "logger_status"):
            return
        self.logger_status.setText(f"Przygotowuję oficjalne ADX {expected_version} MS4X dla {family}…")
        self.adx_family_worker = AdxFamilyDownloadWorker(family, self)
        self.adx_family_worker.completed.connect(self._on_family_adx_ready)
        self.adx_family_worker.failed.connect(self._on_family_adx_failed)
        self.adx_family_worker.start()

    def _on_family_adx_ready(self, result: AdxFamilyResult) -> None:
        if result.common_protocol:
            self.adx_families_ready.add(result.ecu_family)
        ready = len(result.available)
        total = ready + len(result.failures)
        if result.common_protocol and result.available:
            entry = result.available[0].entry
            profile_index = self.adx_catalog_selector.findData(entry.key)
            if profile_index >= 0:
                self.adx_catalog_selector.setItemText(
                    profile_index,
                    f"{result.ecu_family} · logger rozszerzony {entry.version} · wspólny dla wariantów silnika",
                )
                self.adx_catalog_selector.setCurrentIndex(profile_index)
                self.adx_catalog_selector.setEnabled(False)
            message = (
                f"ADX {result.ecu_family}: automatycznie wczytano wspólny profil rozszerzony {entry.version}. "
                "Sprawdzone pliki dla wariantów silnika mają te same ramki, kanały i przeliczniki. "
                f"{entry.patch_requirement}"
            )
        elif result.failures:
            self.adx_catalog_selector.setEnabled(False)
            message = (
                f"ADX {result.ecu_family}: pobrano {ready}/{total} oficjalnych profili. "
                "Aplikacja nie uruchomi loggera bez pełnego, zgodnego zestawu definicji. "
                "Ponów identyfikację po przywróceniu dostępu do MS4X."
            )
        else:
            self.adx_catalog_selector.setEnabled(False)
            message = (
                f"ADX {result.ecu_family}: profile różnią się kanałami lub ramkami. "
                "Brakuje potwierdzonego automatycznego mapowania wariantu ECU na profil; logger pozostaje zablokowany."
            )
        patch_state = self._verified_logger_patch_state()
        if patch_state == "disabled":
            message += " W ostatnim pełnym BIN patch rozszerzonego loggera jest wyłączony; połączenie zostanie zablokowane."
        elif patch_state in {"partial", "conflict"}:
            message += " Bajty patcha loggera nie są zgodne z definicją; połączenie zostanie zablokowane."
        elif patch_state is None:
            message += " Pełny BIN jest potrzebny do sprawdzenia, czy wymagany patch jest już aktywny w ECU."
        self.logger_status.setText(message)
        self.adx_auto_status.setText(message)
        self._auto_load_selected_adx()
        self._update_logger_button_state()

    def _verified_logger_patch_state(self) -> str | None:
        """Inspect the untouched full-read file for the exact logger patch bytes."""
        identity = self.direct_ecu_identity
        binary_path = self.direct_read_bin_path
        if identity is None or binary_path is None or not binary_path.is_file():
            return None
        version = self.detected_firmware_version
        if version is None:
            version = detect_identity_firmware(identity.ecu, identity.software_number)
        if version is None and identity.ecu == "MS42":
            software = (identity.software_number or "").upper()
            if "0110C7" in software:
                version = "0110C7"
        patch_path = bundled_patchlist_path(identity.ecu, version)
        if patch_path is None:
            return None
        try:
            definition = load_xdf(patch_path)
            patch = next(
                item for item in definition.patches
                if item.title == "[PATCH] DS2 Logging Feature Enhancement"
            )
            image = binary_path.read_bytes()
        except (OSError, StopIteration, ValueError):
            return None
        if len(image) != 0x80000:
            return None
        states = []
        for entry in patch.entries:
            if entry.base_data is None:
                return "conflict"
            end = entry.address + len(entry.patch_data)
            if entry.address < 0 or end > len(image):
                return "conflict"
            current = image[entry.address:end]
            if current == entry.patch_data:
                states.append("enabled")
            elif current == entry.base_data:
                states.append("disabled")
            else:
                states.append("conflict")
        if states and all(state == "enabled" for state in states):
            return "enabled"
        if states and all(state == "disabled" for state in states):
            return "disabled"
        if states and all(state in {"enabled", "disabled"} for state in states):
            return "partial"
        return "conflict"

    def _on_family_adx_failed(self, message: str) -> None:
        self.logger_status.setText(f"Nie udało się przygotować ADX z MS4X: {message}")
        self.adx_auto_status.setText(
            "Nie udało się pobrać zgodnych definicji ADX. Ponów identyfikację po przywróceniu dostępu do MS4X."
        )
        self._update_logger_button_state()

    def _start_direct_read(self) -> None:
        if self.read_worker and self.read_worker.isRunning():
            self.direct_read_status.setText("Przerywam po zakończeniu bieżącej ramki…")
            self.read_worker.request_cancel()
            self.dashboard_identify_button.setText("Przerywam odczyt…")
            self.dashboard_identify_button.setEnabled(False)
            self.direct_read_button.setEnabled(False)
            return
        if self.live_worker and self.live_worker.isRunning():
            QMessageBox.information(
                self,
                "Port jest zajęty",
                "Zatrzymaj logger przed identyfikacją i pełnym odczytem ECU.",
            )
            return
        port_names = self._port_candidates()
        if not port_names:
            self._refresh_ports()
            QMessageBox.information(
                self,
                "Nie wykryto kabla",
                "Podłącz interfejs USB K+DCAN. Aplikacja sama wykryje jego port.",
            )
            return
        port_name = port_names[0]

        self.direct_port_label.setText(port_name)
        self.direct_read_status.setText("Otwieram port i wysyłam wyłącznie zapytania identyfikacyjne DS2.")
        self.direct_read_progress.setRange(0, 0)
        self.direct_read_button.setText("Przerwij odczyt")
        self.direct_read_button.setEnabled(True)
        self.dashboard_identify_button.setText("Przerwij odczyt")
        self.read_worker = DirectReadWorker(port_names, self)
        self.read_worker.progress.connect(self._on_direct_read_progress)
        self.read_worker.port_selected.connect(self._set_detected_port)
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
        self.direct_ecu_identity = identity
        self.detected_firmware_version = detect_identity_firmware(identity.ecu, identity.software_number)
        self.direct_read_bin_path = None
        self.adx_definition = None
        if hasattr(self, "diagnostic_dtc_read_button"):
            self.diagnostic_dtc_read_button.setEnabled(identity.ecu == "MS43")
            self.diagnostic_dtc_read_button.setText("Odczytaj DTC · MS43" if identity.ecu == "MS43" else "Odczyt DTC niedostępny dla tego ECU")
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
        self._auto_load_identity_xdf(identity)
        self._refresh_adx_catalog()
        if self.detected_firmware_version or supported_extended_adx_version(identity.ecu, identity.software_number):
            self._ensure_family_adx(
                identity.ecu,
                self.detected_firmware_version or identity.software_number,
            )
        else:
            message = (
                f"Zidentyfikowano {identity.ecu}, ale odpowiedź DS2 nie zawiera jednoznacznego firmware. "
                "Pełny odczyt BIN potwierdzi wersję i automatycznie dobierze XDF oraz ADX."
            )
            self.logger_status.setText(message)
            self.adx_auto_status.setText(message)
        self.statusBar().showMessage(f"Zidentyfikowano {identity.ecu} · HW {identity.hardware_number} · SW {identity.software_number}.")
        self._update_logger_button_state()

    def _auto_load_identity_xdf(self, identity) -> None:
        """Load an exact bundled XDF early when no BIN is attached to the workspace."""
        if self.quickmods.bin_path is not None:
            return
        version = detect_identity_firmware(identity.ecu, identity.software_number)
        path = bundled_xdf_path(identity.ecu, version)
        if path is None:
            self.quick_xdf_label.setText(
                f"SW ECU: {identity.software_number or '—'} · XDF dobiorę z pełnego BIN po odczycie"
            )
            self.active_xdf_label.setText("XDF: oczekuje na marker wersji w BIN")
            return
        try:
            definition = self.quickmods.load_definition(path)
        except (OSError, ValueError) as error:
            self.quick_xdf_label.setText(f"Nie udało się wczytać XDF dla {version}: {error}")
            return
        self.active_xdf_label.setText(f"XDF: {definition.path.name}")
        self.quick_xdf_label.setText(
            f"Wstępne dopasowanie po SW ECU · {version}; potwierdzenie nastąpi po pełnym odczycie BIN"
        )
        self._refresh_quickmods()

    def _start_diagnostic_identify(self) -> None:
        if self.diagnostic_worker and self.diagnostic_worker.isRunning():
            return
        if self.live_worker and self.live_worker.isRunning():
            self.diagnostic_status_label.setText("Zatrzymaj logger przed nową identyfikacją ECU.")
            return
        port_names = self._port_candidates()
        if not port_names:
            self._refresh_ports()
            self.diagnostic_status_label.setText("Nie wykryto portu COM. Podłącz interfejs i odśwież porty.")
            return
        port_name = port_names[0]
        self.diagnostic_identify_button.setEnabled(False)
        self.diagnostic_identify_button.setText("Identyfikuję ECU…")
        self.diagnostic_status_label.setText(f"Łączę przez {port_name}; wysyłam wyłącznie zapytania odczytowe DS2.")
        self.diagnostic_worker = DirectIdentifyWorker(port_names, self)
        self.diagnostic_worker.port_selected.connect(self._set_detected_port)
        self.diagnostic_worker.completed.connect(self._on_diagnostic_identity)
        self.diagnostic_worker.failed.connect(self._on_diagnostic_identity_failed)
        self.diagnostic_worker.finished.connect(self._on_diagnostic_identify_finished)
        self.diagnostic_worker.start()

    def _on_diagnostic_identity(self, identity) -> None:
        self._on_direct_identity(identity)
        self.diagnostic_identity_label.setText(
            f"{identity.ecu} · HW {identity.hardware_number} · SW {identity.software_number}\n"
            f"BMW {identity.bmw_number} · dispatch {identity.dispatch_id} · "
            f"wariant {identity.ecu_variant or '—'}"
        )
        self.diagnostic_status_label.setText(
            "ECU odpowiedziało. Dla MS43 można odczytać surową odpowiedź DTC; kasowanie, adaptacje i zapis są zablokowane."
            if identity.ecu == "MS43"
            else "ECU odpowiedziało. Ta wersja odczytu DTC jest potwierdzona tylko dla MS43; MS42 pozostaje w trybie identyfikacji."
        )

    def _start_diagnostic_dtc_read(self) -> None:
        if self.diagnostic_dtc_worker and self.diagnostic_dtc_worker.isRunning():
            return
        if self.diagnostic_worker and self.diagnostic_worker.isRunning():
            self.diagnostic_status_label.setText("Poczekaj na zakończenie identyfikacji ECU.")
            return
        identity = self.direct_ecu_identity
        if identity is None or identity.ecu != "MS43":
            self.diagnostic_status_label.setText("Odczyt DTC jest dostępny wyłącznie po identyfikacji MS43.")
            return
        port_names = self._port_candidates()
        if not port_names:
            self._refresh_ports()
            self.diagnostic_status_label.setText("Nie wykryto portu COM. Podłącz interfejs i ponów odczyt DTC.")
            return
        self.diagnostic_dtc_read_button.setEnabled(False)
        self.diagnostic_dtc_read_button.setText("Odczytuję DTC…")
        self.diagnostic_status_label.setText("Ponownie identyfikuję ECU i wysyłam wyłącznie DS2 04 01 (odczyt DTC).")
        self.diagnostic_dtc_worker = DtcReadWorker(port_names, self)
        self.diagnostic_dtc_worker.port_selected.connect(self._set_detected_port)
        self.diagnostic_dtc_worker.completed.connect(self._on_diagnostic_dtc_read)
        self.diagnostic_dtc_worker.failed.connect(self._on_diagnostic_dtc_failed)
        self.diagnostic_dtc_worker.finished.connect(self._on_diagnostic_dtc_finished)
        self.diagnostic_dtc_worker.start()

    def _on_diagnostic_dtc_read(self, identity, port_name: str, raw_response: bytes) -> None:
        self.diagnostic_dtc_identity = identity
        self.diagnostic_dtc_port = port_name
        self.diagnostic_dtc_raw = bytes(raw_response)
        raw_hex = raw_response.hex(" ").upper() or "(brak wpisów w odpowiedzi ECU)"
        self.diagnostic_dtc_raw_label.setText(
            f"DS2 04 01 · odpowiedź A0 · {len(raw_response)} bajtów\n{raw_hex}\n\n"
            "Dane pozostają surowe. AUTO_LOGIC nie przypisuje kodów, opisów ani statusów bez potwierdzonego dekodera MS43."
        )
        self.diagnostic_report_button.setEnabled(True)
        self.diagnostic_status_label.setText(
            f"MS43 odpowiedziało na {port_name}. Odczyt zakończony bez zmiany danych ECU; raport możesz zapisać lokalnie."
        )

    def _on_diagnostic_dtc_failed(self, message: str) -> None:
        self.diagnostic_status_label.setText(message)

    def _on_diagnostic_dtc_finished(self) -> None:
        identity = self.direct_ecu_identity
        self.diagnostic_dtc_read_button.setEnabled(identity is not None and identity.ecu == "MS43")
        self.diagnostic_dtc_read_button.setText("Odczytaj DTC · MS43")

    def _save_diagnostic_report(self) -> None:
        identity = self.diagnostic_dtc_identity
        raw_response = self.diagnostic_dtc_raw
        if identity is None or raw_response is None:
            return
        default = Path.home() / "Documents" / "AUTO_LOGIC_MS4X_DTC_report.txt"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Zapis raportu diagnostycznego",
            str(default),
            "Raport tekstowy (*.txt)",
        )
        if not path:
            return
        report = (
            f"AUTO_LOGIC MS4X · raport diagnostyczny\n"
            f"Czas: {datetime.now().astimezone().isoformat(timespec='seconds')}\n"
            f"ECU: {identity.ecu}\nHW: {identity.hardware_number}\nSW: {identity.software_number}\n"
            f"BMW: {identity.bmw_number}\nDS2 dispatch: {identity.dispatch_id}\n"
            f"Port COM: {self.diagnostic_dtc_port or 'nieznany'}\n"
            f"Żądanie: 12 05 04 01 12 (odczyt DTC)\n"
            f"Odpowiedź: A0 {raw_response.hex(' ').upper()}\n"
            "Dekodowanie: brak zweryfikowanego dekodera DTC dla tego profilu; zapisano wyłącznie surową odpowiedź.\n"
        )
        try:
            Path(path).write_text(report, encoding="utf-8")
        except OSError as error:
            QMessageBox.warning(self, "Raport diagnostyczny", f"Nie udało się zapisać raportu: {error}")
            return
        self.diagnostic_status_label.setText(f"Raport diagnostyczny zapisano: {path}")

    def _on_diagnostic_identity_failed(self, message: str) -> None:
        self.diagnostic_status_label.setText(message)

    def _on_diagnostic_identify_finished(self) -> None:
        self.diagnostic_identify_button.setEnabled(True)
        self.diagnostic_identify_button.setText("Połącz i zidentyfikuj ECU")

    def _on_direct_read_completed(self, identity, binary_path: str, report_path: str) -> None:
        try:
            image = self.quickmods.load_bin(binary_path)
        except (OSError, ValueError) as error:
            self.direct_read_status.setText(f"Odczyt zapisano, ale nie można wczytać BIN: {error}")
            return
        self.direct_read_bin_path = Path(binary_path)
        self.quick_bin_label.setText(binary_path)
        self.active_bin_label.setText(f"BIN: {Path(binary_path).name}")
        firmware_version, xdf_loaded, xdf_issue = self._auto_match_xdf(
            image, identity.ecu, identity.software_number
        )
        self.detected_firmware_version = firmware_version
        self._refresh_adx_catalog()
        self._ensure_family_adx(identity.ecu, firmware_version or identity.software_number)
        patch_state = self._verified_logger_patch_state()
        if patch_state == "disabled":
            self.logger_status.setText(
                f"ADX dobrany automatycznie dla {firmware_version or identity.ecu}. "
                "Pełny BIN pokazuje, że wymagany patch rozszerzonego loggera jest wyłączony; "
                "odczyt parametrów z tego ADX pozostaje zablokowany."
            )
        elif patch_state in {"partial", "conflict"}:
            self.logger_status.setText(
                "Pełny BIN zawiera bajty patcha loggera niezgodne z oficjalną definicją; "
                "logger pozostaje zablokowany."
            )
        self.direct_identity_label.setText(
            f"ECU: {identity.ecu} · HW {identity.hardware_number} · SW {identity.software_number} · "
            f"firmware {firmware_version or 'niepotwierdzony'} · klucz DS2 {identity.dispatch_id}"
        )
        self._refresh_quickmods()
        self._refresh_flasher_summary(image)
        self.direct_read_progress.setRange(0, 100)
        self.direct_read_progress.setValue(100)
        if xdf_loaded:
            self.direct_read_status.setText(
                f"Pełny odczyt {identity.ecu} · firmware {firmware_version}; dokładny XDF załadowany. "
                + (f"{xdf_issue}. " if xdf_issue else "")
                + f"Raport: {report_path}"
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
        self._update_logger_button_state()

    def _auto_match_xdf(
        self, image: bytes, ecu: str, software_number: str | None = None
    ) -> tuple[str | None, bool, str | None]:
        self.quickmods.clear_definition()
        firmware_version = detect_firmware_version(
            ecu, image, software_number=software_number
        )
        matching_xdf = bundled_xdf_path(ecu, firmware_version)
        if matching_xdf is None:
            self.quick_xdf_label.setText(
                f"Wersja {firmware_version or 'niepotwierdzona'} · brak pasującego XDF w aplikacji"
            )
            self.active_xdf_label.setText("XDF: brak potwierdzonego dopasowania")
            return firmware_version, False, None
        try:
            definition = self.quickmods.load_definition(matching_xdf)
        except (OSError, ValueError) as error:
            self.active_xdf_label.setText("XDF: błąd dopasowania")
            self.quick_xdf_label.setText(f"Wbudowany XDF {matching_xdf.name} nie został wczytany: {error}")
            return firmware_version, False, str(error)
        patchlist = bundled_patchlist_path(ecu, firmware_version)
        patchlist_issue = None
        if patchlist is not None:
            try:
                self.quickmods.load_patch_definition(patchlist)
            except (OSError, ValueError) as error:
                patchlist_issue = f"Nie udało się wczytać patchlisty: {error}"
        self.active_xdf_label.setText(f"XDF: {matching_xdf.name}")
        summary = f"Wczytano automatycznie · {len(definition.quick_mods)} dostępnych przełączników"
        if patchlist_issue:
            summary += f" · {patchlist_issue}"
        self.quick_xdf_label.setText(summary)
        return firmware_version, True, patchlist_issue

    def _on_direct_read_failed(self, message: str) -> None:
        self.direct_read_status.setText(message)
        self.direct_read_progress.setRange(0, 100)
        if "przerwany przez użytkownika" not in message.lower():
            QMessageBox.warning(self, "Odczyt ECU", message)

    def _on_direct_read_finished(self) -> None:
        self.direct_read_button.setEnabled(True)
        self.direct_read_button.setText("Identyfikuj i odczytaj ECU")
        self.dashboard_identify_button.setEnabled(True)
        self.dashboard_identify_button.setText("Identyfikuj i odczytaj ECU")

    def _change_ecu(self, index: int) -> None:
        previous_family = self.ecu_type
        selected = self.ecu_selector.itemData(index)
        try:
            self.ecu_type = EcuType(selected)
        except (TypeError, ValueError):
            self.ecu_type = EcuType.UNKNOWN
        if self.ecu_type != previous_family and self.direct_ecu_identity is not None:
            self.direct_ecu_identity = None
        if self.ecu_type != previous_family:
            self.direct_read_bin_path = None
            self.adx_definition = None
            self.quickmods.clear_definition()
            if hasattr(self, "quick_xdf_label"):
                self.quick_xdf_label.setText("Zidentyfikuj ECU lub wczytaj BIN, aby dobrać XDF.")
            if hasattr(self, "adx_file_label"):
                self.adx_file_label.setText("Zidentyfikuj ECU, aby dobrać zgodny ADX.")
        if hasattr(self, "ms42_choice"):
            self.ms42_choice.setChecked(self.ecu_type == EcuType.MS42)
            self.ms43_choice.setChecked(self.ecu_type == EcuType.MS43)
        self._refresh_adx_catalog()
        if self.ecu_type == EcuType.UNKNOWN:
            self.statusBar().showMessage("Wybierz MS42 albo MS43 przed połączeniem.")
        else:
            self.statusBar().showMessage(f"Wybrany profil: {self.ecu_type.value}. Zweryfikuj zgodność ADX/XDF.")
        self._update_logger_button_state()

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
        self.adx_catalog_selector.setEnabled(self.ecu_type != EcuType.UNKNOWN)
        if selected_key:
            index = self.adx_catalog_selector.findData(selected_key)
            if index >= 0:
                self.adx_catalog_selector.setCurrentIndex(index)
        self.adx_catalog_selector.blockSignals(False)
        logger_version = None
        if family:
            software = self.detected_firmware_version
            if software is None and self.direct_ecu_identity is not None:
                software = self.direct_ecu_identity.software_number
            logger_version = supported_extended_adx_version(family, software)

        if family and logger_version and family in self.adx_families_ready and entries:
            entry = entries[0]
            index = self.adx_catalog_selector.findData(entry.key)
            if index >= 0:
                self.adx_catalog_selector.setItemText(
                    index,
                    f"{family} · logger rozszerzony {entry.version} · wspólny dla wariantów silnika",
                )
                self.adx_catalog_selector.setCurrentIndex(index)
                self.adx_catalog_selector.setEnabled(False)
                self._auto_load_selected_adx()
        else:
            self.adx_catalog_selector.setCurrentIndex(0)
            self.adx_catalog_selector.setEnabled(False)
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

    def _auto_load_selected_adx(self, *_args) -> None:
        key = self.adx_catalog_selector.currentData() if hasattr(self, "adx_catalog_selector") else None
        if not key or self.ecu_type == EcuType.UNKNOWN:
            return
        entry = get_catalog_entry(key)
        if entry.ecu_family != self.ecu_type.value:
            return
        if self.adx_family_worker and self.adx_family_worker.isRunning():
            message = "Definicje ADX pobierają się automatycznie; profil wczyta się po pobraniu."
            self.logger_status.setText(message)
            self.adx_auto_status.setText(message)
            return
        try:
            result = load_cached_adx(key)
        except (OSError, ValueError):
            if self.adx_download_worker and self.adx_download_worker.isRunning():
                return
            self._download_selected_adx()
            return
        if self.adx_definition and self.adx_definition.path == result.path:
            return
        if self._activate_adx(result.path):
            message = f"Wczytano automatycznie {entry.label}. {entry.patch_requirement}"
            self.logger_status.setText(message)
            self.adx_auto_status.setText(message)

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
        if hasattr(self, "adx_auto_status"):
            self.adx_auto_status.setText(f"Pobieram w aplikacji: {entry.label}…")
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
        if (
            self.ecu_type == EcuType.UNKNOWN
            or result.entry.ecu_family != self.ecu_type.value
            or result.entry.key != self.adx_catalog_selector.currentData()
        ):
            self.logger_status.setText(
                "ADX jest zapisany lokalnie. Aplikacja wczyta go po potwierdzeniu zgodności firmware ECU."
            )
            return
        if self._activate_adx(result.path):
            message = f"Pobrano i wczytano {result.entry.label}. {result.entry.patch_requirement}"
            self.logger_status.setText(message)
            self.adx_auto_status.setText(message)

    def _on_adx_download_failed(self, message: str) -> None:
        self.download_adx_button.setEnabled(True)
        self._update_adx_cache_button()
        self.logger_status.setText("Pobieranie ADX nie powiodło się. Zmień lub ponownie wybierz profil, aby spróbować jeszcze raz.")
        if hasattr(self, "adx_auto_status"):
            self.adx_auto_status.setText(f"Pobieranie ADX nie powiodło się: {message}")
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
        self._update_logger_button_state()
        return True

    def _update_logger_button_state(self) -> None:
        button = getattr(self, "connect_button", None)
        if button is None:
            return
        if self.live_worker and self.live_worker.isRunning():
            button.setEnabled(True)
            button.setText("Rozłącz")
            button.setToolTip("Zakończ bieżącą sesję loggera.")
            return

        reason = "Najpierw zidentyfikuj ECU i wykonaj pełny odczyt BIN."
        ready = False
        if self.direct_ecu_identity is not None and self.adx_definition is None:
            reason = self.adx_auto_status.text() or "Brak zgodnej, automatycznie dobranej definicji ADX."
        elif self.adx_definition is not None:
            patch_state = self._verified_logger_patch_state()
            if patch_state == "enabled":
                ready = True
                reason = "Zgodny ADX i aktywny patch loggera potwierdzone w pełnym odczycie BIN."
            elif patch_state == "disabled":
                reason = "Patch rozszerzonego loggera jest wyłączony w ECU. AUTO_LOGIC nie zmieni ECU."
            elif patch_state in {"partial", "conflict"}:
                reason = "Stan patcha loggera nie pasuje do zweryfikowanej definicji; połączenie zablokowane."
            else:
                reason = "Wykonaj pełny odczyt BIN, aby potwierdzić stan wymaganego patcha loggera."
        button.setEnabled(ready)
        button.setText("Połącz i loguj" if ready else "Logger niedostępny")
        button.setToolTip(reason)

    def _toggle_connection(self) -> None:
        if self.live_worker and self.live_worker.isRunning():
            self._stop_live_logger()
            return
        if self.adx_definition is None:
            QMessageBox.information(
                self,
                "Brak zgodnego profilu loggera",
                "AUTO_LOGIC dobiera ADX po potwierdzeniu wersji ECU. Wykonaj pełny odczyt BIN, "
                "aby ustalić firmware. Jeśli dla tej wersji nie ma zweryfikowanego profilu, logger pozostanie zablokowany.",
            )
            return
        port_names = self._port_candidates()
        if not port_names:
            self._refresh_ports()
            QMessageBox.information(self, "Brak portu", "Podłącz interfejs K-line/K+DCAN; aplikacja ponownie skanuje porty.")
            return
        if self.ecu_type == EcuType.UNKNOWN:
            QMessageBox.information(self, "Wybierz ECU", "Wybierz MS42 albo MS43 i upewnij się, że ADX jest do niego przeznaczony.")
            return
        identity = self.direct_ecu_identity
        if identity is None or identity.ecu != self.ecu_type.value:
            QMessageBox.information(
                self,
                "Najpierw zidentyfikuj ECU",
                "Uruchom identyfikację przez DS2. Po odczytaniu wersji software aplikacja sama dobierze zgodny ADX.",
            )
            return
        matched_software = self.detected_firmware_version or identity.software_number
        expected_adx_version = supported_extended_adx_version(identity.ecu, matched_software)
        selected_key = self.adx_catalog_selector.currentData()
        if expected_adx_version is None or not selected_key:
            QMessageBox.information(
                self,
                "Brak zgodnego loggera",
                "Dla wykrytej wersji software nie ma wbudowanej, potwierdzonej definicji rozszerzonego loggera MS4X.",
            )
            return
        selected_entry = get_catalog_entry(selected_key)
        if selected_entry.version != expected_adx_version:
            QMessageBox.warning(
                self,
                "Niezgodna wersja loggera",
                f"Wykryte ECU wymaga ADX {expected_adx_version}; aktualny profil to {selected_entry.version}.",
            )
            return
        patch_state = self._verified_logger_patch_state()
        if patch_state != "enabled":
            if patch_state == "disabled":
                detail = "Ostatni pełny odczyt pokazuje, że patch DS2 Logging Feature Enhancement jest wyłączony."
            elif patch_state in {"partial", "conflict"}:
                detail = "Odczytane bajty patcha loggera są częściowe albo nie pasują do oficjalnej definicji."
            else:
                detail = "Brakuje pełnego odczytu BIN z dokładnym profilem patcha."
            QMessageBox.information(
                self,
                "Logger rozszerzony niedostępny",
                detail + " AUTO_LOGIC nie wyśle komendy loggera ani nie zapisze patcha do ECU.",
            )
            return
        answer = QMessageBox.question(
            self,
            "Rozpocząć odczyt DS2?",
            "AUTO_LOGIC wyśle wyłącznie ramki z makr connect/monitor/disconnect w wybranym ADX.\n\n"
            f"ECU: {self.ecu_type.value}\nPorty do automatycznego sprawdzenia: {', '.join(port_names)}\n"
            f"ADX: {self.adx_definition.path.name}\n"
            f"Connect: {self.adx_definition.connect.request.data.hex(' ').upper()}\n"
            f"Monitor: {self.adx_definition.monitor.request.data.hex(' ').upper()}\n\n"
            "Wersja ADX oraz patch w odczytanym BIN zostały sprawdzone. Rozpocząć odczyt parametrów?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.live_worker = LiveLoggerWorker(self.adx_definition, port_names, self.ecu_type.value, self)
        self.live_worker.sample_ready.connect(self._on_live_sample)
        self.live_worker.status_changed.connect(self._on_live_status)
        self.live_worker.failed.connect(self._on_live_error)
        self.live_worker.port_selected.connect(self._set_detected_port)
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
        identity = self.direct_ecu_identity if Path(path) == self.direct_read_bin_path else None
        software_number = (
            identity.software_number
            if identity is not None and identity.ecu == self.ecu_type.value
            else None
        )
        _version, loaded, _issue = self._auto_match_xdf(
            image, self.ecu_type.value, software_number
        ) if self.ecu_type in (EcuType.MS42, EcuType.MS43) else (None, False, None)
        if self.ecu_type == EcuType.UNKNOWN:
            self.quickmods.clear_definition()
            self.quick_xdf_label.setText("Wybierz lub zidentyfikuj ECU, aby dobrać wbudowany XDF.")
            self.active_xdf_label.setText("XDF: oczekiwanie na ECU")
        elif not loaded:
            self.quickmods_summary.setText("Brak dokładnego, wbudowanego XDF dla wykrytej wersji.")
        self._refresh_quickmods()
        self._refresh_flasher_summary(image)
        self.statusBar().showMessage(
            f"Wczytano BIN: {len(image):,} B. "
            + ("Pasujący XDF został dobrany automatycznie." if loaded else "Oryginalny plik nie został zmieniony.")
        )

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
        while self.quickmods_cards_layout.count():
            item = self.quickmods_cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        for index, state in enumerate(states):
            constant = state.constant
            key = constant.title.casefold()
            title_text = _QUICKMOD_TITLES_PL.get(key, key.replace("c_conf_", "").replace("_", " ").capitalize())
            card = QFrame()
            card.setObjectName("surface")
            card.setToolTip(constant.description or "Opis źródłowy XDF.")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(15, 13, 15, 13)
            card_layout.setSpacing(8)

            title = QLabel(title_text)
            title.setObjectName("cardHeading")
            title.setWordWrap(True)
            card_layout.addWidget(title)

            description = QLabel(_QUICKMOD_DESCRIPTIONS_PL.get(key, "Ustawienie odczytane z dopasowanego XDF."))
            description.setObjectName("mutedLabel")
            description.setWordWrap(True)
            card_layout.addWidget(description)

            control_row = QHBoxLayout()
            control_row.setSpacing(10)
            choices = {choice.raw_value: choice.description for choice in constant.choices}
            translated = _QUICKMOD_OPTIONS_PL.get(key, {})
            choice_text = lambda raw: translated.get(raw) or choices.get(raw) or f"Wartość {raw}"
            use_switch = set(choices) == {0, 1}
            current = QLabel()
            current.setObjectName("cardValue")
            if use_switch:
                if key in _QUICKMOD_BOOLEAN_KEYS:
                    current.setText("Włączone" if state.raw_value == 1 else "Wyłączone")
                else:
                    current.setText(choice_text(state.raw_value))
                current.setToolTip(choice_text(state.raw_value))
                toggle = ToggleSwitch()
                toggle.setChecked(state.raw_value == 1)
                toggle.setAccessibleName(f"{title_text}: {'włączone' if state.raw_value == 1 else 'wyłączone'}")
                toggle.toggled.connect(
                    lambda enabled, name=constant.title: self._apply_quickmod_selection(name, 1 if enabled else 0)
                )
                control_row.addWidget(current, 1)
                control_row.addWidget(toggle)
            else:
                current.setText(f"Bieżące ustawienie: {choice_text(state.raw_value)}")
                current.setWordWrap(True)
                selector = QComboBox()
                selector.setMinimumWidth(250)
                for choice in constant.choices:
                    selector.addItem(f"{choice_text(choice.raw_value)}", choice.raw_value)
                selected_index = selector.findData(state.raw_value)
                if selected_index < 0:
                    selector.insertItem(0, f"Nieopisana wartość: {state.raw_value}", state.raw_value)
                    selected_index = 0
                selector.setCurrentIndex(selected_index)
                selector.currentIndexChanged.connect(
                    lambda _index, name=constant.title, control=selector: self._apply_quickmod_selection(
                        name, int(control.currentData())
                    )
                )
                control_row.addWidget(current, 1)
                control_row.addWidget(selector, 2)
            card_layout.addLayout(control_row)
            self.quickmods_cards_layout.addWidget(card, index // 2, index % 2)

        ews_card = QFrame()
        ews_card.setObjectName("infoBanner")
        ews_layout = QVBoxLayout(ews_card)
        ews_layout.setContentsMargins(15, 13, 15, 13)
        ews_title = QLabel("EWS / immobilizer · zgodność zależna od firmware")
        ews_title.setObjectName("cardHeading")
        ews_text = QLabel()
        ews_text.setWordWrap(True)
        ews_layout.addWidget(ews_title)
        ews_layout.addWidget(ews_text)
        ews_patch = next(
            (
                patch
                for patch in self.quickmods.patches
                if patch.title.casefold() == "[patch] immobilizer bypass"
            ),
            None,
        )
        if ews_patch is not None and self.quickmods.ready:
            patch_state = self.quickmods.patch_status(ews_patch.title)
            patch_source = (
                self.quickmods.patch_definition.title
                if self.quickmods.patch_definition is not None
                else "oficjalnego XDF MS4X"
            )
            ews_text.setText(
                f"Patch pochodzi z {patch_source} i został dobrany do rozpoznanego firmware. "
                "Włączenie wyłącza kontrolę immobilizera EWS. Tylko do testów stanowiskowych "
                "lub zamkniętego toru; nie do jazdy drogowej. Zmiana trafia wyłącznie do lokalnej kopii BIN."
            )
            patch_state_label = QLabel()
            patch_state_label.setObjectName("cardValue")
            patch_switch = ToggleSwitch()
            patch_switch.setChecked(patch_state == "enabled")
            if patch_state == "enabled":
                patch_state_label.setText("EWS wyłączony w kopii BIN")
            elif patch_state == "disabled":
                patch_state_label.setText("EWS pozostaje aktywny")
            else:
                patch_state_label.setText("Konflikt bajtów patcha · zmiana zablokowana")
                patch_switch.setEnabled(False)
            patch_switch.setAccessibleName("Lokalny patch obejścia immobilizera EWS dla MS43 430069")
            patch_switch.toggled.connect(self._apply_ews_patch)
            ews_controls = QHBoxLayout()
            ews_controls.addWidget(patch_state_label, 1)
            ews_controls.addWidget(patch_switch)
            ews_layout.addLayout(ews_controls)
        else:
            ews_text.setText(
                "Przełącznik EWS pojawia się wyłącznie przy pełnym BIN i dokładnym firmware, dla którego "
                "istnieje zgodna patchlista: MS42 0110C6 albo MS43 430069. Starsze MS43 (0037–0066) "
                "mają własne XDF-y Quick Mods, ale oficjalna lista patchy MS43 nie jest z nimi zgodna."
            )
        ews_row = len(states) // 2 + (1 if len(states) % 2 else 0)
        self.quickmods_cards_layout.addWidget(ews_card, ews_row, 0, 1, 2)
        if states:
            switch_count = sum(
                1 for state in states if {choice.raw_value for choice in state.constant.choices} == {0, 1}
            )
            choice_count = len(states) - switch_count
            self.quickmods_summary.setText(
                f"{switch_count} przełączników · {choice_count} konfiguracji wielowariantowych · "
                f"{len(self.quickmods.edits)} lokalnych zmian"
            )
        elif self.quickmods.ready:
            self.quickmods_summary.setText("W XDF nie znaleziono stałych c_conf_* z opisanymi wartościami.")
        else:
            self.quickmods_summary.setText("Wczytaj BIN albo wykonaj odczyt ECU; XDF dobierze się automatycznie.")
        self._refresh_flasher_summary()

    def _apply_quickmod_selection(self, key: str, value: int) -> None:
        try:
            self.quickmods.apply_switch(key, int(value))
        except ValueError as error:
            QMessageBox.warning(self, "Zmiana zablokowana", str(error))
            self._refresh_quickmods()
            return
        self._refresh_quickmods()

    def _apply_ews_patch(self, enabled: bool) -> None:
        if enabled:
            answer = QMessageBox.question(
                self,
                "Wyłączyć immobilizer EWS w kopii BIN?",
                "Ten patch wyłącza kontrolę immobilizera EWS. Może umożliwić uruchomienie silnika bez "
                "autoryzowanego klucza i zmienia lokalny obraz BIN. Nie jest wysyłany do ECU.\n\n"
                "Włączaj go wyłącznie w legalnym teście stanowiskowym lub na zamkniętym torze. "
                "Czy zastosować patch do roboczej kopii BIN?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self._refresh_quickmods()
                return
        try:
            self.quickmods.apply_patch("[PATCH] Immobilizer Bypass", enabled)
        except ValueError as error:
            QMessageBox.warning(self, "Patch EWS zablokowany", str(error))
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
            QMessageBox.information(
                self,
                "Brak danych do modyfikacji",
                "Wczytaj pełny BIN lub wykonaj odczyt ECU. Dopasowanie wbudowanego XDF nastąpi automatycznie.",
            )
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
        image = self.quickmods.current_image()
        assert image is not None
        correction = None
        checksum_report: dict[str, object] | None = None
        identity = self.direct_ecu_identity
        is_direct_image = identity is not None and source == self.direct_read_bin_path
        try:
            correction = correct_checksums(image, ecu=identity.ecu if is_direct_image else None)
            checksum_report = {
                "ecu": correction.after.ecu,
                "firmware": correction.after.firmware,
                "verified_after": correction.after.valid,
                "changed_offsets": [f"0x{offset:X}" for offset in correction.changed_offsets],
                "ecu_write_performed": False,
            }
        except ChecksumError as error:
            checksum_report = {"corrected": False, "reason": str(error), "ecu_write_performed": False}
        try:
            target = self.quickmods.save_copy(
                path,
                overwrite=overwrite,
                image_override=correction.image if correction else None,
                checksum_report=checksum_report,
            )
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Nie można zapisać kopii BIN", str(error))
            return
        self._refresh_flasher_summary()
        if correction:
            details = (
                f"Checksum {correction.after.ecu} {correction.after.firmware} zostały automatycznie przeliczone "
                f"i sprawdzone ({len(correction.after.entries)} pól)."
            )
        else:
            details = f"Checksum nie zostały zmienione: {checksum_report['reason'] if checksum_report else 'brak danych'}."
        QMessageBox.information(
            self,
            "Kopia BIN zapisana",
            f"Zapisano lokalny plik:\n{target}\n\n{details}\n"
            "Oryginał pozostał bez zmian. AUTO_LOGIC nie wysłał danych do ECU.",
        )

    def _refresh_flasher_summary(self, image: bytes | None = None) -> None:
        if self.quickmods.bin_path is None:
            self.flash_file_value.setText("Brak BIN")
            self.flash_size_value.setText("—")
            self.flash_hash_value.setText("—")
            self.flash_xdf_value.setText("Brak XDF")
            self.flash_match_value.setText("Wczytaj BIN lub wykonaj odczyt ECU.")
            self.flash_checksum_value.setText("Wczytaj pełny BIN 512 KiB, aby sprawdzić obsługiwany profil.")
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
            self.flash_match_value.setText("Brak dokładnego XDF. Zidentyfikuj ECU, aby sprawdzić wersję SW.")
        elif definition.expected_size is None:
            self.flash_match_value.setText("XDF nie deklaruje regionu o znanym rozmiarze.")
        elif self.quickmods.image_size == definition.expected_size:
            self.flash_match_value.setText(f"Rozmiar pasuje: {definition.expected_size:,} B. Wersję SW potwierdź osobno.")
        else:
            self.flash_match_value.setText(
                f"Niezgodność: BIN {self.quickmods.image_size:,} B; XDF {definition.expected_size:,} B."
            )
        self._refresh_checksum_summary(image)

    def _refresh_checksum_summary(self, image: bytes | None = None) -> None:
        current = image if image is not None else self.quickmods.current_image()
        if current is None:
            self.flash_checksum_value.setText("Wczytaj pełny BIN 512 KiB, aby sprawdzić obsługiwany profil.")
            return
        identity = self.direct_ecu_identity
        is_direct_image = identity is not None and self.quickmods.bin_path == self.direct_read_bin_path
        report = inspect_checksums(
            current,
            ecu=identity.ecu if is_direct_image else None,
        )
        if not report.supported:
            self.flash_checksum_value.setText(f"Korekta niedostępna: {report.reason}")
            return
        failed = sum(not entry.valid for entry in report.entries)
        if failed:
            self.flash_checksum_value.setText(
                f"{report.ecu} {report.firmware}: {failed}/{len(report.entries)} kontrolowanych pól wymaga korekty. "
                "Boot checksum nie jest zmieniany; zapis ECU jest wyłączony."
            )
        else:
            self.flash_checksum_value.setText(
                f"{report.ecu} {report.firmware}: {len(report.entries)} kontrolowanych pól jest poprawnych. "
                "Boot checksum nie jest zmieniany; zapis ECU jest wyłączony."
            )

    def _correct_checksum_copy(self) -> None:
        image = self.quickmods.current_image()
        source = self.quickmods.bin_path
        if image is None or source is None:
            QMessageBox.information(self, "Brak BIN", "Najpierw wykonaj pełny odczyt ECU albo wczytaj lokalny BIN.")
            return
        identity = self.direct_ecu_identity
        is_direct_image = identity is not None and source == self.direct_read_bin_path
        try:
            correction = correct_checksums(
                image,
                ecu=identity.ecu if is_direct_image else None,
                software_number=identity.software_number if is_direct_image else None,
            )
        except ChecksumError as error:
            QMessageBox.information(self, "Checksum niedostępny", str(error))
            return
        default = str(source.with_name(source.stem + "_CHECKSUM_OK.bin"))
        path, _ = QFileDialog.getSaveFileName(self, "Zapis poprawionej kopii BIN", default, "Pliki BIN (*.bin)")
        if not path:
            return
        target_path = Path(path).resolve()
        if target_path == source.resolve():
            QMessageBox.warning(self, "Oryginał chroniony", "Wybierz nową nazwę. Plik źródłowy nie zostanie nadpisany.")
            return
        if target_path.exists():
            QMessageBox.warning(self, "Plik już istnieje", "Wybierz nową nazwę kopii, aby zachować istniejący plik.")
            return
        checksum_report = {
            "ecu": correction.after.ecu,
            "firmware": correction.after.firmware,
            "fields": [
                {
                    "name": entry.name,
                    "offset": f"0x{entry.offset:X}",
                    "before": entry.stored,
                    "calculated": entry.calculated,
                    "valid_before": entry.valid,
                }
                for entry in correction.before.entries
            ],
            "changed_offsets": [f"0x{offset:X}" for offset in correction.changed_offsets],
            "verified_after": correction.after.valid,
            "ecu_write_performed": False,
        }
        try:
            target = self.quickmods.save_copy(
                target_path,
                image_override=correction.image,
                checksum_report=checksum_report,
            )
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Nie można zapisać kopii BIN", str(error))
            return
        self.statusBar().showMessage(
            f"Checksum {correction.after.ecu} {correction.after.firmware} zweryfikowany; kopia zapisana."
        )
        QMessageBox.information(
            self,
            "Poprawiona kopia zapisana",
            f"Zapisano nową kopię: {target}\n\n"
            f"Zweryfikowano {len(correction.after.entries)} pól checksum. "
            f"Zmienione bajty: {len(correction.changed_offsets)}. Oryginał pozostał bez zmian. "
            "Do ECU nie wysłano żadnych danych.",
        )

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
