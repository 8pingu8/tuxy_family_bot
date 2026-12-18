"""I "buchi": ore in cui un bimbo resterebbe senza nessuno, e le coperture che li chiudono.

Regola (decisa con Lorenzo, 13 dicembre 2026): il bimbo non puo' stare solo. In ogni ora serve
un genitore libero oppure qualcuno di responsabile (una routine o un impegno che "copre":
scuola, babysitter fissa, nonni). Di default il bimbo e' "a casa" e serve un adulto.

- I genitori si valutano a fasce (mattino, pomeriggio, notte): se in una fascia c'e' almeno un
  genitore libero (o non si sa, per una sigla non ancora spiegata) non ci sono buchi in quella fascia.
- Il bimbo si valuta alle ore vere: scuola 8-16 con entrambi i genitori occupati al mattino e al
  pomeriggio lascia due buchi, 6-8 e 16-fine fascia.
- Una COPERTURA e' la soluzione scelta per un buco (babysitter, nonni, cambio turno...): ha uno stato,
  "proposta" (da confermare con la persona) oppure "confermata". Il buco coperto resta nell'elenco,
  con la sua soluzione; senza copertura e' "aperto".
- Si guarda solo da oggi in poi. La notte del giorno D appartiene al giorno D (finisce alle 6 di D+1).

Funzioni pure (niente rete, niente database).
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

from .impegni import Impegno
from .timeline import FASCE, Giorno, intervallo_fascia

APERTO, PROPOSTA, CONFERMATA = "aperto", "proposta", "confermata"
TUTTI = "tutti"   # copertura per tutti i bimbi: il caso normale («i nonni ci sono per entrambi»)

# Le soluzioni con cui parte ogni calendario (poi si possono aggiungere: «Altra…» con una nota).
SOLUZIONI_INIZIALI = ("Babysitter", "Amica", "Nonni", "Può stare solo")


@dataclass(frozen=True)
class Copertura:
    id: int
    figlio: str                  # figlio1, figlio2 oppure "tutti" (di norma: la soluzione vale per tutti i bimbi)
    data: dt.date                # il giorno della fascia (la notte di D e' di D)
    fascia: str
    dal: dt.datetime
    al: dt.datetime
    soluzione: str
    nota: str
    stato: str                   # PROPOSTA o CONFERMATA


@dataclass(frozen=True)
class Buco:
    figlio: str                  # ruolo: figlio1 o figlio2
    giorno: dt.date              # il giorno della fascia (la notte di D e' di D)
    fascia: str
    dal: dt.datetime
    al: dt.datetime
    motivi: tuple[str, ...] = () # titoli degli impegni (che non coprono) dentro il buco, es. "Calcio"
    stato: str = APERTO
    copertura_id: int | None = None
    soluzione: str = ""
    nota: str = ""


def _togli(intervallo: tuple[dt.datetime, dt.datetime], coperti: list[tuple[dt.datetime, dt.datetime]]):
    """Cio' che resta di un intervallo togliendo gli intervalli coperti."""
    resto = [intervallo]
    for c_inizio, c_fine in sorted(coperti):
        nuovo = []
        for inizio, fine in resto:
            if c_fine <= inizio or c_inizio >= fine:
                nuovo.append((inizio, fine))
                continue
            if c_inizio > inizio:
                nuovo.append((inizio, c_inizio))
            if c_fine < fine:
                nuovo.append((c_fine, fine))
        resto = nuovo
    return resto


