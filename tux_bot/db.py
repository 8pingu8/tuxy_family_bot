"""Database SQLite del bot.

REGOLA DI PRIVACY: un solo database per tutti i calendari, ma ogni dato che
appartiene a un calendario si legge e si scrive SOLO tramite `RepoCalendario`
(ottenuto con `db.per_calendario(calendario_id)`), che aggiunge sempre il
filtro `calendario_id`. Quando aggiungeremo turni, impegni e conflitti, le
loro query andranno scritte dentro `RepoCalendario` e da nessun'altra parte.

Le uniche query "non filtrate" sono quelle di ingresso, che per forza
partono da qualcosa che non e' ancora un calendario: l'ID Telegram di chi
scrive o il codice d'invito.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
import datetime as dt
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .bozza import Bozza
from .config import MAX_MEMBRI_PER_CALENDARIO
from .famiglia import RUOLI, Persona, famiglia_vuota
from .formato import SIGLE_INIZIALI
from .impegni import Impegno
from .buchi import SOLUZIONI_INIZIALI, Copertura
from .routine import Pausa, Routine, espandi
from .timeline import FASCE

# Alfabeto senza caratteri facili da confondere (0/O, 1/I/L).
_ALFABETO_CODICE = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_LUNGHEZZA_CODICE = 8

_SCHEMA = """
CREATE TABLE IF NOT EXISTS calendari (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nome          TEXT NOT NULL,
    codice_invito TEXT NOT NULL UNIQUE,
    creato_il     TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Una persona (ID Telegram) puo' appartenere a un solo calendario.
CREATE TABLE IF NOT EXISTS membri (
    telegram_user_id INTEGER PRIMARY KEY,
    calendario_id    INTEGER NOT NULL REFERENCES calendari(id),
    nome             TEXT NOT NULL,
    aggiunto_il      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_membri_calendario ON membri(calendario_id);

-- Le quattro persone della famiglia (mamma, papa, figlio1, figlio2) con nome e, per i
-- genitori, il cognome come e' scritto nella tabella dei turni.
CREATE TABLE IF NOT EXISTS famiglia (
    calendario_id INTEGER NOT NULL REFERENCES calendari(id),
    ruolo         TEXT NOT NULL,
    nome          TEXT NOT NULL DEFAULT '',
    cognome       TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (calendario_id, ruolo)
);

-- Impegni scritti a parole. persona: un ruolo; NULL = tutta la famiglia.
CREATE TABLE IF NOT EXISTS impegni (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    calendario_id INTEGER NOT NULL REFERENCES calendari(id),
    data          TEXT NOT NULL,   -- AAAA-MM-GG
    ora           TEXT NOT NULL,   -- HH:MM
    durata_min    INTEGER NOT NULL,
    persona       TEXT,
    titolo        TEXT NOT NULL,
    creato_da     INTEGER NOT NULL,
    creato_il     TEXT NOT NULL DEFAULT (datetime('now')),
    copre         INTEGER NOT NULL DEFAULT 0   -- 1 = il bimbo e' gia' con qualcuno di responsabile
);
CREATE INDEX IF NOT EXISTS idx_impegni ON impegni(calendario_id, data);

-- Turni confermati: una riga per ogni sigla, per giorno e per persona.
-- posizione: 1 = riga alta della cella, 2 = riga bassa. Le celle vuote non hanno righe.
-- Niente fascia oraria e niente colore: la fascia si ricava dalla sigla nel codice.
CREATE TABLE IF NOT EXISTS turni (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    calendario_id INTEGER NOT NULL REFERENCES calendari(id),
    persona       TEXT NOT NULL,   -- il ruolo: 'mamma' o 'papa'
    persona_nome  TEXT NOT NULL,   -- il nome com'era al momento della conferma
    data          TEXT NOT NULL,   -- AAAA-MM-GG
    posizione     INTEGER NOT NULL,
    sigla         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_turni ON turni(calendario_id, persona, data);

-- Cosa significa ogni sigla dei turni, per calendario: le fasce che occupa ('mattino,pomeriggio'...),
-- oppure '' = libero (riposo, ferie). Una sigla senza riga e' "non ancora spiegata".
CREATE TABLE IF NOT EXISTS sigle (
    calendario_id INTEGER NOT NULL REFERENCES calendari(id),
    sigla         TEXT NOT NULL,
    fasce         TEXT NOT NULL,
    PRIMARY KEY (calendario_id, sigla)
);

-- Routine settimanali dei bimbi (scuola, calcio, babysitter fissa...): una riga per routine.
-- giorni: '0,2,4' (0 = lunedi'); copre = 1 se in quelle ore il bimbo e' gia' con qualcuno di responsabile.
CREATE TABLE IF NOT EXISTS routine (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    calendario_id INTEGER NOT NULL REFERENCES calendari(id),
    persona       TEXT NOT NULL,
    giorni        TEXT NOT NULL,
    ora           TEXT NOT NULL,
    durata_min    INTEGER NOT NULL,
    titolo        TEXT NOT NULL,
    copre         INTEGER NOT NULL,
    creato_da     INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_routine ON routine(calendario_id);

-- Pause di una routine: un'eccezione e' una pausa di un solo giorno, le vacanze una pausa lunga (dal/al compresi).
CREATE TABLE IF NOT EXISTS pause_routine (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    calendario_id INTEGER NOT NULL REFERENCES calendari(id),
    routine_id    INTEGER NOT NULL,
    dal           TEXT NOT NULL,
    al            TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pause ON pause_routine(calendario_id, routine_id);

-- Le soluzioni tra cui scegliere per chiudere un buco (babysitter, nonni...), per calendario.
CREATE TABLE IF NOT EXISTS soluzioni (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    calendario_id INTEGER NOT NULL REFERENCES calendari(id),
    nome          TEXT NOT NULL,
    UNIQUE (calendario_id, nome)
);

-- Una copertura e' una soluzione usata su un buco: un bimbo, una fascia di un giorno, le ore coperte
-- (dal/al come AAAA-MM-GGTHH:MM), e lo stato: 'proposta' (da confermare) o 'confermata'.
CREATE TABLE IF NOT EXISTS coperture (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    calendario_id INTEGER NOT NULL REFERENCES calendari(id),
    figlio        TEXT NOT NULL,
    data          TEXT NOT NULL,
    fascia        TEXT NOT NULL,
    dal           TEXT NOT NULL,
    al            TEXT NOT NULL,
    soluzione     TEXT NOT NULL,
    nota          TEXT NOT NULL DEFAULT '',
    stato         TEXT NOT NULL,
    creato_da     INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_coperture ON coperture(calendario_id, data);

-- Un cambio turno in attesa: la soluzione (copertura 'proposta') di un buco e' "un genitore lascia un turno e ne fa
-- un altro". Alla conferma si toglie il turno vecchio, si scrive il nuovo e la copertura sparisce (il buco e' chiuso davvero).
CREATE TABLE IF NOT EXISTS cambi_turno (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    calendario_id INTEGER NOT NULL REFERENCES calendari(id),
    copertura_id  INTEGER NOT NULL,
    ruolo         TEXT NOT NULL,
    data_vecchia  TEXT NOT NULL,
    sigla_vecchia TEXT NOT NULL,
    data_nuova    TEXT NOT NULL,
    sigla_nuova   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cambi_turno ON cambi_turno(calendario_id, copertura_id);

-- Modifiche scritte a parole, in attesa di conferma: il piano (JSON) che l'utente ha visto nel riepilogo.
CREATE TABLE IF NOT EXISTS modifiche (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    calendario_id INTEGER NOT NULL REFERENCES calendari(id),
    contenuto     TEXT NOT NULL,
    creata_da     INTEGER NOT NULL,
    creata_il     TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Bozze in attesa di conferma: una per persona e mese, la nuova sostituisce la vecchia.
CREATE TABLE IF NOT EXISTS bozze (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    calendario_id INTEGER NOT NULL REFERENCES calendari(id),
    persona       TEXT NOT NULL,
    anno          INTEGER NOT NULL,
    mese          INTEGER NOT NULL,
    contenuto     TEXT NOT NULL,   -- JSON della bozza
    creata_da     INTEGER NOT NULL,
    creata_il     TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (calendario_id, persona, anno, mese)
);
"""


@contextmanager
def _transazione_su(conn: sqlite3.Connection):
    # BEGIN IMMEDIATE blocca subito le scritture altrui: evita che due
    # persone riempiano insieme l'ultimo posto libero di un calendario.
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


class ErroreDb(Exception):
    """Base degli errori che il bot sa spiegare all'utente."""


class GiaCollegato(ErroreDb):
    pass


class CodiceNonValido(ErroreDb):
    pass


class CalendarioPieno(ErroreDb):
    pass


@dataclass(frozen=True)
class Calendario:
    id: int
    nome: str
    codice_invito: str  # salvato senza trattino, es. "K7M2QX9P"

    @property
    def codice_leggibile(self) -> str:
        """Es. "K7M2-QX9P", piu' facile da dettare o copiare."""
        c = self.codice_invito
        return f"{c[:4]}-{c[4:]}"


def normalizza_codice(testo: str) -> str:
    """Accetta "k7m2-qx9p", "K7M2 QX9P" ecc. e restituisce "K7M2QX9P"."""
    return "".join(ch for ch in testo.upper() if ch.isalnum())


def _nuovo_codice() -> str:
    return "".join(secrets.choice(_ALFABETO_CODICE) for _ in range(_LUNGHEZZA_CODICE))


class Database:
    def __init__(self, percorso: Path | str):
        if str(percorso) != ":memory:":
            Path(percorso).parent.mkdir(parents=True, exist_ok=True)
        # isolation_level=None: le transazioni le apriamo noi in `_transazione`.
        # check_same_thread=False: il bot usa un solo thread asincrono, quindi
        # non ci sono accessi simultanei.
        self._conn = sqlite3.connect(str(percorso), isolation_level=None, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(_SCHEMA)
        # Database creati prima della colonna `copre` sugli impegni: si aggiunge senza toccare i dati.
        colonne = {r["name"] for r in self._conn.execute("PRAGMA table_info(impegni)")}
        if "copre" not in colonne:
            self._conn.execute("ALTER TABLE impegni ADD COLUMN copre INTEGER NOT NULL DEFAULT 0")
        # Le bozze non confermate della prima versione erano legate al cognome, non al ruolo:
        # erano solo prove, si scartano.
        self._conn.execute("""DELETE FROM bozze WHERE contenuto NOT LIKE '%"ruolo": "_%'""")
        # Ogni calendario parte con le sigle gia' confermate (quelle che ci sono non si toccano).
        for riga in self._conn.execute("SELECT id FROM calendari").fetchall():
            self._semina_sigle(self._conn, riga["id"])
            self._semina_soluzioni(self._conn, riga["id"])
        # Le modifiche mai confermate dopo una settimana non servono piu'.
        self._conn.execute("DELETE FROM modifiche WHERE creata_il < datetime('now', '-7 days')")

    def chiudi(self) -> None:
        self._conn.close()

    def _transazione(self):
        return _transazione_su(self._conn)

    # ----- Punti d'ingresso (non filtrati per calendario, vedi nota in cima) -----

    def calendario_di_utente(self, telegram_user_id: int) -> Calendario | None:
        riga = self._conn.execute(
            """SELECT c.id, c.nome, c.codice_invito
               FROM membri m JOIN calendari c ON c.id = m.calendario_id
               WHERE m.telegram_user_id = ?""",
            (telegram_user_id,),
        ).fetchone()
        return Calendario(**riga) if riga else None

    def crea_calendario(self, nome: str, telegram_user_id: int, nome_utente: str) -> Calendario:
        with self._transazione() as conn:
            if self._utente_collegato(conn, telegram_user_id):
                raise GiaCollegato()
            # Il codice e' casuale: in caso (rarissimo) di doppione, ne tira un altro.
            while True:
                codice = _nuovo_codice()
                esiste = conn.execute(
                    "SELECT 1 FROM calendari WHERE codice_invito = ?", (codice,)
                ).fetchone()
                if not esiste:
                    break
            cur = conn.execute(
                "INSERT INTO calendari (nome, codice_invito) VALUES (?, ?)", (nome, codice)
            )
            calendario_id = cur.lastrowid
            conn.execute(
                "INSERT INTO membri (telegram_user_id, calendario_id, nome) VALUES (?, ?, ?)",
                (telegram_user_id, calendario_id, nome_utente),
            )
            self._semina_sigle(conn, calendario_id)
            self._semina_soluzioni(conn, calendario_id)
        return Calendario(id=calendario_id, nome=nome, codice_invito=codice)

    @staticmethod
    def _semina_sigle(conn: sqlite3.Connection, calendario_id: int) -> None:
        conn.executemany(
            "INSERT OR IGNORE INTO sigle (calendario_id, sigla, fasce) VALUES (?, ?, ?)",
            [(calendario_id, sigla, ",".join(fasce)) for sigla, fasce in SIGLE_INIZIALI.items()],
        )

    @staticmethod
    def _semina_soluzioni(conn: sqlite3.Connection, calendario_id: int) -> None:
        """Le soluzioni di partenza, solo se il calendario non ne ha ancora."""
        if conn.execute("SELECT 1 FROM soluzioni WHERE calendario_id = ?", (calendario_id,)).fetchone():
            return
        conn.executemany(
            "INSERT INTO soluzioni (calendario_id, nome) VALUES (?, ?)",
            [(calendario_id, nome) for nome in SOLUZIONI_INIZIALI],
        )

    def collega_con_codice(self, codice: str, telegram_user_id: int, nome_utente: str) -> Calendario:
        codice = normalizza_codice(codice)
        with self._transazione() as conn:
            if self._utente_collegato(conn, telegram_user_id):
                raise GiaCollegato()
            riga = conn.execute(
                "SELECT id, nome, codice_invito FROM calendari WHERE codice_invito = ?",
                (codice,),
            ).fetchone()
            if riga is None:
                raise CodiceNonValido()
            calendario = Calendario(**riga)
            occupati = conn.execute(
                "SELECT COUNT(*) FROM membri WHERE calendario_id = ?", (calendario.id,)
            ).fetchone()[0]
            if occupati >= MAX_MEMBRI_PER_CALENDARIO:
                raise CalendarioPieno()
            conn.execute(
                "INSERT INTO membri (telegram_user_id, calendario_id, nome) VALUES (?, ?, ?)",
                (telegram_user_id, calendario.id, nome_utente),
            )
        return calendario

    def scollega_utente(self, telegram_user_id: int) -> Calendario | None:
        """Toglie l'utente dal suo calendario e basta: il calendario e tutti i suoi dati restano
        dove sono (anche se non ha piu' membri), cosi' si puo' sempre tornare indietro con
        /collegati CODICE. Restituisce il calendario lasciato, o None se non era collegato."""
        with self._transazione() as conn:
            riga = conn.execute(
                """SELECT c.id, c.nome, c.codice_invito
                   FROM membri m JOIN calendari c ON c.id = m.calendario_id
                   WHERE m.telegram_user_id = ?""",
                (telegram_user_id,),
            ).fetchone()
            if riga is None:
                return None
            conn.execute("DELETE FROM membri WHERE telegram_user_id = ?", (telegram_user_id,))
        return Calendario(**riga)

    @staticmethod
    def _utente_collegato(conn: sqlite3.Connection, telegram_user_id: int) -> bool:
        return (
            conn.execute(
                "SELECT 1 FROM membri WHERE telegram_user_id = ?", (telegram_user_id,)
            ).fetchone()
            is not None
        )

    # ----- Accesso ai dati di un calendario -----

    def per_calendario(self, calendario_id: int) -> "RepoCalendario":
        return RepoCalendario(self._conn, calendario_id)


class RepoCalendario:
    """Tutte le query sui dati di UN calendario. Filtra sempre per calendario_id."""

    def __init__(self, conn: sqlite3.Connection, calendario_id: int):
        self._conn = conn
        self._cid = calendario_id

    def calendario(self) -> Calendario:
        riga = self._conn.execute(
            "SELECT id, nome, codice_invito FROM calendari WHERE id = ?", (self._cid,)
        ).fetchone()
        return Calendario(**riga)

    def membri(self) -> list[dict]:
        righe = self._conn.execute(
            """SELECT telegram_user_id, nome FROM membri
               WHERE calendario_id = ? ORDER BY aggiunto_il, telegram_user_id""",
            (self._cid,),
        ).fetchall()
        return [dict(r) for r in righe]

    # ----- Bozze dei turni -----

    def salva_bozza(self, bozza: Bozza, creata_da: int) -> int:
        """Salva la bozza (sostituisce quella non confermata di stessa persona e mese). Restituisce l'id."""
        with _transazione_su(self._conn) as conn:
            conn.execute(
                """INSERT INTO bozze (calendario_id, persona, anno, mese, contenuto, creata_da)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT (calendario_id, persona, anno, mese) DO UPDATE SET
                       contenuto = excluded.contenuto,
                       creata_da = excluded.creata_da,
                       creata_il = datetime('now')""",
                (self._cid, bozza.persona, bozza.anno, bozza.mese, bozza.a_json(), creata_da),
            )
            return conn.execute(
                "SELECT id FROM bozze WHERE calendario_id = ? AND persona = ? AND anno = ? AND mese = ?",
                (self._cid, bozza.persona, bozza.anno, bozza.mese),
            ).fetchone()[0]

    def bozza(self, bozza_id: int) -> Bozza | None:
        riga = self._conn.execute(
            "SELECT contenuto FROM bozze WHERE id = ? AND calendario_id = ?", (bozza_id, self._cid)
        ).fetchone()
        return Bozza.da_json(riga["contenuto"]) if riga else None

    def aggiorna_bozza(self, bozza_id: int, bozza: Bozza) -> None:
        with _transazione_su(self._conn) as conn:
            conn.execute(
                "UPDATE bozze SET contenuto = ? WHERE id = ? AND calendario_id = ?",
                (bozza.a_json(), bozza_id, self._cid),
            )

    def bozze_aperte(self) -> list[tuple[int, Bozza]]:
        righe = self._conn.execute(
            "SELECT id, contenuto FROM bozze WHERE calendario_id = ? ORDER BY creata_il, id",
            (self._cid,),
        ).fetchall()
        return [(r["id"], Bozza.da_json(r["contenuto"])) for r in righe]

    def conferma_bozza(self, bozza_id: int) -> Bozza | None:
        """Salva i turni della bozza al posto di quelli gia' presenti per quella persona e mese.

        Tutto in un'unica operazione: o si fa tutto o niente. Restituisce la bozza
        confermata, oppure None se non esiste piu' (gia' confermata o sostituita).
        """
        with _transazione_su(self._conn) as conn:
            riga = conn.execute(
                "SELECT contenuto FROM bozze WHERE id = ? AND calendario_id = ?",
                (bozza_id, self._cid),
            ).fetchone()
            if riga is None:
                return None
            bozza = Bozza.da_json(riga["contenuto"])
            conn.execute(
                "DELETE FROM turni WHERE calendario_id = ? AND persona = ? AND data LIKE ?",
                (self._cid, bozza.persona, f"{bozza.anno:04d}-{bozza.mese:02d}-%"),
            )
            conn.executemany(
                """INSERT INTO turni (calendario_id, persona, persona_nome, data, posizione, sigla)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                [
                    (self._cid, bozza.persona, bozza.persona_nome, data, pos, sigla)
                    for data, pos, sigla in bozza.righe_turni()
                ],
            )
            conn.execute(
                "DELETE FROM bozze WHERE id = ? AND calendario_id = ?", (bozza_id, self._cid)
            )
            return bozza

    # ----- Turni confermati -----

    def turni_del_mese(self, anno: int, mese: int) -> list[dict]:
        righe = self._conn.execute(
            """SELECT persona AS ruolo, persona_nome AS persona, data, posizione, sigla FROM turni
               WHERE calendario_id = ? AND data LIKE ?
               ORDER BY persona, data, posizione""",
            (self._cid, f"{anno:04d}-{mese:02d}-%"),
        ).fetchall()
        return [dict(r) for r in righe]

    def turni_tra(self, da: dt.date, a: dt.date) -> list[dict]:
        """Righe dei turni dal giorno `da` al giorno `a` compresi."""
        righe = self._conn.execute(
            """SELECT persona AS ruolo, persona_nome AS persona, data, posizione, sigla FROM turni
               WHERE calendario_id = ? AND data BETWEEN ? AND ?
               ORDER BY persona, data, posizione, id""",
            (self._cid, da.isoformat(), a.isoformat()),
        ).fetchall()
        return [dict(r) for r in righe]

    def impegni_tra(self, da: dt.date, a: dt.date) -> list[tuple[int, Impegno]]:
        """Impegni che iniziano dal giorno `da` al giorno `a` compresi."""
        righe = self._conn.execute(
            """SELECT * FROM impegni WHERE calendario_id = ? AND data BETWEEN ? AND ?
               ORDER BY data, ora, id""",
            (self._cid, da.isoformat(), a.isoformat()),
        ).fetchall()
        return [(r["id"], self._impegno_da_riga(r)) for r in righe]

    # ----- Routine dei bimbi -----

    def routine(self) -> list[Routine]:
        righe = self._conn.execute(
            "SELECT * FROM routine WHERE calendario_id = ? ORDER BY persona, ora, id", (self._cid,)
        ).fetchall()
        return [
            Routine(r["id"], r["persona"], tuple(int(g) for g in r["giorni"].split(",") if g), r["ora"],
                    r["durata_min"], r["titolo"], bool(r["copre"]))
            for r in righe
        ]

    def aggiungi_routine(
        self, persona: str, giorni: tuple[int, ...], ora: str, durata_min: int, titolo: str, copre: bool, creato_da: int
    ) -> bool:
        """True se la routine e' nuova (identica a una gia' presente: non si raddoppia)."""
        with _transazione_su(self._conn) as conn:
            return self._applica_passo(conn, {
                "t": "aggiungi_routine", "persona": persona, "giorni": list(giorni), "ora": ora,
                "durata": durata_min, "titolo": titolo, "copre": copre,
            }, creato_da)

    def pause_routine(self) -> list[Pausa]:
        righe = self._conn.execute(
            "SELECT * FROM pause_routine WHERE calendario_id = ? ORDER BY dal, id", (self._cid,)
        ).fetchall()
        return [Pausa(r["id"], r["routine_id"], dt.date.fromisoformat(r["dal"]), dt.date.fromisoformat(r["al"]))
                for r in righe]

    def impegni_con_routine_tra(self, da: dt.date, a: dt.date) -> list[Impegno]:
        """Gli impegni scritti a mano e quelli delle routine (non in pausa), dal giorno `da` al giorno `a`."""
        veri = [i for _, i in self.impegni_tra(da, a)]
        return veri + espandi(self.routine(), self.pause_routine(), da, a)

    # ----- Soluzioni e coperture dei buchi -----

    def soluzioni(self) -> list[tuple[int, str]]:
        righe = self._conn.execute(
            "SELECT id, nome FROM soluzioni WHERE calendario_id = ? ORDER BY id", (self._cid,)
        ).fetchall()
        return [(r["id"], r["nome"]) for r in righe]

    def aggiungi_soluzione(self, nome: str) -> bool:
        """False se c'e' gia' una soluzione con questo nome (o il nome e' vuoto)."""
        nome = " ".join(nome.split())
        if not nome:
            return False
        with _transazione_su(self._conn) as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO soluzioni (calendario_id, nome) VALUES (?, ?)", (self._cid, nome)
            )
            return cur.rowcount > 0

    def togli_soluzione(self, soluzione_id: int) -> bool:
        """Toglie la soluzione dall'elenco delle scelte; le coperture gia' fatte restano com'erano."""
        with _transazione_su(self._conn) as conn:
            cur = conn.execute(
                "DELETE FROM soluzioni WHERE id = ? AND calendario_id = ?", (soluzione_id, self._cid)
            )
            return cur.rowcount > 0

    @staticmethod
    def _copertura_da_riga(r: sqlite3.Row) -> Copertura:
        return Copertura(
            r["id"], r["figlio"], dt.date.fromisoformat(r["data"]), r["fascia"],
            dt.datetime.fromisoformat(r["dal"]), dt.datetime.fromisoformat(r["al"]),
            r["soluzione"], r["nota"], r["stato"],
        )

    def coperture_tra(self, da: dt.date, a: dt.date) -> list[Copertura]:
        """Le coperture il cui giorno (della fascia) va da `da` a `a` compresi."""
        righe = self._conn.execute(
            "SELECT * FROM coperture WHERE calendario_id = ? AND data BETWEEN ? AND ? ORDER BY dal, id",
            (self._cid, da.isoformat(), a.isoformat()),
        ).fetchall()
        return [self._copertura_da_riga(r) for r in righe]

    def coperture(self, ids: list[int]) -> list[Copertura]:
        if not ids:
            return []
        segnaposto = ", ".join("?" for _ in ids)
        righe = self._conn.execute(
            f"SELECT * FROM coperture WHERE calendario_id = ? AND id IN ({segnaposto}) ORDER BY id",
            (self._cid, *ids),
        ).fetchall()
        return [self._copertura_da_riga(r) for r in righe]

    def aggiungi_copertura(
        self, figlio: str, data: dt.date, fascia: str, dal: dt.datetime, al: dt.datetime,
        soluzione: str, nota: str, creato_da: int,
    ) -> int:
        """Una soluzione scelta per un buco; nasce 'proposta' (da confermare con la persona)."""
        if figlio not in ("figlio1", "figlio2", "tutti") or fascia not in FASCE or al <= dal:
            raise ValueError((figlio, fascia, dal, al))
        with _transazione_su(self._conn) as conn:
            cur = conn.execute(
                """INSERT INTO coperture (calendario_id, figlio, data, fascia, dal, al, soluzione, nota, stato, creato_da)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'proposta', ?)""",
                (self._cid, figlio, data.isoformat(), fascia, dal.isoformat(timespec="minutes"),
                 al.isoformat(timespec="minutes"), soluzione, nota, creato_da),
            )
            return cur.lastrowid

    def conferma_coperture(self, ids: list[int]) -> int:
        """Quante coperture sono passate a 'confermata'."""
        return self._cambia_coperture(ids, "UPDATE coperture SET stato = 'confermata'", ())

    def cambia_orario_coperture(self, ids: list[int], dal: dt.datetime, al: dt.datetime) -> int:
        if al <= dal:
            raise ValueError((dal, al))
        return self._cambia_coperture(
            ids, "UPDATE coperture SET dal = ?, al = ?",
            (dal.isoformat(timespec="minutes"), al.isoformat(timespec="minutes")),
        )

    def togli_coperture(self, ids: list[int]) -> int:
        self._cambia_coperture(ids, "DELETE FROM cambi_turno", (), colonna="copertura_id")
        return self._cambia_coperture(ids, "DELETE FROM coperture", ())

    # ----- Cambi turno in attesa -----

    def aggiungi_cambio_turno(
        self, copertura_id: int, ruolo: str, data_vecchia: dt.date, sigla_vecchia: str,
        data_nuova: dt.date, sigla_nuova: str,
    ) -> None:
        with _transazione_su(self._conn) as conn:
            conn.execute(
                """INSERT INTO cambi_turno (calendario_id, copertura_id, ruolo, data_vecchia, sigla_vecchia,
                                            data_nuova, sigla_nuova) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (self._cid, copertura_id, ruolo, data_vecchia.isoformat(), sigla_vecchia,
                 data_nuova.isoformat(), sigla_nuova),
            )

    def cambio_turno_di_copertura(self, copertura_id: int) -> dict | None:
        r = self._conn.execute(
            "SELECT * FROM cambi_turno WHERE calendario_id = ? AND copertura_id = ? ORDER BY id DESC LIMIT 1",
            (self._cid, copertura_id),
        ).fetchone()
        if r is None:
            return None
        return {"ruolo": r["ruolo"], "data_vecchia": dt.date.fromisoformat(r["data_vecchia"]),
                "sigla_vecchia": r["sigla_vecchia"], "data_nuova": dt.date.fromisoformat(r["data_nuova"]),
                "sigla_nuova": r["sigla_nuova"]}

    def applica_cambio_turno(self, copertura_id: int, nome: str) -> bool:
        """Toglie il turno vecchio e scrive il nuovo; poi il cambio e la sua copertura spariscono.

        False (e non cambia niente) se il turno vecchio non c'e' piu' (per esempio la tabella e' stata ricaricata).
        """
        cambio = self.cambio_turno_di_copertura(copertura_id)
        if cambio is None:
            return False
        with _transazione_su(self._conn) as conn:
            riga = conn.execute(
                "SELECT id FROM turni WHERE calendario_id = ? AND persona = ? AND data = ? AND sigla = ? ORDER BY id LIMIT 1",
                (self._cid, cambio["ruolo"], cambio["data_vecchia"].isoformat(), cambio["sigla_vecchia"]),
            ).fetchone()
            if riga is None:
                return False
            conn.execute("DELETE FROM turni WHERE id = ?", (riga["id"],))
            nuova = cambio["data_nuova"].isoformat()
            if not conn.execute(
                "SELECT 1 FROM turni WHERE calendario_id = ? AND persona = ? AND data = ? AND sigla = ?",
                (self._cid, cambio["ruolo"], nuova, cambio["sigla_nuova"]),
            ).fetchone():
                posizione = conn.execute(
                    "SELECT COALESCE(MAX(posizione), 0) + 1 FROM turni WHERE calendario_id = ? AND persona = ? AND data = ?",
                    (self._cid, cambio["ruolo"], nuova),
                ).fetchone()[0]
                conn.execute(
                    """INSERT INTO turni (calendario_id, persona, persona_nome, data, posizione, sigla)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (self._cid, cambio["ruolo"], nome, nuova, posizione, cambio["sigla_nuova"]),
                )
            conn.execute("DELETE FROM cambi_turno WHERE calendario_id = ? AND copertura_id = ?", (self._cid, copertura_id))
            conn.execute("DELETE FROM coperture WHERE calendario_id = ? AND id = ?", (self._cid, copertura_id))
        return True

    def _cambia_coperture(self, ids: list[int], comando: str, parametri: tuple, colonna: str = "id") -> int:
        if not ids:
            return 0
        segnaposto = ", ".join("?" for _ in ids)
        with _transazione_su(self._conn) as conn:
            cur = conn.execute(
                f"{comando} WHERE calendario_id = ? AND {colonna} IN ({segnaposto})", (*parametri, self._cid, *ids)
            )
            return cur.rowcount

    # ----- Famiglia -----

    def famiglia(self) -> dict[str, Persona]:
        """Le quattro persone; quelle mai impostate hanno nome e cognome vuoti."""
        persone = famiglia_vuota()
        for r in self._conn.execute(
            "SELECT ruolo, nome, cognome FROM famiglia WHERE calendario_id = ?", (self._cid,)
        ):
            if r["ruolo"] in persone:
                persone[r["ruolo"]] = Persona(r["ruolo"], r["nome"], r["cognome"])
        return persone

    def imposta_persona(self, ruolo: str, nome: str | None = None, cognome: str | None = None) -> None:
        """Cambia nome e/o cognome (quello che non passi resta com'e')."""
        if ruolo not in RUOLI:
            raise ValueError(ruolo)
        with _transazione_su(self._conn) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO famiglia (calendario_id, ruolo) VALUES (?, ?)", (self._cid, ruolo)
            )
            if nome is not None:
                conn.execute(
                    "UPDATE famiglia SET nome = ? WHERE calendario_id = ? AND ruolo = ?",
                    (nome, self._cid, ruolo),
                )
            if cognome is not None:
                conn.execute(
                    "UPDATE famiglia SET cognome = ? WHERE calendario_id = ? AND ruolo = ?",
                    (cognome, self._cid, ruolo),
                )

    # ----- Impegni -----

    def aggiungi_impegno(self, impegno: Impegno, creato_da: int) -> int:
        with _transazione_su(self._conn) as conn:
            cur = conn.execute(
                """INSERT INTO impegni (calendario_id, data, ora, durata_min, persona, titolo, creato_da, copre)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    self._cid, impegno.data.isoformat(), impegno.ora, impegno.durata_min,
                    impegno.persona, impegno.titolo, creato_da, int(impegno.copre),
                ),
            )
            return cur.lastrowid

    @staticmethod
    def _impegno_da_riga(r: sqlite3.Row) -> Impegno:
        return Impegno(dt.date.fromisoformat(r["data"]), r["ora"], r["durata_min"], r["persona"], r["titolo"],
                       copre=bool(r["copre"]))

    def impegno(self, impegno_id: int) -> Impegno | None:
        r = self._conn.execute(
            "SELECT * FROM impegni WHERE id = ? AND calendario_id = ?", (impegno_id, self._cid)
        ).fetchone()
        return self._impegno_da_riga(r) if r else None

    def elimina_impegno(self, impegno_id: int) -> bool:
        """True se l'impegno c'era ed e' stato tolto."""
        with _transazione_su(self._conn) as conn:
            cur = conn.execute(
                "DELETE FROM impegni WHERE id = ? AND calendario_id = ?", (impegno_id, self._cid)
            )
            return cur.rowcount > 0

    def impegni_del_mese(self, anno: int, mese: int) -> list[tuple[int, Impegno]]:
        righe = self._conn.execute(
            """SELECT * FROM impegni WHERE calendario_id = ? AND data LIKE ?
               ORDER BY data, ora, id""",
            (self._cid, f"{anno:04d}-{mese:02d}-%"),
        ).fetchall()
        return [(r["id"], self._impegno_da_riga(r)) for r in righe]

    # ----- Sigle dei turni -----

    def sigle(self) -> dict[str, tuple[str, ...]]:
        """Le sigle spiegate di questo calendario: sigla -> fasce che occupa (() = libero)."""
        righe = self._conn.execute(
            "SELECT sigla, fasce FROM sigle WHERE calendario_id = ? ORDER BY sigla", (self._cid,)
        ).fetchall()
        return {r["sigla"]: tuple(f for f in r["fasce"].split(",") if f) for r in righe}

    def imposta_sigla(self, sigla: str, fasce: tuple[str, ...] | list[str]) -> None:
        """Spiega (o cambia) una sigla. `fasce` vuote = libero."""
        if any(f not in FASCE for f in fasce):
            raise ValueError(fasce)
        ordinate = ",".join(f for f in FASCE if f in fasce)
        with _transazione_su(self._conn) as conn:
            conn.execute(
                """INSERT INTO sigle (calendario_id, sigla, fasce) VALUES (?, ?, ?)
                   ON CONFLICT (calendario_id, sigla) DO UPDATE SET fasce = excluded.fasce""",
                (self._cid, sigla, ordinate),
            )

    def sigle_da_spiegare(self) -> list[tuple[str, int]]:
        """Sigle presenti nei turni salvati ma non ancora spiegate, con il numero di giorni in cui compaiono."""
        segnaposto = ", ".join("?" for _ in FASCE)
        righe = self._conn.execute(
            f"""SELECT sigla, COUNT(DISTINCT persona || data) AS giorni FROM turni
                WHERE calendario_id = ?
                  AND sigla NOT IN (SELECT sigla FROM sigle WHERE calendario_id = ?)
                  AND sigla NOT IN ({segnaposto})
                GROUP BY sigla ORDER BY giorni DESC, sigla""",
            (self._cid, self._cid, *FASCE),
        ).fetchall()
        return [(r["sigla"], r["giorni"]) for r in righe]

    def sigla_nei_turni(self, sigla: str) -> bool:
        return self._conn.execute(
            "SELECT 1 FROM turni WHERE calendario_id = ? AND sigla = ? LIMIT 1", (self._cid, sigla)
        ).fetchone() is not None

    # ----- Modifiche a parole: piano da confermare -----

    def salva_modifica(self, passi: list[dict], creata_da: int) -> int:
        with _transazione_su(self._conn) as conn:
            cur = conn.execute(
                "INSERT INTO modifiche (calendario_id, contenuto, creata_da) VALUES (?, ?, ?)",
                (self._cid, json.dumps(passi, ensure_ascii=False), creata_da),
            )
            return cur.lastrowid

    def modifica(self, modifica_id: int) -> list[dict] | None:
        riga = self._conn.execute(
            "SELECT contenuto FROM modifiche WHERE id = ? AND calendario_id = ?", (modifica_id, self._cid)
        ).fetchone()
        return json.loads(riga["contenuto"]) if riga else None

    def annulla_modifica(self, modifica_id: int) -> bool:
        with _transazione_su(self._conn) as conn:
            cur = conn.execute(
                "DELETE FROM modifiche WHERE id = ? AND calendario_id = ?", (modifica_id, self._cid)
            )
            return cur.rowcount > 0

    def applica_modifica(self, modifica_id: int) -> tuple[list[dict], list[int]] | None:
        """Applica TUTTO il piano in un'unica operazione (o tutto o niente).

        Restituisce (passi, posizioni dei passi gia' a posto, es. un impegno gia' tolto),
        oppure None se il piano non esiste piu' (gia' confermato o annullato).
        """
        with _transazione_su(self._conn) as conn:
            riga = conn.execute(
                "SELECT contenuto, creata_da FROM modifiche WHERE id = ? AND calendario_id = ?",
                (modifica_id, self._cid),
            ).fetchone()
            if riga is None:
                return None
            passi = json.loads(riga["contenuto"])
            saltati = []
            for n, p in enumerate(passi):
                if not self._applica_passo(conn, p, riga["creata_da"]):
                    saltati.append(n)
            conn.execute("DELETE FROM modifiche WHERE id = ?", (modifica_id,))
            return passi, saltati

    def _applica_passo(self, conn: sqlite3.Connection, p: dict, creato_da: int) -> bool:
        """True se il passo ha cambiato qualcosa."""
        tipo = p["t"]
        if tipo == "aggiungi_impegno":
            conn.execute(
                """INSERT INTO impegni (calendario_id, data, ora, durata_min, persona, titolo, creato_da, copre)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (self._cid, p["data"], p["ora"], p["durata"], p["persona"], p["titolo"], creato_da,
                 int(bool(p.get("copre", False)))),
            )
            return True
        if tipo == "togli_impegno":
            cur = conn.execute("DELETE FROM impegni WHERE id = ? AND calendario_id = ?", (p["id"], self._cid))
            return cur.rowcount > 0
        if tipo == "aggiungi_copertura":
            # Scritta a parole e confermata nel riepilogo: nasce gia' confermata.
            if conn.execute(
                """SELECT 1 FROM coperture WHERE calendario_id = ? AND figlio = ? AND data = ? AND dal = ? AND al = ?
                   AND soluzione = ? AND nota = ?""",
                (self._cid, p["figlio"], p["data"], p["dal"], p["al"], p["soluzione"], p["nota"]),
            ).fetchone():
                return False
            conn.execute(
                """INSERT INTO coperture (calendario_id, figlio, data, fascia, dal, al, soluzione, nota, stato, creato_da)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'confermata', ?)""",
                (self._cid, p["figlio"], p["data"], p["fascia"], p["dal"], p["al"], p["soluzione"], p["nota"], creato_da),
            )
            return True
        if tipo == "togli_copertura":
            cur = conn.execute("DELETE FROM coperture WHERE id = ? AND calendario_id = ?", (p["id"], self._cid))
            return cur.rowcount > 0
        if tipo == "aggiungi_turno":
            aggiunti = 0
            for fascia in p["fasce"]:
                esiste = conn.execute(
                    "SELECT 1 FROM turni WHERE calendario_id = ? AND persona = ? AND data = ? AND sigla = ?",
                    (self._cid, p["ruolo"], p["data"], fascia),
                ).fetchone()
                if esiste:
                    continue
                posizione = conn.execute(
                    "SELECT COALESCE(MAX(posizione), 0) + 1 FROM turni WHERE calendario_id = ? AND persona = ? AND data = ?",
                    (self._cid, p["ruolo"], p["data"]),
                ).fetchone()[0]
                conn.execute(
                    """INSERT INTO turni (calendario_id, persona, persona_nome, data, posizione, sigla)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (self._cid, p["ruolo"], p["nome"], p["data"], posizione, fascia),
                )
                aggiunti += 1
            return aggiunti > 0
        if tipo == "togli_turno":
            segnaposto = ", ".join("?" for _ in p["sigle"])
            cur = conn.execute(
                f"DELETE FROM turni WHERE calendario_id = ? AND persona = ? AND data = ? AND sigla IN ({segnaposto})",
                (self._cid, p["ruolo"], p["data"], *p["sigle"]),
            )
            return cur.rowcount > 0
        if tipo == "aggiungi_routine":
            giorni = ",".join(str(g) for g in p["giorni"])
            esiste = conn.execute(
                """SELECT 1 FROM routine WHERE calendario_id = ? AND persona = ? AND giorni = ? AND ora = ?
                   AND durata_min = ? AND titolo = ? AND copre = ?""",
                (self._cid, p["persona"], giorni, p["ora"], p["durata"], p["titolo"], int(p["copre"])),
            ).fetchone()
            if esiste:
                return False
            conn.execute(
                """INSERT INTO routine (calendario_id, persona, giorni, ora, durata_min, titolo, copre, creato_da)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (self._cid, p["persona"], giorni, p["ora"], p["durata"], p["titolo"], int(p["copre"]), creato_da),
            )
            return True
        if tipo == "togli_routine":
            conn.execute("DELETE FROM pause_routine WHERE calendario_id = ? AND routine_id = ?", (self._cid, p["id"]))
            cur = conn.execute("DELETE FROM routine WHERE id = ? AND calendario_id = ?", (p["id"], self._cid))
            return cur.rowcount > 0
        if tipo == "pausa_routine":
            if not conn.execute(
                "SELECT 1 FROM routine WHERE id = ? AND calendario_id = ?", (p["routine_id"], self._cid)
            ).fetchone():
                return False
            if conn.execute(
                "SELECT 1 FROM pause_routine WHERE calendario_id = ? AND routine_id = ? AND dal = ? AND al = ?",
                (self._cid, p["routine_id"], p["dal"], p["al"]),
            ).fetchone():
                return False
            conn.execute(
                "INSERT INTO pause_routine (calendario_id, routine_id, dal, al) VALUES (?, ?, ?, ?)",
                (self._cid, p["routine_id"], p["dal"], p["al"]),
            )
            return True
        raise ValueError(tipo)

    def sigle_del_giorno(self, ruolo: str, giorno: dt.date) -> list[str]:
        righe = self._conn.execute(
            """SELECT sigla FROM turni WHERE calendario_id = ? AND persona = ? AND data = ?
               ORDER BY posizione, id""",
            (self._cid, ruolo, giorno.isoformat()),
        ).fetchall()
        return [r["sigla"] for r in righe]
