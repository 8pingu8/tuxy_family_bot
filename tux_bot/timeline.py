"""Timeline della famiglia: chi e' libero e chi e' occupato, fascia per fascia.

Funzioni pure (niente rete, niente database): si possono provare con i test.

Regole (decise con Lorenzo, 13 dicembre 2026):
- Tre fasce per giorno: mattino 6-14, pomeriggio 14-22, notte 22-6 (la notte del giorno D
  va dalle 22 di D alle 6 di D+1). Orari generici per ora: si cambiano qui sotto.
- Un turno occupa solo la propria fascia. La cella vuota della tabella = libero ("a casa").
- Un genitore e' occupato anche quando ha un impegno suo che tocca la fascia.
- Gli impegni dei figli e quelli "per tutti" non occupano i genitori: sono cose
  "da gestire", cioe' serve che almeno un genitore sia libero. Se nessuno lo e', c'e' un conflitto.
  Fanno eccezione quelli che "coprono" il bimbo (scuola, babysitter fissa): non serve nessuno.
- Sigla senza spiegazione (non e' nella tabella `sigle` del calendario): la fascia e' sconosciuta. Non e' ne' libera
  ne' occupata, e non genera conflitti finche' non lo sappiamo.
- Niente turni salvati = libero: si segnalano solo gli impegni, quindi partendo da zero e' tutto verde.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from .famiglia import GENITORI
from .impegni import Impegno

FASCE = ("mattino", "pomeriggio", "notte")
# (ora di inizio, ora di fine): 30 = le 6 del giorno dopo.
_ORE = {"mattino": (6, 14), "pomeriggio": (14, 22), "notte": (22, 30)}

LIBERO = "libero"
OCCUPATO = "occupato"
SCONOSCIUTO = "sconosciuto"


def fasce_della_sigla(sigla: str, sigle: dict[str, tuple[str, ...]]) -> tuple[str, ...] | None:
    """Le fasce che occupa una sigla. () = libero (riposo, ferie); None = sigla non ancora spiegata.

    `sigle` sono le sigle spiegate del calendario (dal database). I turni scritti a mano hanno
    come sigla il nome della fascia ("mattino"...).
    """
    if sigla in FASCE:
        return (sigla,)
    return sigle.get(sigla)


def e_manuale(sigla: str) -> bool:
    """I turni aggiunti a parole si salvano con il nome della fascia al posto della sigla."""
    return sigla in FASCE


def intervallo_fascia(giorno: dt.date, fascia: str) -> tuple[dt.datetime, dt.datetime]:
    inizio_ora, fine_ora = _ORE[fascia]
    base = dt.datetime.combine(giorno, dt.time(0, 0))
    return base + dt.timedelta(hours=inizio_ora), base + dt.timedelta(hours=fine_ora)


def fascia_di(momento: dt.datetime) -> tuple[dt.date, str]:
    """(giorno, fascia) a cui appartiene un momento: prima delle 6 e' la notte del giorno prima."""
    if momento.hour < 6:
        return momento.date() - dt.timedelta(days=1), "notte"
    if momento.hour < 14:
        return momento.date(), "mattino"
    return momento.date(), "pomeriggio" if momento.hour < 22 else "notte"


def fasce_toccate(impegno: Impegno) -> list[tuple[dt.date, str]]:
    """Le (giorno, fascia) che l'impegno tocca, anche attraversando la mezzanotte."""
    toccate = []
    giorno = impegno.data - dt.timedelta(days=1)  # la notte di ieri arriva fino alle 6 di oggi
    ultimo = impegno.fine.date()
    while giorno <= ultimo:
        for fascia in FASCE:
            inizio, fine = intervallo_fascia(giorno, fascia)
            if impegno.inizio < fine and impegno.fine > inizio:
                toccate.append((giorno, fascia))
        giorno += dt.timedelta(days=1)
    return toccate


