import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from tux_bot.confronto import leggi_con_conferma
from tux_bot.bozza import Bozza
from tux_bot.formato import messaggio_bozza, riga_consumo
from tux_bot.lettura_tabella import ErroreLettura
from tux_bot.modelli import Cella, LetturaTabella, RigaDipendente, UsoToken, seleziona_riga


def lettura(valori: dict[int, str], etichetta="3 Barengo", uso=(1000, 500), colori=None):
    """Una lettura di dicembre 2026 con i turni dati (giorno -> 'alta' o 'alta/bassa'); gli altri giorni vuoti."""
    colori = colori or {}
    celle = []
    for g in range(1, 32):
        testo = valori.get(g, "")
        alta, _, bassa = testo.partition("/")
        celle.append(Cella(g, alta, bassa, colori.get(g, "")))
    costo = (uso[0] * 2 + uso[1] * 10) / 1e6
    return LetturaTabella(
        12, 2026, {}, [RigaDipendente(etichetta, celle)], "", UsoToken(uso[0], uso[1], costo), ["2 Baldi", etichetta]
    )


def esegui(*esiti, cognome="Barengo"):
    lettore = SimpleNamespace(leggi_tabella=AsyncMock(side_effect=list(esiti)))
    risultato = asyncio.run(leggi_con_conferma(lettore, b"img", "image/jpeg", cognome))
    return risultato, lettore


