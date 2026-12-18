import datetime as dt
import unittest

from tux_bot.formato import SIGLE_INIZIALI
from tux_bot.impegni import Impegno
from tux_bot.timeline import (
    LIBERO, OCCUPATO, SCONOSCIUTO, costruisci_giorni, e_manuale, fasce_della_sigla, fasce_toccate,
)

D = dt.date(2026, 12, 15)  # martedi'


def t(ruolo, giorno, sigla, pos=1):
    return {"ruolo": ruolo, "data": f"2026-12-{giorno:02d}", "posizione": pos, "sigla": sigla}


def un_giorno(turni=(), impegni=(), data=D, sigle=SIGLE_INIZIALI):
    (g,) = costruisci_giorni([data], list(turni), list(impegni), sigle)
    return g


class TestFasce(unittest.TestCase):
    def test_sigle_note_e_manuali(self):
        s = {**SIGLE_INIZIALI, "r": (), "8-20": ("mattino", "pomeriggio")}
        self.assertEqual(fasce_della_sigla("S", s), ("mattino",))
        self.assertEqual(fasce_della_sigla("Gp", s), ("pomeriggio",))
        self.assertEqual(fasce_della_sigla("N", s), ("notte",))
        self.assertEqual(fasce_della_sigla("r", s), ())                       # libero, ma spiegata
        self.assertEqual(fasce_della_sigla("8-20", s), ("mattino", "pomeriggio"))
        self.assertIsNone(fasce_della_sigla("ST", s))
        self.assertIsNone(fasce_della_sigla("s", s))  # maiuscole e minuscole contano
        self.assertEqual(fasce_della_sigla("mattino", {}), ("mattino",))
        self.assertTrue(e_manuale("notte"))
        self.assertFalse(e_manuale("N"))

    def test_sigla_spiegata_dal_calendario_cambia_la_timeline(self):
        turni = [t("mamma", 15, "ST")]
        g = un_giorno(turni)
        self.assertEqual(g.sconosciute, {"ST"})
        self.assertEqual(g.fasce["mattino"].genitori["mamma"], SCONOSCIUTO)
        g = un_giorno(turni, sigle={**SIGLE_INIZIALI, "ST": ("pomeriggio", "notte")})
        self.assertEqual(g.sconosciute, set())
        self.assertEqual([g.fasce[f].genitori["mamma"] for f in ("mattino", "pomeriggio", "notte")],
                         [LIBERO, OCCUPATO, OCCUPATO])
        g = un_giorno(turni, sigle={**SIGLE_INIZIALI, "ST": ()})  # libero: riposo, ferie
        self.assertEqual([g.fasce[f].genitori["mamma"] for f in ("mattino", "pomeriggio", "notte")], [LIBERO] * 3)

    def test_impegno_dentro_una_fascia(self):
        i = Impegno(D, "17:00", 120, "figlio1", "calcio")
        self.assertEqual(fasce_toccate(i), [(D, "pomeriggio")])

    def test_confini_delle_fasce(self):
        self.assertEqual(fasce_toccate(Impegno(D, "14:00", 60, None, "x")), [(D, "pomeriggio")])
        self.assertEqual(fasce_toccate(Impegno(D, "13:00", 60, None, "x")), [(D, "mattino")])
        self.assertEqual(fasce_toccate(Impegno(D, "13:30", 60, None, "x")), [(D, "mattino"), (D, "pomeriggio")])

    def test_impegno_che_attraversa_piu_fasce_e_la_mezzanotte(self):
        i = Impegno(D, "21:00", 180, None, "cena")
        self.assertEqual(fasce_toccate(i), [(D, "pomeriggio"), (D, "notte")])

    def test_dopo_mezzanotte_cade_nella_notte_di_ieri(self):
        i = Impegno(D, "02:00", 60, None, "x")
        self.assertEqual(fasce_toccate(i), [(D - dt.timedelta(days=1), "notte")])
        i = Impegno(D, "06:00", 60, None, "x")
        self.assertEqual(fasce_toccate(i), [(D, "mattino")])


