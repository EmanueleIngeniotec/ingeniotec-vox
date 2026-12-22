"""La guida in PDF inclusa nel programma, e l'avviso al primo avvio su come impostare OBS."""

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtWidgets import QMessageBox

NOME = "Guida Ingeniotec Vox.pdf"
SEZIONE_OBS = "Registrare una call con OBS"
VISTA = "guida_obs_vista"           # QSettings: True dopo «Apri la guida»


def percorso() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / NOME
    return Path(__file__).resolve().parents[2] / "dist" / "installer" / NOME


def pagina(pdf: Path, titolo: str) -> int:
    """Pagina (da 1) in cui comincia la sezione: il testo dev'essere un titolo, non un rimando."""
    try:
        import pymupdf
        with pymupdf.open(pdf) as doc:
            for n, page in enumerate(doc, 1):
                for block in page.get_text("dict")["blocks"]:
                    for line in block.get("lines", []):
                        text = "".join(s["text"] for s in line["spans"])
                        if text.strip().startswith(titolo) and line["spans"][0]["size"] > 12:
                            return n
    except Exception:
        pass
    return 1


def _edge() -> str | None:
    import winreg
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            exe = winreg.QueryValue(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe")
            if exe and Path(exe).is_file():
                return exe
        except OSError:
            pass
    return None


def apri(parent, obs: bool = False) -> bool:
    """Apre la guida (in Edge, che sa andare alla pagina giusta). False se non c'è o non si apre."""
    pdf = percorso()
    if not pdf.is_file():
        QMessageBox.warning(parent, "Guida", "Il file della guida non c'è: reinstalla Vox, o chiedi la guida a "
                            "chi ti ha dato il programma.")
        return False
    try:
        edge = _edge()
        if edge:
            url = pdf.as_uri() + (f"#page={pagina(pdf, SEZIONE_OBS)}" if obs else "")
            subprocess.Popen([edge, url])
        else:
            os.startfile(str(pdf))  # noqa: S606 (Windows)
        return True
    except OSError as exc:
        QMessageBox.warning(parent, "Guida", f"Non riesco ad aprire la guida ({exc}). Il file è qui:\n{pdf}")
        return False


def avviso_primo_avvio(parent, settings) -> None:
    """Finché non si apre la guida (o si dice di aver già impostato OBS); compare anche a chi aggiorna da una versione vecchia."""
    if settings.value(VISTA, False, type=bool):
        return
    box = QMessageBox(parent)
    box.setWindowTitle("Prima di registrare una call")
    box.setIcon(QMessageBox.Information)
    box.setText("<b>Prima di registrare una call, leggi come impostare OBS</b>: 5 minuti, una volta sola.")
    box.setInformativeText(
        "Vox scrive un buon report se la registrazione ha:<br>"
        "1. la <b>finestra della riunione</b>, grande e con i riquadri delle persone;<br>"
        "2. <b>due tracce audio</b>: una con tutto, una con il solo tuo microfono;<br>"
        "3. il tuo nome nella casella <b>Chi registra</b> di Vox.<br><br>"
        "La guida spiega tutto passo per passo. La ritrovi in <b>Impostazioni → Guida</b>.")
    read = box.addButton("Apri la guida", QMessageBox.AcceptRole)
    done = box.addButton("Ho già impostato OBS", QMessageBox.ActionRole)
    box.addButton("Più tardi", QMessageBox.RejectRole)
    box.setDefaultButton(read)
    box.exec()
    if box.clickedButton() is done or (box.clickedButton() is read and apri(parent, obs=True)):
        settings.setValue(VISTA, True)
