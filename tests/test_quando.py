"""Data e ora della registrazione dai nomi dei file più comuni (0.1.5).

    .venv\\Scripts\\python tests\\test_quando.py
"""

import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingeniotec_vox import pipeline_call  # noqa: E402
from ingeniotec_vox.core import quando as q  # noqa: E402


def utc(*a) -> str:
    return f"{datetime(*a, tzinfo=timezone.utc).astimezone():%Y-%m-%d %H:%M}"


# nome del file → data e ora attese («» = ora non nota), nota
NOMI = [
    # marche dei programmi: certe
    ("2026-06-18 14-35-18", "2026-06-18 14:35", ""), ("2026-06-18 14-35-18 (2)", "2026-06-18 14:35", ""),      # OBS
    ("2026-06-18 14-35-18 CLIENTE", "2026-06-18 14:35", ""), ("Riunione 2026-06-18 14-35-18", "2026-06-18 14:35", ""),
    ("Screen Recording 2024-06-25 120541", "2024-06-25 12:05", ""),                     # Strumento di cattura
    ("Titolo-20260618_123518UTC-Meeting Recording", utc(2026, 6, 18, 12, 35), ""),     # Teams
    ("Titolo-20260618_143518-Registrazione della riunione", "2026-06-18 14:35", ""),    # Teams di prima
    ("Coordinamento 2-20260618_143518-Registrazione della riunione", "2026-06-18 14:35", ""),
    ("GMT20260715-140000_Recording_1920x1080", utc(2026, 7, 15, 14, 0), ""),            # Zoom
    ("Titolo - 2026_05_29 16_00 CEST - Recording", "2026-05-29 16:00", ""),             # Meet
    ("Titolo (2026-04-28 at 20_36 GMT-7)", utc(2026, 4, 29, 3, 36), ""),
    ("Titolo (2026-06-18 at 14_35 GMT+2)", utc(2026, 6, 18, 12, 35), ""),
    ("Titolo - 2026_05_29 16_00 EST - Recording", "2026-05-29", q.ORA),
    ("PXL_20260618_123518123", utc(2026, 6, 18, 12, 35), ""), ("20260514_101500", "2026-05-14 10:15", ""),    # telefoni
    ("Screen Recording 2026-06-18 at 10.35.18 PM", "2026-06-18 22:35", ""),             # macOS
    ("Screen Recording 2026-06-18 at 2.35.18 PM", "2026-06-18 14:35", ""),
    ("Registrazione schermo 2026-06-18 alle 14.35.18", "2026-06-18 14:35", ""),
    ("Titolo 2026-06-18 12-05-00 AM", "2026-06-18 00:05", ""),
    # la marca del programma vince su ciò che c'è nel titolo
    ("SAL del 17-09-2026 2026-06-18 14-35-18", "2026-06-18 14:35", ""),
    ("SAL del 17-09-2026 (2026-06-18 at 14_35 GMT+2)", utc(2026, 6, 18, 12, 35), ""),
    ("SAL del 17-09-2026 - 2026_06_18 14_35 CEST - Recording", "2026-06-18 14:35", ""),
    ("Seguito riunione del 17.09.2026-20260618_143518-Registrazione della riunione", "2026-06-18 14:35", ""),
    ("Lotto 1-2 2026-06-18 14-35-18", "2026-06-18 14:35", ""), ("Lotti_1_2_2026-06-18 14-35-18", "2026-06-18 14:35", ""),
    ("AB_123_2026-06-18 14-35-18", "2026-06-18 14:35", ""),
    ("WhatsApp Audio 2026-06-18 at 14.35.18", "2026-06-18", q.WHATSAPP), ("VID-20260618-WA0004", "2026-06-18", q.WHATSAPP),
    # nomi scritti a mano: la data sì, l'ora sempre da verificare
    ("20240315_Registrazione", "2024-03-15", ""), ("Riunione del 3.5.2026", "2026-05-03", ""),
    ("Call cliente 18.06.2026", "2026-06-18", ""), ("18_06_2026 riunione", "2026-06-18", ""),
    ("Riunione 18-06-2026 10-12", "2026-06-18 10:12", q.ORA), ("18.06.2026 09.15-10.30", "2026-06-18 09:15", q.ORA),
    ("Riunione 2026-06-18 9.15", "2026-06-18 09:15", q.ORA), ("Call 18-06-2026 ore 9.30 cliente", "2026-06-18 09:30", q.ORA),
    ("05-03-2026 09.30-11.00", "2026-03-05 09:30", q.ORA), ("2026-06-18 12.50 KW pompa", "2026-06-18 12:50", q.ORA),
    ("Riunione 2026-06-18 1920x1080", "2026-06-18", ""), ("2026-06-18 - 1700 kVA trafo", "2026-06-18", ""),
    ("2026-06-18 1200 pannelli", "2026-06-18", ""), ("Fase 3.1 2026-06-18", "2026-06-18", ""),
    ("Commessa 20231105 call", "2023-11-05", q.NOME), ("2026-06-18 100000 euro", "2026-06-18", ""),
    ("Sala_2026-06-18T12_35_18.123Z", utc(2026, 6, 18, 12, 35), ""), ("2026-06-18 12.35.18 UTC", utc(2026, 6, 18, 12, 35), ""),
    # più date diverse: nessuna è certa
    ("2026-06-18 Commento al verbale del 2026-09-17", "2026-06-18", q.PIU_DATE),
    ("SAL del 17-09-2026 2026-06-18", "2026-09-17", q.PIU_DATE), ("2026-06-18 verbale 18.06.2026", "2026-06-18", ""),
]


