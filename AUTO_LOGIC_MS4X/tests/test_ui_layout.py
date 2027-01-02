import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from autologic_ms4x.app import MainWindow


def test_work_pages_fit_without_horizontal_scrolling():
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    window.show()

    try:
        for width in (1024, 1366):
            window.resize(width, 700)
            for page_index in range(window.tabs.count()):
                window.tabs.setCurrentIndex(page_index)
                app.processEvents()
                scroll_area = window.tabs.widget(page_index)
                assert scroll_area.horizontalScrollBar().maximum() == 0

        assert window.dashboard_identify_button.text() == "Identyfikuj i odczytaj ECU"
        assert not window.adx_catalog_selector.isVisible()
        assert not window.port_selector.isVisible()
        assert not window.connect_button.isEnabled()
        assert window.connect_button.text() == "Logger niedostępny"
    finally:
        window.close()
        app.processEvents()
