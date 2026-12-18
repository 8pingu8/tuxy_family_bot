"""Testi dei messaggi del bot sulla lettura della tabella.

Funzioni pure (niente rete, niente database): si possono provare con i test.
"""

from __future__ import annotations

import calendar
import datetime as dt
from typing import TYPE_CHECKING

from .modelli import LetturaTabella, RigaDipendente

if TYPE_CHECKING:  # solo per i tipi: bozza.py importa questo modulo, non il contrario
    from .bozza import Bozza
    from .famiglia import Persona
    from .impegni import Impegno

# Sigle confermate da Lorenzo (specifiche v1): sono solo i valori di partenza di ogni calendario.
# Le sigle vere stanno nel database (tabella `sigle`) e si cambiano dal bot con /sigle.
# Per ogni sigla: le fasce che occupa (mattino, pomeriggio, notte); () = libero.
SIGLE_INIZIALI: dict[str, tuple[str, ...]] = {
    "S": ("mattino",),
    "Gm": ("mattino",),
    "Gp": ("pomeriggio",),
    "N": ("notte",),
    "Rim": ("mattino",),
    "Rip": ("pomeriggio",),
}

_MESI = [
    "", "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
    "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
]
_GIORNI = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"]
_MESI_BREVI = ["", "gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"]


def _periodo_valido(lettura: LetturaTabella) -> bool:
    return (
        lettura.mese is not None
        and lettura.anno is not None
        and 1 <= lettura.mese <= 12
        and 2000 <= lettura.anno <= 2100
    )


def _controlla_giorni(lettura: LetturaTabella, riga: RigaDipendente) -> list[str]:
    """Confronta i nomi dei giorni letti con quelli calcolati: scova letture sbagliate."""
    avvisi = []
    if not _periodo_valido(lettura):
        return ["Mese o anno non letti con sicurezza: non posso raggruppare per settimane."]

    n_giorni = calendar.monthrange(lettura.anno, lettura.mese)[1]
    visti = set()
    for c in riga.celle:
        if not 1 <= c.giorno <= n_giorni:
            avvisi.append(f"Giorno {c.giorno} non esiste in {_MESI[lettura.mese]} {lettura.anno}: ignorato.")
        elif c.giorno in visti:
            avvisi.append(f"Giorno {c.giorno} letto due volte: uso la prima lettura.")
        else:
            visti.add(c.giorno)
    # Claude deve restituire ogni giorno, anche le celle vuote: se ne salta uno, lo diciamo.
    mancanti = [g for g in range(1, n_giorni + 1) if g not in visti]
    if mancanti:
        avvisi.append(
            "Giorni non restituiti dalla lettura (li mostro come vuoti, ma controlla): "
            + ", ".join(map(str, mancanti)) + "."
        )

    sospetti = []
    for giorno, nome_letto in sorted(lettura.giorni_letti.items()):
        if not 1 <= giorno <= n_giorni or len(nome_letto) < 2:
            continue
        atteso = _GIORNI[dt.date(lettura.anno, lettura.mese, giorno).weekday()]
        if nome_letto[:2].lower() != atteso[:2].lower():
            sospetti.append(f"{giorno} (letto «{nome_letto}», atteso {atteso})")
    if sospetti:
        avvisi.append(
            "Nomi dei giorni che non tornano col calendario: " + ", ".join(sospetti)
            + ". Forse la lettura ha saltato o spostato una colonna."
        )
    return avvisi


