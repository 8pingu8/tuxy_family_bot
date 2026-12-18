import dataclasses
import datetime as dt
import unittest

from tux_bot.buchi import CONFERMATA, trova_buchi
from tux_bot.famiglia import Persona, famiglia_vuota
from tux_bot.formato import SIGLE_INIZIALI
from tux_bot.impegni import Impegno
from tux_bot.routine import Routine, espandi
from tux_bot.timeline import costruisci_giorni
from tux_bot.viste import testo_conflitti

OGGI = dt.date(2026, 12, 13)
MARTEDI = dt.date(2026, 12, 15)


def turno(ruolo, giorno, sigla):
    return {"ruolo": ruolo, "data": giorno.isoformat(), "posizione": 1, "sigla": sigla}


def buchi(turni, impegni=(), bimbi=("figlio1",), giorni=(MARTEDI,), oggi=OGGI):
    impegni = list(impegni)
    return trova_buchi(costruisci_giorni(list(giorni), turni, impegni, SIGLE_INIZIALI), impegni, list(bimbi), oggi)


def ore(b):
    return (b.fascia, b.dal.strftime("%H:%M"), b.al.strftime("%H:%M"), b.al.date() - b.giorno)


class TestBuchi(unittest.TestCase):
    def test_da_zero_nessun_buco_e_con_un_genitore_libero_neppure(self):
        self.assertEqual(buchi([]), [])
        self.assertEqual(buchi([turno("mamma", MARTEDI, "Gp")]), [])      # papa' libero

    def test_entrambi_occupati_il_bimbo_a_casa_resta_scoperto_nella_fascia(self):
        t = [turno("mamma", MARTEDI, "Gp"), turno("papa", MARTEDI, "Rip")]
        (b,) = buchi(t)
        self.assertEqual(ore(b), ("pomeriggio", "14:00", "22:00", dt.timedelta(0)))

    def test_la_scuola_toglie_solo_le_sue_ore_e_restano_i_buchi_precisi(self):
        scuola = Routine(1, "figlio1", (1,), "08:00", 480, "Scuola", True)    # 8-16
        t = [turno(r, MARTEDI, s) for r in ("mamma", "papa") for s in ("Gm", "Gp")]
        b = buchi(t, espandi([scuola], [], MARTEDI, MARTEDI))
        self.assertEqual([ore(x)[:3] for x in b], [("mattino", "06:00", "08:00"), ("pomeriggio", "16:00", "22:00")])
        # una babysitter fissa 6-8 chiude il primo buco
        babysitter = Routine(2, "figlio1", (1,), "06:00", 120, "Babysitter", True)
        b = buchi(t, espandi([scuola, babysitter], [], MARTEDI, MARTEDI))
        self.assertEqual([ore(x)[:3] for x in b], [("pomeriggio", "16:00", "22:00")])

    def test_la_notte_attraversa_la_mezzanotte_ed_e_del_giorno_di_inizio(self):
        t = [turno("mamma", MARTEDI, "N"), turno("papa", MARTEDI, "N")]
        (b,) = buchi(t)
        self.assertEqual(ore(b), ("notte", "22:00", "06:00", dt.timedelta(days=1)))
        self.assertEqual(b.giorno, MARTEDI)
        dormire_fuori = Impegno(MARTEDI, "21:00", 11 * 60, "figlio1", "Dorme dall'amico", copre=True)   # 21-08
        self.assertEqual(buchi(t, [dormire_fuori]), [])

    def test_impegni_che_non_coprono_diventano_il_motivo_e_i_due_bimbi_si_distinguono(self):
        t = [turno("mamma", MARTEDI, "Gp"), turno("papa", MARTEDI, "Rip")]
        calcio = Impegno(MARTEDI, "16:00", 60, "figlio1", "Calcio")
        tutti = Impegno(MARTEDI, "18:00", 60, None, "Cena")
        b = buchi(t, [calcio, tutti], bimbi=("figlio1", "figlio2"))
        self.assertEqual([(x.figlio, x.motivi) for x in b], [("figlio1", ("Calcio", "Cena")), ("figlio2", ("Cena",))])
        # un impegno di Sara che copre non cambia Luca
        sara = Impegno(MARTEDI, "14:00", 480, "figlio2", "Nonni", copre=True)
        self.assertEqual([x.figlio for x in buchi(t, [sara], bimbi=("figlio1", "figlio2"))], ["figlio1"])

    def test_sigla_non_spiegata_e_giorni_passati_non_segnalano(self):
        self.assertEqual(buchi([turno("mamma", MARTEDI, "Gp"), turno("papa", MARTEDI, "???")]), [])
        t = [turno("mamma", MARTEDI, "Gp"), turno("papa", MARTEDI, "Rip")]
        self.assertEqual(buchi(t, oggi=dt.date(2026, 12, 16)), [])


