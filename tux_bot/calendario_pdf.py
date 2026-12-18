"""Il calendario del mese da stampare (PDF A4 orizzontale, pensato per il bianco e nero).

Pagina 1: la griglia a quadretti (lunedi'-domenica) con, in ogni giorno, le sigle dei turni di mamma e papa',
tre simboli per i bimbi (mattino, pomeriggio, notte) e gli impegni / le soluzioni in breve.
Pagina 2 (e seguenti): il promemoria completo di impegni e soluzioni, e la legenda.

Niente emoji: nel PDF i simboli sono disegnati (forme), cosi' si leggono anche stampati in bianco e nero.
"""

from __future__ import annotations

import datetime as dt
import io
from dataclasses import dataclass

from .buchi import APERTO, CONFERMATA, PROPOSTA, TUTTI, Buco, Copertura
from .famiglia import Persona
from .formato import _GIORNI, _MESI
from .impegni import Impegno
from .timeline import FASCE, Giorno

_FASCIA_BREVE = {"mattino": "mat", "pomeriggio": "pom", "notte": "notte"}
_FASCIA_LUNGA = {"mattino": "mattino", "pomeriggio": "pomeriggio e sera", "notte": "notte"}
_RUOLI = ("mamma", "papa", "figlio1", "figlio2")


@dataclass
class DatiStampa:
    mese: dt.date                       # primo giorno del mese
    famiglia: dict[str, Persona]
    giorni: list[Giorno]                # tutti i giorni del mese, con lo stato dei bimbi gia' applicato
    impegni: list[Impegno]              # quelli veri del mese (le routine no)
    coperture: list[Copertura]
    buchi: list[Buco]
    bimbi: list[str]                    # i bimbi con il nome impostato


def pulito(testo: str) -> str:
    """Toglie quello che il font del PDF non sa disegnare (emoji, simboli strani)."""
    return " ".join(testo.encode("cp1252", "ignore").decode("cp1252").split())


def sigle_persone(famiglia: dict[str, Persona]) -> dict[str, str]:
    """Una sigla breve e diversa per ogni persona: l'iniziale, e piu' lettere solo per chi comincia come un altro."""
    nomi = {r: pulito(famiglia[r].etichetta) or r for r in _RUOLI}
    lunghezze = {r: 1 for r in _RUOLI}
    for _ in range(6):
        sigle = {r: nomi[r][: lunghezze[r]].capitalize() for r in _RUOLI}
        doppie = [r for r in _RUOLI if list(sigle.values()).count(sigle[r]) > 1 and lunghezze[r] < len(nomi[r])]
        if not doppie:
            return sigle
        for r in doppie:
            lunghezze[r] += 1
    return {r: nomi[r] for r in _RUOLI}


def stato_conflitti(buchi: list[Buco], bimbi: list[str]) -> tuple[str, bool]:
    """(frase per il riquadro in alto, True se resta qualcosa da sistemare)."""
    if not bimbi:
        return "Nomi dei bimbi non impostati: conflitti non controllati", True
    per_stato: dict[str, set] = {APERTO: set(), PROPOSTA: set(), CONFERMATA: set()}
    for b in buchi:
        per_stato[b.stato].add((b.giorno, b.fascia))
    aperti, proposte, risolti = (len(per_stato[s]) for s in (APERTO, PROPOSTA, CONFERMATA))
    if aperti or proposte:
        pezzi = []
        if aperti:
            pezzi.append(f"{aperti} senza nessuno")
        if proposte:
            pezzi.append(f"{proposte} da confermare")
        return "DA SISTEMARE: " + ", ".join(pezzi), True
    if risolti:
        return f"Nessun conflitto aperto: tutti risolti ({risolti})", False
    return "Nessun conflitto", False


def _testo_stretto(c, testo: str, font: str, size: float, larghezza: float) -> str:
    """Il testo accorciato con «...» finche' non sta nella larghezza."""
    if c.stringWidth(testo, font, size) <= larghezza:
        return testo
    while testo and c.stringWidth(testo + "...", font, size) > larghezza:
        testo = testo[:-1]
    return testo.rstrip() + "..."


# ---------- simboli disegnati ----------
# Colori come nel bot (verde, giallo, rosso, arancione, blu, grigio). Ogni stato ha anche una forma diversa,
# cosi' il foglio si legge anche stampato in bianco e nero.

_VERDE = (0.18, 0.66, 0.28)
_GIALLO = (0.99, 0.80, 0.08)
_ROSSO = (0.85, 0.12, 0.12)
_ARANCIO = (0.95, 0.50, 0.06)
_ARANCIO_CHIARO = (1.0, 0.86, 0.62)
_BLU = (0.14, 0.40, 0.85)
_BLU_CHIARO = (0.80, 0.88, 1.0)
_GRIGIO = (0.45, 0.45, 0.45)


