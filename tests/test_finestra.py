"""Finestra: rubrica, primo avvio, avviso di aggiornamento, lavori vecchi (0.1.5). Senza schermo.

    .venv\\Scripts\\python tests\\test_finestra.py [cartella per le immagini di controllo]

Usa una cartella dati e impostazioni temporanee: non tocca quelle vere.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="vox_finestra_"))
os.environ["LOCALAPPDATA"] = str(TMP)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QSettings, QTimer  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(TMP / "qt"))

from ingeniotec_vox.app import guida, nomi, runner, window  # noqa: E402
from ingeniotec_vox.app.rubrica import RubricaDialog  # noqa: E402
from ingeniotec_vox.app.theme import apply_style  # noqa: E402
from ingeniotec_vox.core import env_check, rubrica as rub  # noqa: E402

app = QApplication([])
app.setFont(QFont("Segoe UI", 9))
apply_style(app)
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 and __name__ == "__main__" else None
window.QSettings = lambda *_: QSettings(str(TMP / "vox.ini"), QSettings.IniFormat)
window.MainWindow.run_checks = lambda self: None           # niente controlli veri del PC
window.MainWindow.check_updates = lambda self, quiet: None  # niente rete


def shot(w, name: str) -> None:
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        w.show()
        app.processEvents()
        w.grab().save(str(SHOTS / f"{name}.png"))


def main_window():
    w = window.MainWindow()
    w.set_out(TMP / "out")
    return w


def answer(button: str, shot_name: str = "") -> None:
    """Preme `button` nella prossima finestra di messaggio."""
    def press():
        box = app.activeModalWidget()
        assert isinstance(box, QMessageBox), box
        if shot_name:
            shot(box, shot_name)
        next(b for b in box.buttons() if b.text().replace("&", "") == button).click()
    QTimer.singleShot(50, press)


def test_primo_avvio() -> None:
    w = main_window()
    opened = []
    real, guida.apri = guida.apri, lambda parent, obs=False: opened.append(obs) or True
    try:
        answer("Più tardi", "primo_avvio")
        w.first_start()
        assert not opened
        answer("Apri la guida")
        w.first_start()                 # rimandato: si ripropone
        assert opened == [True]
        w.first_start()                 # letta: non torna (se tornasse, il test resterebbe fermo)
        assert opened == [True]
    finally:
        guida.apri = real


def test_guida_pagina_giusta() -> None:
    pdf = guida.percorso()
    if not pdf.is_file():
        print("    (guida non costruita: salto)")
        return
    import pymupdf
    with pymupdf.open(pdf) as doc:
        assert guida.SEZIONE_OBS in doc[guida.pagina(pdf, guida.SEZIONE_OBS) - 1].get_text()


def test_rubrica_incolla_da_excel() -> None:
    d = RubricaDialog("")
    d.title.setText("Progetto di prova")
    d.people.paste("Nome in Teams o Meet\tNome completo\tAzienda\tRuolo\r\n"
                   "Rossi M\tMario Rossi\tAzienda X\tDL\r\n\tMarco Verdi\r\n")
    d.terms.paste("\n".join(f"S{k}\tsignificato {k}" for k in range(30)))
    shot(d, "rubrica")
    d._save()
    assert d.name == "Progetto di prova"
    b = rub.carica(d.name)
    assert [p["nome"] for p in b["persone"]] == ["Mario Rossi", "Marco Verdi"] and len(b["sigle"]) == 30, b
    d = RubricaDialog("Progetto di prova")          # rinominata: la vecchia sparisce
    d.title.setText("Altro nome")
    d._save()
    assert rub.elenco() == ["Altro nome"]


def test_rubrica_nel_lavoro() -> None:
    rub.salva("Prova", {"persone": [{"nome": "Mario Rossi"}]})
    w = main_window()
    w._fill_books("Prova")
    assert w.book_edit.text() == "Modifica…"
    w.env_ok = True
    v = TMP / "2026-01-02 10-00-00.mkv"
    v.write_bytes(b"x")
    w.rb_call.setChecked(True)
    w.video.setText(str(v))
    d, rec = w._new_record()
    assert rec["opzioni"]["rubrica"] == "Prova"
    args = runner.job_args(rec, d)
    assert args[args.index("--rubrica") + 1] == "Prova"
    old = {**rec, "opzioni": {"chi_registra": "x"}}
    assert "--rubrica" not in runner.job_args(old, d), "lavori della 0.1.4"
    w.rb_lesson.setChecked(True)
    assert w.book_row.isHidden() and w.book_label.isHidden()
    w.rb_call.setChecked(True)
    shot(w, "principale")


def test_avviso_aggiorna_claude() -> None:
    w = main_window()
    checks = [env_check.Check(env_check.UPDATE_CHECK, False, "Claude va aggiornato.", False)] \
        if hasattr(env_check, "Check") else None
    if checks:
        w._show_checks(checks)
        assert w.env_ok and not w.claude_update_btn.isHidden() and w.login_btn.isHidden()
        shot(w, "aggiorna_claude")


def test_correggi_nomi_lavoro_vecchio_e_nuovo() -> None:
    d = TMP / "out" / "Call_x"
    w = d / "_lavoro"
    w.mkdir(parents=True)
    segs = [{"start": 0, "end": 40, "text": "Una frase."}]
    (w / "trascrizione.json").write_text(json.dumps({"segments": segs}), "utf-8")
    (w / "voci.json").write_text(json.dumps({"voci": [{"id": "V1", "secondi": 40}],
                                             "segmenti": [{"voce": "V1"}]}), "utf-8")
    n = {"voci": {"V1": {"nome": "Persona A", "modo": "voce"}}, "segmenti": ["Persona A"],
         "persone": {"Persona A": 40}}
    (w / "nomi.json").write_text(json.dumps(n), "utf-8")
    dlg = nomi.NamesDialog(d)
    assert dlg.corrections() == {}
    n["voci"]["V1"]["incerta"] = True
    (w / "nomi.json").write_text(json.dumps(n), "utf-8")
    (w / "rubrica.json").write_text(json.dumps({"persone": [{"nome": "Mario Rossi"}], "sigle": []}), "utf-8")
    dlg = nomi.NamesDialog(d)
    cb = dlg.combos["V1"][0]
    assert cb.findText("Mario Rossi") > 0, "i nomi della rubrica sono proposti"
    shot(dlg, "correggi_nomi")


if __name__ == "__main__":
    try:
        for name, fn in list(globals().items()):
            if name.startswith("test_"):
                fn()
                print("ok ", name, flush=True)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
