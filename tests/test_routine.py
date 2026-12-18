import datetime as dt
import unittest

from tux_bot.buchi import Copertura
from tux_bot.db import Database
from tux_bot.famiglia import Persona, famiglia_vuota
from tux_bot.formato import SIGLE_INIZIALI, descrizione_giorni, descrizione_pausa, descrizione_routine
from tux_bot.impegni import Impegno
from tux_bot.interprete_impegni import costruisci_prompt, interpreta_risposta
from tux_bot.modifiche import Operazione, prepara
from tux_bot.routine import Pausa, Routine, espandi, giorni_da_testo
from tux_bot.timeline import costruisci_giorni

OGGI = dt.date(2026, 12, 13)  # domenica


def fam():
    f = famiglia_vuota()
    f["mamma"] = Persona("mamma", "Anna")
    f["figlio1"] = Persona("figlio1", "Luca")
    f["figlio2"] = Persona("figlio2", "Sara")
    return f


SCUOLA = Routine(1, "figlio1", (0, 1, 2, 3, 4), "08:00", 480, "Scuola", True)
CALCIO = Routine(2, "figlio1", (1,), "16:00", 60, "Calcio", False)
NOTE = {1: SCUOLA, 2: CALCIO}


def vai(*ops, destinatario=None):
    return prepara(list(ops), OGGI, destinatario, fam(), {}, lambda r, d: [], SIGLE_INIZIALI, NOTE)


class TestEspandi(unittest.TestCase):
    def test_giorni_della_settimana_e_pause(self):
        da, a = dt.date(2026, 12, 14), dt.date(2026, 12, 20)          # lunedi' - domenica
        imp = espandi([SCUOLA, CALCIO], [], da, a)
        self.assertEqual(sorted((i.data.day, i.titolo) for i in imp),
                         [(14, "Scuola"), (15, "Calcio"), (15, "Scuola"), (16, "Scuola"), (17, "Scuola"), (18, "Scuola")])
        self.assertTrue(all(i.da_routine for i in imp))
        self.assertEqual({i.titolo: i.copre for i in imp}, {"Scuola": True, "Calcio": False})
        # un'eccezione (un giorno) e le vacanze (un periodo): solo la routine indicata si ferma
        pause = [Pausa(1, 2, dt.date(2026, 12, 15), dt.date(2026, 12, 15)), Pausa(2, 1, dt.date(2026, 12, 16), dt.date(2026, 12, 17))]
        imp = espandi([SCUOLA, CALCIO], pause, da, a)
        self.assertEqual(sorted((i.data.day, i.titolo) for i in imp), [(14, "Scuola"), (15, "Scuola"), (18, "Scuola")])

    def test_giorni_da_testo(self):
        self.assertEqual(giorni_da_testo(["Mercoledì", "lun", "lun", "boh", 3]), (0, 2))
        self.assertEqual(giorni_da_testo(None), ())

    def test_descrizioni(self):
        self.assertEqual(descrizione_giorni((1,)), "ogni martedì")
        self.assertEqual(descrizione_giorni((0, 2, 4)), "ogni lunedì, mercoledì e venerdì")
        self.assertEqual(descrizione_giorni((0, 1, 2, 3, 4)), "dal lunedì al venerdì")
        self.assertEqual(descrizione_giorni(range(7)), "ogni giorno")
        self.assertEqual(descrizione_routine("figlio1", (1,), "22:30", 120, "Festa", False, fam()),
                         "🧒 Luca · Festa · ogni martedì · 22:30–00:30 (+1 giorno) · serve un adulto")
        self.assertEqual(descrizione_pausa("figlio1", "Scuola", dt.date(2026, 12, 23), dt.date(2027, 1, 6), fam(), OGGI),
                         "🧒 Luca · Scuola · dal Mer 23 dic al Mer 6 gen 2027")


