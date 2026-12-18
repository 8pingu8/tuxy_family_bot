import datetime as dt
import unittest

from tux_bot.famiglia import Persona, famiglia_vuota
from tux_bot.formato import SIGLE_INIZIALI
from tux_bot.impegni import Impegno
from tux_bot.modifiche import (
    MAX_OPERAZIONI, Operazione, messaggio_fatto, messaggio_riepilogo, prepara, testo_conferma_modifiche,
)

OGGI = dt.date(2026, 12, 13)  # domenica


def fam():
    f = famiglia_vuota()
    f["mamma"] = Persona("mamma", "Anna")
    f["papa"] = Persona("papa", "Mario")
    return f


NOTI = {
    5: Impegno(dt.date(2026, 12, 18), "18:00", 60, "papa", "dentista"),
    6: Impegno(dt.date(2026, 12, 18), "20:00", 60, "papa", "dentista bis"),
}
SIGLE = {("mamma", dt.date(2026, 12, 23)): ["S", "Gp", "8-20"]}
SIGLE_NOTE = {**SIGLE_INIZIALI, "8-20": ("mattino", "pomeriggio")}


def vai(*ops, destinatario=None, noti=NOTI):
    return prepara(list(ops), OGGI, destinatario, fam(), noti, lambda r, d: SIGLE.get((r, d), []), SIGLE_NOTE)