@dataclass
class Fascia:
    nome: str
    genitori: dict[str, str]                       # ruolo -> LIBERO / OCCUPATO / SCONOSCIUTO
    da_gestire: list[Impegno] = field(default_factory=list)
    # Se nessun genitore e' libero: i bimbi sono "aperto" (scoperti), "proposta" (soluzione da
    # confermare) o "coperto" (routine che coprono o soluzioni confermate). Lo imposta applica_buchi().
    bimbi: str = "aperto"

    @property
    def liberi(self) -> int:
        return sum(1 for s in self.genitori.values() if s == LIBERO)

    @property
    def sconosciuti(self) -> int:
        return sum(1 for s in self.genitori.values() if s == SCONOSCIUTO)

    @property
    def conflitto(self) -> bool:
        """Qualcosa da gestire, ma di sicuro nessun genitore libero."""
        return bool(self.da_gestire) and self.liberi == 0 and self.sconosciuti == 0

    @property
    def simbolo(self) -> str:
        """Un solo simbolo per la vista compatta."""
        if self.sconosciuti and not self.liberi:     # se l'altro genitore e' libero di sicuro, almeno uno e' libero
            return "⚪"
        if self.liberi == 0:
            return {"aperto": "🔴", "proposta": "🟠", "coperto": "🔵"}[self.bimbi]
        return "🟢" if self.liberi >= 2 else "🟡"      # con un genitore ignoto e uno libero: 🟡


@dataclass
class Giorno:
    data: dt.date
    fasce: dict[str, Fascia]
    sigle: dict[str, list[str]]                    # ruolo -> sigle del giorno (in ordine)
    sconosciute: set[str] = field(default_factory=set)   # tra quelle, le sigle non ancora spiegate
    impegni: list[Impegno] = field(default_factory=list)  # quelli che INIZIANO in questo giorno

    @property
    def conflitti(self) -> list[Fascia]:
        return [f for f in self.fasce.values() if f.conflitto]


def costruisci_giorni(
    giorni: list[dt.date],
    turni: list[dict],
    impegni: list[Impegno],
    sigle_note: dict[str, tuple[str, ...]],
) -> list[Giorno]:
    """Costruisce la timeline dei giorni chiesti.

    turni: righe con `ruolo`, `data` (AAAA-MM-GG), `posizione`, `sigla`.
    impegni: tutti quelli che possono toccare quei giorni (anche il giorno prima).
    sigle_note: le sigle spiegate del calendario (sigla -> fasce che occupa).
    """
    sigle_per_giorno: dict[tuple[str, dt.date], list[tuple[int, str]]] = {}
    for t in turni:
        chiave = (t["ruolo"], dt.date.fromisoformat(t["data"]))
        sigle_per_giorno.setdefault(chiave, []).append((t["posizione"], t["sigla"]))

    # (giorno, fascia) -> genitori occupati da un impegno proprio / impegni da gestire
    occupati_da_impegni: dict[tuple[dt.date, str], set[str]] = {}
    da_gestire: dict[tuple[dt.date, str], list[Impegno]] = {}
    for imp in impegni:
        for giorno_fascia in fasce_toccate(imp):
            if imp.copre:
                continue   # scuola, babysitter fissa...: il bimbo e' gia' coperto, non serve un genitore
            if imp.persona in GENITORI:
                occupati_da_impegni.setdefault(giorno_fascia, set()).add(imp.persona)
            else:
                da_gestire.setdefault(giorno_fascia, []).append(imp)

    risultato = []
    for data in giorni:
        sigle = {}
        sconosciute: set[str] = set()
        stati: dict[str, dict[str, str]] = {f: {} for f in FASCE}
        for ruolo in GENITORI:
            elenco = [s for _, s in sorted(sigle_per_giorno.get((ruolo, data), []))]
            sigle[ruolo] = elenco
            coperte: set[str] = set()
            ci_sono_sconosciute = False
            for s in elenco:
                fasce_sigla = fasce_della_sigla(s, sigle_note)
                if fasce_sigla is None:
                    ci_sono_sconosciute = True
                    sconosciute.add(s)
                else:
                    coperte.update(fasce_sigla)
            for fascia in FASCE:
                if fascia in coperte or ruolo in occupati_da_impegni.get((data, fascia), ()):
                    stato = OCCUPATO
                elif ci_sono_sconosciute:
                    stato = SCONOSCIUTO
                else:
                    stato = LIBERO
                stati[fascia][ruolo] = stato
        risultato.append(
            Giorno(
                data=data,
                fasce={f: Fascia(f, stati[f], list(da_gestire.get((data, f), []))) for f in FASCE},
                sigle=sigle,
                sconosciute=sconosciute,
                impegni=sorted((i for i in impegni if i.data == data), key=lambda i: (i.ora, i.titolo)),
            )
        )
    return risultato