def test_nomi() -> None:
    for name, want, note in NOMI:
        r = q.dal_nome(name)
        assert r, name
        got = f"{r.giorno:%Y-%m-%d %H:%M}" if r.ora else f"{r.giorno:%Y-%m-%d}"
        assert (got, r.nota) == (want, note), (name, got, r.nota)


def test_nomi_senza_data() -> None:
    for name in ("2026-13-45 10-30", "video1234567890", "riunione", "Commessa 12345678 rev 3", "3-12-26 call",
                 "2099-01-01 10-00-00"):
        assert q.dal_nome(name) is None, (name, q.dal_nome(name))


def test_teams_vecchio_in_utc() -> None:
    created = datetime(2026, 6, 18, 12, 35, 20, tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    r = q.dal_nome("Titolo-20260618_123518-Meeting Recording", created)
    assert f"{r.giorno:%Y-%m-%d %H:%M}" == utc(2026, 6, 18, 12, 35)


def test_i_dati_del_file_valgono_piu_del_titolo() -> None:
    """Registrazione di OBS o del telefono rinominata «SAL del 17-09-2026»: il file sa quando è stata fatta."""
    real = q.Quando(datetime(2026, 5, 21, 10, 5), True)
    old = q._dal_file
    try:
        q._dal_file = lambda p: (real.giorno, real)
        for name, want in (("SAL del 17-09-2026", real), ("Lezione DM 03.08.2015", real), ("riunione", real)):
            assert q.quando(Path(f"{name}.mp4")) == want, name
        assert q.quando(Path("2026-06-18 14-35-18.mp4")).giorno.day == 18, "la marca del programma resta"
        assert q.quando(Path("VID-20260618-WA0004.mp4")).nota == q.WHATSAPP
        q._dal_file = lambda p: (real.giorno, q.Quando(real.giorno, False, q.FILE))
        assert q.quando(Path("SAL del 17-09-2026.mp4")).nota == q.NOME
        assert q.quando(Path("ScreenRecording_03-04-2026 08-17-00_1.mp4")).nota == q.NOME, "mese e giorno invertiti"
    finally:
        q._dal_file = old


def test_file_senza_data() -> None:
    """La data di modifica si dichiara incerta e non dà mai l'ora (è la fine, o lo scaricamento)."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "riunione.mp4"
        p.write_bytes(b"x")
        t = datetime(2026, 3, 4, 18, 30).timestamp()
        os.utime(p, (t, t))
        m = pipeline_call.call_meta(p)
        assert (m["data"], m["ora"], m["nota_data"]) == ("04/03/2026", "", q.SALVATO), m
        assert pipeline_call.default_name(p).startswith("Call_2026-03-04_")
        folder = Path(d) / "2026-06-18 14.35.18 Riunione"       # Zoom sul PC
        folder.mkdir()
        v = folder / "video1234567890.mp4"
        v.write_bytes(b"x")
        assert pipeline_call.call_meta(v)["ora"] == "14:35"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name, flush=True)
