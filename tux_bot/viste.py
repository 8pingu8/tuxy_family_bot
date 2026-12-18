"""Testi delle viste Giorno, Settimana e Mese (la timeline della famiglia).

Funzioni pure (niente rete, niente database): si possono provare con i test.
"""

from __future__ import annotations

import datetime as dt

from .famiglia import GENITORI, Persona
from .buchi import APERTO, CONFERMATA, PROPOSTA, Buco
from .formato import _GIORNI, _MESI, data_breve
from .impegni import Impegno
from .timeline import FASCE, LIBERO, OCCUPATO, Giorno, e_manuale

LIMITE_TELEGRAM = 4096
_ICONE = {"mattino": "☀️", "pomeriggio": "🌆", "notte": "🌙"}
_NOMI = {"mattino": "Mattino", "pomeriggio": "Pomeriggio", "notte": "Notte"}
_STATO = {LIBERO: "🟢", OCCUPATO: "🔴"}  # tutto il resto: ⚪

LEGENDA = (
    "🟢 liberi entrambi · 🟡 libero uno solo · ⚪ non so\n"
    "Nessun genitore libero: 🔵 bimbi coperti · 🟠 soluzione da confermare · 🔴 bimbi scoperti"
)

VISTE = ("g", "s", "m")  # giorno, settimana, mese


def icona_fascia(fascia: str) -> str:
    return _ICONE[fascia]


def nome_fascia(fascia: str) -> str:
    return _NOMI[fascia]


def descrizione_fasce(fasce: tuple[str, ...]) -> str:
    """Es. "☀️ mattino + 🌆 pomeriggio"; nessuna fascia = "🏠 libero"."""
    if not fasce:
        return "🏠 libero"
    return " + ".join(f"{_ICONE[f]} {f}" for f in FASCE if f in fasce)


# ---------- date ----------

def lunedi(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=d.weekday())


