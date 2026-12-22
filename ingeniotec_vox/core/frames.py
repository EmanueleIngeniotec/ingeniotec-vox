"""Fotogrammi candidati dal video e fogli di anteprima per Claude.

Si decodificano solo i fotogrammi chiave (veloce anche su video di ore) e si
tiene quello che differisce abbastanza dall'ultimo tenuto: un cambio di
schermata condivisa, una slide nuova, il passaggio alla griglia dei volti.

Una registrazione di più schermi affiancati (tela OBS 3840×1080 con due monitor, vedi
GUIDA.md) si divide in schermi 16:9: i cambi si cercano su ciascuno e ogni candidato è uno
schermo solo, a piena risoluzione, con il numero dello schermo (`schermo`). Il formato da
solo non basta (un monitor ultrawide 32:9 ha lo stesso formato di due 16:9): si divide solo se
al confine tra gli schermi l'immagine ha un salto netto (`split`).
"""

from pathlib import Path

from .ingresso import key_frames, open_media, picture, time_origin, video_stream

SMALL = (96, 54)        # confronto su miniatura in scala di grigi
PIXEL_DELTA = 24        # differenza minima di un pixel per contarlo come cambiato
CHANGED_SHARE = 0.08    # quota di pixel cambiati per un nuovo candidato
MIN_GAP = 20.0          # secondi minimi tra due candidati
MAX_CANDIDATES = 144    # oltre, si tengono i cambi più marcati
FULL_WIDTH = 1920

SHEET_COLS, SHEET_ROWS = 4, 3
THUMB = (480, 270)


def hms(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}"


def screens(width: int, height: int) -> int:
    """Quanti schermi 16:9 affiancati ci sono in un fotogramma (1 per un video normale)."""
    return max(1, round(width / height / (16 / 9)))


SEAM_REF = 40           # pixel ai lati del confine per il confronto


def split(grays, n: int) -> int:
    """`n` se le immagini in scala di grigi hanno un confine netto tra gli `n` schermi, altrimenti 1.

    Due monitor affiancati hanno contenuti indipendenti: alla colonna di confine la differenza
    tra pixel vicini è molto più alta che nelle colonne accanto, oppure c'è una banda nera
    (monitor con un formato diverso, riquadrato da OBS), oppure le linee orizzontali dei due
    lati non coincidono. In un monitor ultrawide unico una finestra attraversa il centro
    senza salti e con le stesse linee. Serve almeno metà delle immagini utili.
    """
    import numpy as np

    if n <= 1:
        return 1
    votes = useful = 0
    for g in grays:
        g = np.asarray(g, np.float32)
        d = np.abs(np.diff(g, axis=1)).mean(axis=0)        # d[i]: colonne i e i+1
        for k in range(1, n):
            c = round(k * g.shape[1] / n)
            if c < SEAM_REF + 4 or c > g.shape[1] - SEAM_REF - 4:
                continue
            seam = float(d[c - 2:c + 1].max())
            ref = float(np.median(np.concatenate([d[c - SEAM_REF:c - 3], d[c + 2:c + SEAM_REF]])))
            bars = all(g[:, j].mean() < 8 and g[:, j].std() < 2 for j in (c - 1, c))
            # linee orizzontali (bordi, barre, testo) appena a sinistra e a destra del confine:
            # in un'immagine continua proseguono di là, tra due monitor no
            ev = np.abs(np.diff(g[:, c - 8:c + 8], axis=0))
            left, right = ev[:, :6].mean(axis=1), ev[:, 10:].mean(axis=1)
            # striscia di sfondo che attraversa il centro (spazio tra due riquadri di una
            # galleria su un unico monitor): le due colonne del confine sono uguali e quasi
            # piatte dall'alto in basso; l'immagine è continua, i lati non contano
            band = g[:, c - 1:c + 1]
            strip = (float(np.abs(band[:, 0] - band[:, 1]).mean()) < 1
                     and float(np.abs(np.diff(band, axis=0)).mean()) < 0.5)
            if bars or seam > max(3 * ref, ref + 3):
                useful, votes = useful + 1, votes + 1
            elif strip:
                useful += 1
            elif left.std() > 1 and right.std() > 1:
                useful += 1
                votes += float(np.corrcoef(left, right)[0, 1]) < 0.5
            elif seam >= 3 or ref >= 1:
                useful += 1
    return n if useful and 2 * votes >= useful else 1


def sample_grays(video: Path, count: int = 12) -> list:
    """`count` fotogrammi chiave in scala di grigi, distribuiti sulla durata del video."""
    import av

    out = []
    with open_media(video) as c:
        st = video_stream(c)
        st.codec_context.skip_frame = "NONKEY"
        duration = (c.duration or 0) / 1e6
        origin = time_origin(c)
        for i in range(count):
            try:
                c.seek(int((origin + (i + 0.5) / count * duration) * 1e6))
                fr = next(c.decode(st))
            except (StopIteration, av.error.FFmpegError):
                continue
            out.append(fr.to_ndarray(format="gray"))
    return out


def video_screens(video: Path) -> int:
    """Schermi affiancati nella registrazione: formato più conferma del confine netto."""
    with open_media(video) as c:
        cc = video_stream(c).codec_context
        n = screens(cc.width, cc.height)
    return split(sample_grays(video), n) if n > 1 else 1


def _jpeg(img) -> bytes:
    from io import BytesIO

    if img.width > FULL_WIDTH:
        img = img.resize((FULL_WIDTH, round(img.height * FULL_WIDTH / img.width)))
    out = BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=85)
    return out.getvalue()