def _migliaia(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def riga_consumo(lettura: LetturaTabella) -> str:
    uso = lettura.uso
    if uso is None:
        return ""
    etichetta = (
        f"Consumo totale ({lettura.chiamate} chiamate a Claude)"
        if lettura.chiamate > 1
        else "Consumo di questa lettura"
    )
    testo = (
        f"💶 {etichetta}: "
        f"{_migliaia(uso.token_ingresso)} token in ingresso, {_migliaia(uso.token_uscita)} in uscita"
    )
    if uso.costo_usd is not None:
        testo += f" — costo stimato circa ${uso.costo_usd:.3f}"
    else:
        testo += " (prezzo del modello non noto)"
    return testo


ISTRUZIONI_CORREZIONE = (
    "✏️ Scrivi le correzioni, una per riga. Per esempio:\n"
    "28 vuoto\n"
    "29 Nr\n"
    "5 cMC / PC\n\n"
    "Per mettere la sigla solo nella riga bassa della cella: 29 / Nr\n"
    "Per tornare indietro scrivi: annulla"
)

_MAX_AVVISI = 4
_MAX_CARATTERI_AVVISO = 200


def _testo_cella_bozza(c) -> str:
    righe = [r for r in (c.alta, c.bassa) if r]
    testo = " / ".join(righe) if righe else "—"
    if c.dubbia:
        testo += " ❓"
        if c.alternative:
            etichetta = "altra lettura" if len(c.alternative) == 1 else "altre letture"
            testo += f" ({etichetta}: " + ", ".join(c.alternative) + ")"
    return testo


def messaggio_bozza(bozza: "Bozza", salvata: bool = False) -> str:
    """Il messaggio unico con la bozza dei turni: da guardare al volo e confermare o correggere."""
    periodo = f"{bozza.persona_nome}, {_MESI[bozza.mese]} {bozza.anno}"
    dubbi = bozza.giorni_dubbi()
    if salvata:
        testa = [f"✅ Turni salvati — {periodo}", f"{bozza.giorni_con_turni()} giorni con turni."]
    else:
        testa = [f"📝 Bozza turni — {periodo}"]
        if dubbi:
            giorni = ", ".join(map(str, dubbi))
            testa.append(f"❓ {len(dubbi)} celle da controllare (giorni {giorni})")
        elif bozza.corretta:
            testa.append("✏️ Bozza corretta a mano")
        else:
            testa.append("✅ Le letture concordano su tutte le celle")

    righe = []
    for c in bozza.celle:
        data = dt.date(bozza.anno, bozza.mese, c.giorno)
        if righe and data.weekday() == 0:
            righe.append("")  # riga vuota tra una settimana e l'altra
        righe.append(f"{_GIORNI[data.weekday()]} {c.giorno} · {_testo_cella_bozza(c)}")

    parti = ["\n".join(testa), "\n".join(righe)]
    if bozza.avvisi and not salvata:
        avvisi = [a if len(a) <= _MAX_CARATTERI_AVVISO else a[: _MAX_CARATTERI_AVVISO - 1] + "…"
                  for a in bozza.avvisi[:_MAX_AVVISI]]
        parti.append("\n".join(f"⚠️ {a}" for a in avvisi))
    if not salvata:
        parti.append("Se è giusta, premi Conferma. Altrimenti, Correggi.")
    return "\n\n".join(parti)


def data_breve(d: dt.date, oggi: dt.date) -> str:
    """Es. "Ven 18 dic" (con l'anno se non e' quello corrente)."""
    testo = f"{_GIORNI[d.weekday()]} {d.day} {_MESI_BREVI[d.month]}"
    return testo + (f" {d.year}" if d.year != oggi.year else "")


def descrizione_impegno(impegno: "Impegno", famiglia: "dict[str, Persona]", oggi: dt.date) -> str:
    """Es.: 👨 Mario · Ven 18 dic · 18:00–20:00 · dentista"""
    chi = famiglia[impegno.persona].pulsante if impegno.persona in famiglia else "👥 Tutti"
    fine = impegno.fine
    ora_fine = fine.strftime("%H:%M") + (" (+1 giorno)" if fine.date() != impegno.data else "")
    coperto = " · 🛟 già coperto" if impegno.copre and not impegno.da_routine else ""
    return f"{chi} · {data_breve(impegno.data, oggi)} · {impegno.ora}–{ora_fine} · {impegno.titolo}{coperto}"


def descrizione_turno(ruolo: str, giorno: dt.date, sigle: list[str], famiglia: "dict[str, Persona]", oggi: dt.date) -> str:
    """Es.: Turno 👩 Anna · Mer 23 dic · S   (i turni scritti a mano hanno ✏️ davanti)"""
    nomi = ", ".join(f"✏️ {s}" if s in ("mattino", "pomeriggio", "notte") else s for s in sigle)
    return f"Turno {famiglia[ruolo].pulsante} · {data_breve(giorno, oggi)} · {nomi}"


def testo_impegno(impegno: "Impegno", famiglia: "dict[str, Persona]", oggi: dt.date) -> str:
    """Una riga per l'impegno appena segnato, es.: ✅ 👨 Mario · Ven 18 dic · 18:00–20:00 · dentista"""
    return "✅ " + descrizione_impegno(impegno, famiglia, oggi)


def testo_conferma_turni(bozza: "Bozza") -> str:
    """Il messaggio breve che arriva in fondo alla chat dopo la conferma dei turni."""
    return (
        f"✅ Salvati i turni di {bozza.persona_nome}, {_MESI[bozza.mese]} {bozza.anno} "
        f"({bozza.giorni_con_turni()} giorni con turni)."
    )


def descrizione_giorni(giorni: "tuple[int, ...] | list[int]") -> str:
    """Es.: «ogni martedì», «dal lunedì al venerdì», «ogni lunedì, mercoledì e venerdì»."""
    from .routine import NOMI_GIORNI

    g = tuple(sorted(giorni))
    if g == tuple(range(7)):
        return "ogni giorno"
    if len(g) > 2 and g == tuple(range(g[0], g[-1] + 1)):
        return f"dal {NOMI_GIORNI[g[0]]} al {NOMI_GIORNI[g[-1]]}"
    nomi = [NOMI_GIORNI[i] for i in g]
    if len(nomi) == 1:
        return f"ogni {nomi[0]}"
    return "ogni " + ", ".join(nomi[:-1]) + " e " + nomi[-1]


def _orario_da(ora: str, durata_min: int) -> str:
    h, m = map(int, ora.split(":"))
    fine = dt.datetime.combine(dt.date(2000, 1, 1), dt.time(h, m)) + dt.timedelta(minutes=durata_min)
    return f"{ora}–{fine.strftime('%H:%M')}" + (" (+1 giorno)" if fine.date() != dt.date(2000, 1, 1) else "")


def descrizione_routine(
    persona: str, giorni, ora: str, durata_min: int, titolo: str, copre: bool,
    famiglia: "dict[str, Persona]",
) -> str:
    """Es.: 🧒 Luca · Calcio · ogni martedì · 16:00–17:00 · serve un adulto"""
    chi = famiglia[persona].pulsante if persona in famiglia else persona
    stato = "già coperto" if copre else "serve un adulto"
    return f"{chi} · {titolo} · {descrizione_giorni(giorni)} · {_orario_da(ora, durata_min)} · {stato}"


def descrizione_pausa(
    persona: str, titolo: str, dal: dt.date, al: dt.date, famiglia: "dict[str, Persona]", oggi: dt.date
) -> str:
    """Es.: 🧒 Luca · Scuola · dal Mer 23 dic al Mer 6 gen   (un giorno solo: «il Mar 15 dic»)"""
    chi = famiglia[persona].pulsante if persona in famiglia else persona
    periodo = f"il {data_breve(dal, oggi)}" if dal == al else f"dal {data_breve(dal, oggi)} al {data_breve(al, oggi)}"
    return f"{chi} · {titolo} · {periodo}"


def descrizione_copertura(
    figlio: str, giorno: dt.date, dal: dt.datetime, al: dt.datetime, soluzione: str, nota: str,
    famiglia: "dict[str, Persona]", oggi: dt.date,
) -> str:
    """Es.: Nonni · Mer 16 dic · 14:00–22:00 · 🧒 tutti i bimbi"""
    chi = famiglia[figlio].pulsante if figlio in famiglia else "🧒 tutti i bimbi"
    nome = soluzione + (f" ({nota})" if nota else "")
    return f"{nome} · {data_breve(giorno, oggi)} · {dal:%H:%M}–{al:%H:%M} · {chi}"