class TestTestoConflitti(unittest.TestCase):
    def test_righe_raggruppate_per_giorno_e_avvisi(self):
        fam = famiglia_vuota()
        fam["figlio1"] = Persona("figlio1", "Luca")
        fam["figlio2"] = Persona("figlio2", "Sara")
        t = [turno("mamma", MARTEDI, "N"), turno("papa", MARTEDI, "N")]
        calcio = Impegno(MARTEDI, "23:00", 60, None, "Veglia")
        b = buchi(t, [calcio], bimbi=("figlio1", "figlio2"))
        testo = testo_conflitti(b, fam, dt.date(2026, 12, 1), OGGI, ["ℹ️ nota"])
        self.assertIn("🔴 Mar 15 dic\n🌙 22:00–06:00 (+1 giorno) · 🧒 Luca (veglia) e 🧒 Sara (veglia)", testo)
        self.assertTrue(testo.endswith("ℹ️ nota"))
        self.assertIn("✅ Nessun buco", testo_conflitti([], fam, dt.date(2026, 12, 1), OGGI, []))

    def test_i_buchi_confermati_non_compaiono_ma_si_vedono_tra_i_risolti(self):
        fam = famiglia_vuota()
        fam["figlio1"] = Persona("figlio1", "Luca")
        t = [turno("mamma", MARTEDI, "N"), turno("papa", MARTEDI, "N")]
        b = buchi(t, [], bimbi=("figlio1",))
        b = [dataclasses.replace(x, stato=CONFERMATA, soluzione="Nonni", copertura_id=1) for x in b]
        mese = dt.date(2026, 12, 1)
        testo = testo_conflitti(b, fam, mese, OGGI, [])
        self.assertIn("Nessun conflitto da sistemare", testo)
        self.assertIn("1 già risolto", testo)
        self.assertNotIn("Nonni", testo)
        risolti = testo_conflitti(b, fam, mese, OGGI, [], risolti=True)
        self.assertIn("🔵 Mar 15 dic", risolti)
        self.assertIn("✅ Nonni", risolti)
        self.assertIn("Nessun buco risolto", testo_conflitti([], fam, mese, OGGI, [], risolti=True))

    def test_non_supera_il_limite_di_telegram(self):
        fam = famiglia_vuota()
        fam["figlio1"] = Persona("figlio1", "Luca")
        giorni = [dt.date(2026, 12, 14) + dt.timedelta(days=n) for n in range(300)]
        t = [turno(r, g, "N") for g in giorni for r in ("mamma", "papa")]
        b = buchi(t, giorni=giorni)
        testo = testo_conflitti(b, fam, dt.date(2026, 12, 1), OGGI, [])
        self.assertLessEqual(len(testo), 4096)
        self.assertIn("e altri giorni più avanti", testo)


if __name__ == "__main__":
    unittest.main()


from tux_bot.buchi import APERTO, CONFERMATA, PROPOSTA, Copertura, applica_buchi, interpreta_orario


def cop(id, figlio, dal_ore, al_ore, stato=PROPOSTA, soluzione="Babysitter", giorno=MARTEDI, fascia="pomeriggio"):
    base = dt.datetime.combine(giorno, dt.time(0))
    return Copertura(id, figlio, giorno, fascia, base + dt.timedelta(hours=dal_ore), base + dt.timedelta(hours=al_ore),
                     soluzione, "", stato)