def candidates(video: Path, out_dir: Path, progress=None,
               max_candidates: int = MAX_CANDIDATES) -> list[dict]:
    """Salva i fotogrammi candidati in `out_dir` e ne restituisce l'elenco (vuoto se non c'è video)."""
    import numpy as np

    out_dir.mkdir(parents=True, exist_ok=True)
    found = []
    with open_media(video) as c:
        if video_stream(c) is None:
            return []
        duration = (c.duration or 0) / 1e6
    n = video_screens(video)
    last, last_t = [None] * n, [-MIN_GAP] * n
    for t, fr in key_frames(video):
        small = fr.reformat(width=SMALL[0] * n, height=SMALL[1], format="gray").to_ndarray()
        small = small.astype(np.int16)
        image = None
        for k in range(n):
            part = small[:, k * SMALL[0]:(k + 1) * SMALL[0]]
            score = 1.0 if last[k] is None else float((abs(part - last[k]) > PIXEL_DELTA).mean())
            if score >= CHANGED_SHARE and t - last_t[k] >= MIN_GAP:
                image = image or picture(fr)
                w = image.width / n
                crop = image if n == 1 else image.crop((round(k * w), 0, round((k + 1) * w), image.height))
                # subito compresso: in 3 ore di 4K le immagini intere riempirebbero la memoria
                found.append({"t": round(t, 1), "score": round(score, 3), "jpeg": _jpeg(crop),
                              **({"schermo": k + 1} if n > 1 else {})})
                last[k], last_t[k] = part, t
        if progress and duration:
            progress(min(t / duration, 1.0))

    if len(found) > max_candidates:
        keep = sorted(found, key=lambda f: f["score"], reverse=True)[:max_candidates]
        found = sorted(keep, key=lambda f: (f["t"], f.get("schermo", 0)))

    result = []
    for n, f in enumerate(found, 1):
        name = f"f{n:03d}_{hms(f['t']).replace(':', '-')}.jpg"
        (out_dir / name).write_bytes(f.pop("jpeg"))
        result.append({"id": f"f{n:03d}", "t": f["t"], "min": hms(f["t"]), "file": name,
                       "score": f["score"], **({"schermo": f["schermo"]} if "schermo" in f else {})})
    return result


def label(f: dict) -> str:
    """Id, minuto e, nelle registrazioni a più schermi, lo schermo: «f012 (0:14:05, schermo 2)»."""
    where = f", schermo {f['schermo']}" if f.get("schermo") else ""
    return f"{f['id']} ({f['min']}{where})"


def listing(frames: list[dict], sheets: list[dict]) -> str:
    """Elenco per Claude con il **nome esatto** di ogni file: può aprire i file ma non elencarli, e con
    «f001_*.jpg» doveva indovinarli (metà delle letture dei nomi si arrendeva)."""
    return ("fogli di anteprima " + ", ".join(f"`fogli/{s['file']}`" for s in sheets) + "; fotogrammi "
            + ", ".join(f"{label(f)} `fotogrammi/{f['file']}`" for f in frames))


def contact_sheets(frames: list[dict], frames_dir: Path, out_dir: Path) -> list[dict]:
    """Fogli di anteprima 4×3 con id e minuto su ogni miniatura."""
    from PIL import Image, ImageDraw, ImageFont

    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        font = ImageFont.truetype("arialbd.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
    per = SHEET_COLS * SHEET_ROWS
    sheets = []
    for k in range(0, len(frames), per):
        group = frames[k:k + per]
        sheet = Image.new("RGB", (SHEET_COLS * THUMB[0], SHEET_ROWS * THUMB[1]), "white")
        draw = ImageDraw.Draw(sheet)
        for i, f in enumerate(group):
            with Image.open(frames_dir / f["file"]) as im:
                thumb = im.convert("RGB").resize(THUMB)
            x, y = (i % SHEET_COLS) * THUMB[0], (i // SHEET_COLS) * THUMB[1]
            sheet.paste(thumb, (x, y))
            draw.rectangle([x, y, x + THUMB[0] - 1, y + THUMB[1] - 1], outline="white", width=2)
            text = f"{f['id']} · {f['min']}" + (f" · S{f['schermo']}" if f.get("schermo") else "")
            draw.rectangle([x, y, x + 12 + draw.textlength(text, font=font), y + 32], fill="yellow")
            draw.text((x + 6, y + 4), text, fill="black", font=font)
        name = f"foglio_{k // per + 1:02d}.jpg"
        sheet.save(out_dir / name, quality=80)
        sheets.append({"file": name, "ids": [f["id"] for f in group]})
    return sheets


def crop(src: Path, dst: Path, box: list[float] | None, width: int = 1600) -> Path:
    """Ritaglia `src` con `box` = [x0, y0, x1, y1] in frazioni dell'immagine."""
    from PIL import Image

    with Image.open(src) as im:
        if box:
            x0, y0, x1, y1 = (max(0.0, min(1.0, v)) for v in box)
            if x1 - x0 > 0.05 and y1 - y0 > 0.05:
                im = im.crop((round(x0 * im.width), round(y0 * im.height),
                              round(x1 * im.width), round(y1 * im.height)))
        if im.width > width:
            im = im.resize((width, round(im.height * width / im.width)))
        dst.parent.mkdir(parents=True, exist_ok=True)
        im.convert("RGB").save(dst, quality=90)
    return dst
