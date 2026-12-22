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

import numpy as np  # noqa: E402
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


def test_gia_impostato_obs() -> None:
    w = main_window()
    w.settings.remove(guida.VISTA)
    answer("Ho già impostato OBS")
    w.first_start()
    w.first_start()                     # non torna


def test_sta_su_un_portatile() -> None:
    """1366×768 al 125 %: circa 535 punti utili in altezza."""
    w = main_window()
    for lesson in (False, True):
        w.rb_lesson.setChecked(lesson)
        w.update_banner.setText("È disponibile la versione 9.9")
        w.update_banner.show()
        for page in (0, 1):
            w.stack.setCurrentIndex(page)
            w.show()
            w.resize(1000, 520)
            app.processEvents()
            assert w.height() <= 535, (lesson, page, w.height())
            shot(w, f"portatile_{int(lesson)}{page}")
            if page == 0:       # niente schiacciato: ciò che non sta si raggiunge scorrendo
                assert w.start_btn.height() >= w.start_btn.sizeHint().height() - 1
                assert w.recorder.isHidden() or w.recorder.height() >= w.recorder.sizeHint().height() - 1
    w.hide()


def test_pulsanti_in_italiano() -> None:
    from ingeniotec_vox.app.main import italian
    italian(app)
    box = QMessageBox(QMessageBox.Question, "", "", QMessageBox.Yes | QMessageBox.No)
    assert sorted(b.text().replace("&", "") for b in box.buttons()) == ["No", "Sì"]


def test_niente_lavori_mentre_si_aggiorna_claude() -> None:
    class Busy:
        def poll(self):
            return None
    w = main_window()
    w.claude_proc = Busy()
    answer("OK")
    w.launch(TMP / "x", {"tipo": "call", "video": "x.mkv"}, [])
    assert w.runner is None and w.stack.currentIndex() == 0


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
    assert "--rubrica=Prova" in args
    old = {**rec, "opzioni": {"chi_registra": "x"}}
    assert not any(a.startswith("--rubrica") for a in runner.job_args(old, d)), "lavori della 0.1.4"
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


def test_gia_elaborata_solo_se_e_lo_stesso_file() -> None:
    """Una call già fatta si riconosce anche in una cartella con un altro nome; una nuova con lo stesso
    percorso, o una lezione rifatta con un altro tipo, no."""
    v = TMP / "riunione.mkv"
    v.write_bytes(b"x" * 100)
    old = TMP / "out" / "Call_vecchia" / "_lavoro"
    old.mkdir(parents=True)
    rec = {"tipo": "call", "video": str(v), "esito": "completato", "aggiornato": "2026-01-01T10:00:00"}
    (old / "lavoro.json").write_text(json.dumps(rec), "utf-8")
    w = main_window()
    w.env_ok = True
    w.video.setText(str(v))
    started = []
    w.launch = lambda d, r, a: started.append((d.name, a))
    answer("Continua")
    w.start_new()
    assert started[-1][0] == "Call_vecchia"
    (old / "ingresso.json").write_text(json.dumps({"dimensione": 999}), "utf-8")
    w.start_new()
    assert started[-1][0] != "Call_vecchia", "stesso percorso, altro file"
    rec["tipo"] = "lezione"
    (old / "lavoro.json").write_text(json.dumps(rec), "utf-8")
    w.rb_lesson.setChecked(True)
    w.profile.setCurrentIndex(1)
    w.start_new()
    assert started[-1][0] != "Call_vecchia"
    w.rb_call.setChecked(True)
    shutil.rmtree(old.parent)


