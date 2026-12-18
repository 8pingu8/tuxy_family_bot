"""Modifiche scritte a parole: cosa ha capito l'AI e come diventa un piano da confermare.

Claude si limita a ESTRARRE le operazioni ("togli il turno di mamma del 23", "aggiungi
dentista il 15 alle 18"). Il codice le completa con le regole di sempre (date, durate),
controlla che quello che si vuole togliere esista davvero e prepara il PIANO: l'elenco di
passi che l'utente vede nel riepilogo e conferma. Funzioni pure: niente rete, niente database.

Un passo del piano e' un dizionario semplice (si salva come JSON finche' non si conferma):
  {"t": "aggiungi_impegno", "data", "ora", "durata", "persona", "titolo", "copre", "testo"}
  {"t": "togli_impegno",    "id", "testo"}
  {"t": "aggiungi_turno",   "ruolo", "nome", "data", "fasce", "testo"}
  {"t": "togli_turno",      "ruolo", "data", "sigle", "testo"}
  {"t": "aggiungi_routine", "persona", "giorni", "ora", "durata", "titolo", "copre", "testo"}
  {"t": "togli_routine",    "id", "testo"}
  {"t": "pausa_routine",    "routine_id", "dal", "al", "testo"}
  {"t": "aggiungi_copertura", "figlio", "data", "fascia", "dal", "al", "soluzione", "nota", "testo"}
  {"t": "togli_copertura",  "id", "testo"}
"testo" e' la riga mostrata nel riepilogo.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass, field
from typing import Callable

from .buchi import TUTTI, Copertura
from .famiglia import GENITORI, Persona
from .formato import (
    data_breve, descrizione_copertura, descrizione_impegno, descrizione_pausa, descrizione_routine, descrizione_turno,
)
from .impegni import (
    DURATA_PREDEFINITA_MIN, Impegno, Interpretazione, _ora_valida, costruisci_impegno, risolvi_data,
)
from .modelli import UsoToken
from .routine import Routine
from .timeline import FASCE, fasce_della_sigla, fascia_di, intervallo_fascia

MAX_OPERAZIONI = 12
TIPI = (
    "aggiungi_impegno", "togli_impegno", "aggiungi_turno", "togli_turno",
    "aggiungi_routine", "togli_routine", "pausa_routine", "aggiungi_copertura", "togli_copertura",
)
BIMBI = ("figlio1", "figlio2")

AIUTO_ESEMPI = (
    "Scrivi per esempio: «dentista il 15 alle 18», «togli il dentista del 15» "
    "«togli il turno di mamma del 23 e aggiungi un turno di mamma il 21 mattina», "
    "«calcio ogni martedì alle 16», «niente scuola dal 23 dicembre al 6 gennaio» "
    "oppure «mercoledì pomeriggio vengono i nonni»."
)


@dataclass
class Operazione:
    """Una operazione come l'ha capita l'AI, ancora da completare."""

    tipo: str
    giorno: int | None = None
    mese: int | None = None
    anno: int | None = None
    data_relativa: dt.date | None = None
    ora: str | None = None
    durata_min: int | None = None
    persona: str | None = None            # un ruolo, oppure "tutti"
    persona_sconosciuta: str = ""
    titolo: str = ""
    impegno_ids: list[int] = field(default_factory=list)   # per togli_impegno
    fasce: list[str] = field(default_factory=list)         # per i turni
    giorni_settimana: list[int] = field(default_factory=list)   # per le routine: 0 = lunedi'
    copre: bool | None = None                              # per le routine: None = non detto
    routine_ids: list[int] = field(default_factory=list)   # per togli_routine e pausa_routine
    fine_giorno: int | None = None                         # per le pause: ultimo giorno
    fine_mese: int | None = None
    fine_anno: int | None = None
    copertura_ids: list[int] = field(default_factory=list)  # per togli_copertura

    def come_interpretazione(self) -> Interpretazione:
        return Interpretazione(
            esito="impegno", giorno=self.giorno, mese=self.mese, anno=self.anno,
            data_relativa=self.data_relativa, ora=self.ora, durata_min=self.durata_min,
            persona=self.persona, persona_sconosciuta=self.persona_sconosciuta, titolo=self.titolo,
        )


@dataclass
class LetturaOperazioni:
    operazioni: list[Operazione] = field(default_factory=list)
    uso: UsoToken | None = None


@dataclass
class EsitoPiano:
    passi: list[dict] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)   # cose non trovate o ambigue, saltate
    messaggio: str = ""                                # domanda o spiegazione, se non c'e' un piano
    aspetta: bool = False                              # la prossima frase e' la risposta alla domanda


def _data(op: Operazione, oggi: dt.date) -> dt.date | None:
    return op.data_relativa or risolvi_data(op.giorno, op.mese, op.anno, oggi)


def _etichetta(op: Operazione) -> str:
    return f"«{op.titolo}»" if op.titolo else "un'operazione"


def _domanda(testo: str, soggetto: str, molte: bool) -> EsitoPiano:
    """Una domanda; se nel messaggio c'erano piu' cose, dice a quale si riferisce."""
    if molte and soggetto:
        return EsitoPiano(messaggio=f"Per {soggetto}: {testo[0].lower()}{testo[1:]}", aspetta=True)
    return EsitoPiano(messaggio=testo, aspetta=True)


def _testo_routine(r: Routine, famiglia: dict[str, Persona]) -> str:
    return descrizione_routine(r.persona, r.giorni, r.ora, r.durata_min, r.titolo, r.copre, famiglia)


def _descrizione_breve(imp: Impegno, famiglia: dict[str, Persona], oggi: dt.date) -> str:
    return descrizione_impegno(imp, famiglia, oggi)


def _testo_copertura(c: Copertura, famiglia: dict[str, Persona], oggi: dt.date) -> str:
    return descrizione_copertura(c.figlio, c.data, c.dal, c.al, c.soluzione, c.nota, famiglia, oggi)


def _nome_soluzione(titolo: str, soluzioni: list[str]) -> tuple[str, str]:
    """(soluzione, nota): il nome dell'elenco se riconosciuto («i nonni» -> Nonni), altrimenti «Altra» con una nota."""
    chiaro = " ".join(titolo.split())
    minuscolo = chiaro.casefold()
    for nome in soluzioni:
        n = nome.casefold()
        if n == minuscolo or (len(n) >= 4 and n in minuscolo) or (len(minuscolo) >= 4 and minuscolo in n):
            return nome, ""
    return "Altra", chiaro[:60]