class TestTimelineConRoutine(unittest.TestCase):
    def test_chi_copre_non_serve_un_genitore_chi_non_copre_si(self):
        martedi = dt.date(2026, 12, 15)
        imp = espandi([SCUOLA, CALCIO], [], martedi, martedi)
        # mamma e papa' occupati tutto il pomeriggio
        turni = [{"ruolo": r, "data": "2026-12-15", "posizione": 1, "sigla": "Gp"} for r in ("mamma", "papa")]
        (g,) = costruisci_giorni([martedi], turni, imp, SIGLE_INIZIALI)
        self.assertTrue(g.fasce["pomeriggio"].conflitto)      # il calcio (16:00) senza nessuno
        self.assertEqual([i.titolo for i in g.fasce["pomeriggio"].da_gestire], ["Calcio"])
        self.assertEqual(g.fasce["mattino"].da_gestire, [])    # la scuola copre


class TestPreparaRoutine(unittest.TestCase):
    def test_aggiungi_routine_completa_con_le_regole(self):
        e = vai(Operazione("aggiungi_routine", persona="figlio2", titolo="Nuoto", ora="17:30",
                           giorni_settimana=[3, 1, 1], copre=False))
        (p,) = e.passi
        self.assertEqual((p["persona"], p["giorni"], p["ora"], p["durata"], p["copre"]),
                         ("figlio2", [1, 3], "17:30", 60, False))
        self.assertEqual(p["testo"], "🧒 Sara · Nuoto · ogni martedì e giovedì · 17:30–18:30 · serve un adulto")

    def test_mancanze_e_genitori(self):
        base = dict(titolo="Calcio", ora="16:00", giorni_settimana=[1], copre=False)
        self.assertIn("Di quale bimbo", vai(Operazione("aggiungi_routine", **base)).messaggio)
        self.assertIn("Le routine sono dei bimbi", vai(Operazione("aggiungi_routine", persona="mamma", **base)).messaggio)
        e = vai(Operazione("aggiungi_routine", persona="figlio1", titolo="Calcio", ora="16:00", copre=False))
        self.assertEqual((e.messaggio, e.aspetta), ("In quali giorni della settimana? (Per esempio: ogni martedì.)", True))
        e = vai(Operazione("aggiungi_routine", persona="figlio1", titolo="Calcio", giorni_settimana=[1], copre=False))
        self.assertEqual(e.messaggio, "A che ora comincia?")
        e = vai(Operazione("aggiungi_routine", persona="figlio1", titolo="Calcio", ora="16:00", giorni_settimana=[1]))
        self.assertIn("già con qualcuno di responsabile", e.messaggio)
        self.assertTrue(e.aspetta)

    def test_pausa_un_giorno_e_periodo(self):
        e = vai(Operazione("pausa_routine", routine_ids=[2], giorno=15, titolo="calcio"))
        (p,) = e.passi
        self.assertEqual((p["routine_id"], p["dal"], p["al"]), (2, "2026-12-15", "2026-12-15"))
        e = vai(Operazione("pausa_routine", routine_ids=[1, 99], giorno=23, mese=12, fine_giorno=6, fine_mese=1, titolo="scuola"))
        (p,) = e.passi                                           # la 99 non esiste: solo la scuola
        self.assertEqual((p["dal"], p["al"]), ("2026-12-23", "2027-01-06"))
        e = vai(Operazione("pausa_routine", routine_ids=[1, 2], giorno=23, mese=12, fine_giorno=30, titolo="tutto"))
        self.assertEqual([x["routine_id"] for x in e.passi], [1, 2])      # tutte quelle indicate
        self.assertEqual(e.passi[0]["al"], "2026-12-30")                  # senza mese: lo stesso dell'inizio
        e = vai(Operazione("pausa_routine", routine_ids=[1], titolo="scuola"))
        self.assertEqual((e.passi, e.messaggio), ([], "Da quale giorno?"))
        e = vai(Operazione("pausa_routine", routine_ids=[1], giorno=23, mese=12, fine_giorno=40))
        self.assertIn("Non ho capito fino a quando", e.messaggio)
        e = vai(Operazione("pausa_routine", routine_ids=[], giorno=23, titolo="ginnastica"))
        self.assertEqual(e.passi, [])
        self.assertIn("Non trovo la routine «ginnastica»", e.messaggio)

    def test_togli_routine_trovata_mancante_o_ambigua(self):
        (p,) = vai(Operazione("togli_routine", routine_ids=[2], titolo="calcio")).passi
        self.assertEqual((p["t"], p["id"]), ("togli_routine", 2))
        self.assertEqual(vai(Operazione("togli_routine", routine_ids=[9], titolo="x")).passi, [])
        e = vai(Operazione("togli_routine", routine_ids=[1, 2], titolo="tutto"))
        self.assertEqual(e.passi, [])
        self.assertIn("ne trovo più d'una", e.messaggio)


