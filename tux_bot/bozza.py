"""La bozza dei turni di UNA persona per UN mese, in attesa di conferma.

Funzioni pure (niente rete, niente database): la bozza nasce dalla lettura di Claude,
si puo' correggere a mano con un testo semplice e, alla conferma, diventa una lista di
righe da salvare (`righe_turni`). Il salvataggio vero sta in `db.py`.
"""

from __future__ import annotations

import calendar
import datetime as dt
import json
import re
from dataclasses import asdict, dataclass, field

from .formato import _controlla_giorni, _periodo_valido
from .modelli import LetturaTabella, RigaDipendente


@dataclass
class CellaBozza:
    giorno: int
    alta: str = ""    # sigla della riga alta della cella ("" = niente)
    bassa: str = ""   # sigla della riga bassa
    dubbia: bool = False  # le letture di Claude non concordavano
    alternative: list[str] = field(default_factory=list)  # cosa hanno letto le altre

    def sigle(self) -> list[tuple[int, str]]:
        """Coppie (posizione, sigla): 1 = riga alta, 2 = riga bassa. Le righe vuote non ci sono."""
        return [(pos, s) for pos, s in ((1, self.alta), (2, self.bassa)) if s]


@dataclass
class Bozza:
    persona_nome: str                  # come lo mostriamo (es. "Mario")
    anno: int
    mese: int
    celle: list[CellaBozza]            # una per ogni giorno del mese, in ordine
    avvisi: list[str] = field(default_factory=list)
    corretta: bool = False             # qualcuno ha corretto a mano
    ruolo: str = ""                    # "mamma" o "papa": di chi sono i turni

    @property
    def persona(self) -> str:
        """La chiave con cui i turni si salvano e si cancellano: il ruolo, non il cognome."""
        return self.ruolo

    def giorni_dubbi(self) -> list[int]:
        return [c.giorno for c in self.celle if c.dubbia]

    def giorni_con_turni(self) -> int:
        return sum(1 for c in self.celle if c.sigle())

    def righe_turni(self) -> list[tuple[str, int, str]]:
        """(data AAAA-MM-GG, posizione, sigla): una riga per ogni sigla. Le celle vuote non danno righe."""
        righe = []
        for c in self.celle:
            data = dt.date(self.anno, self.mese, c.giorno).isoformat()
            righe.extend((data, pos, sigla) for pos, sigla in c.sigle())
        return righe

    def a_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def da_json(cls, testo: str) -> "Bozza":
        d = json.loads(testo)
        d["celle"] = [CellaBozza(**c) for c in d["celle"]]
        return cls(**d)

    @classmethod
    def da_lettura(
        cls, lettura: LetturaTabella, riga: RigaDipendente, ruolo: str = "", nome: str = ""
    ) -> "Bozza | None":
        """Crea la bozza dalla riga letta. None se mese o anno non sono stati letti."""
        if not _periodo_valido(lettura):
            return None
        n_giorni = calendar.monthrange(lettura.anno, lettura.mese)[1]
        lette = {}
        for c in riga.celle:
            if 1 <= c.giorno <= n_giorni:
                lette.setdefault(c.giorno, c)  # se un giorno e' doppio vale il primo
        celle = []
        for g in range(1, n_giorni + 1):
            c = lette.get(g)
            if c is None:
                celle.append(CellaBozza(g))
            else:
                celle.append(CellaBozza(g, c.riga_alta, c.riga_bassa, c.da_controllare, list(c.alternative)))
        avvisi = _controlla_giorni(lettura, riga)
        if lettura.n_letture == 1:
            avvisi.append("Una sola lettura valida: nessuna cella è stata confermata da una seconda lettura.")
        return cls(
            persona_nome=nome,
            ruolo=ruolo,
            anno=lettura.anno,
            mese=lettura.mese,
            celle=celle,
            avvisi=avvisi,
        )


# ---------- correzioni scritte a mano ----------

_VOCE = re.compile(r"^(?:giorno\s+)?(\d{1,2})(?!\d)\s*[:=]?\s*(.+)$", re.IGNORECASE)
_SIGLA = re.compile(r"^[^\W_][\w .+'’-]{0,19}$")
_VUOTO = {"vuoto", "vuota", "niente", "nulla", "nessuno", "-", "—"}


def _interpreta_voce(voce: str, n_giorni: int) -> tuple[int, str, str] | None:
    """"5 cMC / PC" -> (5, "cMC", "PC"); "28 vuoto" -> (28, "", ""); "29 / Nr" -> (29, "", "Nr")."""
    m = _VOCE.match(voce.strip())
    if not m:
        return None
    giorno, resto = int(m.group(1)), m.group(2).strip()
    if not 1 <= giorno <= n_giorni:
        return None
    if resto.lower() in _VUOTO:
        return giorno, "", ""
    parti = [p.strip() for p in resto.split("/")]
    if len(parti) > 2 or not any(parti):
        return None
    if any(p and not _SIGLA.match(p) for p in parti):
        return None
    alta, bassa = (parti + [""])[:2]
    return giorno, alta, bassa


def applica_correzioni(bozza: Bozza, testo: str) -> tuple[int, list[str]]:
    """Applica alla bozza le correzioni scritte dall'utente (una per riga, o separate da ; o ,).

    Restituisce (quante applicate, voci non capite). Una cella corretta a mano non e' piu' dubbia.
    """
    applicate = 0
    non_capite = []
    for voce in re.split(r"[\n;,]+", testo):
        if not voce.strip():
            continue
        esito = _interpreta_voce(voce, len(bozza.celle))
        if esito is None:
            non_capite.append(voce.strip())
            continue
        giorno, alta, bassa = esito
        cella = bozza.celle[giorno - 1]
        cella.alta, cella.bassa, cella.dubbia, cella.alternative = alta, bassa, False, []
        applicate += 1
    if applicate:
        bozza.corretta = True
    return applicate, non_capite
