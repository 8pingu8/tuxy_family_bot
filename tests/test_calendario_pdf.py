import datetime as dt
import unittest

from tux_bot.buchi import APERTO, CONFERMATA, PROPOSTA, Buco
from tux_bot.calendario_pdf import DatiStampa, genera_pdf, pulito, sigle_persone, stato_conflitti
from tux_bot.famiglia import Persona
from tux_bot.timeline import costruisci_giorni
from tux_bot.viste import giorni_della_vista


def famiglia(m="Giulia", p="Rip", f1="Nora", f2="Nico"):
    return {"mamma": Persona("mamma", m), "papa": Persona("papa", p),
            "figlio1": Persona("figlio1", f1), "figlio2": Persona("figlio2", f2)}


def buco(stato, giorno=1, fascia="notte", figlio="figlio1"):
    d = dt.date(2027, 1, giorno)
    return Buco(figlio, d, fascia, dt.datetime.combine(d, dt.time(22)), dt.datetime.combine(d, dt.time(23)), stato=stato)


class TestCalendarioPdf(unittest.TestCase):
    def test_sigle_diverse_e_corte(self):
        self.assertEqual(sigle_persone(famiglia()), {"mamma": "G", "papa": "R", "figlio1": "No", "figlio2": "Ni"})
        s = sigle_persone(famiglia("Anna", "Andrea", "Luca", "Lisa"))
        self.assertEqual(len(set(s.values())), 4)
        self.assertEqual(sigle_persone(famiglia("Anna", "Anna", "A", "A")).keys(), {"mamma", "papa", "figlio1", "figlio2"})

    def test_emoji_tolte(self):
        self.assertEqual(pulito("Dentista 😀  ore  18"), "Dentista ore 18")

    def test_frase_di_stato(self):
        bimbi = ["figlio1"]
        self.assertEqual(stato_conflitti([], bimbi), ("Nessun conflitto", False))
        self.assertEqual(stato_conflitti([buco(CONFERMATA)], bimbi),
                         ("Nessun conflitto aperto: tutti risolti (1)", False))
        frase, da_fare = stato_conflitti([buco(APERTO), buco(APERTO, figlio="figlio2"), buco(PROPOSTA, 2)], bimbi)
        self.assertTrue(da_fare)
        self.assertEqual(frase, "DA SISTEMARE: 1 senza nessuno, 1 da confermare")   # i due bimbi nella stessa fascia contano una volta
        self.assertTrue(stato_conflitti([], [])[1])                                    # senza nomi dei bimbi non controllo

    def test_pdf_di_un_mese_vuoto_e_di_uno_lungo(self):
        for mese in (dt.date(2027, 2, 1), dt.date(2026, 8, 1)):        # 4 settimane / 6 settimane
            date = giorni_della_vista("m", mese)
            giorni = costruisci_giorni(date, [], [], {})
            pdf = genera_pdf(DatiStampa(mese, famiglia(), giorni, [], [], [], ["figlio1"]))
            self.assertTrue(pdf.startswith(b"%PDF"))

    def test_promemoria_su_piu_pagine(self):
        from tux_bot.impegni import Impegno
        mese = dt.date(2026, 12, 1)
        giorni = costruisci_giorni(giorni_della_vista("m", mese), [], [], {})
        tanti = [Impegno(dt.date(2026, 12, 1 + n % 28), "10:00", 30, None, f"Cosa {n} " + "x" * 200) for n in range(120)]
        pdf = genera_pdf(DatiStampa(mese, famiglia(), giorni, tanti, [], [], []))
        self.assertGreaterEqual(pdf.count(b"/Type /Page\n"), 3)        # calendario + almeno due di promemoria


if __name__ == "__main__":
    unittest.main()