class TestInterpreteRoutine(unittest.TestCase):
    def test_la_risposta_dell_ai_diventa_operazione(self):
        lett = interpreta_risposta({"operazioni": [{
            "tipo": "aggiungi_routine", "persona": "figlio1", "titolo": "Scuola", "ora": "08:00", "durata_minuti": 480,
            "giorni_settimana": ["lun", "Martedì", "boh"], "copre": True,
        }, {
            "tipo": "pausa_routine", "routine_ids": [1, "x", 2], "giorno": 23, "mese": 12,
            "fine_giorno": 6, "fine_mese": 1, "copre": "si",
        }]})
        a, b = lett.operazioni
        self.assertEqual((a.giorni_settimana, a.copre, a.durata_min), ([0, 1], True, 480))
        self.assertEqual((b.routine_ids, b.fine_giorno, b.fine_mese, b.copre), ([1, 2], 6, 1, None))

    def test_il_prompt_elenca_le_routine(self):
        prompt = costruisci_prompt(OGGI, {}, None, [SCUOLA, CALCIO])
        self.assertIn("#1 · figlio1 · lun,mar,mer,gio,ven · 08:00 · 480 min · Scuola · copre", prompt)
        self.assertIn("#2 · figlio1 · mar · 16:00 · 60 min · Calcio · serve un genitore", prompt)
        self.assertIn("(nessuna)", costruisci_prompt(OGGI, {}))


