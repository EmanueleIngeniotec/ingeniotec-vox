"""Finestra «Rubrica»: persone e sigle di un progetto, da scrivere o incollare da Excel."""

import csv
import io
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QTabWidget, QVBoxLayout, QWidget)

from ..core import rubrica as rub
from .widgets import fit

PERSONE = [("visto", "Nome in Teams o Meet"), ("nome", "Nome completo"),
           ("azienda", "Azienda"), ("ruolo", "Ruolo")]
SIGLE = [("sigla", "Sigla"), ("significato", "Significato")]
RIGHE_VUOTE = 8


TITOLI = re.compile(r"(nome|nominativo|cognome|persona|partecipante|azienda|societ[aà]|ditta|impresa|ruolo|qualifica|"
                    r"funzione|mansione|sigla|abbreviazione|significato|descrizione|mail|e-mail|telefono)\b", re.I)


def _titles(row: list[str]) -> bool:
    """La prima riga copiata da Excel è l'intestazione: tutte le celle piene sono titoli di colonna."""
    cells = [c for c in row if c.strip()]
    return len(cells) > 1 and all(TITOLI.match(c.strip()) for c in cells)


class Table(QTableWidget):
    """Tabella in cui si incolla da Excel (Ctrl+V) a partire dalla cella scelta."""

    def __init__(self, columns: list[tuple[str, str]], rows: list[dict]):
        super().__init__(len(rows) + RIGHE_VUOTE, len(columns))
        self.keys = [k for k, _ in columns]
        self.titles = [t for _, t in columns]
        self.setHorizontalHeaderLabels(self.titles)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for r, row in enumerate(rows):
            for c, k in enumerate(self.keys):
                self.setItem(r, c, QTableWidgetItem(row.get(k, "")))
        self.setCurrentCell(0, 0)

    def keyPressEvent(self, e) -> None:
        if e.matches(QKeySequence.Paste):
            self.paste(QGuiApplication.clipboard().text())
        elif e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            for it in self.selectedItems():
                it.setText("")
        else:
            super().keyPressEvent(e)

    def paste(self, text: str) -> None:
        # Excel mette tra virgolette le celle con un a capo o con virgolette: le legge `csv`
        lines = [[" ".join(c.split()) for c in row] for row in
                 csv.reader(io.StringIO(text.replace("\r\n", "\n").replace("\r", "\n")), delimiter="\t")]
        r0, c0 = max(self.currentRow(), 0), max(self.currentColumn(), 0)
        # chi copia da Excel prende spesso anche la riga dei titoli
        if lines and _titles(lines[0]):
            lines = lines[1:]
        if r0 + len(lines) + 1 > self.rowCount():
            self.setRowCount(r0 + len(lines) + RIGHE_VUOTE)
        for r, cells in enumerate(lines, r0):
            for c, v in enumerate(cells, c0):
                if c < self.columnCount():
                    self.setItem(r, c, QTableWidgetItem(v))

    def rows(self) -> list[dict]:
        if self.state() == QTableWidget.EditingState:      # cella ancora aperta: il testo si tiene
            self.setCurrentCell(-1, -1)
        return [{k: (self.item(r, c).text() if self.item(r, c) else "") for c, k in enumerate(self.keys)}
                for r in range(self.rowCount())]

    def remove_selected(self) -> None:
        for r in sorted({i.row() for i in self.selectedIndexes()}, reverse=True):
            self.removeRow(r)


class RubricaDialog(QDialog):
    """`name` vuoto: rubrica nuova. Dopo «Salva», `self.name` è il nome scelto; dopo «Elimina», «»."""

    def __init__(self, name: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Rubrica del progetto")
        self.name = self.old = name
        if rub.rotta(name):     # aprirla vuota e salvarla la cancellerebbe
            QMessageBox.warning(parent, "Rubrica", f"Il file della rubrica «{name}» non si legge. Se la salvi "
                                "di nuovo, quella vecchia va persa.")
        data = rub.carica(name)
        lay = QVBoxLayout(self)
        intro = QLabel(
            "Facoltativa: serve a scrivere giusti nomi, aziende e sigle nel report. Compila solo ciò che sai; "
            "puoi copiare le celle da Excel e incollarle qui con Ctrl+V. Resta su questo PC; durante il "
            "lavoro va a Claude insieme alla trascrizione.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        form = QFormLayout()
        self.title = QLineEdit(name)
        self.title.setPlaceholderText("es. il nome del progetto o del cliente")
        form.addRow("Nome della rubrica:", self.title)
        lay.addLayout(form)
        self.people = Table(PERSONE, data["persone"])
        self.terms = Table(SIGLE, data["sigle"])
        self.tabs = QTabWidget()
        for table, label in ((self.people, "Persone"), (self.terms, "Sigle del progetto")):
            page = QWidget()
            pl = QVBoxLayout(page)
            pl.addWidget(table)
            row = QHBoxLayout()
            b = QPushButton("Togli le righe selezionate")
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, t=table: t.remove_selected())
            row.addWidget(b)
            row.addStretch(1)
            pl.addLayout(row)
            self.tabs.addTab(page, label)
        lay.addWidget(self.tabs, 1)
        buttons = QDialogButtonBox()
        ok = buttons.addButton("Salva", QDialogButtonBox.AcceptRole)
        ok.setAutoDefault(False)
        if name:
            delete = buttons.addButton("Elimina la rubrica", QDialogButtonBox.DestructiveRole)
            delete.setAutoDefault(False)
            delete.clicked.connect(self._delete)
        cancel = buttons.addButton("Annulla", QDialogButtonBox.RejectRole)
        cancel.setAutoDefault(False)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        fit(self, 860, 520)

    def _save(self) -> None:
        name = rub.nome_valido(self.title.text())
        if not name:
            QMessageBox.information(self, "Rubrica", "Scrivi un nome per la rubrica.")
            self.title.setFocus()
            return
        exists = name.casefold() in [n.casefold() for n in rub.elenco()]
        if exists and name.casefold() != self.old.casefold() and QMessageBox.question(
                self, "Rubrica", f"La rubrica «{name}» esiste già. Sostituirla con questa?") != QMessageBox.Yes:
            return
        try:
            rub.salva(name, {"persone": self.people.rows(), "sigle": self.terms.rows()})
            if self.old and self.old.casefold() != name.casefold():
                rub.elimina(self.old)
        except OSError as exc:
            QMessageBox.warning(self, "Rubrica", f"Non riesco a salvare la rubrica: {exc}")
            return
        self.name = name
        self.accept()

    def _delete(self) -> None:
        if QMessageBox.question(self, "Rubrica", f"Eliminare la rubrica «{self.old}»? I report già fatti "
                                "restano come sono.") != QMessageBox.Yes:
            return
        rub.elimina(self.old)
        self.name = ""
        self.accept()