def _pezzi_per_fascia(dal: dt.datetime, al: dt.datetime) -> list[tuple[dt.date, str, dt.datetime, dt.datetime]]:
    """Spezza un intervallo nelle fasce che attraversa: (giorno della fascia, fascia, dal, al)."""
    pezzi = []
    while dal < al:
        giorno, fascia = fascia_di(dal)
        fine = min(al, intervallo_fascia(giorno, fascia)[1])
        pezzi.append((giorno, fascia, dal, fine))
        dal = fine
    return pezzi


def _passi_copertura(op: Operazione, oggi: dt.date, famiglia: dict[str, Persona], soluzioni: list[str], molte: bool):
    """I passi per una soluzione scritta a parole, oppure un EsitoPiano con la domanda/l'avviso."""
    soggetto = f"la soluzione {_etichetta(op)}" if op.titolo else "una soluzione"
    if not op.titolo.strip():
        return _domanda("Chi o cosa copre? (Per esempio: i nonni, la babysitter.)", "una soluzione", molte)
    giorno = _data(op, oggi)
    if giorno is None:
        return _domanda("Per quale giorno?", soggetto, molte)
    if giorno < oggi:
        return EsitoPiano(avvisi=[f"{_etichetta(op).capitalize()}: {data_breve(giorno, oggi)} è già passato, non lo tocco."])
    ora = _ora_valida(op.ora)
    if ora is not None:
        dal = dt.datetime.combine(giorno, dt.time(int(ora[:2]), int(ora[3:])))
        if op.durata_min and 5 <= op.durata_min <= 24 * 60:
            al = dal + dt.timedelta(minutes=op.durata_min)
        else:
            g, f = fascia_di(dal)
            al = intervallo_fascia(g, f)[1]
        intervalli = _pezzi_per_fascia(dal, al)
    else:
        fasce = [f for f in dict.fromkeys(op.fasce) if f in FASCE]
        if not fasce:
            return _domanda("In quale fascia: mattino, pomeriggio, notte? Oppure un orario, per esempio 16-18.",
                            soggetto, molte)
        intervalli = [(giorno, f, *intervallo_fascia(giorno, f)) for f in fasce]
    figlio = op.persona if op.persona in BIMBI else TUTTI
    soluzione, nota = _nome_soluzione(op.titolo, soluzioni)
    return [{
        "t": "aggiungi_copertura", "figlio": figlio, "data": g.isoformat(), "fascia": f,
        "dal": a.isoformat(timespec="minutes"), "al": b.isoformat(timespec="minutes"),
        "soluzione": soluzione, "nota": nota,
        "testo": descrizione_copertura(figlio, g, a, b, soluzione, nota, famiglia, oggi),
    } for g, f, a, b in intervalli]


