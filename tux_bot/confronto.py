"""Lettura con conferma: piu' letture indipendenti della stessa foto, a confronto.

Ogni lettura e' una chiamata a Claude del tutto nuova: non conosce le altre e non
vede i loro risultati, quindi non puo' fidarsi di una lettura precedente.

Flusso:
1. Due letture in parallelo.
2. Cella per cella: se concordano, la cella e' confermata.
3. Se ci sono celle in disaccordo si fa una terza lettura, che serve a scegliere a
   maggioranza. Quelle celle restano comunque segnate "da controllare" e
   mostrano cosa hanno letto le altre letture.

Si confronta solo il testo delle celle, non il colore: il colore e' descritto a parole
dall'AI e cambia spesso da una lettura all'altra senza che cambi la lettura vera.
Per ora non conta nemmeno in quale riga della cella (alta o bassa) sta una sigla:
"cNC" in alto e "cNC" in basso sono la stessa lettura. Se la cella ha due sigle conta
l'ordine (prima l'alta, poi la bassa). Colore e posizione di una cella vengono presi
dalla prima lettura che ha il valore scelto.
"""

from __future__ import annotations

import asyncio
import calendar
import logging
from collections import Counter

from .lettura_tabella import ErroreLettura
from .modelli import Cella, LetturaTabella, RigaDipendente, UsoToken, seleziona_riga

log = logging.getLogger(__name__)

MAX_CHIAMATE = 3  # due letture + al massimo una terza (o un tentativo dopo un errore)

Chiave = tuple[str, ...]  # le sigle non vuote della cella, dall'alto in basso


def _chiave(c: Cella | None) -> Chiave:
    if c is None:
        return ()
    return tuple(r for r in (c.riga_alta.strip(), c.riga_bassa.strip()) if r)


def _descrivi(chiave: Chiave) -> str:
    return " / ".join(chiave) if chiave else "—"


def _per_giorno(riga: RigaDipendente) -> dict[int, Cella]:
    mappa: dict[int, Cella] = {}
    for c in riga.celle:
        mappa.setdefault(c.giorno, c)  # vale la prima lettura dello stesso giorno
    return mappa


def _somma_uso(letture: list[LetturaTabella]) -> UsoToken | None:
    usi = [l.uso for l in letture if l.uso is not None]
    if not usi:
        return None
    costo = None if any(u.costo_usd is None for u in usi) else sum(u.costo_usd for u in usi)
    return UsoToken(sum(u.token_ingresso for u in usi), sum(u.token_uscita for u in usi), costo)


def _discordano(a: RigaDipendente, b: RigaDipendente) -> bool:
    ma, mb = _per_giorno(a), _per_giorno(b)
    return any(_chiave(ma.get(g)) != _chiave(mb.get(g)) for g in set(ma) | set(mb))


def _giorni_del_mese(base: LetturaTabella, mappe: list[dict[int, Cella]]) -> list[int]:
    if base.mese is not None and base.anno is not None and 1 <= base.mese <= 12 and 2000 <= base.anno <= 2100:
        return list(range(1, calendar.monthrange(base.anno, base.mese)[1] + 1))
    return sorted(set().union(*[set(m) for m in mappe]))