def _disegna_simbolo(c, f, x: float, y: float, r: float) -> None:
    """Il simbolo di una fascia, centrato in (x, y), raggio r.

    Pieno = tutti e due i genitori liberi; mezzo pieno = uno solo; vuoto con X = bimbi scoperti;
    con «?» = soluzione da confermare; con «C» = bimbi coperti; tratteggiato = sigla da spiegare.
    """
    c.setDash()
    c.setLineWidth(1.0)
    c.setStrokeGray(0)
    c.setFillGray(1)
    if f.liberi == 0 and not f.sconosciuti:                      # nessun genitore libero: conta lo stato dei bimbi
        if f.bimbi == "aperto":                                  # scoperti: cerchio vuoto con una grossa X
            c.setStrokeColorRGB(*_ROSSO)
            c.setLineWidth(1.6)
            c.circle(x, y, r, stroke=1, fill=1)
            c.setLineWidth(2.6)
            d = r * 0.62
            c.line(x - d, y - d, x + d, y + d)
            c.line(x - d, y + d, x + d, y - d)
        elif f.bimbi == "proposta":                              # da confermare: cerchio con «?»
            c.setStrokeColorRGB(*_ARANCIO)
            c.setFillColorRGB(*_ARANCIO_CHIARO)
            c.setLineWidth(1.6)
            c.circle(x, y, r, stroke=1, fill=1)
            c.setFillGray(0)
            c.setFont("Helvetica-Bold", r * 1.7)
            c.drawCentredString(x, y - r * 0.58, "?")
        else:                                                    # coperti: cerchio con «C»
            c.setStrokeColorRGB(*_BLU)
            c.setFillColorRGB(*_BLU_CHIARO)
            c.setLineWidth(1.6)
            c.circle(x, y, r, stroke=1, fill=1)
            c.setFillGray(0)
            c.setFont("Helvetica-Bold", r * 1.6)
            c.drawCentredString(x, y - r * 0.56, "C")
    elif f.sconosciuti and not f.liberi:                         # non so: cerchio tratteggiato grigio
        c.setStrokeColorRGB(*_GRIGIO)
        c.setLineWidth(1.3)
        c.setDash(2, 2)
        c.circle(x, y, r, stroke=1, fill=1)
    elif f.liberi >= 2:                                          # tutti e due liberi: cerchio pieno
        c.setFillColorRGB(*_VERDE)
        c.circle(x, y, r, stroke=1, fill=1)
    else:                                                        # uno solo libero: mezzo pieno
        c.circle(x, y, r, stroke=1, fill=1)
        c.setFillColorRGB(*_GIALLO)
        c.wedge(x - r, y - r, x + r, y + r, 90, 180, stroke=0, fill=1)
        c.setFillGray(1)
        c.circle(x, y, r, stroke=1, fill=0)
    c.setDash()
    c.setStrokeGray(0)
    c.setFillGray(0)


def _legenda(c, x: float, y: float, r: float = 5.0) -> float:
    """La legenda dei simboli su una riga; restituisce la x finale."""

    class _F:  # una fascia finta per disegnare l'esempio
        def __init__(self, liberi=0, sconosciuti=0, bimbi="aperto"):
            self.liberi, self.sconosciuti, self.bimbi = liberi, sconosciuti, bimbi

    voci = [
        (_F(liberi=2), "tutti e due liberi"),
        (_F(liberi=1), "uno libero"),
        (_F(bimbi="aperto"), "bimbi scoperti"),
        (_F(bimbi="proposta"), "soluzione da confermare"),
        (_F(bimbi="coperto"), "bimbi coperti"),
        (_F(sconosciuti=1), "sigla da spiegare"),
    ]
    for f, testo in voci:
        _disegna_simbolo(c, f, x + r, y + 2.5, r)
        c.setFillGray(0)
        c.setFont("Helvetica", 8)
        c.drawString(x + 2 * r + 4, y, testo)
        x += 2 * r + 4 + c.stringWidth(testo, "Helvetica", 8) + 12
    return x