class TestCoperture(unittest.TestCase):
    T = [turno("mamma", MARTEDI, "Gp"), turno("papa", MARTEDI, "Rip")]

    def trova(self, coperture, bimbi=("figlio1",)):
        giorni = costruisci_giorni([MARTEDI], self.T, [], SIGLE_INIZIALI)
        return giorni, trova_buchi(giorni, [], list(bimbi), OGGI, coperture)

    def test_la_copertura_chiude_tutto_o_parte_del_buco(self):
        _, b = self.trova([cop(1, "figlio1", 14, 22)])
        self.assertEqual([(x.stato, x.copertura_id, x.soluzione) for x in b], [(PROPOSTA, 1, "Babysitter")])
        _, b = self.trova([cop(1, "figlio1", 16, 18, CONFERMATA)])
        self.assertEqual([(x.dal.hour, x.al.hour, x.stato) for x in b],
                         [(14, 16, APERTO), (16, 18, CONFERMATA), (18, 22, APERTO)])
        # due soluzioni sullo stesso buco, una per pezzo
        _, b = self.trova([cop(1, "figlio1", 14, 18, CONFERMATA), cop(2, "figlio1", 18, 22, PROPOSTA, "Nonni")])
        self.assertEqual([(x.soluzione, x.stato) for x in b], [("Babysitter", CONFERMATA), ("Nonni", PROPOSTA)])

    def test_la_copertura_vale_solo_per_il_suo_bimbo_e_la_sua_fascia(self):
        _, b = self.trova([cop(1, "figlio2", 14, 22)], bimbi=("figlio1", "figlio2"))
        self.assertEqual([(x.figlio, x.stato) for x in b], [("figlio1", APERTO), ("figlio2", PROPOSTA)])
        _, b = self.trova([cop(1, "figlio1", 6, 14, fascia="mattino")])
        self.assertEqual([x.stato for x in b], [APERTO])

    def test_una_copertura_per_tutti_vale_per_ogni_bimbo_nelle_sue_ore(self):
        # Luca ha il doposcuola 14-16 che copre; Sara no: restano 16-22 per Luca e 14-22 per Sara
        doposcuola = Impegno(MARTEDI, "14:00", 120, "figlio1", "Doposcuola", copre=True)
        giorni = costruisci_giorni([MARTEDI], self.T, [doposcuola], SIGLE_INIZIALI)
        bimbi = ["figlio1", "figlio2"]
        nonni = Copertura(1, "tutti", MARTEDI, "pomeriggio", dt.datetime(2026, 12, 15, 16), dt.datetime(2026, 12, 15, 22),
                          "Nonni", "", CONFERMATA)
        b = trova_buchi(giorni, [doposcuola], bimbi, OGGI, [nonni])
        self.assertEqual([(x.figlio, x.dal.hour, x.al.hour, x.stato) for x in b], [
            ("figlio2", 14, 16, APERTO), ("figlio1", 16, 22, CONFERMATA), ("figlio2", 16, 22, CONFERMATA)])

    def test_simbolo_della_fascia_aperto_proposta_o_coperto(self):
        def simbolo(coperture, impegni=()):
            giorni = costruisci_giorni([MARTEDI], self.T, list(impegni), SIGLE_INIZIALI)
            applica_buchi(giorni, trova_buchi(giorni, list(impegni), ["figlio1"], OGGI, coperture), ["figlio1"], OGGI)
            return giorni[0].fasce["pomeriggio"].simbolo
        self.assertEqual(simbolo([]), "🔴")
        self.assertEqual(simbolo([cop(1, "figlio1", 14, 22)]), "🟠")
        self.assertEqual(simbolo([cop(1, "figlio1", 14, 22, CONFERMATA)]), "🔵")
        self.assertEqual(simbolo([cop(1, "figlio1", 14, 20, CONFERMATA)]), "🔴")      # resta un pezzo scoperto
        self.assertEqual(simbolo([cop(1, "figlio1", 14, 20, CONFERMATA), cop(2, "figlio1", 20, 22)]), "🟠")
        scuola = Impegno(MARTEDI, "14:00", 480, "figlio1", "Doposcuola", copre=True)  # una routine che copre = blu
        self.assertEqual(simbolo([], [scuola]), "🔵")

    def test_senza_bimbi_resta_nessun_genitore_libero(self):
        giorni = costruisci_giorni([MARTEDI], self.T, [], SIGLE_INIZIALI)
        applica_buchi(giorni, [], [], OGGI)
        self.assertEqual(giorni[0].fasce["pomeriggio"].simbolo, "🔴")


class TestOrario(unittest.TestCase):
    def test_orari_dentro_la_fascia(self):
        self.assertEqual(interpreta_orario("16-18", MARTEDI, "pomeriggio"),
                         (dt.datetime(2026, 12, 15, 16), dt.datetime(2026, 12, 15, 18)))
        self.assertEqual(interpreta_orario(" 16:30 – 18.15 ", MARTEDI, "pomeriggio"),
                         (dt.datetime(2026, 12, 15, 16, 30), dt.datetime(2026, 12, 15, 18, 15)))
        self.assertEqual(interpreta_orario("14 a 22", MARTEDI, "pomeriggio")[1].hour, 22)

    def test_notte_attraversa_la_mezzanotte(self):
        self.assertEqual(interpreta_orario("23-2", MARTEDI, "notte"),
                         (dt.datetime(2026, 12, 15, 23), dt.datetime(2026, 12, 16, 2)))
        self.assertEqual(interpreta_orario("1-3", MARTEDI, "notte"),
                         (dt.datetime(2026, 12, 16, 1), dt.datetime(2026, 12, 16, 3)))

    def test_orari_non_validi(self):
        for testo in ("boh", "16", "16-16", "12-15", "13-15", "20-23", "25-26", "16:70-18", ""):
            self.assertIsNone(interpreta_orario(testo, MARTEDI, "pomeriggio"), testo)


class TestSimboloConSigleIgnote(unittest.TestCase):
    def test_un_genitore_ignoto_e_l_altro_libero_e_giallo(self):
        from tux_bot.timeline import LIBERO, OCCUPATO, SCONOSCIUTO, Fascia
        def simbolo(m, p):
            return Fascia("pomeriggio", {"mamma": m, "papa": p}).simbolo
        self.assertEqual(simbolo(SCONOSCIUTO, LIBERO), "🟡")
        self.assertEqual(simbolo(LIBERO, SCONOSCIUTO), "🟡")
        self.assertEqual(simbolo(SCONOSCIUTO, OCCUPATO), "⚪")
        self.assertEqual(simbolo(SCONOSCIUTO, SCONOSCIUTO), "⚪")
        self.assertEqual(simbolo(LIBERO, LIBERO), "🟢")
        self.assertEqual(simbolo(OCCUPATO, LIBERO), "🟡")