def unisci(valide: list[tuple[LetturaTabella, RigaDipendente]], tutte: list[LetturaTabella]) -> LetturaTabella:
    """Unisce 1-3 letture valide in una sola, segnando le celle in disaccordo."""
    base, riga_base = valide[0]
    mappe = [_per_giorno(r) for _, r in valide]
    celle: list[Cella] = []
    mai_restituiti: list[int] = []

    for g in _giorni_del_mese(base, mappe):
        if not any(g in m for m in mappe):
            mai_restituiti.append(g)
            celle.append(Cella(giorno=g))
            continue
        chiavi = [_chiave(m.get(g)) for m in mappe]
        da_controllare = False
        if len(valide) >= 2 and chiavi[0] != chiavi[1]:
            da_controllare = True
            scelta = chiavi[0]
            if len(valide) >= 3:
                valore, quante = Counter(chiavi).most_common(1)[0]
                if quante >= 2:
                    scelta = valore
        else:
            scelta = chiavi[0]

        # La cella scelta (con il suo colore) viene dalla prima lettura che la contiene.
        origine = next((m.get(g) for m in mappe if _chiave(m.get(g)) == scelta), None)
        colore = next((m[g].colore for m in mappe if g in m and _chiave(m[g]) == scelta and m[g].colore), "")
        alternative = []
        for k in chiavi:
            if k != scelta and _descrivi(k) not in alternative:
                alternative.append(_descrivi(k))
        celle.append(
            Cella(
                giorno=g,
                riga_alta=origine.riga_alta.strip() if origine else "",
                riga_bassa=origine.riga_bassa.strip() if origine else "",
                colore=colore or (origine.colore if origine else ""),
                da_controllare=da_controllare,
                alternative=alternative if da_controllare else [],
            )
        )

    dubbi = []
    for n, (lettura, _) in enumerate(valide, start=1):
        if lettura.dubbi:
            dubbi.append(f"[lettura {n}] {lettura.dubbi}")
    if mai_restituiti:
        dubbi.append("Giorni mai restituiti da nessuna lettura: " + ", ".join(map(str, mai_restituiti)) + ".")
    periodi = {(l.mese, l.anno) for l, _ in valide}
    if len(periodi) > 1:
        dubbi.append("Le letture non concordano su mese e anno: controlla il periodo.")

    return LetturaTabella(
        mese=base.mese,
        anno=base.anno,
        giorni_letti=base.giorni_letti,
        righe=[RigaDipendente(etichetta=riga_base.etichetta, celle=celle)],
        dubbi=" ".join(dubbi),
        uso=_somma_uso(tutte),
        etichette_tutte=next((l.etichette_tutte for l, _ in valide if l.etichette_tutte), []),
        n_letture=len(valide),
        chiamate=len(tutte),
    )


async def leggi_con_conferma(
    lettore, immagine: bytes, media_type: str, cognome: str | None = None
) -> LetturaTabella:
    """Fa le letture necessarie e restituisce una lettura unica, con le celle dubbie segnate."""
    letture: list[LetturaTabella] = []
    ultimo_errore: ErroreLettura | None = None
    chiamate = 0

    # 1) Due letture indipendenti, in parallelo.
    esiti = await asyncio.gather(
        *[lettore.leggi_tabella(immagine, media_type, cognome) for _ in range(2)],
        return_exceptions=True,
    )
    chiamate += 2
    for e in esiti:
        if isinstance(e, ErroreLettura):
            ultimo_errore = e
            log.warning("Una lettura e' fallita: %s", e)
        elif isinstance(e, BaseException):
            raise e
        else:
            letture.append(e)

    def valide() -> list[tuple[LetturaTabella, RigaDipendente]]:
        coppie = []
        for l in letture:
            r = seleziona_riga(l, cognome=cognome)
            if r is not None:
                coppie.append((l, r))
        return coppie

    # 2) Eventuale lettura in piu': per rimpiazzare una lettura fallita o per decidere i disaccordi.
    while chiamate < MAX_CHIAMATE:
        v = valide()
        if len(v) >= 2:
            if not _discordano(v[0][1], v[1][1]):
                break
        elif len(letture) >= 2 and not v:
            break  # due letture riuscite ma senza la riga chiesta: inutile insistere
        try:
            letture.append(await lettore.leggi_tabella(immagine, media_type, cognome))
        except ErroreLettura as e:
            ultimo_errore = e
            log.warning("La lettura aggiuntiva e' fallita: %s", e)
        chiamate += 1

    if not letture:
        raise ultimo_errore or ErroreLettura("Lettura non riuscita: riprova.")

    v = valide()
    if not v:
        # Nessuna lettura contiene la riga chiesta: restituiamo la prima, il bot lo dira'.
        prima = letture[0]
        prima.uso = _somma_uso(letture)
        prima.chiamate = chiamate
        return prima

    risultato = unisci(v, letture)
    risultato.chiamate = chiamate
    log.info(
        "Confronto letture: %s valide su %s chiamate, celle da controllare: %s",
        risultato.n_letture, chiamate,
        [c.giorno for c in risultato.righe[0].celle if c.da_controllare],
    )
    return risultato
