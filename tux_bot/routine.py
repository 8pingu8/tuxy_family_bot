"""Routine settimanali dei bimbi (scuola, calcio, babysitter fissa...) e loro pause.

Una routine e' una riga sola ("calcio ogni martedi' alle 16"): non si salva mese per mese.
Il codice la "espande" giorno per giorno in impegni virtuali quando servono (viste, controlli).
Una pausa spegne la routine in un periodo: un'eccezione e' una pausa di un solo giorno,
le vacanze sono una pausa piu' lunga. Funzioni pure: niente rete, niente database.

`copre`: in quelle ore il bimbo e' gia' con qualcuno di responsabile (scuola, babysitter,
nonni). Se e' falso (calcio, visita) serve un genitore libero.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from .impegni import Impegno

SIGLE_GIORNI = ("lun", "mar", "mer", "gio", "ven", "sab", "dom")   # 0 = lunedi'
NOMI_GIORNI = ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica")


@dataclass(frozen=True)
class Routine:
    id: int
    persona: str                 # figlio1 o figlio2
    giorni: tuple[int, ...]      # 0 = lunedi' ... 6 = domenica
    ora: str                     # HH:MM
    durata_min: int
    titolo: str
    copre: bool


@dataclass(frozen=True)
class Pausa:
    id: int
    routine_id: int
    dal: dt.date
    al: dt.date                  # compreso


def giorni_da_testo(valori) -> tuple[int, ...]:
    """["lun", "Mercoledì"] -> (0, 2). Ignora tutto cio' che non e' un giorno; niente doppioni."""
    trovati = set()
    for v in valori or []:
        sigla = str(v).strip().lower()[:3]
        if sigla in SIGLE_GIORNI:
            trovati.add(SIGLE_GIORNI.index(sigla))
    return tuple(sorted(trovati))


def in_pausa(pause: list[Pausa], routine_id: int, giorno: dt.date) -> bool:
    return any(p.routine_id == routine_id and p.dal <= giorno <= p.al for p in pause)


def espandi(routine: list[Routine], pause: list[Pausa], da: dt.date, a: dt.date) -> list[Impegno]:
    """Gli impegni virtuali delle routine dal giorno `da` al giorno `a` compresi."""
    risultato = []
    giorno = da
    while giorno <= a:
        for r in routine:
            if giorno.weekday() in r.giorni and not in_pausa(pause, r.id, giorno):
                risultato.append(Impegno(
                    data=giorno, ora=r.ora, durata_min=r.durata_min, persona=r.persona,
                    titolo=r.titolo, copre=r.copre, da_routine=True,
                ))
        giorno += dt.timedelta(days=1)
    return risultato
