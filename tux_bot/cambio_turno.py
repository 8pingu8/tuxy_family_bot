"""Cambio turno: un genitore lascia un suo turno (cosi' un buco dei bimbi si chiude) e ne fa un altro in un giorno
in cui l'assenza da casa non crea problemi.

Funzioni pure (niente rete, niente database): si provano con i test.

Regole (decise con Lorenzo, 14 dicembre 2026):
- Solo mattino e pomeriggio: la notte e' particolare e non si propone mai (ne' si lascia, ne' si prende).
- I giorni proposti sono solo quelli del mese del conflitto, da oggi in poi, al massimo 10 (i piu' vicini).
- Un giorno e' proposto solo se il genitore e' di sicuro libero in quella fascia e, andando al lavoro, non si crea
  un buco: l'altro genitore e' libero, oppure i bimbi sono gia' coperti (routine che coprono o soluzioni confermate).
  Se non si sa (sigla da spiegare) non si propone: a mano si puo' sempre scegliere.
"""

from __future__ import annotations

import datetime as dt
import re

from .buchi import CONFERMATA, trova_buchi
from .formato import _MESI
from .impegni import Impegno
from .timeline import FASCE, LIBERO, costruisci_giorni, fasce_della_sigla
from .viste import giorni_della_vista

FASCE_CAMBIO = ("mattino", "pomeriggio")
MAX_PROPOSTE = 10


def turno_da_lasciare(turni: list[dict], sigle: dict, ruolo: str, giorno: dt.date, fascia: str) -> str | None:
    """La sigla del turno di `ruolo` che copre `fascia` di `giorno` e che si puo' lasciare (niente notti)."""
    if fascia not in FASCE_CAMBIO:
        return None
    for t in sorted(turni, key=lambda r: r["posizione"]):
        if t["ruolo"] == ruolo and t["data"] == giorno.isoformat():
            fasce = fasce_della_sigla(t["sigla"], sigle)
            if fasce and fascia in fasce and "notte" not in fasce:
                return t["sigla"]
    return None


def _senza_turno(turni: list[dict], ruolo: str, giorno: dt.date, sigla: str) -> list[dict]:
    fatto, resto = False, []
    for t in turni:
        if not fatto and t["ruolo"] == ruolo and t["data"] == giorno.isoformat() and t["sigla"] == sigla:
            fatto = True
            continue
        resto.append(t)
    return resto


def proponi_cambi(
    turni: list[dict], impegni: list[Impegno], sigle: dict, coperture: list, bimbi: list[str],
    ruolo: str, giorno: dt.date, fascia: str, oggi: dt.date,
) -> list[tuple[dt.date, str]] | None:
    """I (giorno, fascia) dove `ruolo` potrebbe lavorare al posto del turno lasciato.

    None = lasciare quel turno non basta a chiudere il buco (o il turno non c'e'): il cambio non si propone.
    """
    sigla = turno_da_lasciare(turni, sigle, ruolo, giorno, fascia)
    if sigla is None:
        return None
    senza = _senza_turno(turni, ruolo, giorno, sigla)
    if costruisci_giorni([giorno], senza, impegni, sigle)[0].fasce[fascia].liberi < 1:
        return None
    date_mese = giorni_della_vista("m", giorno.replace(day=1))
    trovati = []
    for g in costruisci_giorni(date_mese, senza, impegni, sigle):
        if g.data < oggi:
            continue
        for f in FASCE_CAMBIO:
            if (g.data, f) == (giorno, fascia) or g.fasce[f].genitori[ruolo] != LIBERO:
                continue
            con = senza + [{"ruolo": ruolo, "data": g.data.isoformat(), "posizione": 999, "sigla": f}]
            g2 = costruisci_giorni([g.data], con, impegni, sigle)[0]
            fa = g2.fasce[f]
            if fa.liberi >= 1:
                sicuro = True
            elif fa.sconosciuti:
                sicuro = False
            else:
                sicuro = all(b.stato == CONFERMATA for b in trova_buchi([g2], impegni, bimbi, g.data, coperture)
                             if b.fascia == f)
            if sicuro:
                trovati.append((g.data, f))
    vicini = sorted(trovati, key=lambda x: (abs((x[0] - giorno).days), x[0], FASCE.index(x[1])))[:MAX_PROPOSTE]
    return sorted(vicini, key=lambda x: (x[0], FASCE.index(x[1])))


def opzioni_sigla(sigla_vecchia: str, fascia_nuova: str, sigle: dict) -> list[str]:
    """Le sigle possibili per il turno nuovo: la stessa se copre solo quella fascia, altrimenti quelle spiegate che
    occupano solo quella fascia; se non ce n'e' nessuna, il turno si scrive col nome della fascia («mattino»)."""
    if fasce_della_sigla(sigla_vecchia, sigle) == (fascia_nuova,):
        return [sigla_vecchia]
    return sorted(s for s, f in sigle.items() if tuple(f) == (fascia_nuova,)) or [fascia_nuova]


_MESI_MINUSCOLI = {nome.lower(): n for n, nome in enumerate(_MESI) if nome}


def interpreta_giorno_fascia(testo: str, mese: dt.date, oggi: dt.date) -> tuple[dt.date, str] | str:
    """«22 mattino», «5 gennaio pomeriggio», «22/12 sera»: (giorno, fascia) oppure la frase d'errore da mostrare.

    Senza il mese si intende il mese del conflitto. La notte non si accetta. I giorni passati nemmeno.
    """
    t = " ".join(testo.lower().split())
    if "nott" in t:
        return "La notte non la gestisco con i cambi turno. Scrivi mattino o pomeriggio."
    if "mattin" in t:
        fascia = "mattino"
    elif "pomerigg" in t or "sera" in t:
        fascia = "pomeriggio"
    else:
        return "Non ho capito la fascia: scrivi mattino o pomeriggio, per esempio «22 mattino»."
    mese_scritto = None
    m = re.search(r"\b(\d{1,2})\s*[/.]\s*(\d{1,2})\b", t)
    if m:
        giorno, mese_scritto = int(m.group(1)), int(m.group(2))
    else:
        m = re.search(r"\b(\d{1,2})\b", t)
        if not m:
            return "Non ho capito il giorno: scrivilo con il numero, per esempio «22 mattino»."
        giorno = int(m.group(1))
        for nome, n in _MESI_MINUSCOLI.items():
            if re.search(rf"\b{nome}\b", t):
                mese_scritto = n
    anno, mese_n = mese.year, mese.month
    if mese_scritto is not None:
        if not 1 <= mese_scritto <= 12:
            return "Quel mese non esiste."
        mese_n = mese_scritto
        if dt.date(anno, mese_n, 1) < oggi.replace(day=1):
            anno += 1
    try:
        data = dt.date(anno, mese_n, giorno)
    except ValueError:
        return "Quel giorno non esiste in quel mese."
    if data < oggi:
        return "Quel giorno è già passato."
    return data, fascia