def test_chiede_chi_ha_registrato() -> None:
    """Due tracce e voce non ancora nota: il nome scritto in «Chi registra» può non essere di chi ha registrato."""
    import av
    v = TMP / "due_tracce.mkv"
    with av.open(str(v), "w") as c:
        ss = [c.add_stream("pcm_s16le", rate=16000) for _ in range(2)]
        for s in ss:
            s.layout = "mono"
        for s in ss:
            f = av.AudioFrame.from_ndarray(np.zeros((1, 16000), np.int16), format="s16", layout="mono")
            f.sample_rate, f.pts = 16000, 0
            c.mux(s.encode(f))
            c.mux(s.encode())
    w = main_window()
    w.env_ok = True
    w.rb_call.setChecked(True)
    w.video.setText(str(v))
    w.recorder.setText("Persona Nuova")
    started, args = [], []
    w.launch = lambda d, r, a: (started.append(r["opzioni"]["chi_registra"]), args.append(a))
    for button, want in (("Sì", ["Persona Nuova"]), ("No, un'altra persona", [""]), ("Annulla", [])):
        started.clear()
        args.clear()
        answer(button)
        w.start_new()
        assert started == want, (button, started)
        assert all(("--registrata-da-me" in a) == (button == "Sì") for a in args), args
    from ingeniotec_vox.core import diarize
    diarize.save_print("Nuova Persona", [1.0, 0.0], 90)      # stesso nome, scritto al contrario
    started.clear()
    w.start_new()
    assert started == ["Persona Nuova"], "voce già nota: non si chiede più"
    answer("Sì")
    w.forget_voice()
    assert diarize.load_print("Persona Nuova") is None


def test_incolla_celle_difficili() -> None:
    d = RubricaDialog("")
    t = d.people
    t.paste('Nome\tNome e cognome\tSocietà\tRuolo\r\n\tMario Rossi\t"Impresa ""Alfa"""\t"Direttore lavori\nstrutture"\r\n')
    rows = [r for r in t.rows() if any(r.values())]
    assert rows == [{"visto": "", "nome": "Mario Rossi", "azienda": 'Impresa "Alfa"',
                     "ruolo": "Direttore lavori strutture"}], rows


def test_rotella_non_cambia_i_nomi() -> None:
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from ingeniotec_vox.app.widgets import Combo
    cb = Combo()
    cb.addItems(["a", "b", "c"])
    cb.show()
    e = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                    Qt.NoScrollPhase, False)
    app.sendEvent(cb, e)
    assert cb.currentIndex() == 0 and not e.isAccepted()


def test_segnalazione_senza_contenuti() -> None:
    """La issue è pubblica: solo tipo di errore, file e riga del programma."""
    from urllib.parse import unquote_plus
    from ingeniotec_vox.app import supporto
    log = TMP / "vox.log"
    log.write_text("\n".join([
        "2026-01-02 10:00:00  Report di call da C:\\Users\\pippo\\Commessa Segreta\\call.mkv",
        "2026-01-02 10:00:01    [D4] correggere: collaudo fallito per un errore di Mario Rossi",
        "2026-01-02 10:00:02    Error Budget cliente Segreto - Report.pdf: 2 pagine",
        "2026-01-02 10:00:03  ERRORE: FileNotFoundError: [WinError 3] Impossibile trovare il percorso: "
        "'\\\\Server1\\Commessa Segreta\\Mario Rossi.docx'",
        "Traceback (most recent call last):",
        '  File "C:\\Users\\pippo\\x\\ingeniotec_vox\\pipeline_call.py", line 12, in run',
        '    raise ValueError("Mario Rossi")',
        "ValueError: Mario Rossi ha detto 100 euro",
        "2026-01-02 10:00:04  ERRORE: KeyError: 'Mario Rossi'",
        "2026-01-02 10:00:05  ERRORE: RegistrazioneError: Il file «Call Segreta.mkv» non si apre",
        "2026-01-02 10:00:06  ERRORE: OSError: Z:\\Commessa Segreta\\a b.docx bloccato da Mario Rossi",
    ]), "utf-8")
    body = unquote_plus(supporto.issue_url(log, log, "lavoro call"))
    for bad in ("Mario", "Rossi", "Segret", "pippo", "100 euro", "Server1", "collaudo"):
        assert bad not in body, (bad, body)
    for good in ("ERRORE: FileNotFoundError: [WinError 3]", "ingeniotec_vox/pipeline_call.py", "line 12, in run",
                 "ERRORE: KeyError", "RegistrazioneError: Il file <…> non si apre"):
        assert good in body, (good, body)
    assert supporto.pulisci("L'audio dell'altro file non c'è") == "L'audio dell'altro file non c'è"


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
    cb.setCurrentText("Persona A")
    assert dlg.corrections() == {"V1": "Persona A"}, "confermare un nome incerto si salva"
    shot(dlg, "correggi_nomi")


if __name__ == "__main__":
    try:
        for name, fn in list(globals().items()):
            if name.startswith("test_"):
                fn()
                print("ok ", name, flush=True)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