class TestDatabaseRoutine(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.db.crea_calendario("A", 1, "Anna")
        self.db.crea_calendario("B", 2, "Bruno")
        self.a = self.db.per_calendario(self.db.calendario_di_utente(1).id)
        self.b = self.db.per_calendario(self.db.calendario_di_utente(2).id)

    def test_salvataggio_senza_doppioni_e_calendari_separati(self):
        self.assertTrue(self.a.aggiungi_routine("figlio1", (1,), "16:00", 60, "Calcio", False, 1))
        self.assertFalse(self.a.aggiungi_routine("figlio1", (1,), "16:00", 60, "Calcio", False, 1))
        self.assertEqual(self.b.routine(), [])
        (r,) = self.a.routine()
        self.assertEqual((r.persona, r.giorni, r.copre), ("figlio1", (1,), False))

    def test_impegni_con_routine_e_togliere_toglie_anche_le_pause(self):
        self.a.aggiungi_routine("figlio2", (0, 2), "10:00", 60, "Nido", True, 1)
        (r,) = self.a.routine()
        self.a.salva_modifica([{"t": "pausa_routine", "routine_id": r.id, "dal": "2026-12-16", "al": "2026-12-16", "testo": "x"}], 1)
        mid = 1
        self.assertIsNotNone(self.a.applica_modifica(mid))
        self.assertEqual(len(self.a.pause_routine()), 1)
        giorni = [i.data.day for i in self.a.impegni_con_routine_tra(dt.date(2026, 12, 14), dt.date(2026, 12, 20))]
        self.assertEqual(giorni, [14])                           # il 16 e' in pausa, il 21 e' fuori periodo
        self.assertEqual(self.b.impegni_con_routine_tra(dt.date(2026, 12, 14), dt.date(2026, 12, 20)), [])
        self.a.salva_modifica([{"t": "togli_routine", "id": r.id, "testo": "x"}], 1)
        self.assertIsNotNone(self.a.applica_modifica(2))
        self.assertEqual((self.a.routine(), self.a.pause_routine()), ([], []))

    def test_passi_non_piu_applicabili_si_saltano(self):
        self.a.salva_modifica([{"t": "pausa_routine", "routine_id": 99, "dal": "2026-12-16", "al": "2026-12-16", "testo": "x"},
                               {"t": "togli_routine", "id": 99, "testo": "y"}], 1)
        _, saltati = self.a.applica_modifica(1)
        self.assertEqual(saltati, [0, 1])


if __name__ == "__main__":
    unittest.main()


class TestDatabaseCoperture(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.db.crea_calendario("A", 1, "Anna")
        self.db.crea_calendario("B", 2, "Bruno")
        self.a = self.db.per_calendario(self.db.calendario_di_utente(1).id)
        self.b = self.db.per_calendario(self.db.calendario_di_utente(2).id)
        self.giorno = dt.date(2026, 12, 15)
        self.dal, self.al = dt.datetime(2026, 12, 15, 16), dt.datetime(2026, 12, 15, 18)

    def test_soluzioni_di_partenza_per_calendario(self):
        self.assertEqual([n for _, n in self.a.soluzioni()],
                         ["Babysitter", "Amica", "Nonni", "Può stare solo"])
        self.assertNotEqual({i for i, _ in self.a.soluzioni()}, {i for i, _ in self.b.soluzioni()})

    def test_ciclo_di_una_copertura(self):
        i = self.a.aggiungi_copertura("figlio1", self.giorno, "pomeriggio", self.dal, self.al, "Nonni", "Maria", 1)
        (c,) = self.a.coperture([i])
        self.assertEqual((c.stato, c.soluzione, c.nota, c.dal, c.al), ("proposta", "Nonni", "Maria", self.dal, self.al))
        self.assertEqual(self.a.conferma_coperture([i]), 1)
        self.assertEqual(self.a.coperture([i])[0].stato, "confermata")
        self.assertEqual(self.a.cambia_orario_coperture([i], self.dal, self.al + dt.timedelta(hours=1)), 1)
        self.assertEqual(self.a.coperture([i])[0].al.hour, 19)
        # l'altro calendario non vede e non tocca niente
        self.assertEqual(self.b.coperture_tra(dt.date(2026, 12, 1), dt.date(2026, 12, 31)), [])
        self.assertEqual((self.b.conferma_coperture([i]), self.b.togli_coperture([i])), (0, 0))
        self.assertEqual(self.a.togli_coperture([i]), 1)
        self.assertEqual(self.a.coperture_tra(dt.date(2026, 12, 1), dt.date(2026, 12, 31)), [])

    def test_dati_non_validi_si_rifiutano(self):
        with self.assertRaises(ValueError):
            self.a.aggiungi_copertura("mamma", self.giorno, "pomeriggio", self.dal, self.al, "x", "", 1)
        with self.assertRaises(ValueError):
            self.a.aggiungi_copertura("figlio1", self.giorno, "sera", self.dal, self.al, "x", "", 1)
        with self.assertRaises(ValueError):
            self.a.aggiungi_copertura("figlio1", self.giorno, "pomeriggio", self.al, self.dal, "x", "", 1)


class TestImpegnoSingoloCoperto(unittest.TestCase):
    def test_piano_salvataggio_e_effetto_sui_buchi(self):
        e = vai(Operazione("aggiungi_impegno", persona="figlio1", titolo="Dorme dall'amico", giorno=15, mese=12,
                           ora="14:00", durata_min=480, copre=True))
        (p,) = e.passi
        self.assertTrue(p["copre"])
        self.assertIn("🛟 già coperto", p["testo"])
        # per un genitore il «copre» non conta; senza «copre» detto resta falso
        (g,) = vai(Operazione("aggiungi_impegno", persona="mamma", titolo="Dentista", giorno=15, mese=12,
                              ora="14:00", copre=True)).passi
        self.assertFalse(g["copre"])
        (n,) = vai(Operazione("aggiungi_impegno", persona="figlio1", titolo="Calcio", giorno=15, mese=12, ora="17:00")).passi
        self.assertFalse(n["copre"])
        self.assertNotIn("già coperto", n["testo"])
        # salvato dal passo e riletto
        db = Database(":memory:")
        db.crea_calendario("A", 1, "Anna")
        repo = db.per_calendario(db.calendario_di_utente(1).id)
        repo.applica_modifica(repo.salva_modifica([p, n], 1))
        (i,) = [x for _, x in repo.impegni_tra(dt.date(2026, 12, 15), dt.date(2026, 12, 15)) if x.copre]
        self.assertTrue(i.copre)

    def test_database_vecchio_senza_la_colonna_si_aggiorna(self):
        import sqlite3
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            percorso = Path(d) / "vecchio.sqlite3"
            c = sqlite3.connect(percorso)
            c.executescript("""
                CREATE TABLE calendari (id INTEGER PRIMARY KEY, nome TEXT, codice_invito TEXT);
                CREATE TABLE impegni (id INTEGER PRIMARY KEY AUTOINCREMENT, calendario_id INTEGER NOT NULL,
                    data TEXT NOT NULL, ora TEXT NOT NULL, durata_min INTEGER NOT NULL, persona TEXT,
                    titolo TEXT NOT NULL, creato_da INTEGER NOT NULL, creato_il TEXT NOT NULL DEFAULT (datetime('now')));
                INSERT INTO impegni (calendario_id, data, ora, durata_min, persona, titolo, creato_da)
                    VALUES (1, '2026-12-15', '17:00', 60, 'figlio1', 'calcio', 1);
            """)
            c.commit()
            c.close()
            db = Database(percorso)
            db.chiudi()
            c = sqlite3.connect(percorso)
            self.assertEqual(c.execute("SELECT titolo, copre FROM impegni").fetchall(), [("calcio", 0)])
            c.close()
            Database(percorso).chiudi()      # una seconda apertura non rompe niente


SOLUZIONI = ["Babysitter", "Nonni"]


def cop(**k):
    return Operazione("aggiungi_copertura", **k)


def vai_cop(*ops, coperture=None):
    return prepara(list(ops), OGGI, None, fam(), {}, lambda r, d: [], SIGLE_INIZIALI, NOTE, coperture or {}, SOLUZIONI)


class TestFrasiSulleSoluzioni(unittest.TestCase):
    def test_fascia_intera_per_tutti_con_nome_riconosciuto(self):
        (p,) = vai_cop(cop(titolo="i nonni", giorno=16, mese=12, fasce=["pomeriggio"])).passi
        self.assertEqual((p["figlio"], p["soluzione"], p["nota"], p["fascia"]), ("tutti", "Nonni", "", "pomeriggio"))
        self.assertEqual((p["dal"], p["al"]), ("2026-12-16T14:00", "2026-12-16T22:00"))
        self.assertEqual(p["testo"], "Nonni · Mer 16 dic · 14:00–22:00 · 🧒 tutti i bimbi")

    def test_nome_non_in_elenco_diventa_altra_con_nota_e_un_solo_bimbo(self):
        (p,) = vai_cop(cop(titolo="zia Maria", persona="figlio2", giorno=16, mese=12, ora="16:00", durata_min=120)).passi
        self.assertEqual((p["figlio"], p["soluzione"], p["nota"]), ("figlio2", "Altra", "zia Maria"))
        self.assertEqual((p["dal"], p["al"]), ("2026-12-16T16:00", "2026-12-16T18:00"))
        self.assertEqual(p["testo"], "Altra (zia Maria) · Mer 16 dic · 16:00–18:00 · 🧒 Sara")
        # un genitore indicato per errore dall'AI non diventa il destinatario: vale per tutti
        (g,) = vai_cop(cop(titolo="nonni", persona="mamma", giorno=16, mese=12, fasce=["mattino"])).passi
        self.assertEqual(g["figlio"], "tutti")

    def test_piu_fasce_e_orario_a_cavallo_di_due_fasce(self):
        e = vai_cop(cop(titolo="babysitter", giorno=16, mese=12, fasce=["mattino", "pomeriggio"]))
        self.assertEqual([(p["fascia"], p["dal"][-5:], p["al"][-5:]) for p in e.passi],
                         [("mattino", "06:00", "14:00"), ("pomeriggio", "14:00", "22:00")])
        e = vai_cop(cop(titolo="babysitter", giorno=16, mese=12, ora="13:00", durata_min=180))
        self.assertEqual([(p["fascia"], p["dal"][-5:], p["al"][-5:]) for p in e.passi],
                         [("mattino", "13:00", "14:00"), ("pomeriggio", "14:00", "16:00")])
        e = vai_cop(cop(titolo="nonni", giorno=16, mese=12, ora="20:00"))      # senza durata: fino a fine fascia
        self.assertEqual([(p["fascia"], p["dal"][-5:], p["al"][-5:]) for p in e.passi], [("pomeriggio", "20:00", "22:00")])

    def test_domande_e_giorni_passati(self):
        self.assertIn("Per quale giorno", vai_cop(cop(titolo="nonni", fasce=["mattino"])).messaggio)
        self.assertIn("In quale fascia", vai_cop(cop(titolo="nonni", giorno=16, mese=12)).messaggio)
        self.assertIn("Chi o cosa copre", vai_cop(cop(giorno=16, mese=12, fasce=["mattino"])).messaggio)
        e = vai_cop(cop(titolo="nonni", data_relativa=dt.date(2026, 12, 10), fasce=["mattino"]))
        self.assertEqual(e.passi, [])
        self.assertIn("già passato", e.messaggio)

    def test_togliere_una_soluzione(self):
        c1 = Copertura(5, "tutti", dt.date(2026, 12, 16), "pomeriggio", dt.datetime(2026, 12, 16, 14),
                       dt.datetime(2026, 12, 16, 22), "Nonni", "", "confermata")
        c2 = Copertura(6, "tutti", dt.date(2026, 12, 17), "pomeriggio", dt.datetime(2026, 12, 17, 14),
                       dt.datetime(2026, 12, 17, 22), "Nonni", "", "proposta")
        note = {5: c1, 6: c2}
        (p,) = vai_cop(Operazione("togli_copertura", titolo="nonni", copertura_ids=[5]), coperture=note).passi
        self.assertEqual((p["t"], p["id"]), ("togli_copertura", 5))
        e = vai_cop(Operazione("togli_copertura", titolo="nonni", copertura_ids=[5, 6]), coperture=note)
        self.assertEqual(e.passi, [])
        self.assertIn("ne trovo più d'una", e.messaggio)
        e = vai_cop(Operazione("togli_copertura", titolo="nonni", copertura_ids=[99]), coperture=note)
        self.assertIn("Non trovo", e.messaggio)

    def test_lettura_dell_ai_e_prompt(self):
        lettura = interpreta_risposta({"operazioni": [
            {"tipo": "aggiungi_copertura", "titolo": "nonni", "giorno": 16, "fasce": ["pomeriggio"], "persona": "figlio1"},
            {"tipo": "togli_copertura", "titolo": "babysitter", "copertura_ids": [5, "7", "x"]},
        ]})
        a, b = lettura.operazioni
        self.assertEqual((a.tipo, a.titolo, a.persona, a.fasce), ("aggiungi_copertura", "nonni", "figlio1", ["pomeriggio"]))
        self.assertEqual(b.copertura_ids, [5, 7])
        c = Copertura(5, "tutti", dt.date(2026, 12, 16), "pomeriggio", dt.datetime(2026, 12, 16, 14),
                      dt.datetime(2026, 12, 16, 22), "Altra", "zia", "confermata")
        prompt = costruisci_prompt(OGGI, {}, [], [], [c], ["Nonni", "Babysitter"])
        self.assertIn("#5 · 2026-12-16 14:00-22:00 · tutti · Altra (zia)", prompt)
        self.assertIn("Soluzioni dell'elenco: Nonni, Babysitter.", prompt)
        self.assertIn("aggiungi_copertura", prompt)

    def test_salvataggio_confermato_senza_doppioni_e_togliere(self):
        db = Database(":memory:")
        db.crea_calendario("A", 1, "Anna")
        repo = db.per_calendario(db.calendario_di_utente(1).id)
        passi = vai_cop(cop(titolo="nonni", giorno=16, mese=12, fasce=["pomeriggio"])).passi
        repo.applica_modifica(repo.salva_modifica(passi, 1))
        (c,) = repo.coperture_tra(dt.date(2026, 12, 16), dt.date(2026, 12, 16))
        self.assertEqual((c.figlio, c.soluzione, c.stato), ("tutti", "Nonni", "confermata"))
        _, saltati = repo.applica_modifica(repo.salva_modifica(passi, 1))      # la stessa frase due volte
        self.assertEqual(saltati, [0])
        self.assertEqual(len(repo.coperture_tra(dt.date(2026, 12, 16), dt.date(2026, 12, 16))), 1)
        repo.applica_modifica(repo.salva_modifica([{"t": "togli_copertura", "id": c.id, "testo": "x"}], 1))
        self.assertEqual(repo.coperture_tra(dt.date(2026, 12, 16), dt.date(2026, 12, 16)), [])