def trova_buchi(
    giorni: list[Giorno], impegni: list[Impegno], bimbi: list[str], oggi: dt.date,
    coperture: list[Copertura] | tuple = (),
) -> list[Buco]:
    """I buchi dei `bimbi` nei `giorni` (solo da `oggi` in poi), in ordine di tempo.

    Le `coperture` chiudono (in tutto o in parte) i buchi: la parte coperta resta, con stato e soluzione.
    """
    buchi = []
    for g in giorni:
        if g.data < oggi:
            continue
        for fascia in FASCE:
            f = g.fasce[fascia]
            if f.liberi or f.sconosciuti:
                continue                       # c'e' un genitore libero (o non si sa): nessun buco
            inizio, fine = intervallo_fascia(g.data, fascia)
            for bimbo in bimbi:
                coperti = [
                    (max(i.inizio, inizio), min(i.fine, fine))
                    for i in impegni if i.copre and i.persona == bimbo and i.inizio < fine and i.fine > inizio
                ]
                for dal, al in _togli((inizio, fine), coperti):
                    proprie = sorted(
                        (c for c in coperture
                         if c.figlio in (bimbo, TUTTI) and c.data == g.data and c.fascia == fascia),
                        key=lambda c: (c.dal, c.id),
                    )
                    aperti = [(dal, al)]
                    for c in proprie:
                        ancora = []
                        for a_dal, a_al in aperti:
                            s, e = max(a_dal, c.dal), min(a_al, c.al)
                            if s >= e:
                                ancora.append((a_dal, a_al))
                                continue
                            buchi.append(Buco(bimbo, g.data, fascia, s, e, (), c.stato, c.id, c.soluzione, c.nota))
                            if a_dal < s:
                                ancora.append((a_dal, s))
                            if e < a_al:
                                ancora.append((e, a_al))
                        aperti = ancora
                    for a_dal, a_al in aperti:
                        motivi = tuple(dict.fromkeys(
                            i.titolo for i in impegni
                            if not i.copre and i.persona in (bimbo, None) and i.inizio < a_al and i.fine > a_dal
                        ))
                        buchi.append(Buco(bimbo, g.data, fascia, a_dal, a_al, motivi))
    return sorted(buchi, key=lambda b: (b.dal, b.figlio, b.stato))


def applica_buchi(giorni: list[Giorno], buchi: list[Buco], bimbi: list[str], oggi: dt.date) -> None:
    """Imposta su ogni fascia senza genitori liberi lo stato dei bimbi (aperto, proposta o coperto)."""
    if not bimbi:
        return                                 # senza bimbi da controllare resta «nessun genitore libero»
    per_fascia: dict[tuple[dt.date, str], set[str]] = {}
    for b in buchi:
        per_fascia.setdefault((b.giorno, b.fascia), set()).add(b.stato)
    for g in giorni:
        if g.data < oggi:
            continue
        for nome, f in g.fasce.items():
            if f.liberi or f.sconosciuti:
                continue
            stati = per_fascia.get((g.data, nome), set())
            f.bimbi = "aperto" if APERTO in stati else "proposta" if PROPOSTA in stati else "coperto"


_ORARIO = re.compile(r"^\s*(\d{1,2})(?:[:.](\d{2}))?\s*(?:-|–|—|alle|a)\s*(\d{1,2})(?:[:.](\d{2}))?\s*$", re.IGNORECASE)


def interpreta_orario(testo: str, giorno: dt.date, fascia: str) -> tuple[dt.datetime, dt.datetime] | None:
    """«16-18» o «16:30-18» dentro la fascia del giorno (la notte attraversa la mezzanotte).

    Restituisce (dal, al) oppure None se non e' un orario o non sta dentro la fascia.
    """
    m = _ORARIO.match(testo or "")
    if not m:
        return None
    h1, m1, h2, m2 = int(m.group(1)), int(m.group(2) or 0), int(m.group(3)), int(m.group(4) or 0)
    if h1 > 23 or h2 > 24 or m1 > 59 or m2 > 59 or (h2 == 24 and m2):
        return None
    inizio_fascia, fine_fascia = intervallo_fascia(giorno, fascia)
    durata = (h2 * 60 + m2 - (h1 * 60 + m1)) % (24 * 60)
    if durata == 0:
        return None
    for base in (giorno, giorno + dt.timedelta(days=1)):
        dal = dt.datetime.combine(base, dt.time(h1, m1))
        al = dal + dt.timedelta(minutes=durata)
        if inizio_fascia <= dal and al <= fine_fascia:
            return dal, al
    return None
