import asyncio
import datetime as dt
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from tux_bot.famiglia import Persona, famiglia_vuota
from tux_bot.formato import testo_impegno
from tux_bot.impegni import Impegno, Interpretazione, costruisci_impegno, risolvi_data
from tux_bot.interprete_impegni import InterpreteModifiche, costruisci_prompt, interpreta_risposta
from tux_bot.lettura_tabella import ErroreLettura

OGGI = dt.date(2026, 12, 13)  # domenica


class TestRisolviData(unittest.TestCase):
    def test_solo_il_giorno(self):
        self.assertEqual(risolvi_data(15, None, None, OGGI), dt.date(2026, 12, 15))  # questo mese
        self.assertEqual(risolvi_data(13, None, None, OGGI), dt.date(2026, 12, 13))  # oggi conta
        self.assertEqual(risolvi_data(12, None, None, OGGI), dt.date(2027, 1, 12))   # gia' passato: mese dopo
        self.assertEqual(risolvi_data(1, None, None, dt.date(2026, 5, 20)), dt.date(2026, 6, 1))

    def test_giorno_che_non_esiste_in_quel_mese(self):
        self.assertEqual(risolvi_data(31, None, None, dt.date(2026, 11, 5)), dt.date(2026, 12, 31))
        self.assertEqual(risolvi_data(30, None, None, dt.date(2027, 1, 31)), dt.date(2027, 3, 30))  # no febbraio

    def test_con_il_mese(self):
        self.assertEqual(risolvi_data(5, 1, None, OGGI), dt.date(2027, 1, 5))   # gennaio e' il prossimo
        self.assertEqual(risolvi_data(20, 12, None, OGGI), dt.date(2026, 12, 20))
        self.assertEqual(risolvi_data(5, 12, None, OGGI), dt.date(2027, 12, 5))  # dicembre e' passato
        self.assertEqual(risolvi_data(29, 2, None, OGGI), None)                  # 2027 e 2028? solo l'anno corrente e il prossimo
        self.assertEqual(risolvi_data(29, 2, 2028, OGGI), dt.date(2028, 2, 29))

    def test_dati_impossibili(self):
        for args in [(None, None, None), (0, None, None), (32, None, None), (5, 13, None), (5, None, 2027), (31, 4, 2026)]:
            self.assertIsNone(risolvi_data(*args, OGGI), msg=str(args))


def interp(**campi):
    base = dict(esito="impegno", giorno=15, ora="18:00", titolo="dentista")
    base.update(campi)
    return Interpretazione(**base)


class TestCostruisciImpegno(unittest.TestCase):
    def test_impegno_completo_con_default(self):
        imp, msg, aspetta = costruisci_impegno(interp(), OGGI)
        self.assertEqual(imp, Impegno(dt.date(2026, 12, 15), "18:00", 60, None, "dentista"))
        self.assertEqual((msg, aspetta), ("", False))

    def test_durata_persona_e_titolo(self):
        imp, _, _ = costruisci_impegno(interp(durata_min=120, persona="figlio1", titolo="  calcio   serale "), OGGI)
        self.assertEqual((imp.durata_min, imp.persona, imp.titolo), (120, "figlio1", "calcio serale"))
        imp, _, _ = costruisci_impegno(interp(persona="tutti", titolo="", durata_min=2), OGGI)
        self.assertEqual((imp.persona, imp.titolo, imp.durata_min), (None, "Impegno", 60))  # durata assurda: default

    def test_il_pulsante_vale_piu_del_testo(self):
        imp, _, _ = costruisci_impegno(interp(persona="figlio1"), OGGI, destinatario="papa")
        self.assertEqual(imp.persona, "papa")

    def test_ora_normalizzata_e_data_relativa(self):
        imp, _, _ = costruisci_impegno(interp(ora="8:05", giorno=None, data_relativa=dt.date(2026, 12, 14)), OGGI)
        self.assertEqual((imp.data, imp.ora), (dt.date(2026, 12, 14), "08:05"))

    def test_dati_mancanti_chiedono_e_aspettano_la_risposta(self):
        _, msg, aspetta = costruisci_impegno(interp(ora=None), OGGI)
        self.assertEqual((msg, aspetta), ("A che ora?", True))
        _, msg, aspetta = costruisci_impegno(interp(giorno=None), OGGI)
        self.assertEqual((msg, aspetta), ("Per quale giorno?", True))
        _, msg, aspetta = costruisci_impegno(interp(giorno=None, ora=None), OGGI)
        self.assertIn("giorno e ora", msg)
        self.assertTrue(aspetta)
        _, msg, _ = costruisci_impegno(interp(ora="25:99"), OGGI)  # ora non valida: come se mancasse
        self.assertEqual(msg, "A che ora?")

    def test_non_e_un_impegno_e_persona_sconosciuta(self):
        imp, msg, aspetta = costruisci_impegno(Interpretazione(esito="altro"), OGGI)
        self.assertIsNone(imp)
        self.assertIn("Non ho capito", msg)
        self.assertFalse(aspetta)
        imp, msg, aspetta = costruisci_impegno(interp(persona_sconosciuta="Marta"), OGGI)
        self.assertIsNone(imp)
        self.assertIn("«Marta»", msg)
        self.assertFalse(aspetta)
        # ma se hai toccato un pulsante, il nome sconosciuto non blocca
        imp, _, _ = costruisci_impegno(interp(persona_sconosciuta="Marta"), OGGI, destinatario="mamma")
        self.assertEqual(imp.persona, "mamma")


