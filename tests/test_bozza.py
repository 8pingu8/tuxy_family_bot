import unittest

from tux_bot.bozza import Bozza, CellaBozza, applica_correzioni


def bozza(**celle):
    """Dicembre 2026 vuoto, con le celle date (es. g28=("S2", "", True))."""
    lista = [CellaBozza(g) for g in range(1, 32)]
    for chiave, (alta, bassa, dubbia) in celle.items():
        c = lista[int(chiave[1:]) - 1]
        c.alta, c.bassa, c.dubbia = alta, bassa, dubbia
        c.alternative = ["S2"] if dubbia else []
    return Bozza("Barengo", 2026, 12, lista)


class TestCorrezioni(unittest.TestCase):
    def test_esempi_della_guida(self):
        b = bozza(g28=("S2", "", True), g29=("Nr", "", True))
        n, non_capite = applica_correzioni(b, "28 vuoto\n29 / Nr\n5 cMC / PC")
        self.assertEqual((n, non_capite), (3, []))
        self.assertEqual((b.celle[27].alta, b.celle[27].bassa), ("", ""))
        self.assertEqual((b.celle[28].alta, b.celle[28].bassa), ("", "Nr"))
        self.assertEqual((b.celle[4].alta, b.celle[4].bassa), ("cMC", "PC"))
        # le celle corrette non sono piu' dubbie
        self.assertEqual(b.giorni_dubbi(), [])
        self.assertTrue(b.corretta)

    def test_separatori_e_forme_diverse(self):
        b = bozza()
        n, non_capite = applica_correzioni(b, "3 S2; 10: Gm, giorno 11 No P ,  12 -")
        self.assertEqual((n, non_capite), (4, []))
        self.assertEqual(b.celle[2].alta, "S2")
        self.assertEqual(b.celle[9].alta, "Gm")
        self.assertEqual(b.celle[10].alta, "No P")
        self.assertEqual((b.celle[11].alta, b.celle[11].bassa), ("", ""))

    def test_voci_non_capite_non_toccano_la_bozza(self):
        b = bozza(g28=("S2", "", True))
        n, non_capite = applica_correzioni(b, "32 S2\nciao\n0 N\n28\n7 a/b/c\n9 <b>\n7 /")
        self.assertEqual(n, 0)
        self.assertEqual(len(non_capite), 7)
        self.assertEqual(b.giorni_dubbi(), [28])  # nulla e' cambiato
        self.assertFalse(b.corretta)

    def test_una_voce_capita_e_una_no(self):
        b = bozza()
        n, non_capite = applica_correzioni(b, "5 ST\npippo")
        self.assertEqual((n, non_capite), (1, ["pippo"]))

    def test_ultima_correzione_dello_stesso_giorno_vince(self):
        b = bozza()
        applica_correzioni(b, "5 ST\n5 S2")
        self.assertEqual(b.celle[4].alta, "S2")

    def test_giorno_oltre_la_fine_del_mese(self):
        b = Bozza("X", 2026, 11, [CellaBozza(g) for g in range(1, 31)])  # novembre: 30 giorni
        self.assertEqual(applica_correzioni(b, "31 N"), (0, ["31 N"]))
        # "285" non diventa "giorno 28, sigla 5"
        self.assertEqual(applica_correzioni(bozza(), "285"), (0, ["285"]))


class TestSerializzazione(unittest.TestCase):
    def test_giro_completo_in_json(self):
        b = bozza(g28=("S2", "Rip", True))
        b.avvisi, b.corretta = ["x"], True
        uguale = Bozza.da_json(b.a_json())
        self.assertEqual(uguale, b)

    def test_righe_turni(self):
        b = bozza(g1=("ST", "", False), g5=("cMC", "PC", False), g16=("", "Nr", False))
        self.assertEqual(
            b.righe_turni(),
            [("2026-12-01", 1, "ST"), ("2026-12-05", 1, "cMC"), ("2026-12-05", 2, "PC"), ("2026-12-16", 2, "Nr")],
        )
        self.assertEqual(b.giorni_con_turni(), 3)

    def test_la_persona_e_il_ruolo_non_il_nome(self):
        self.assertEqual(Bozza("Germanò", 2026, 12, [], ruolo="mamma").persona, "mamma")


if __name__ == "__main__":
    unittest.main()