class TestGiorno(unittest.TestCase):
    def test_turno_occupa_solo_la_sua_fascia(self):
        g = un_giorno([t("mamma", 15, "S")])
        self.assertEqual([g.fasce[f].genitori["mamma"] for f in ("mattino", "pomeriggio", "notte")],
                         [OCCUPATO, LIBERO, LIBERO])
        self.assertEqual(g.fasce["mattino"].simbolo, "🟡")
        self.assertEqual(g.fasce["pomeriggio"].simbolo, "🟢")

    def test_due_turni_nello_stesso_giorno(self):
        g = un_giorno([t("mamma", 15, "S", 1), t("mamma", 15, "Gp", 2)])
        self.assertEqual(g.sigle["mamma"], ["S", "Gp"])
        self.assertEqual(g.fasce["mattino"].genitori["mamma"], OCCUPATO)
        self.assertEqual(g.fasce["pomeriggio"].genitori["mamma"], OCCUPATO)

    def test_entrambi_occupati_e_simbolo_rosso(self):
        g = un_giorno([t("mamma", 15, "Gp"), t("papa", 15, "Rip")])
        self.assertEqual(g.fasce["pomeriggio"].simbolo, "🔴")

    def test_senza_turni_salvati_tutto_libero_anche_a_mese_mai_caricato(self):
        g = un_giorno([t("mamma", 16, "S")])  # il giorno 15 nessuno ha niente, il papa' non ha mai caricato niente
        self.assertEqual([g.fasce[f].simbolo for f in ("mattino", "pomeriggio", "notte")], ["🟢"] * 3)
        self.assertEqual(g.sigle, {"mamma": [], "papa": []})

    def test_sigla_sconosciuta_non_dice_ne_libero_ne_occupato(self):
        g = un_giorno([t("mamma", 15, "ST"), t("papa", 15, "S")])
        self.assertEqual([g.fasce[f].genitori["mamma"] for f in ("mattino", "pomeriggio", "notte")],
                         [SCONOSCIUTO] * 3)
        # ma una sigla nota continua a occupare la sua fascia
        g = un_giorno([t("mamma", 15, "ST", 1), t("mamma", 15, "Gp", 2)])
        self.assertEqual(g.fasce["pomeriggio"].genitori["mamma"], OCCUPATO)
        self.assertEqual(g.fasce["mattino"].genitori["mamma"], SCONOSCIUTO)

    def test_turno_scritto_a_mano(self):
        g = un_giorno([t("mamma", 15, "mattino")])
        self.assertEqual(g.fasce["mattino"].genitori["mamma"], OCCUPATO)

    def test_impegno_di_un_genitore_lo_occupa(self):
        g = un_giorno([t("mamma", 16, "S")], [Impegno(D, "16:00", 60, "papa", "dentista")])
        self.assertEqual(g.fasce["pomeriggio"].genitori["papa"], OCCUPATO)

    def test_impegno_dei_figli_non_occupa_i_genitori_ma_va_gestito(self):
        g = un_giorno([], [Impegno(D, "17:00", 120, "figlio1", "calcio")])
        f = g.fasce["pomeriggio"]
        self.assertEqual(f.genitori, {"mamma": LIBERO, "papa": LIBERO})
        self.assertEqual([i.titolo for i in f.da_gestire], ["calcio"])
        self.assertFalse(f.conflitto)

    def test_conflitto_quando_nessun_genitore_e_libero(self):
        g = un_giorno([t("mamma", 15, "Gp"), t("papa", 15, "Rip")],
                      [Impegno(D, "17:00", 120, "figlio1", "calcio")])
        self.assertTrue(g.fasce["pomeriggio"].conflitto)
        self.assertEqual(g.conflitti, [g.fasce["pomeriggio"]])
        self.assertFalse(g.fasce["mattino"].conflitto)

    def test_impegno_per_tutti_conta_come_da_gestire(self):
        g = un_giorno([t("mamma", 15, "Gp"), t("papa", 15, "Gp")], [Impegno(D, "18:00", 60, None, "spesa")])
        self.assertTrue(g.fasce["pomeriggio"].conflitto)

    def test_un_solo_libero_basta_per_non_avere_conflitto(self):
        g = un_giorno([t("mamma", 15, "Gp")], [Impegno(D, "17:00", 60, "figlio2", "calcio")])
        self.assertFalse(g.fasce["pomeriggio"].conflitto)

    def test_con_un_genitore_sconosciuto_non_si_segnala_conflitto(self):
        g = un_giorno([t("mamma", 15, "Gp"), t("papa", 15, "ST")], [Impegno(D, "17:00", 60, "figlio1", "calcio")])
        self.assertFalse(g.fasce["pomeriggio"].conflitto)

    def test_impegni_del_giorno_ordinati_e_solo_quelli_che_iniziano_quel_giorno(self):
        a = Impegno(D, "18:00", 60, None, "b")
        b = Impegno(D, "09:00", 60, "mamma", "a")
        altro = Impegno(D + dt.timedelta(days=1), "09:00", 60, None, "domani")
        g = un_giorno([], [a, altro, b])
        self.assertEqual([i.titolo for i in g.impegni], ["a", "b"])

    def test_notte_attraversa_la_mezzanotte_nel_giorno_dopo(self):
        # impegno alle 23 del 15 che finisce all'1 del 16: tocca la notte del 15 e basta
        g15, g16 = costruisci_giorni([D, D + dt.timedelta(days=1)], [],
                                     [Impegno(D, "23:00", 120, "figlio1", "festa")], SIGLE_INIZIALI)
        self.assertEqual(len(g15.fasce["notte"].da_gestire), 1)
        self.assertEqual(g16.fasce["notte"].da_gestire, [])
        self.assertEqual(g16.fasce["mattino"].da_gestire, [])


if __name__ == "__main__":
    unittest.main()