def _righe_giorno(c, g: Giorno, d: DatiStampa, sigle: dict[str, str], larghezza: float, max_righe: int) -> list[str]:
    """Gli impegni e le soluzioni del giorno in breve, gia' accorciati per stare nel quadretto."""
    righe: list[str] = []
    for i in sorted((i for i in d.impegni if i.data == g.data), key=lambda x: (x.ora, x.titolo)):
        chi = "" if i.persona is None else sigle[i.persona] + " "
        righe.append(("+" if i.copre else "") + f"{i.ora} {chi}{pulito(i.titolo)}")
    viste = []
    for cop in sorted((x for x in d.coperture if x.data == g.data), key=lambda x: (x.dal, x.id)):
        quando = _FASCIA_BREVE[cop.fascia]
        chi = "" if cop.figlio == TUTTI else f" ({sigle[cop.figlio]})"
        riga = f"+{quando}: {pulito(cop.soluzione)}{chi}{'' if cop.stato == CONFERMATA else ' ?'}"
        if riga not in viste:
            viste.append(riga)
    righe += viste
    if len(righe) > max_righe:
        resto = len(righe) - (max_righe - 1)
        righe = righe[: max_righe - 1] + [f"... altri {resto} (pag. 2)"]
    return [_testo_stretto(c, r, "Helvetica", 7.2, larghezza) for r in righe]


