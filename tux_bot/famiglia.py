"""Le quattro persone del calendario: mamma, papa' e due figli.

Funzioni e dati puri (niente rete, niente database).
"""

from __future__ import annotations

from dataclasses import dataclass

# I "ruoli" sono fissi (sono quelli che il bot usa in giro); cambiano solo i nomi.
RUOLI = ("mamma", "papa", "figlio1", "figlio2")
GENITORI = ("mamma", "papa")

_NOME_PREDEFINITO = {"mamma": "Mamma", "papa": "Papà", "figlio1": "Figlio 1", "figlio2": "Figlio 2"}
_EMOJI = {"mamma": "👩", "papa": "👨", "figlio1": "🧒", "figlio2": "🧒"}


@dataclass(frozen=True)
class Persona:
    ruolo: str
    nome: str = ""      # come la chiamiamo; "" = non ancora impostato
    cognome: str = ""   # solo per i genitori: come e' scritto nella tabella dei turni

    @property
    def etichetta(self) -> str:
        """Il nome da mostrare: quello impostato, altrimenti "Mamma", "Papà"..."""
        return self.nome or _NOME_PREDEFINITO[self.ruolo]

    @property
    def pulsante(self) -> str:
        """Il testo del pulsante sulla tastiera, es. "👨 Mario"."""
        return f"{_EMOJI[self.ruolo]} {self.etichetta}"

    @property
    def emoji(self) -> str:
        return _EMOJI[self.ruolo]

    @property
    def e_genitore(self) -> bool:
        return self.ruolo in GENITORI


def famiglia_vuota() -> dict[str, Persona]:
    return {r: Persona(r) for r in RUOLI}