class TestConfronto(unittest.TestCase):
    def test_due_letture_concordano(self):
        r, lettore = esegui(lettura({1: "ST", 5: "cMC/PC"}), lettura({1: "ST", 5: "cMC/PC"}))
        self.assertEqual(lettore.leggi_tabella.await_count, 2)  # nessuna terza lettura
        self.assertEqual((r.n_letture, r.chiamate), (2, 2))
        riga = r.righe[0]
        self.assertTrue(all(not c.da_controllare for c in riga.celle))
        self.assertEqual(len(riga.celle), 31)
        testo = messaggio_bozza(Bozza.da_lettura(r, riga))
        self.assertIn("✅ Le letture concordano su tutte le celle", testo)
        self.assertIn("Consumo totale (2 chiamate a Claude): 2.000 token in ingresso, 1.000 in uscita", riga_consumo(r))

    def test_disaccordo_risolto_con_terza_lettura_a_maggioranza(self):
        a = lettura({1: "ST", 28: "S2"})
        b = lettura({1: "ST"})
        c = lettura({1: "ST"})
        r, lettore = esegui(a, b, c)
        self.assertEqual(lettore.leggi_tabella.await_count, 3)
        celle = {x.giorno: x for x in r.righe[0].celle}
        self.assertEqual(celle[28].riga_alta, "")  # 2 letture su 3 dicono "vuota"
        self.assertTrue(celle[28].da_controllare)
        self.assertEqual(celle[28].alternative, ["S2"])
        self.assertFalse(celle[1].da_controllare)
        testo = messaggio_bozza(Bozza.da_lettura(r, r.righe[0]))
        self.assertIn("Lun 28 · — ❓ (altra lettura: S2)", testo)
        self.assertIn("❓ 1 celle da controllare (giorni 28)", testo)
        self.assertEqual(r.chiamate, 3)

    def test_cambia_solo_la_riga_alta_o_bassa_non_e_un_dubbio(self):
        # il caso di lunedi' 7 nel log: "cNC" in alto per una lettura, in basso per le altre
        r, lettore = esegui(lettura({7: "cNC", 9: "ST"}), lettura({7: "/cNC", 9: "ST"}))
        self.assertEqual(lettore.leggi_tabella.await_count, 2)  # nessuna terza lettura
        c = {x.giorno: x for x in r.righe[0].celle}[7]
        self.assertFalse(c.da_controllare)
        self.assertEqual(c.alternative, [])
        self.assertEqual((c.riga_alta, c.riga_bassa), ("cNC", ""))  # vale la prima lettura
        self.assertIn("✅ Le letture concordano", messaggio_bozza(Bozza.da_lettura(r, r.righe[0])))

    def test_due_sigle_in_ordine_diverso_restano_un_dubbio(self):
        r, lettore = esegui(lettura({9: "MC/PC"}), lettura({9: "PC/MC"}), lettura({9: "MC/PC"}))
        self.assertEqual(lettore.leggi_tabella.await_count, 3)
        c = {x.giorno: x for x in r.righe[0].celle}[9]
        self.assertTrue(c.da_controllare)
        self.assertEqual((c.riga_alta, c.riga_bassa, c.alternative), ("MC", "PC", ["PC / MC"]))

    def test_dubbio_vero_resta_ma_non_per_la_sola_posizione(self):
        # come nel log: 7 solo posizione (non conta), 8 vuota contro "r" (conta)
        a = lettura({7: "cNC", 8: "r"})
        b = lettura({7: "/cNC"})
        c = lettura({7: "/cNC", 8: "r"})
        r, lettore = esegui(a, b, c)
        dubbie = [x.giorno for x in r.righe[0].celle if x.da_controllare]
        self.assertEqual(dubbie, [8])
        self.assertEqual(lettore.leggi_tabella.await_count, 3)

    def test_tre_letture_tutte_diverse(self):
        r, _ = esegui(lettura({29: "Nr"}), lettura({29: "S2"}), lettura({29: "r"}))
        c = {x.giorno: x for x in r.righe[0].celle}[29]
        self.assertTrue(c.da_controllare)
        self.assertEqual(c.riga_alta, "Nr")  # nessuna maggioranza: vale la prima
        self.assertEqual(sorted(c.alternative), ["S2", "r"])

    def test_cella_confermata_dalle_prime_due_non_cambia_con_la_terza(self):
        # giorno 3 concorde nelle prime due; la terza (chiamata per il giorno 28) dice altro
        r, _ = esegui(lettura({3: "S2", 28: "S2"}), lettura({3: "S2"}), lettura({3: "ST"}))
        celle = {x.giorno: x for x in r.righe[0].celle}
        self.assertEqual(celle[3].riga_alta, "S2")
        self.assertFalse(celle[3].da_controllare)

    def test_una_lettura_fallita_viene_ripetuta(self):
        r, lettore = esegui(lettura({1: "ST"}), ErroreLettura("troncata"), lettura({1: "ST"}))
        self.assertEqual(lettore.leggi_tabella.await_count, 3)
        self.assertEqual(r.n_letture, 2)
        self.assertNotIn("Una sola lettura", messaggio_bozza(Bozza.da_lettura(r, r.righe[0])))

    def test_una_sola_lettura_valida_lo_dice(self):
        r, _ = esegui(lettura({1: "ST"}), ErroreLettura("x"), ErroreLettura("y"))
        self.assertEqual(r.n_letture, 1)
        testo = messaggio_bozza(Bozza.da_lettura(r, r.righe[0]))
        self.assertIn("⚠️ Una sola lettura valida", testo)

    def test_tutte_fallite(self):
        with self.assertRaises(ErroreLettura) as ctx:
            esegui(ErroreLettura("a"), ErroreLettura("b"), ErroreLettura("Boom"))
        self.assertEqual(str(ctx.exception), "Boom")

    def test_riga_non_trovata_non_fa_la_terza_lettura(self):
        r, lettore = esegui(lettura({}, "19 Sacco"), lettura({}, "19 Sacco"), cognome="Sanci")
        self.assertEqual(lettore.leggi_tabella.await_count, 2)
        self.assertIsNone(seleziona_riga(r, cognome="Sanci"))
        self.assertEqual(r.chiamate, 2)
        self.assertEqual(r.uso.token_ingresso, 2000)

    def test_una_lettura_con_la_riga_e_una_senza_chiama_la_terza(self):
        r, lettore = esegui(lettura({1: "ST"}), lettura({}, "19 Sacco"), lettura({1: "ST"}))
        self.assertEqual(lettore.leggi_tabella.await_count, 3)
        self.assertEqual(r.n_letture, 2)

    def test_colore_non_causa_disaccordo(self):
        r, lettore = esegui(
            lettura({9: "Gm"}, colori={9: "giallo"}), lettura({9: "Gm"}, colori={9: "arancione"})
        )
        self.assertEqual(lettore.leggi_tabella.await_count, 2)
        c = {x.giorno: x for x in r.righe[0].celle}[9]
        self.assertFalse(c.da_controllare)
        self.assertEqual(c.colore, "giallo")  # preso dalla prima lettura

    def test_giorni_mai_restituiti_finiscono_nei_dubbi(self):
        a = lettura({1: "ST"})
        a.righe[0].celle = [c for c in a.righe[0].celle if c.giorno != 31]
        b = lettura({1: "ST"})
        b.righe[0].celle = [c for c in b.righe[0].celle if c.giorno != 31]
        r, _ = esegui(a, b)
        self.assertIn("Giorni mai restituiti da nessuna lettura: 31", r.dubbi)


if __name__ == "__main__":
    unittest.main()
