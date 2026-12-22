"""Piccoli elementi comuni alle finestre."""

from PySide6.QtWidgets import QComboBox, QSpinBox, QWidget


class Combo(QComboBox):
    """La rotella scorre la pagina: sopra una casella non ne cambia il valore senza che ci si accorga."""

    def wheelEvent(self, e) -> None:
        e.ignore()


class Spin(QSpinBox):
    def wheelEvent(self, e) -> None:
        e.ignore()


def fit(w: QWidget, width: int, height: int) -> None:
    """Dimensione iniziale, mai più grande dello schermo (barra del titolo compresa)."""
    area = w.screen().availableGeometry()
    w.resize(min(width, area.width() - 20), min(height, area.height() - 50))