def prepara(
    operazioni: list[Operazione],
    oggi: dt.date,
    destinatario: str | None,
    famiglia: dict[str, Persona],
    impegni_noti: dict[int, Impegno],
    sigle_del_giorno: Callable[[str, dt.date], list[str]],
    sigle_note: dict[str, tuple[str, ...]],
    routine_note: dict[int, Routine] | None = None,
    coperture_note: dict[int, Copertura] | None = None,
    soluzioni: list[str] | None = None,
) -> EsitoPiano:
    """Dalle operazioni capite dall'AI al piano da mostrare e confermare.

    impegni_noti: gli impegni che si possono togliere (id -> impegno).
    sigle_del_giorno(ruolo, data): le sigle gia' salvate per quel genitore in quel giorno.
    sigle_note: le sigle spiegate del calendario (servono a capire in che fascia cade un turno).
    routine_note: le routine esistenti (id -> routine), per toglierle o metterle in pausa.
    coperture_note: le coperture esistenti (id -> copertura), per toglierle.
    soluzioni: i nomi delle soluzioni del calendario (Nonni, Babysitter...), per riconoscere cosa e' stato scritto.
    """
    routine_note = routine_note or {}
    coperture_note = coperture_note or {}
    soluzioni = soluzioni or []
    if not operazioni:
        return EsitoPiano(messaggio="Non ho capito cosa vuoi cambiare. " + AIUTO_ESEMPI)
    if len(operazioni) > MAX_OPERAZIONI:
        return EsitoPiano(messaggio=f"Troppe cose in un messaggio (massimo {MAX_OPERAZIONI}): dividile in due.")

    molte = len(operazioni) > 1
    esito = EsitoPiano()
    togliendo: set[int] = set()
    togliendo_routine: set[int] = set()
    togliendo_coperture: set[int] = set()

    for op in operazioni:
        if op.tipo == "aggiungi_impegno":
            impegno, messaggio, aspetta = costruisci_impegno(op.come_interpretazione(), oggi, destinatario)
            if impegno is None:
                if aspetta:
                    return _domanda(messaggio, _etichetta(op) if op.titolo else "", molte)
                return EsitoPiano(messaggio=messaggio)
            if op.copre and impegno.persona in BIMBI:       # solo per i bimbi: «dorme dall'amico»
                impegno = dataclasses.replace(impegno, copre=True)
            esito.passi.append({
                "t": "aggiungi_impegno", "data": impegno.data.isoformat(), "ora": impegno.ora,
                "durata": impegno.durata_min, "persona": impegno.persona, "titolo": impegno.titolo,
                "copre": impegno.copre,
                "testo": descrizione_impegno(impegno, famiglia, oggi),
            })

        elif op.tipo == "togli_impegno":
            candidati = [i for i in dict.fromkeys(op.impegno_ids) if i in impegni_noti]
            if not candidati:
                esito.avvisi.append(f"Non trovo l'impegno {_etichetta(op)} da togliere: non lo tocco.")
            elif len(candidati) > 1:
                elenco = "; ".join(_descrizione_breve(impegni_noti[i], famiglia, oggi) for i in candidati[:4])
                esito.avvisi.append(
                    f"{_etichetta(op).capitalize()}: ne trovo più d'uno ({elenco}). Non lo tocco: "
                    "riscrivilo indicando giorno e ora."
                )
            elif candidati[0] not in togliendo:
                togliendo.add(candidati[0])
                esito.passi.append({
                    "t": "togli_impegno", "id": candidati[0],
                    "testo": _descrizione_breve(impegni_noti[candidati[0]], famiglia, oggi),
                })

        elif op.tipo == "aggiungi_routine":
            bimbo = op.persona if op.persona in BIMBI else (destinatario if destinatario in BIMBI else None)
            if bimbo is None:
                if op.persona in GENITORI or op.persona_sconosciuta:
                    return EsitoPiano(messaggio="Le routine sono dei bimbi. Scrivi di quale bimbo parli.")
                a, b = (famiglia[r].etichetta for r in BIMBI)
                return _domanda(f"Di quale bimbo è la routine, {a} o {b}?", _etichetta(op) if op.titolo else "una routine", molte)
            soggetto = f"la routine {_etichetta(op)}" if op.titolo else "una routine"
            giorni = tuple(sorted(set(g for g in op.giorni_settimana if 0 <= g <= 6)))
            if not giorni:
                return _domanda("In quali giorni della settimana? (Per esempio: ogni martedì.)", soggetto, molte)
            ora = _ora_valida(op.ora)
            if ora is None:
                return _domanda("A che ora comincia?", soggetto, molte)
            if op.copre is None:
                return _domanda(
                    "In quelle ore il bimbo è già con qualcuno di responsabile (scuola, babysitter, nonni) "
                    "oppure serve un genitore (calcio, visite)?", soggetto, molte,
                )
            durata = op.durata_min if op.durata_min and 5 <= op.durata_min <= 24 * 60 else DURATA_PREDEFINITA_MIN
            titolo = " ".join(op.titolo.split())[:80] or "Routine"
            esito.passi.append({
                "t": "aggiungi_routine", "persona": bimbo, "giorni": list(giorni), "ora": ora,
                "durata": durata, "titolo": titolo, "copre": bool(op.copre),
                "testo": descrizione_routine(bimbo, giorni, ora, durata, titolo, bool(op.copre), famiglia),
            })

        elif op.tipo == "togli_routine":
            candidati = [i for i in dict.fromkeys(op.routine_ids) if i in routine_note]
            if not candidati:
                esito.avvisi.append(f"Non trovo la routine {_etichetta(op)} da togliere: non la tocco.")
            elif len(candidati) > 1:
                elenco = "; ".join(_testo_routine(routine_note[i], famiglia) for i in candidati[:4])
                esito.avvisi.append(
                    f"{_etichetta(op).capitalize()}: ne trovo più d'una ({elenco}). Non la tocco: "
                    "riscrivila indicando di quale bimbo si tratta."
                )
            elif candidati[0] not in togliendo_routine:
                togliendo_routine.add(candidati[0])
                esito.passi.append({
                    "t": "togli_routine", "id": candidati[0], "testo": _testo_routine(routine_note[candidati[0]], famiglia),
                })

        elif op.tipo == "pausa_routine":
            candidati = [i for i in dict.fromkeys(op.routine_ids) if i in routine_note]
            if not candidati:
                esito.avvisi.append(f"Non trovo la routine {_etichetta(op)} da sospendere: non la tocco.")
                continue
            inizio = _data(op, oggi)
            if inizio is None:
                return _domanda("Da quale giorno?", f"la pausa di {_etichetta(op)}", molte)
            fine = inizio
            if op.fine_giorno is not None:
                fine = risolvi_data(op.fine_giorno, op.fine_mese, op.fine_anno, inizio)
                if fine is None or fine < inizio:
                    return EsitoPiano(messaggio=(
                        "Non ho capito fino a quando. Scrivi per esempio: «niente scuola dal 23 dicembre al 6 gennaio»."
                    ))
            for rid in candidati:
                r = routine_note[rid]
                esito.passi.append({
                    "t": "pausa_routine", "routine_id": rid, "dal": inizio.isoformat(), "al": fine.isoformat(),
                    "testo": descrizione_pausa(r.persona, r.titolo, inizio, fine, famiglia, oggi),
                })

        elif op.tipo == "aggiungi_copertura":
            risultato = _passi_copertura(op, oggi, famiglia, soluzioni, molte)
            if isinstance(risultato, EsitoPiano):      # una domanda (si ferma) oppure un avviso (si salta)
                if risultato.aspetta:
                    return risultato
                esito.avvisi += risultato.avvisi
            else:
                esito.passi += risultato

        elif op.tipo == "togli_copertura":
            candidati = [i for i in dict.fromkeys(op.copertura_ids) if i in coperture_note]
            if not candidati:
                esito.avvisi.append(f"Non trovo la soluzione {_etichetta(op)} da togliere: non la tocco.")
            elif len(candidati) > 1:
                elenco = "; ".join(_testo_copertura(coperture_note[i], famiglia, oggi) for i in candidati[:4])
                esito.avvisi.append(
                    f"{_etichetta(op).capitalize()}: ne trovo più d'una ({elenco}). Non la tocco: "
                    "riscrivila indicando giorno e fascia."
                )
            elif candidati[0] not in togliendo_coperture:
                togliendo_coperture.add(candidati[0])
                esito.passi.append({
                    "t": "togli_copertura", "id": candidati[0],
                    "testo": _testo_copertura(coperture_note[candidati[0]], famiglia, oggi),
                })

        else:  # aggiungi_turno / togli_turno
            ruolo = op.persona if op.persona in GENITORI or op.persona in famiglia else None
            if ruolo is None and destinatario in GENITORI:
                ruolo = destinatario
            if ruolo is None:
                if op.persona_sconosciuta:
                    return EsitoPiano(messaggio=(
                        f"Non conosco «{op.persona_sconosciuta}» tra i familiari. "
                        "Registralo in Famiglia oppure riscrivi indicando mamma o papà."
                    ))
                return _domanda("Di chi è il turno, mamma o papà?", "un turno", molte)
            if ruolo not in GENITORI:
                return EsitoPiano(messaggio="I turni di lavoro sono solo di mamma e papà.")
            giorno = _data(op, oggi)
            soggetto = f"il turno di {famiglia[ruolo].etichetta}"
            if giorno is None:
                return _domanda("Per quale giorno?", soggetto, molte)
            fasce = [f for f in dict.fromkeys(op.fasce) if f in FASCE]

            if op.tipo == "aggiungi_turno":
                if not fasce:
                    return _domanda(
                        "Per quale fascia: mattino, pomeriggio o notte? (Anche più di una.)",
                        f"il turno di {famiglia[ruolo].etichetta} del {data_breve(giorno, oggi)}", molte,
                    )
                esito.passi.append({
                    "t": "aggiungi_turno", "ruolo": ruolo, "nome": famiglia[ruolo].etichetta,
                    "data": giorno.isoformat(), "fasce": fasce,
                    "testo": descrizione_turno(ruolo, giorno, fasce, famiglia, oggi),
                })
            else:
                presenti = sigle_del_giorno(ruolo, giorno)
                da_togliere = [
                    s for s in presenti
                    if not fasce or set(fasce_della_sigla(s, sigle_note) or ()) & set(fasce)
                ]
                if not da_togliere:
                    esito.avvisi.append(
                        f"Non ho turni di {famiglia[ruolo].etichetta} del {data_breve(giorno, oggi)}"
                        + (f" in {', '.join(fasce)}" if fasce else "") + " da togliere."
                    )
                else:
                    esito.passi.append({
                        "t": "togli_turno", "ruolo": ruolo, "data": giorno.isoformat(), "sigle": da_togliere,
                        "testo": descrizione_turno(ruolo, giorno, da_togliere, famiglia, oggi),
                    })

    if not esito.passi:
        esito.messaggio = "Non c'è niente da cambiare.\n" + "\n".join(f"❔ {a}" for a in esito.avvisi)
    return esito