class TestTestoImpegno(unittest.TestCase):
    def setUp(self):
        self.f = famiglia_vuota()
        self.f["papa"] = Persona("papa", "Mario", "Rossi")

    def test_testo(self):
        imp = Impegno(dt.date(2026, 12, 18), "18:00", 120, "papa", "dentista")
        self.assertEqual(testo_impegno(imp, self.f, OGGI), "✅ 👨 Mario · Ven 18 dic · 18:00–20:00 · dentista")
        tutti = Impegno(dt.date(2027, 1, 12), "23:30", 60, None, "cena")
        self.assertEqual(
            testo_impegno(tutti, self.f, OGGI), "✅ 👥 Tutti · Mar 12 gen 2027 · 23:30–00:30 (+1 giorno) · cena"
        )


class FinteChiamate:
    def __init__(self, risposta):
        self.create = AsyncMock(return_value=risposta)


class TestInterprete(unittest.TestCase):
    def test_interpreta_risposta_tollerante(self):
        lettura = interpreta_risposta({"operazioni": [
            {"tipo": "aggiungi_impegno", "giorno": "15", "mese": None, "ora": " 18:00 ", "durata_minuti": "x",
             "persona": "Papà", "data_relativa": "non-una-data", "titolo": " dentista ",
             "persona_sconosciuta": "M" * 100},
            {"tipo": "boh"},                       # tipo sconosciuto: ignorato
            "non un dizionario",
            {"tipo": "togli_impegno", "impegno_ids": [3, "4", "x", None], "fasce": ["Mattino", "sera"]},
            {"tipo": "aggiungi_turno", "persona": "nonno", "data_relativa": "2026-12-14", "fasce": "mattino"},
        ]})
        self.assertEqual([o.tipo for o in lettura.operazioni], ["aggiungi_impegno", "togli_impegno", "aggiungi_turno"])
        a, t, n = lettura.operazioni
        self.assertEqual((a.giorno, a.mese, a.ora, a.durata_min), (15, None, "18:00", None))
        self.assertEqual((a.persona, a.data_relativa, a.titolo), ("papa", None, "dentista"))
        self.assertEqual(len(a.persona_sconosciuta), 40)
        self.assertEqual(t.impegno_ids, [3, 4])
        self.assertEqual(t.fasce, ["mattino"])                 # "sera" non e' una fascia valida
        self.assertIsNone(n.persona)
        self.assertEqual(n.data_relativa, dt.date(2026, 12, 14))
        self.assertEqual(n.fasce, [])                          # non e' una lista: ignorata
        self.assertEqual(interpreta_risposta({}).operazioni, [])
        self.assertEqual(interpreta_risposta({"operazioni": "boh"}).operazioni, [])

    def test_prompt_con_data_nomi_e_impegni(self):
        noti = [(12, Impegno(dt.date(2026, 12, 18), "18:00", 60, "papa", "dentista")),
                (13, Impegno(dt.date(2026, 12, 19), "10:00", 60, None, "spesa"))]
        testo = costruisci_prompt(OGGI, {"mamma": "Anna", "papa": "Mario", "figlio1": "", "figlio2": "Sara"}, noti)
        self.assertIn("domenica 13 dicembre 2026 (2026-12-13)", testo)
        self.assertIn("mamma = Anna; papa = Mario; figlio1 = (nome non impostato); figlio2 = Sara", testo)
        self.assertIn("#12 · 2026-12-18 18:00 · papa · dentista", testo)
        self.assertIn("#13 · 2026-12-19 10:00 · tutti · spesa", testo)
        self.assertIn("(nessuno)", costruisci_prompt(OGGI, {}, []))

    def test_chiamata_a_claude_con_risposta_finta(self):
        blocco = SimpleNamespace(type="tool_use", name="registra_operazioni",
                                 input={"operazioni": [{"tipo": "aggiungi_impegno", "giorno": 15, "ora": "18:00"}]})
        risposta = SimpleNamespace(content=[blocco], usage=SimpleNamespace(input_tokens=700, output_tokens=60))
        interprete = InterpreteModifiche("chiave", "claude-sonnet-5-5")
        interprete._client.messages = FinteChiamate(risposta)
        r = asyncio.run(interprete.interpreta("dentista il 15 alle 18", OGGI, {}))
        self.assertEqual((r.operazioni[0].giorno, r.operazioni[0].ora), (15, "18:00"))
        self.assertAlmostEqual(r.uso.costo_usd, 700 * 2 / 1e6 + 60 * 10 / 1e6)
        kw = interprete._client.messages.create.call_args.kwargs
        self.assertEqual(kw["tool_choice"], {"type": "auto"})
        self.assertEqual(kw["thinking"], {"type": "between_tools"})
        self.assertEqual(kw["max_tokens"], 1500)
        # il messaggio dell'utente e' un blocco a parte, non mescolato alle istruzioni
        self.assertEqual(kw["messages"][0]["content"][1]["text"], "Messaggio dell'utente:\ndentista il 15 alle 18")

    def test_senza_strumento_errore_comprensibile(self):
        interprete = InterpreteModifiche("chiave", "m")
        interprete._client.messages = FinteChiamate(SimpleNamespace(content=[SimpleNamespace(type="text")]))
        with self.assertRaises(ErroreLettura):
            asyncio.run(interprete.interpreta("ciao", OGGI, {}))


if __name__ == "__main__":
    unittest.main()
