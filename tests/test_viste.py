import datetime as dt
import unittest

from tux_bot.famiglia import Persona, famiglia_vuota
from tux_bot.impegni import Impegno
from tux_bot.formato import SIGLE_INIZIALI
from tux_bot.timeline import costruisci_giorni
from tux_bot import viste

OGGI = dt.date(2026, 12, 15)  # martedi'


def t(ruolo, giorno, sigla, pos=1):
    return {"ruolo": ruolo, "data": f"2026-12-{giorno:02d}", "posizione": pos, "sigla": sigla}


def fam():
    f = famiglia_vuota()
    f["mamma"] = Persona("mamma", "Anna")
    f["papa"] = Persona("papa", "Mario")
    f["figlio1"] = Persona("figlio1", "Luca")
    return f


class TestDate(unittest.TestCase):
    def test_giorni_della_vista(self):
        self.assertEqual(viste.giorni_della_vista("g", OGGI), [OGGI])
        sett = viste.giorni_della_vista("s", OGGI)
        self.assertEqual((sett[0], sett[-1]), (dt.date(2026, 12, 14), dt.date(2026, 12, 20)))
        mese = viste.giorni_della_vista("m", OGGI)
        self.assertEqual((len(mese), mese[0], mese[-1]), (31, dt.date(2026, 12, 1), dt.date(2026, 12, 31)))
        self.assertEqual(len(viste.giorni_della_vista("m", dt.date(2028, 2, 10))), 29)

    def test_sposta(self):
        self.assertEqual(viste.sposta("g", OGGI, -1), dt.date(2026, 12, 14))
        self.assertEqual(viste.sposta("s", OGGI, 1), dt.date(2026, 12, 22))
        self.assertEqual(viste.sposta("m", OGGI, 1), dt.date(2027, 1, 1))
        self.assertEqual(viste.sposta("m", dt.date(2026, 1, 20), -1), dt.date(2025, 12, 1))


class TestTesti(unittest.TestCase):
    def giorni(self, vista, turni, impegni):
        return costruisci_giorni(viste.giorni_della_vista(vista, OGGI), turni, impegni, SIGLE_INIZIALI)

    def test_giorno_con_conflitto(self):
        imp = [Impegno(OGGI, "17:00", 120, "figlio1", "calcio"), Impegno(OGGI, "18:00", 60, None, "spesa")]
        (g,) = self.giorni("g", [t("mamma", 15, "Gp"), t("papa", 15, "Rip"), t("papa", 15, "ST", 2)], imp)
        testo = viste.testo_giorno(g, fam(), OGGI)
        self.assertIn("📅 Mar 15 dicembre (oggi)", testo)
        self.assertIn("👩 Anna · 👨 Mario", testo)
        self.assertIn("🌆 Pomeriggio  👩🔴 👨🔴  🔴", testo)
        self.assertIn("👩 Anna: Gp", testo)
        self.assertIn("👨 Mario: Rip · ST ⚪", testo)
        self.assertIn("🧒 Luca · 17:00–19:00 · calcio", testo)
        self.assertIn("👥 Tutti · 18:00–19:00 · spesa", testo)
        self.assertIn("⚪ = non so (sigla non ancora spiegata: /sigle)", testo)

    def test_giorno_tranquillo_senza_turni_del_papa(self):
        (g,) = costruisci_giorni([OGGI], [t("mamma", 15, "S")], [], SIGLE_INIZIALI)
        testo = viste.testo_giorno(g, famiglia_vuota(), OGGI)
        self.assertIn("👩 Mamma: S", testo)
        self.assertIn("👨 Papà: libero", testo)
        self.assertNotIn("⚪", testo)
        self.assertIn("nessuno", testo)  # nessun impegno
        self.assertNotIn("⚠️", testo)

    def test_turno_manuale_e_anno_diverso(self):
        (g,) = costruisci_giorni([dt.date(2027, 1, 5)], [], [], SIGLE_INIZIALI)
        self.assertIn("📅 Mar 5 gennaio 2027", viste.testo_giorno(g, fam(), OGGI))
        (g,) = self.giorni("g", [t("mamma", 15, "mattino")], [])
        self.assertIn("👩 Anna: ✏️ mattino", viste.testo_giorno(g, fam(), OGGI))

    def test_settimana(self):
        giorni = self.giorni("s", [t("mamma", 15, "Gp"), t("papa", 15, "Gp")],
                             [Impegno(OGGI, "17:00", 60, "figlio1", "calcio")])
        testo = viste.testo_settimana(giorni, fam(), OGGI)
        self.assertIn("📆 Settimana 14–20 dicembre", testo)
        self.assertIn("📍 Mar 15  ☀️🟢 🌆🔴 🌙🟢", testo)
        self.assertIn("Mar 15 · 🧒 Luca · 17:00–18:00 · calcio", testo)
        self.assertIn("🟢 liberi entrambi", testo)
        self.assertIn("🔵 bimbi coperti · 🟠 soluzione da confermare · 🔴 bimbi scoperti", testo)

    def test_settimana_a_cavallo_di_due_mesi(self):
        giorni = costruisci_giorni(viste.giorni_della_vista("s", dt.date(2026, 12, 30)), [], [], SIGLE_INIZIALI)
        self.assertIn("28 dicembre – 3 gennaio", viste.testo_settimana(giorni, fam(), OGGI))

    def test_mese_sta_in_un_messaggio_anche_con_tanti_impegni(self):
        imp = [Impegno(dt.date(2026, 12, 1 + n % 31), "17:00", 60, "figlio1", "calcio e poi altre cose") for n in range(300)]
        giorni = self.giorni("m", [], imp)
        testo = viste.testo_mese(giorni, fam(), OGGI)
        self.assertLessEqual(len(testo), viste.LIMITE_TELEGRAM)
        self.assertIn("🗓 Dicembre 2026", testo)
        self.assertIn("e altri", testo)
        self.assertEqual(len([r for r in testo.splitlines() if r.lstrip("📍 ").startswith(("Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom")) and "☀️" in r]), 31)

    def test_mese_senza_impegni_non_ha_la_sezione(self):
        testo = viste.testo_mese(self.giorni("m", [], []), fam(), OGGI)
        self.assertNotIn("Impegni", testo)
        self.assertLess(len(testo), 1500)


if __name__ == "__main__":
    unittest.main()