def righe_riepilogo(passi: list[dict]) -> list[str]:
    segno = {"aggiungi_impegno": "➕ Impegno · ", "togli_impegno": "➖ Impegno · ",
             "aggiungi_turno": "➕ ", "togli_turno": "➖ ",
             "aggiungi_routine": "➕ 🔁 Routine · ", "togli_routine": "➖ 🔁 Routine · ",
             "pausa_routine": "⏸ Pausa · ",
             "aggiungi_copertura": "➕ 🛟 Soluzione · ", "togli_copertura": "➖ 🛟 Soluzione · "}
    return [segno[p["t"]] + p["testo"] for p in passi]


def messaggio_riepilogo(passi: list[dict], avvisi: list[str]) -> str:
    parti = ["Ecco cosa farei:", "\n".join(righe_riepilogo(passi))]
    if avvisi:
        parti.append("\n".join(f"❔ {a}" for a in avvisi))
    parti.append("Se è giusto, premi Conferma.")
    return "\n\n".join(parti)


def messaggio_fatto(passi: list[dict], saltati: list[int]) -> str:
    """Il riepilogo dopo la conferma. `saltati`: posizioni dei passi non piu' applicabili (gia' fatti)."""
    righe = [("✅ " if n not in saltati else "↩️ già a posto: ") + r
             for n, r in enumerate(righe_riepilogo(passi))]
    return "Fatto:\n" + "\n".join(righe)


def testo_conferma_modifiche(passi: list[dict], saltati: list[int]) -> str:
    """Il messaggio breve che arriva in fondo alla chat dopo la conferma."""
    fatte = len(passi) - len(saltati)
    testo = "✅ Fatto: " + ("1 modifica salvata" if fatte == 1 else f"{fatte} modifiche salvate") + "."
    if saltati:
        testo += (
            f" {len(saltati)} " + ("era già a posto." if len(saltati) == 1 else "erano già a posto.")
        )
    return testo