def _pagina_calendario(c, d: DatiStampa, sigle: dict[str, str], larghezza_pag: float, altezza_pag: float) -> None:
    margine = 28
    mese = d.mese
    # titolo e riquadro di stato
    c.setFillGray(0)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(margine, altezza_pag - margine - 16, f"{_MESI[mese.month].capitalize()} {mese.year}")
    frase, da_sistemare = stato_conflitti(d.buchi, d.bimbi)
    extra = sorted({s for g in d.giorni for s in g.sconosciute})
    c.setFont("Helvetica-Bold" if da_sistemare else "Helvetica", 11)
    larg_box = c.stringWidth(frase, "Helvetica-Bold" if da_sistemare else "Helvetica", 11) + 20
    c.setLineWidth(2.5 if da_sistemare else 0.8)
    c.setFillColorRGB(1.0, 0.86, 0.86) if da_sistemare else c.setFillColorRGB(0.84, 0.95, 0.85)
    c.roundRect(larghezza_pag - margine - larg_box, altezza_pag - margine - 22, larg_box, 22, 4, stroke=1, fill=1)
    c.setFillGray(0)
    c.drawString(larghezza_pag - margine - larg_box + 10, altezza_pag - margine - 15, frase)
    if extra:
        c.setFont("Helvetica", 7.5)
        testo = "Sigle da spiegare: " + ", ".join(pulito(s) for s in extra)
        c.drawRightString(larghezza_pag - margine, altezza_pag - margine - 32, _testo_stretto(c, testo, "Helvetica", 7.5, 400))

    # griglia
    primo = d.mese
    offset = primo.weekday()
    n_giorni = len(d.giorni)
    n_righe = (offset + n_giorni + 6) // 7
    alto = altezza_pag - margine - 42
    intestazione = 13
    basso = margine + 16
    altezza_riga = (alto - intestazione - basso) / n_righe
    larg_col = (larghezza_pag - 2 * margine) / 7
    c.setLineWidth(0.6)
    for n, nome in enumerate(("Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica")):
        x = margine + n * larg_col
        c.setFillGray(0.82 if n >= 5 else 0.9)
        c.rect(x, alto - intestazione, larg_col, intestazione, stroke=1, fill=1)
        c.setFillGray(0)
        c.setFont("Helvetica-Bold", 8)
        c.drawCentredString(x + larg_col / 2, alto - intestazione + 3.5, nome)

    for indice, g in enumerate(d.giorni):
        pos = offset + indice
        riga, col = divmod(pos, 7)
        x = margine + col * larg_col
        y = alto - intestazione - (riga + 1) * altezza_riga
        c.setStrokeGray(0)
        c.setLineWidth(0.6)
        c.setFillGray(0.94 if col >= 5 else 1)
        c.rect(x, y, larg_col, altezza_riga, stroke=1, fill=1)
        c.setFillGray(0)
        c.setFont("Helvetica-Bold", 12)
        c.drawString(x + 4, y + altezza_riga - 16, str(g.data.day))
        # i tre simboli dei bimbi: mattino, pomeriggio, notte
        for k, fascia in enumerate(FASCE):
            _disegna_simbolo(c, g.fasce[fascia], x + larg_col - 12 - (2 - k) * 21, y + altezza_riga - 13, 7.5)
        # turni dei genitori
        yy = y + altezza_riga - 31
        for ruolo in ("mamma", "papa"):
            testo = "/".join(g.sigle.get(ruolo, [])) or "-"
            c.setFont("Helvetica-Bold", 9)
            c.drawString(x + 4, yy, sigle[ruolo])
            c.setFont("Helvetica", 9)
            c.drawString(x + 4 + c.stringWidth(sigle[ruolo] + " ", "Helvetica-Bold", 9), yy,
                         _testo_stretto(c, pulito(testo), "Helvetica", 9, larg_col - 32))
            yy -= 10.5
        # impegni e soluzioni
        spazio = yy - (y + 3)
        max_righe = max(1, int(spazio // 8.4))
        c.setFont("Helvetica", 7.2)
        for riga_testo in _righe_giorno(c, g, d, sigle, larg_col - 8, max_righe):
            c.drawString(x + 4, yy, riga_testo)
            yy -= 8.4
    # legenda in fondo
    c.setFillGray(0)
    c.setStrokeGray(0)
    _legenda(c, margine, margine + 2, 4.5)
    c.setFont("Helvetica", 7)
    c.drawRightString(larghezza_pag - margine, margine + 2,
                      "simboli di ogni giorno: mattino · pomeriggio · notte   |   + = copre il bimbo   ? = da confermare")


def _pagina_promemoria(c, d: DatiStampa, sigle: dict[str, str], larghezza_pag: float, altezza_pag: float) -> None:
    margine = 36
    y = [altezza_pag - margine]

    def nuova_pagina(titolo: str) -> None:
        c.showPage()
        y[0] = altezza_pag - margine
        intesta(titolo)

    def intesta(titolo: str) -> None:
        c.setFillGray(0)
        c.setFont("Helvetica-Bold", 14)
        c.drawString(margine, y[0] - 12, titolo)
        y[0] -= 28

    def riga(testo: str, grassetto: bool = False) -> None:
        if y[0] < margine + 14:
            nuova_pagina(f"Promemoria · {_MESI[d.mese.month]} {d.mese.year} (segue)")
        c.setFont("Helvetica-Bold" if grassetto else "Helvetica", 9.5)
        c.setFillGray(0)
        c.drawString(margine, y[0], _testo_stretto(c, testo, "Helvetica-Bold" if grassetto else "Helvetica", 9.5,
                                                   larghezza_pag - 2 * margine))
        y[0] -= 13

    def nome(ruolo: str | None) -> str:
        return "Tutta la famiglia" if ruolo is None else pulito(d.famiglia[ruolo].etichetta)

    intesta(f"Promemoria · {_MESI[d.mese.month].capitalize()} {d.mese.year}")
    riga("Impegni", True)
    if not d.impegni:
        riga("  nessuno questo mese")
    for i in sorted(d.impegni, key=lambda x: (x.data, x.ora, x.titolo)):
        fine = i.fine.strftime("%H:%M")
        coperto = "   [+ copre il bimbo]" if i.copre else ""
        riga(f"  {_GIORNI[i.data.weekday()]} {i.data.day:>2}   {i.ora}-{fine}   {nome(i.persona)}:  {pulito(i.titolo)}{coperto}")
    y[0] -= 6
    riga("Soluzioni per i bimbi", True)
    if not d.coperture:
        riga("  nessuna questo mese")
    for cop in sorted(d.coperture, key=lambda x: (x.dal, x.id)):
        stato = "confermata" if cop.stato == CONFERMATA else "DA CONFERMARE"
        nota = f" ({pulito(cop.nota)})" if cop.nota else ""
        chi = "tutti i bimbi" if cop.figlio == TUTTI else nome(cop.figlio)
        riga(f"  {_GIORNI[cop.data.weekday()]} {cop.data.day:>2}   {cop.dal:%H:%M}-{cop.al:%H:%M}   {chi}:  "
             f"{pulito(cop.soluzione)}{nota}   [{stato}]")
    y[0] -= 6
    riga("Fasce", True)
    for fascia in FASCE:
        ini, fin = {"mattino": ("6", "14"), "pomeriggio": ("14", "22"), "notte": ("22", "6")}[fascia]
        riga(f"  {fascia}: dalle {ini} alle {fin} ({_FASCIA_LUNGA[fascia]})   sigla: {_FASCIA_BREVE[fascia]}")
    y[0] -= 6
    riga("Simboli", True)
    if y[0] < margine + 30:
        nuova_pagina(f"Promemoria · {_MESI[d.mese.month]} {d.mese.year} (segue)")
    _legenda(c, margine, y[0] - 4)
    y[0] -= 16
    c.setFont("Helvetica", 8)
    c.drawString(margine, y[0], "Nel calendario, per ogni giorno, i tre simboli sono: mattino, pomeriggio, notte.")


def genera_pdf(d: DatiStampa) -> bytes:
    """Il PDF del mese. Serve `reportlab` (pip install reportlab)."""
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen import canvas

    larghezza, altezza = landscape(A4)
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(larghezza, altezza))
    c.setTitle(f"Calendario {_MESI[d.mese.month].capitalize()} {d.mese.year}")
    sigle = sigle_persone(d.famiglia)
    _pagina_calendario(c, d, sigle, larghezza, altezza)
    c.showPage()
    # il promemoria parte su una pagina nuova; showPage() dentro _pagina_promemoria aggiunge le successive
    _pagina_promemoria(c, d, sigle, larghezza, altezza)
    c.showPage()
    c.save()
    return buffer.getvalue()