class TestPrepara(unittest.TestCase):
    def test_niente_e_troppe_operazioni(self):
        self.assertIn("Non ho capito cosa vuoi cambiare", vai().messaggio)
        e = vai(*[Operazione("aggiungi_impegno", giorno=15, ora="10:00", titolo="x")] * (MAX_OPERAZIONI + 1))
        self.assertIn("Troppe cose", e.messaggio)

    def test_aggiungi_impegno_usa_le_regole_di_sempre(self):
        e = vai(Operazione("aggiungi_impegno", giorno=15, ora="18:00", persona="papa", titolo="dentista"))
        (p,) = e.passi
        self.assertEqual((p["t"], p["data"], p["durata"], p["persona"]), ("aggiungi_impegno", "2026-12-15", 60, "papa"))
        self.assertEqual(p["testo"], "👨 Mario · Mar 15 dic · 18:00–19:00 · dentista")

    def test_il_pulsante_vale_piu_del_testo(self):
        e = vai(Operazione("aggiungi_impegno", giorno=15, ora="18:00", persona="figlio1", titolo="x"), destinatario="mamma")
        self.assertEqual(e.passi[0]["persona"], "mamma")

    def test_dati_mancanti_chiedono_e_aspettano(self):
        e = vai(Operazione("aggiungi_impegno", giorno=15, titolo="dentista"))
        self.assertEqual((e.passi, e.messaggio, e.aspetta), ([], "A che ora?", True))
        e = vai(Operazione("aggiungi_impegno", giorno=15, ora="18:00", titolo="a"),
                Operazione("aggiungi_impegno", giorno=16, titolo="spesa"))
        self.assertEqual(e.messaggio, "Per «spesa»: a che ora?")

    def test_togli_impegno_trovato_mancante_e_ambiguo(self):
        e = vai(Operazione("togli_impegno", impegno_ids=[5], titolo="dentista"))
        self.assertEqual(e.passi, [{"t": "togli_impegno", "id": 5, "testo": "👨 Mario · Ven 18 dic · 18:00–19:00 · dentista"}])
        e = vai(Operazione("togli_impegno", impegno_ids=[99], titolo="cinema"))
        self.assertEqual(e.passi, [])
        self.assertIn("Non trovo l'impegno «cinema»", e.avvisi[0])
        self.assertIn("Non c'è niente da cambiare", e.messaggio)
        e = vai(Operazione("togli_impegno", impegno_ids=[5, 6], titolo="dentista"))
        self.assertEqual(e.passi, [])
        self.assertIn("ne trovo più d'uno", e.avvisi[0])
        self.assertIn("dentista bis", e.avvisi[0])

    def test_lo_stesso_impegno_due_volte_si_toglie_una_volta(self):
        e = vai(Operazione("togli_impegno", impegno_ids=[5]), Operazione("togli_impegno", impegno_ids=[5]))
        self.assertEqual(len(e.passi), 1)

    def test_togli_turno_tutto_il_giorno_o_solo_una_fascia(self):
        e = vai(Operazione("togli_turno", persona="mamma", giorno=23))
        self.assertEqual(e.passi[0]["sigle"], ["S", "Gp", "8-20"])
        self.assertEqual(e.passi[0]["testo"], "Turno 👩 Anna · Mer 23 dic · S, Gp, 8-20")
        e = vai(Operazione("togli_turno", persona="mamma", giorno=23, fasce=["pomeriggio"]))
        self.assertEqual(e.passi[0]["sigle"], ["Gp", "8-20"])  # 8-20 occupa mattino e pomeriggio
        e = vai(Operazione("togli_turno", persona="mamma", giorno=23, fasce=["notte"]))
        self.assertEqual(e.passi, [])
        self.assertIn("Non ho turni di Anna del Mer 23 dic in notte", e.avvisi[0])
        e = vai(Operazione("togli_turno", persona="papa", giorno=23))
        self.assertIn("Non ho turni di Mario", e.avvisi[0])

    def test_aggiungi_turno(self):
        e = vai(Operazione("aggiungi_turno", persona="mamma", giorno=21, fasce=["mattino", "mattino", "pomeriggio"]))
        (p,) = e.passi
        self.assertEqual((p["ruolo"], p["nome"], p["data"], p["fasce"]), ("mamma", "Anna", "2026-12-21", ["mattino", "pomeriggio"]))
        self.assertEqual(p["testo"], "Turno 👩 Anna · Lun 21 dic · ✏️ mattino, ✏️ pomeriggio")

    def test_turni_chiedono_chi_quando_e_la_fascia(self):
        e = vai(Operazione("aggiungi_turno", giorno=21, fasce=["mattino"]))
        self.assertEqual((e.messaggio, e.aspetta), ("Di chi è il turno, mamma o papà?", True))
        e = vai(Operazione("aggiungi_turno", giorno=21, fasce=["mattino"]), destinatario="papa")
        self.assertEqual(e.passi[0]["ruolo"], "papa")
        e = vai(Operazione("aggiungi_turno", persona="mamma", fasce=["mattino"]))
        self.assertEqual((e.messaggio, e.aspetta), ("Per quale giorno?", True))
        e = vai(Operazione("aggiungi_turno", persona="mamma", giorno=21))
        self.assertTrue(e.aspetta)
        self.assertIn("quale fascia", e.messaggio)

    def test_turni_dei_figli_e_persona_sconosciuta(self):
        e = vai(Operazione("aggiungi_turno", persona="figlio1", giorno=21, fasce=["notte"]))
        self.assertIn("solo di mamma e papà", e.messaggio)
        e = vai(Operazione("togli_turno", persona_sconosciuta="Giulia", giorno=21))
        self.assertIn("Non conosco «Giulia»", e.messaggio)
        self.assertFalse(e.aspetta)

    def test_esempio_di_lorenzo(self):
        e = vai(Operazione("togli_turno", persona="mamma", giorno=23),
                Operazione("aggiungi_turno", persona="mamma", giorno=21, fasce=["mattino"]))
        self.assertEqual([p["t"] for p in e.passi], ["togli_turno", "aggiungi_turno"])
        testo = messaggio_riepilogo(e.passi, e.avvisi)
        self.assertIn("➖ Turno 👩 Anna · Mer 23 dic · S, Gp, 8-20", testo)
        self.assertIn("➕ Turno 👩 Anna · Lun 21 dic · ✏️ mattino", testo)
        self.assertTrue(testo.endswith("Se è giusto, premi Conferma."))

    def test_riepilogo_con_avvisi_e_messaggio_finale(self):
        e = vai(Operazione("aggiungi_impegno", giorno=15, ora="18:00", titolo="x"),
                Operazione("togli_impegno", impegno_ids=[99], titolo="cinema"))
        testo = messaggio_riepilogo(e.passi, e.avvisi)
        self.assertIn("❔ Non trovo l'impegno «cinema»", testo)
        fatto = messaggio_fatto(e.passi, [])
        self.assertTrue(fatto.startswith("Fatto:\n✅ ➕ Impegno"))
        self.assertIn("↩️ già a posto: ➕ Impegno", messaggio_fatto(e.passi, [0]))

    def test_messaggio_di_conferma_breve(self):
        self.assertEqual(testo_conferma_modifiche([{}], []), "✅ Fatto: 1 modifica salvata.")
        self.assertEqual(testo_conferma_modifiche([{}] * 3, [1]), "✅ Fatto: 2 modifiche salvate. 1 era già a posto.")
        self.assertEqual(testo_conferma_modifiche([{}] * 3, [0, 2]), "✅ Fatto: 1 modifica salvata. 2 erano già a posto.")


if __name__ == "__main__":
    unittest.main()
