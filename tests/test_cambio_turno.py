import datetime as dt
import unittest

from tux_bot.cambio_turno import interpreta_giorno_fascia, opzioni_sigla, proponi_cambi, turno_da_lasciare
from tux_bot.impegni import Impegno

OGGI = dt.date(2026, 12, 13)
SIGLE = {"Gp": ("pomeriggio",), "Rip": ("pomeriggio",), "GN": ("pomeriggio", "notte"), "M": ("mattino",), "R": ()}


def turno(ruolo, giorno, sigla, pos=1):
    return {"ruolo": ruolo, "data": dt.date(2026, 12, giorno).isoformat(), "posizione": pos, "sigla": sigla}


class TestCambioTurno(unittest.TestCase):
    def test_turno_da_lasciare(self):
        turni = [turno("mamma", 15, "Gp"), turno("mamma", 16, "GN"), turno("mamma", 17, "XX")]
        d = lambda n: dt.date(2026, 12, n)
        self.assertEqual(turno_da_lasciare(turni, SIGLE, "mamma", d(15), "pomeriggio"), "Gp")
        self.assertIsNone(turno_da_lasciare(turni, SIGLE, "mamma", d(15), "mattino"))        # non copre quella fascia
        self.assertIsNone(turno_da_lasciare(turni, SIGLE, "mamma", d(16), "pomeriggio"))     # tocca la notte
        self.assertIsNone(turno_da_lasciare(turni, SIGLE, "mamma", d(17), "pomeriggio"))     # sigla non spiegata
        self.assertIsNone(turno_da_lasciare(turni, SIGLE, "mamma", d(15), "notte"))
        self.assertIsNone(turno_da_lasciare(turni, SIGLE, "papa", d(15), "pomeriggio"))

    def _proposte(self, turni, impegni, coperture=(), bimbi=("figlio1",)):
        return proponi_cambi(turni, impegni, SIGLE, list(coperture), list(bimbi), "mamma",
                             dt.date(2026, 12, 15), "pomeriggio", OGGI)

    def test_propone_solo_giorni_sicuri(self):
        turni = [turno("mamma", 15, "Gp"), turno("papa", 15, "Rip"),
                 turno("papa", 17, "Rip"),            # il 17 pomeriggio papa lavora: se ci va anche mamma...
                 turno("papa", 18, "XX"),             # sigla non spiegata
                 turno("mamma", 19, "Gp")]            # mamma lavora gia'
        impegni = [Impegno(dt.date(2026, 12, 15), "17:00", 120, "figlio1", "calcio"),
                   Impegno(dt.date(2026, 12, 17), "15:00", 60, "figlio1", "nuoto")]
        p = self._proposte(turni, impegni)
        self.assertIn((dt.date(2026, 12, 16), "pomeriggio"), p)
        self.assertIn((dt.date(2026, 12, 17), "mattino"), p)            # papa lavora solo il pomeriggio
        self.assertNotIn((dt.date(2026, 12, 17), "pomeriggio"), p)      # nessuno a casa durante il nuoto: nuovo buco
        self.assertNotIn((dt.date(2026, 12, 18), "pomeriggio"), p)      # non so se papa e' libero
        self.assertNotIn((dt.date(2026, 12, 19), "pomeriggio"), p)      # lei lavora gia'
        self.assertNotIn((dt.date(2026, 12, 15), "pomeriggio"), p)      # il turno che lascia
        self.assertTrue(all(f != "notte" and d >= OGGI and d.month == 12 for d, f in p))
        self.assertLessEqual(len(p), 10)
        self.assertEqual(p, sorted(p))

    def test_giorno_gia_coperto_va_bene(self):
        from tux_bot.buchi import CONFERMATA, Copertura, TUTTI
        from tux_bot.timeline import intervallo_fascia
        turni = [turno("mamma", 15, "Gp"), turno("papa", 15, "Rip"), turno("papa", 17, "Rip")]
        impegni = [Impegno(dt.date(2026, 12, 15), "17:00", 120, "figlio1", "calcio"),
                   Impegno(dt.date(2026, 12, 17), "15:00", 60, "figlio1", "nuoto")]
        dal, al = intervallo_fascia(dt.date(2026, 12, 17), "pomeriggio")
        coperta = Copertura(1, TUTTI, dt.date(2026, 12, 17), "pomeriggio", dal, al, "Nonni", "", CONFERMATA)
        self.assertIn((dt.date(2026, 12, 17), "pomeriggio"), self._proposte(turni, impegni, [coperta]))

    def test_se_lasciare_il_turno_non_basta(self):
        turni = [turno("mamma", 15, "Gp"), turno("papa", 15, "Rip")]
        impegni = [Impegno(dt.date(2026, 12, 15), "16:00", 60, "mamma", "visita")]    # e' occupata comunque
        self.assertIsNone(self._proposte(turni, impegni))

    def test_sigla_del_turno_nuovo(self):
        self.assertEqual(opzioni_sigla("Gp", "pomeriggio", SIGLE), ["Gp"])
        self.assertEqual(opzioni_sigla("Gp", "mattino", SIGLE), ["M"])
        self.assertEqual(opzioni_sigla("Gp", "pomeriggio", {**SIGLE, "Gp": ("pomeriggio", "notte")}), ["Rip"])
        self.assertEqual(opzioni_sigla("Gp", "mattino", {"Gp": ("pomeriggio",)}), ["mattino"])
        self.assertEqual(opzioni_sigla("mattino", "mattino", {}), ["mattino"])

    def test_giorno_e_fascia_scritti_a_mano(self):
        mese = dt.date(2026, 12, 1)
        self.assertEqual(interpreta_giorno_fascia("22 mattino", mese, OGGI), (dt.date(2026, 12, 22), "mattino"))
        self.assertEqual(interpreta_giorno_fascia("Il 22/12 di sera", mese, OGGI), (dt.date(2026, 12, 22), "pomeriggio"))
        self.assertEqual(interpreta_giorno_fascia("5 gennaio pomeriggio", mese, OGGI), (dt.date(2027, 1, 5), "pomeriggio"))
        self.assertEqual(interpreta_giorno_fascia("5 gennaio pomeriggio", dt.date(2027, 1, 1), OGGI),
                         (dt.date(2027, 1, 5), "pomeriggio"))
        for frase in ("22 notte", "22", "mattino", "31 febbraio mattino", "5 mattino", "40 mattino"):
            self.assertIsInstance(interpreta_giorno_fascia(frase, mese, OGGI), str, frase)


if __name__ == "__main__":
    unittest.main()
