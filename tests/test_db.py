import calendar
import datetime as dt
import unittest

from tux_bot.bozza import Bozza, CellaBozza
from tux_bot.impegni import Impegno
from tux_bot.db import (
    CalendarioPieno,
    CodiceNonValido,
    Database,
    GiaCollegato,
    normalizza_codice,
)


class TestDatabase(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")

    def test_crea_e_ritrova(self):
        cal = self.db.crea_calendario("Famiglia", 1, "Anna")
        self.assertEqual(len(cal.codice_invito), 8)
        trovato = self.db.calendario_di_utente(1)
        self.assertEqual(trovato, cal)
        self.assertIsNone(self.db.calendario_di_utente(999))

    def test_codice_leggibile_e_normalizzazione(self):
        cal = self.db.crea_calendario("F", 1, "Anna")
        self.assertEqual(cal.codice_leggibile.replace("-", ""), cal.codice_invito)
        self.assertEqual(normalizza_codice(" k7m2-qx9p "), "K7M2QX9P")

    def test_collega_con_codice_in_vari_formati(self):
        cal = self.db.crea_calendario("F", 1, "Anna")
        scritto = cal.codice_leggibile.lower()  # minuscolo e col trattino
        collegato = self.db.collega_con_codice(scritto, 2, "Luca")
        self.assertEqual(collegato.id, cal.id)
        self.assertEqual(self.db.calendario_di_utente(2).id, cal.id)

    def test_codice_sbagliato(self):
        with self.assertRaises(CodiceNonValido):
            self.db.collega_con_codice("ZZZZ-ZZZZ", 2, "Luca")

    def test_gia_collegato(self):
        cal = self.db.crea_calendario("F", 1, "Anna")
        with self.assertRaises(GiaCollegato):
            self.db.crea_calendario("Altro", 1, "Anna")
        with self.assertRaises(GiaCollegato):
            self.db.collega_con_codice(cal.codice_invito, 1, "Anna")

    def test_scollega_utente_non_cancella_niente(self):
        cal = self.db.crea_calendario("F", 1, "Anna")
        self.db.collega_con_codice(cal.codice_invito, 2, "Luca")
        self.assertEqual(self.db.scollega_utente(2).id, cal.id)
        self.assertIsNone(self.db.calendario_di_utente(2))
        self.assertEqual(self.db.calendario_di_utente(1).id, cal.id)
        self.assertIsNone(self.db.scollega_utente(2))  # gia' fuori

    def test_scollega_ultimo_membro_poi_si_rientra_col_codice(self):
        cal = self.db.crea_calendario("Sbagliato", 1, "Anna")
        self.db.scollega_utente(1)
        nuovo = self.db.crea_calendario("Giusto", 1, "Anna")  # ora puo' crearne un altro
        self.assertNotEqual(nuovo.id, cal.id)
        self.db.scollega_utente(1)
        self.assertEqual(self.db.collega_con_codice(cal.codice_leggibile, 1, "Anna").id, cal.id)

    def test_calendario_pieno(self):
        cal = self.db.crea_calendario("F", 1, "Anna")
        self.db.collega_con_codice(cal.codice_invito, 2, "Luca")
        with self.assertRaises(CalendarioPieno):
            self.db.collega_con_codice(cal.codice_invito, 3, "Terzo")
        # il rifiutato non deve risultare collegato
        self.assertIsNone(self.db.calendario_di_utente(3))

    def test_calendari_separati(self):
        a = self.db.crea_calendario("A", 1, "Anna")
        b = self.db.crea_calendario("B", 10, "Bruno")
        self.assertNotEqual(a.codice_invito, b.codice_invito)
        membri_a = self.db.per_calendario(a.id).membri()
        membri_b = self.db.per_calendario(b.id).membri()
        self.assertEqual([m["telegram_user_id"] for m in membri_a], [1])
        self.assertEqual([m["telegram_user_id"] for m in membri_b], [10])
        self.assertEqual(self.db.per_calendario(a.id).calendario().nome, "A")


def bozza_prova(sigle: dict[int, tuple[str, str]], nome="Barengo", mese=12, ruolo="papa") -> Bozza:
    celle = [CellaBozza(g, *sigle.get(g, ("", ""))) for g in range(1, calendar.monthrange(2026, mese)[1] + 1)]
    return Bozza(nome, 2026, mese, celle, ruolo=ruolo)


class TestTurniEBozze(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.cal = self.db.crea_calendario("Casa", 1, "Anna")
        self.repo = self.db.per_calendario(self.cal.id)

    def test_conferma_salva_una_riga_per_sigla(self):
        bid = self.repo.salva_bozza(bozza_prova({1: ("ST", ""), 5: ("cMC", "PC"), 16: ("", "Nr")}), 1)
        self.assertIsNotNone(self.repo.bozza(bid))
        self.assertEqual(self.repo.turni_del_mese(2026, 12), [])  # prima della conferma non c'e' nulla
        bozza = self.repo.conferma_bozza(bid)
        self.assertEqual(bozza.persona_nome, "Barengo")
        self.assertEqual(
            [(t["data"], t["posizione"], t["sigla"]) for t in self.repo.turni_del_mese(2026, 12)],
            [("2026-12-01", 1, "ST"), ("2026-12-05", 1, "cMC"), ("2026-12-05", 2, "PC"), ("2026-12-16", 2, "Nr")],
        )
        self.assertIsNone(self.repo.bozza(bid))  # la bozza e' consumata
        self.assertIsNone(self.repo.conferma_bozza(bid))  # una seconda conferma non fa niente
        self.assertEqual(len(self.repo.turni_del_mese(2026, 12)), 4)

    def test_nuova_conferma_azzera_il_mese_della_persona(self):
        self.repo.conferma_bozza(self.repo.salva_bozza(bozza_prova({1: ("ST", ""), 28: ("S2", "")}), 1))
        # stessa persona (anche se nel frattempo ha cambiato nome), stesso mese: la cella 28 ora e' vuota
        self.repo.conferma_bozza(self.repo.salva_bozza(bozza_prova({1: ("ST", "")}, nome="Mario"), 1))
        self.assertEqual([t["data"] for t in self.repo.turni_del_mese(2026, 12)], ["2026-12-01"])

    def test_la_pulizia_tocca_solo_quella_persona_e_quel_mese(self):
        self.repo.conferma_bozza(self.repo.salva_bozza(bozza_prova({1: ("N", "")}, nome="Baldi", ruolo="mamma"), 1))
        self.repo.conferma_bozza(self.repo.salva_bozza(bozza_prova({2: ("N", "")}, mese=11), 1))
        self.repo.conferma_bozza(self.repo.salva_bozza(bozza_prova({3: ("Gm", "")}), 1))
        persone = {(t["persona"], t["data"]) for t in self.repo.turni_del_mese(2026, 12)}
        self.assertEqual(persone, {("Baldi", "2026-12-01"), ("Barengo", "2026-12-03")})
        self.assertEqual({t["ruolo"] for t in self.repo.turni_del_mese(2026, 12)}, {"mamma", "papa"})
        self.assertEqual(len(self.repo.turni_del_mese(2026, 11)), 1)

    def test_bozza_non_confermata_viene_sostituita_dalla_nuova(self):
        a = self.repo.salva_bozza(bozza_prova({1: ("ST", "")}), 1)
        b = self.repo.salva_bozza(bozza_prova({1: ("S2", "")}), 2)
        self.assertEqual(a, b)
        self.assertEqual(len(self.repo.bozze_aperte()), 1)
        self.assertEqual(self.repo.bozza(a).celle[0].alta, "S2")

    def test_aggiorna_bozza(self):
        bid = self.repo.salva_bozza(bozza_prova({}), 1)
        b = self.repo.bozza(bid)
        b.celle[0].alta = "ST"
        self.repo.aggiorna_bozza(bid, b)
        self.assertEqual(self.repo.bozza(bid).celle[0].alta, "ST")

    def test_un_calendario_non_vede_ne_tocca_i_dati_di_un_altro(self):
        altro = self.db.crea_calendario("Altra", 2, "Luca")
        repo2 = self.db.per_calendario(altro.id)
        bid = self.repo.salva_bozza(bozza_prova({1: ("ST", "")}), 1)
        self.assertIsNone(repo2.bozza(bid))
        self.assertIsNone(repo2.conferma_bozza(bid))
        self.assertEqual(repo2.bozze_aperte(), [])
        self.assertEqual(len(self.repo.bozze_aperte()), 1)  # la bozza e' ancora li'
        self.repo.conferma_bozza(bid)
        self.assertEqual(repo2.turni_del_mese(2026, 12), [])
        # stesso ruolo e mese nell'altro calendario: non cancella i turni del primo
        repo2.conferma_bozza(repo2.salva_bozza(bozza_prova({9: ("N", "")}), 2))
        self.assertEqual([t["data"] for t in self.repo.turni_del_mese(2026, 12)], ["2026-12-01"])


class TestFamigliaEImpegni(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.repo = self.db.per_calendario(self.db.crea_calendario("Casa", 1, "Anna").id)

    def test_famiglia_parte_vuota_e_si_aggiorna(self):
        f = self.repo.famiglia()
        self.assertEqual(list(f), ["mamma", "papa", "figlio1", "figlio2"])
        self.assertEqual(f["papa"].etichetta, "Papà")
        self.assertEqual(f["papa"].pulsante, "👨 Papà")
        self.repo.imposta_persona("papa", nome="Mario", cognome="Rossi")
        self.repo.imposta_persona("papa", cognome="Bianchi")  # il nome resta
        self.repo.imposta_persona("figlio1", nome="Luca")
        f = self.repo.famiglia()
        self.assertEqual((f["papa"].nome, f["papa"].cognome), ("Mario", "Bianchi"))
        self.assertEqual(f["figlio1"].pulsante, "🧒 Luca")
        self.assertEqual(f["mamma"].nome, "")
        with self.assertRaises(ValueError):
            self.repo.imposta_persona("nonno", nome="X")

    def test_ogni_calendario_ha_la_sua_famiglia(self):
        self.repo.imposta_persona("mamma", nome="Anna")
        altro = self.db.per_calendario(self.db.crea_calendario("Altra", 2, "Luca").id)
        self.assertEqual(altro.famiglia()["mamma"].nome, "")

    def test_impegni_salvati_letti_e_annullati(self):
        imp = Impegno(dt.date(2026, 12, 15), "18:00", 120, "figlio1", "calcio")
        iid = self.repo.aggiungi_impegno(imp, 1)
        self.assertEqual(self.repo.impegno(iid), imp)
        self.assertEqual(self.repo.impegni_del_mese(2026, 12), [(iid, imp)])
        self.assertEqual(self.repo.impegni_del_mese(2027, 1), [])
        tutti = Impegno(dt.date(2026, 12, 15), "09:00", 60, None, "Impegno")
        self.repo.aggiungi_impegno(tutti, 1)
        self.assertEqual([i.ora for _, i in self.repo.impegni_del_mese(2026, 12)], ["09:00", "18:00"])
        self.assertTrue(self.repo.elimina_impegno(iid))
        self.assertFalse(self.repo.elimina_impegno(iid))
        self.assertIsNone(self.repo.impegno(iid))

    def test_impegni_di_un_altro_calendario_sono_intoccabili(self):
        iid = self.repo.aggiungi_impegno(Impegno(dt.date(2026, 12, 15), "18:00", 60, None, "x"), 1)
        altro = self.db.per_calendario(self.db.crea_calendario("Altra", 2, "Luca").id)
        self.assertIsNone(altro.impegno(iid))
        self.assertFalse(altro.elimina_impegno(iid))
        self.assertEqual(altro.impegni_del_mese(2026, 12), [])
        self.assertIsNotNone(self.repo.impegno(iid))

    def test_vecchie_bozze_senza_ruolo_vengono_scartate(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as cartella:
            percorso = Path(cartella) / "prova.sqlite3"
            db = Database(percorso)
            repo = db.per_calendario(db.crea_calendario("Casa", 1, "Anna").id)
            repo.salva_bozza(bozza_prova({}), 1)  # bozza nuova, con il ruolo
            vecchio = json.loads(bozza_prova({}).a_json())
            del vecchio["ruolo"]  # come le bozze della prima versione
            db._conn.execute(
                "INSERT INTO bozze (calendario_id, persona, anno, mese, contenuto, creata_da) "
                "VALUES (1, 'barengo', 2026, 11, ?, 1)",
                (json.dumps(vecchio, ensure_ascii=False),),
            )
            db.chiudi()
            db = Database(percorso)  # alla riapertura la pulizia scarta solo la vecchia
            bozze = db.per_calendario(1).bozze_aperte()
            self.assertEqual([b.mese for _, b in bozze], [12])
            db.chiudi()


if __name__ == "__main__":
    unittest.main()


class TestLetturaPerIntervallo(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.db.crea_calendario("A", 1, "Anna")
        self.db.crea_calendario("B", 2, "Bruno")

    def test_turni_e_impegni_tra_due_date_solo_del_proprio_calendario(self):
        for uid, ruolo in ((1, "mamma"), (2, "papa")):
            repo = self.db.per_calendario(self.db.calendario_di_utente(uid).id)
            b = Bozza(ruolo, 2026, 12, [CellaBozza(giorno=g, alta="S") for g in range(1, 32)], [], ruolo=ruolo)
            repo.salva_bozza(b, uid)
            repo.conferma_bozza(repo.bozze_aperte()[0][0])
            repo.aggiungi_impegno(Impegno(dt.date(2026, 12, 15), "18:00", 60, None, f"x{uid}"), uid)
        repo = self.db.per_calendario(1)
        turni = repo.turni_tra(dt.date(2026, 12, 14), dt.date(2026, 12, 16))
        self.assertEqual([(t["ruolo"], t["data"]) for t in turni],
                         [("mamma", "2026-12-14"), ("mamma", "2026-12-15"), ("mamma", "2026-12-16")])
        imp = repo.impegni_tra(dt.date(2026, 12, 15), dt.date(2026, 12, 15))
        self.assertEqual([i.titolo for _, i in imp], ["x1"])
        self.assertEqual(repo.impegni_tra(dt.date(2026, 12, 16), dt.date(2026, 12, 20)), [])


class TestModifiche(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.db.crea_calendario("A", 1, "Anna")
        self.db.crea_calendario("B", 2, "Bruno")
        self.repo = self.db.per_calendario(self.db.calendario_di_utente(1).id)
        self.altro = self.db.per_calendario(self.db.calendario_di_utente(2).id)

    def test_applica_tutto_e_una_volta_sola(self):
        imp_id = self.repo.aggiungi_impegno(Impegno(dt.date(2026, 12, 18), "18:00", 60, None, "vecchio"), 1)
        passi = [
            {"t": "aggiungi_impegno", "data": "2026-12-19", "ora": "10:00", "durata": 60, "persona": "papa", "titolo": "spesa", "testo": ""},
            {"t": "togli_impegno", "id": imp_id, "testo": ""},
            {"t": "aggiungi_turno", "ruolo": "mamma", "nome": "Anna", "data": "2026-12-21", "fasce": ["mattino", "pomeriggio"], "testo": ""},
        ]
        mid = self.repo.salva_modifica(passi, 1)
        self.assertEqual(self.repo.modifica(mid), passi)
        self.assertIsNone(self.altro.modifica(mid))                 # un altro calendario non la vede
        self.assertIsNone(self.altro.applica_modifica(mid))
        passi_fatti, saltati = self.repo.applica_modifica(mid)
        self.assertEqual((passi_fatti, saltati), (passi, []))
        self.assertEqual([i.titolo for _, i in self.repo.impegni_del_mese(2026, 12)], ["spesa"])
        self.assertEqual(self.repo.sigle_del_giorno("mamma", dt.date(2026, 12, 21)), ["mattino", "pomeriggio"])
        self.assertIsNone(self.repo.applica_modifica(mid))          # non si applica due volte
        self.assertIsNone(self.repo.modifica(mid))

    def test_passi_gia_a_posto_sono_segnalati(self):
        passi = [
            {"t": "togli_impegno", "id": 999, "testo": ""},
            {"t": "togli_turno", "ruolo": "mamma", "data": "2026-12-23", "sigle": ["S"], "testo": ""},
            {"t": "aggiungi_turno", "ruolo": "mamma", "nome": "Anna", "data": "2026-12-21", "fasce": ["notte"], "testo": ""},
        ]
        self.repo.applica_modifica(self.repo.salva_modifica([passi[2]], 1))
        _, saltati = self.repo.applica_modifica(self.repo.salva_modifica(passi, 1))
        self.assertEqual(saltati, [0, 1, 2])  # impegno inesistente, turno inesistente, notte gia' presente

    def test_annulla_e_sicurezza_tra_calendari(self):
        mid = self.repo.salva_modifica([], 1)
        self.assertFalse(self.altro.annulla_modifica(mid))
        self.assertTrue(self.repo.annulla_modifica(mid))
        self.assertFalse(self.repo.annulla_modifica(mid))

    def test_posizione_dei_turni_aggiunti_a_mano_segue_quelli_che_ci_sono(self):
        b = Bozza("Anna", 2026, 12, [CellaBozza(giorno=g, alta="S" if g == 21 else "") for g in range(1, 32)], [], ruolo="mamma")
        self.repo.salva_bozza(b, 1)
        self.repo.conferma_bozza(self.repo.bozze_aperte()[0][0])
        self.repo.applica_modifica(self.repo.salva_modifica(
            [{"t": "aggiungi_turno", "ruolo": "mamma", "nome": "Anna", "data": "2026-12-21", "fasce": ["notte"], "testo": ""}], 1))
        self.assertEqual(self.repo.sigle_del_giorno("mamma", dt.date(2026, 12, 21)), ["S", "notte"])


class TestSigle(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.db.crea_calendario("A", 1, "Anna")
        self.db.crea_calendario("B", 2, "Bruno")
        self.a = self.db.per_calendario(self.db.calendario_di_utente(1).id)
        self.b = self.db.per_calendario(self.db.calendario_di_utente(2).id)

    def _turni(self, repo, ruolo, sigle_per_giorno):
        celle = [CellaBozza(g, *sigle_per_giorno.get(g, ("", ""))) for g in range(1, 32)]
        repo.salva_bozza(Bozza("X", 2026, 12, celle, [], ruolo=ruolo), 1)
        repo.conferma_bozza(repo.bozze_aperte()[0][0])

    def test_ogni_calendario_parte_con_le_sigle_note(self):
        attese = {"Gm": ("mattino",), "Gp": ("pomeriggio",), "N": ("notte",), "Rim": ("mattino",),
                  "Rip": ("pomeriggio",), "S": ("mattino",)}
        self.assertEqual(self.a.sigle(), attese)
        self.assertEqual(self.b.sigle(), attese)

    def test_spiegare_e_cambiare_una_sigla_solo_nel_proprio_calendario(self):
        self.a.imposta_sigla("ST", ["notte", "mattino"])        # l'ordine delle fasce si sistema da solo
        self.a.imposta_sigla("r", [])                            # libero
        self.a.imposta_sigla("S", ["mattino", "pomeriggio"])     # cambia una nota
        s = self.a.sigle()
        self.assertEqual((s["ST"], s["r"], s["S"]), (("mattino", "notte"), (), ("mattino", "pomeriggio")))
        self.assertNotIn("ST", self.b.sigle())
        self.assertEqual(self.b.sigle()["S"], ("mattino",))
        with self.assertRaises(ValueError):
            self.a.imposta_sigla("X", ["sera"])

    def test_sigle_da_spiegare_contano_i_giorni_e_ignorano_quelle_note_e_le_fasce(self):
        self._turni(self.a, "mamma", {1: ("ST", ""), 2: ("ST", "S3"), 3: ("S", "r"), 4: ("S3", "")})
        self._turni(self.a, "papa", {1: ("ST", "")})
        self.a.applica_modifica(self.a.salva_modifica(
            [{"t": "aggiungi_turno", "ruolo": "mamma", "nome": "A", "data": "2026-12-10", "fasce": ["notte"], "testo": ""}], 1))
        self.assertEqual(self.a.sigle_da_spiegare(), [("ST", 3), ("S3", 2), ("r", 1)])
        self.assertTrue(self.a.sigla_nei_turni("ST"))
        self.assertFalse(self.a.sigla_nei_turni("zz"))
        self.assertEqual(self.b.sigle_da_spiegare(), [])          # l'altro calendario non vede niente
        self.a.imposta_sigla("ST", ["mattino"])
        self.assertEqual(self.a.sigle_da_spiegare(), [("S3", 2), ("r", 1)])

    def test_riavvio_non_rimette_le_sigle_cambiate(self):
        import tempfile, pathlib
        with tempfile.TemporaryDirectory() as cartella:
            percorso = pathlib.Path(cartella) / "t.sqlite3"
            db = Database(percorso)
            db.crea_calendario("A", 1, "Anna")
            repo = db.per_calendario(db.calendario_di_utente(1).id)
            repo.imposta_sigla("S", [])
            db.chiudi()
            db = Database(percorso)                                # nuovo avvio
            repo = db.per_calendario(db.calendario_di_utente(1).id)
            self.assertEqual(repo.sigle()["S"], ())
            db.chiudi()