def giorni_della_vista(vista: str, ancora: dt.date) -> list[dt.date]:
    if vista == "g":
        return [ancora]
    if vista == "s":
        primo = lunedi(ancora)
        return [primo + dt.timedelta(days=i) for i in range(7)]
    primo = ancora.replace(day=1)
    n = (primo.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - primo
    return [primo + dt.timedelta(days=i) for i in range(n.days)]


def sposta(vista: str, ancora: dt.date, passo: int) -> dt.date:
    """Un passo avanti (+1) o indietro (-1) nella vista."""
    if vista == "g":
        return ancora + dt.timedelta(days=passo)
    if vista == "s":
        return ancora + dt.timedelta(days=7 * passo)
    mese = ancora.year * 12 + ancora.month - 1 + passo
    return dt.date(mese // 12, mese % 12 + 1, 1)


# ---------- pezzi di testo ----------

def _orario(i: Impegno) -> str:
    fine = i.fine
    return f"{i.ora}–{fine.strftime('%H:%M')}" + (" (+1 giorno)" if fine.date() != i.data else "")


def _chi(i: Impegno, famiglia: dict[str, Persona]) -> str:
    return famiglia[i.persona].pulsante if i.persona in famiglia else "👥 Tutti"


def _riga_fascia(fascia, famiglia) -> str:
    parti = [f"{famiglia[r].emoji}{_STATO.get(fascia.genitori[r], '⚪')}" for r in GENITORI]
    testo = " ".join(parti)
    if fascia.liberi == 0 and not fascia.sconosciuti:   # nessun genitore libero: com'e' messo il bimbo?
        testo += f"  {fascia.simbolo}"
    return testo


def _legenda_persone(famiglia: dict[str, Persona]) -> str:
    return " · ".join(famiglia[r].pulsante for r in GENITORI)


def _sigle_testo(g: Giorno, ruolo: str) -> str:
    if not g.sigle[ruolo]:
        return "libero"
    pezzi = []
    for s in g.sigle[ruolo]:
        if e_manuale(s):
            pezzi.append(f"✏️ {s}")
        elif s in g.sconosciute:
            pezzi.append(f"{s} ⚪")
        else:
            pezzi.append(s)
    return " · ".join(pezzi)


# ---------- vista Giorno ----------

def _orario_buco(b: Buco) -> str:
    return f"{b.dal.strftime('%H:%M')}–{b.al.strftime('%H:%M')}" + (" (+1 giorno)" if b.al.date() != b.dal.date() else "")


def _riga_buco(b_gruppo: list[Buco], famiglia: dict[str, Persona]) -> str:
    """Una riga per un buco, con tutti i bimbi che hanno lo stesso: «🌆 16:00–22:00 · 🧒 Luca e 🧒 Sara (calcio)»."""
    b = b_gruppo[0]
    if b.stato == APERTO:   # ogni bimbo con i suoi impegni: «🧒 Luca (calcio) e 🧒 Sara»
        nomi = " e ".join(
            famiglia[x.figlio].pulsante + (f" ({', '.join(m.lower() for m in x.motivi)})" if x.motivi else "")
            for x in b_gruppo
        )
    else:
        nomi = " e ".join(famiglia[x.figlio].pulsante for x in b_gruppo)
    riga = f"{_ICONE[b.fascia]} {_orario_buco(b)} · {nomi}"
    if b.stato != APERTO:
        riga += f" · {'🟠' if b.stato == PROPOSTA else '✅'} {b.soluzione}"
        if b.nota:
            riga += f" ({b.nota})"
        if b.stato == PROPOSTA:
            riga += " — da confermare"
    return riga


def raggruppa_buchi(buchi: list[Buco]) -> list[list[Buco]]:
    """Mette insieme i bimbi che hanno lo stesso buco o la stessa soluzione (stesse ore, stesso stato):
    una soluzione vale per tutti i bimbi, quindi si sceglie una volta sola."""
    gruppi: dict[tuple, list[Buco]] = {}
    for b in buchi:
        gruppi.setdefault((b.giorno, b.fascia, b.dal, b.al, b.stato, b.soluzione, b.nota), []).append(b)
    return list(gruppi.values())


def simbolo_buco(b: Buco) -> str:
    return {APERTO: "🔴", PROPOSTA: "🟠"}.get(b.stato, "🔵")


def testo_giorno(
    g: Giorno, famiglia: dict[str, Persona], oggi: dt.date, buchi: list[Buco] | None = None
) -> str:
    d = g.data
    titolo = f"📅 {_GIORNI[d.weekday()]} {d.day} {_MESI[d.month]}"
    if d.year != oggi.year:
        titolo += f" {d.year}"
    if d == oggi:
        titolo += " (oggi)"
    righe = [titolo, _legenda_persone(famiglia), ""]
    for f in FASCE:
        righe.append(f"{_ICONE[f]} {_NOMI[f]}  {_riga_fascia(g.fasce[f], famiglia)}")

    righe += ["", "Turni"]
    for r in GENITORI:
        righe.append(f"{famiglia[r].pulsante}: {_sigle_testo(g, r)}")

    righe += ["", "Impegni"]
    if g.impegni:
        for i in g.impegni:
            coperto = " · 🛟 già coperto" if i.copre and not i.da_routine else ""
            righe.append(f"{'🔁 ' if i.da_routine else ''}{_chi(i, famiglia)} · {_orario(i)} · {i.titolo}{coperto}")
    else:
        righe.append("nessuno")

    aperti = [b for b in (buchi or []) if b.stato == APERTO]
    coperti = [b for b in (buchi or []) if b.stato != APERTO]
    if aperti:
        righe += ["", "🚨 Bimbi senza nessuno"] + [_riga_buco(gr, famiglia) for gr in raggruppa_buchi(aperti)]
    if coperti:
        righe += ["", "🛟 Coperture"] + [_riga_buco(gr, famiglia) for gr in raggruppa_buchi(coperti)]
    if g.sconosciute:
        righe += ["", "⚪ = non so (sigla non ancora spiegata: /sigle)."]
    return "\n".join(righe)


# ---------- schermata Conflitti ----------

def testo_conflitti(
    buchi: list[Buco], famiglia: dict[str, Persona], mese: dt.date, oggi: dt.date, note: list[str],
    risolti: bool = False,
) -> str:
    """I buchi del mese da sistemare (rossi e arancioni), giorno per giorno, con le avvertenze.

    I buchi con la soluzione confermata non compaiono: si vedono con `risolti=True`.
    """
    coda = [""] + note if note else []
    confermati = [b for b in buchi if b.stato == CONFERMATA]
    da_sistemare = [b for b in buchi if b.stato != CONFERMATA]
    if risolti:
        testa = f"✅ Conflitti risolti · {_MESI[mese.month]} {mese.year}"
        if not confermati:
            return "\n".join([testa, "", "Nessun buco risolto in questo mese."] + coda)
        intro = ["", "🔵 coperto. Tocca una riga per cambiare la soluzione o toglierla."]
        elenco = confermati
    else:
        testa = f"🚨 Conflitti · {_MESI[mese.month]} {mese.year}"
        if not buchi:
            corpo = ["", "✅ Nessun buco: in ogni fascia c'è un genitore libero o una routine che copre i bimbi."]
            return "\n".join([testa] + corpo + coda)
        if not da_sistemare:
            n = len(raggruppa_buchi(confermati))
            corpo = ["", "✅ Nessun conflitto da sistemare 🎉",
                     f"{n} già risolt{'o' if n == 1 else 'i'}: li trovi con «✅ Risolti»."]
            return "\n".join([testa] + corpo + coda)
        if any(b.stato == APERTO for b in da_sistemare):
            intro = ["", "🔴 senza nessuno · 🟠 soluzione da confermare. Tocca un buco per sistemarlo."]
        else:
            intro = ["", "🟠 soluzione da confermare. Tocca una riga per confermarla."]
        elenco = da_sistemare
    righe: list[str] = []
    ultimo = None
    for gruppo in raggruppa_buchi(elenco):
        giorno = gruppo[0].giorno
        if giorno != ultimo:
            del_giorno = [b for b in elenco if b.giorno == giorno]
            simbolo = "🔴" if any(b.stato == APERTO for b in del_giorno) else (
                "🟠" if any(b.stato == PROPOSTA for b in del_giorno) else "🔵")
            righe += ["", f"{simbolo} {data_breve(giorno, oggi)}"]
            ultimo = giorno
        righe.append(_riga_buco(gruppo, famiglia))
    testo = "\n".join([testa] + intro + righe + coda)
    while len(testo) > LIMITE_TELEGRAM and righe:   # troppo lungo: tolgo dalle ultime righe
        righe.pop()
        testo = "\n".join([testa] + intro + righe + ["", "… e altri giorni più avanti."] + coda)
    return testo


# ---------- report mensile dei genitori e impegni dei bimbi ----------

def _cella_turni(sigle: list[str]) -> str:
    return " / ".join(f"✏️ {x}" if e_manuale(x) else x for x in sigle) or "—"


def testo_report(
    ruoli: tuple[str, ...], famiglia: dict[str, Persona], mese: dt.date,
    turni: list[dict], impegni: list[Impegno], oggi: dt.date,
) -> str:
    """Turni e impegni personali di uno o dei due genitori, un giorno per riga (come la bozza dei turni).

    Con due genitori ogni riga ha due blocchi: «👩 Gm · 🗓 18:00 Dentista  |  👨 Rip».
    """
    insieme = len(ruoli) > 1
    chi = "👥 Insieme" if insieme else famiglia[ruoli[0]].pulsante
    testa = f"📋 Report · {chi} · {_MESI[mese.month]} {mese.year}"
    sigle: dict[tuple[str, str], list[str]] = {}
    for t in sorted(turni, key=lambda r: (r["data"], r["posizione"])):
        sigle.setdefault((t["ruolo"], t["data"]), []).append(t["sigla"])
    righe: list[str] = []
    for g in giorni_della_vista("m", mese):
        if righe and g.weekday() == 0:
            righe.append("")                      # riga vuota tra una settimana e l'altra
        blocchi = []
        for r in ruoli:
            pezzi = [_cella_turni(sigle.get((r, g.isoformat()), []))]
            pezzi += [f"🗓 {i.ora} {i.titolo}" for i in impegni if i.persona == r and i.data == g]
            blocchi.append((f"{famiglia[r].emoji} " if insieme else "") + " · ".join(pezzi))
        segno = "📍 " if g == oggi else ""
        righe.append(f"{segno}{_GIORNI[g.weekday()]} {g.day} · " + "  |  ".join(blocchi))
    testo = "\n".join([testa, ""] + righe)
    while len(testo) > LIMITE_TELEGRAM and righe:
        righe.pop()
        testo = "\n".join([testa, ""] + righe + ["", "… e altri giorni (troppi per un messaggio)."])
    return testo


def testo_impegni_bimbi(
    impegni: list[Impegno], famiglia: dict[str, Persona], mese: dt.date, oggi: dt.date
) -> str:
    """Gli impegni dei bimbi del mese (le routine no: stanno in 🔁 Routine)."""
    testa = f"🧒 Impegni dei bimbi · {_MESI[mese.month]} {mese.year}"
    mio = [i for i in impegni if i.persona in ("figlio1", "figlio2") and not i.da_routine]
    if not mio:
        return f"{testa}\n\nNessun impegno dei bimbi in questo mese. Le routine si vedono in 🔁 Routine."
    righe = []
    for i in sorted(mio, key=lambda x: (x.data, x.ora)):
        coperto = " · 🛟 già coperto" if i.copre else ""
        segno = "📍 " if i.data == oggi else ""
        righe.append(f"{segno}{_GIORNI[i.data.weekday()]} {i.data.day} · {_chi(i, famiglia)} · {_orario(i)} · {i.titolo}{coperto}")
    testo = "\n".join([testa, ""] + righe + ["", "Le routine si vedono in 🔁 Routine."])
    while len(testo) > LIMITE_TELEGRAM and righe:
        righe.pop()
        testo = "\n".join([testa, ""] + righe + ["", "… e altri impegni (troppi per un messaggio)."])
    return testo


# ---------- viste compatte ----------

def _riga_compatta(g: Giorno, oggi: dt.date) -> str:
    pezzi = []
    for f in FASCE:
        fa = g.fasce[f]
        pezzi.append(f"{_ICONE[f]}{fa.simbolo}")
    segno = "📍 " if g.data == oggi else ""
    return f"{segno}{_GIORNI[g.data.weekday()]} {g.data.day:>2}  " + " ".join(pezzi)


def _elenco_impegni(giorni: list[Giorno], famiglia, spazio: int) -> list[str]:
    """Gli impegni dei giorni, una riga ciascuno; si ferma se non c'e' piu' posto."""
    righe = []
    usati = 0
    tutti = [(g, i) for g in giorni for i in g.impegni if not i.da_routine]   # le routine si vedono nel giorno
    for n, (g, i) in enumerate(tutti):
        riga = f"{_GIORNI[g.data.weekday()]} {g.data.day} · {_chi(i, famiglia)} · {_orario(i)} · {i.titolo}"
        if usati + len(riga) + 1 > spazio:
            righe.append(f"… e altri {len(tutti) - n} impegni (apri il giorno per vederli)")
            break
        righe.append(riga)
        usati += len(riga) + 1
    return righe


def _testo_compatto(titolo: str, giorni: list[Giorno], famiglia, oggi) -> str:
    testa = [titolo, _legenda_persone(famiglia), ""]
    corpo = [_riga_compatta(g, oggi) for g in giorni]
    coda = ["", LEGENDA]
    base = "\n".join(testa + corpo + coda)
    impegni = _elenco_impegni(giorni, famiglia, LIMITE_TELEGRAM - len(base) - 60)
    if not impegni:
        return base
    return "\n".join(testa + corpo + ["", "Impegni"] + impegni + coda)


def testo_settimana(giorni: list[Giorno], famiglia: dict[str, Persona], oggi: dt.date) -> str:
    primo, ultimo = giorni[0].data, giorni[-1].data
    if primo.month == ultimo.month:
        periodo = f"{primo.day}–{ultimo.day} {_MESI[ultimo.month]}"
    else:
        periodo = f"{primo.day} {_MESI[primo.month]} – {ultimo.day} {_MESI[ultimo.month]}"
    return _testo_compatto(f"📆 Settimana {periodo}", giorni, famiglia, oggi)


def testo_mese(giorni: list[Giorno], famiglia: dict[str, Persona], oggi: dt.date) -> str:
    d = giorni[0].data
    return _testo_compatto(f"🗓 {_MESI[d.month].capitalize()} {d.year}", giorni, famiglia, oggi)
