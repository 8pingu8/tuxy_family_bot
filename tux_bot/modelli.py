"""Strutture dati della tabella dei turni letta dall'AI."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


@dataclass
class Cella:
    giorno: int           # numero del giorno del mese
    riga_alta: str = ""   # testo della riga superiore della cella ("" se vuota)
    riga_bassa: str = ""  # testo della riga inferiore, se la cella ne ha due
    colore: str = ""      # colore di sfondo come descritto dall'AI
    # Compilati dal confronto tra letture indipendenti (vedi confronto.py):
    da_controllare: bool = False                         # le letture non concordavano
    alternative: list[str] = field(default_factory=list)  # cosa hanno letto le altre


@dataclass
class RigaDipendente:
    etichetta: str                                  # es. "1 Anchisi", come scritto a sinistra
    celle: list[Cella] = field(default_factory=list)  # solo le celle non vuote o colorate


@dataclass
class UsoToken:
    """Consumo di una chiamata a Claude, per tenere d'occhio la spesa."""

    token_ingresso: int
    token_uscita: int
    costo_usd: float | None  # None se non conosciamo il prezzo del modello usato


@dataclass
class LetturaTabella:
    mese: int | None
    anno: int | None
    giorni_letti: dict[int, str]  # numero giorno -> nome giorno letto nell'intestazione
    righe: list[RigaDipendente] = field(default_factory=list)  # dall'alto verso il basso
    dubbi: str = ""               # incertezze dichiarate dall'AI
    uso: UsoToken | None = None   # consumo della lettura, se disponibile
    # Etichette (numero e cognome) di TUTTE le righe viste dall'AI, per controllo.
    etichette_tutte: list[str] = field(default_factory=list)
    # Compilati da confronto.py: quante letture valide sono state unite (0 = lettura
    # singola non confrontata) e quante chiamate a Claude sono state fatte.
    n_letture: int = 0
    chiamate: int = 1


def _semplifica(testo: str) -> str:
    """Minuscolo e senza accenti, per confrontare cognomi ("Germanò" = "germano")."""
    scomposto = unicodedata.normalize("NFKD", testo)
    return "".join(c for c in scomposto if not unicodedata.combining(c)).casefold().strip()


_COGNOME_VALIDO = re.compile(r"^[^\W\d_][\w .'’-]{0,39}$")


def pulisci_cognome(testo: str | None) -> str | None:
    """Controlla il cognome scritto dall'utente nella didascalia.

    Restituisce None se la didascalia e' vuota; solleva ValueError se non sembra
    un cognome (troppo lunga, simboli strani): finisce dentro le istruzioni per
    l'AI, quindi accettiamo solo lettere, spazi, apostrofi, punti e trattini.
    """
    testo = (testo or "").strip()
    if not testo:
        return None
    if not _COGNOME_VALIDO.match(testo):
        raise ValueError(testo)
    return testo


def seleziona_riga(
    lettura: LetturaTabella, posizione: int = 0, cognome: str | None = None
) -> RigaDipendente | None:
    """Sceglie la riga che interessa, con codice normale e senza AI.

    Con `cognome`: la riga la cui etichetta lo contiene (senza badare a maiuscole e
    accenti); se l'AI ha restituito una riga diversa da quella chiesta, qui non
    passa. Senza cognome: la riga in `posizione` (per default la prima).
    """
    if cognome:
        cercato = _semplifica(cognome)
        for riga in lettura.righe:
            if cercato and cercato in _semplifica(riga.etichetta):
                return riga
        return None
    if 0 <= posizione < len(lettura.righe):
        return lettura.righe[posizione]
    return None

