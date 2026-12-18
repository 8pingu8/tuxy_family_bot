"""Impegni scritti a parole ("dentista il 15 alle 18"): dati letti dall'AI e regole del codice.

L'AI si limita a ESTRARRE quello che l'utente ha scritto (giorno, mese, ora...).
Le regole su come completare i dati mancanti (per esempio "il 12" senza mese) stanno
qui, scritte nel codice, cosi' sono sempre le stesse e si possono provare con i test.
Funzioni pure: niente rete, niente database.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .famiglia import RUOLI
from .modelli import UsoToken

DURATA_PREDEFINITA_MIN = 60
_ORA = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
MAX_CARATTERI_TITOLO = 80


def oggi() -> dt.date:
    """La data di oggi in Italia."""
    try:
        return dt.datetime.now(ZoneInfo("Europe/Rome")).date()
    except ZoneInfoNotFoundError:  # sistema senza database dei fusi orari
        return dt.date.today()


@dataclass
class Interpretazione:
    """Quello che l'AI ha capito dal messaggio, senza completare niente."""

    esito: str = "altro"                     # "impegno" oppure "altro"
    giorno: int | None = None
    mese: int | None = None
    anno: int | None = None
    data_relativa: dt.date | None = None     # solo se l'utente ha detto "domani", "lunedi' prossimo"...
    ora: str | None = None
    durata_min: int | None = None
    persona: str | None = None               # un ruolo, oppure "tutti"
    persona_sconosciuta: str = ""
    titolo: str = ""
    uso: UsoToken | None = None


@dataclass(frozen=True)
class Impegno:
    data: dt.date
    ora: str                  # "HH:MM"
    durata_min: int
    persona: str | None       # un ruolo; None = tutta la famiglia
    titolo: str
    copre: bool = False       # il bimbo e' gia' con qualcuno di responsabile (scuola, babysitter...)
    da_routine: bool = False  # impegno virtuale nato da una routine settimanale

    @property
    def inizio(self) -> dt.datetime:
        h, m = map(int, self.ora.split(":"))
        return dt.datetime.combine(self.data, dt.time(h, m))

    @property
    def fine(self) -> dt.datetime:
        return self.inizio + dt.timedelta(minutes=self.durata_min)


def risolvi_data(
    giorno: int | None, mese: int | None, anno: int | None, oggi: dt.date
) -> dt.date | None:
    """Completa la data come ha chiesto Lorenzo.

    - Con il mese ("il 5 gennaio"): quel mese, nella prossima data futura.
    - Senza il mese ("il 12"): il mese corrente, oppure il prossimo se il giorno e' gia' passato
      (oggi conta come non passato). Se il giorno non esiste in quel mese (il 31 a novembre)
      si passa al mese dopo.
    - Con l'anno scritto dall'utente: si usa cosi' com'e'.
    Restituisce None se i dati non bastano o non formano una data vera.
    """
    if giorno is None or not 1 <= giorno <= 31:
        return None
    if mese is not None and not 1 <= mese <= 12:
        return None
    if anno is not None:
        if mese is None or not 2000 <= anno <= 2100:
            return None
        try:
            return dt.date(anno, mese, giorno)
        except ValueError:
            return None
    if mese is not None:
        for a in (oggi.year, oggi.year + 1):
            try:
                d = dt.date(a, mese, giorno)
            except ValueError:
                continue
            if d >= oggi:
                return d
        return None
    a, m = oggi.year, oggi.month
    for _ in range(13):
        try:
            d = dt.date(a, m, giorno)
            if d >= oggi:
                return d
        except ValueError:
            pass
        m += 1
        if m == 13:
            m, a = 1, a + 1
    return None


def _ora_valida(ora: str | None) -> str | None:
    m = _ORA.match((ora or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def costruisci_impegno(
    i: Interpretazione, oggi: dt.date, destinatario: str | None = None
) -> tuple[Impegno | None, str, bool]:
    """Da cio' che ha capito l'AI all'impegno da salvare.

    Restituisce (impegno, messaggio, aspetta_risposta). Se l'impegno e' None il messaggio e'
    la domanda o la spiegazione da mandare; `aspetta_risposta` dice se la prossima frase
    dell'utente va letta come risposta a quella domanda.
    """
    if i.esito != "impegno":
        return None, "Non ho capito che impegno è. Scrivi per esempio: «dentista il 15 alle 18».", False
    if i.persona_sconosciuta and not destinatario:
        return None, (
            f"Non conosco «{i.persona_sconosciuta}» tra i familiari. "
            "Registralo in Famiglia oppure riscrivi l'impegno senza il nome."
        ), False

    data = i.data_relativa or risolvi_data(i.giorno, i.mese, i.anno, oggi)
    ora = _ora_valida(i.ora)
    if data is None and ora is None:
        return None, "Per quando? Mi servono giorno e ora, per esempio: «il 15 alle 18».", True
    if data is None:
        return None, "Per quale giorno?", True
    if ora is None:
        return None, "A che ora?", True

    durata = i.durata_min if i.durata_min and 5 <= i.durata_min <= 24 * 60 else DURATA_PREDEFINITA_MIN
    if destinatario:  # il pulsante premuto vale piu' di quello che l'AI ha letto nel testo
        persona = destinatario
    elif i.persona in RUOLI:
        persona = i.persona
    else:
        persona = None  # "tutti" oppure non detto: vale per tutta la famiglia
    titolo = " ".join((i.titolo or "").split())[:MAX_CARATTERI_TITOLO] or "Impegno"
    return Impegno(data, ora, durata, persona, titolo), "", False
