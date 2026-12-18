import asyncio
import os
import stat
import tempfile
import unittest
from pathlib import Path

from tux_bot.trascrizione import ErroreTrascrizione, Trascrittore, pulisci_testo

FFMPEG_FINTO = """#!/bin/sh
for a; do ultimo="$a"; done
echo wav > "$ultimo"
"""

WHISPER_FINTO = """#!/bin/sh
while [ $# -gt 0 ]; do
  case "$1" in -of) base="$2"; shift;; esac
  shift
done
printf ' Dentista  il 15 [BLANK_AUDIO] alle 18\\n' > "$base.txt"
"""


def script(cartella: Path, nome: str, corpo: str) -> str:
    p = cartella / nome
    p.write_text(corpo)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


class TestTrascrittore(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.modello = self.dir / "modello.bin"
        self.modello.write_bytes(b"x")
        self.audio = self.dir / "vocale"
        self.audio.write_bytes(b"ogg")
        self.ffmpeg = script(self.dir, "ffmpeg", FFMPEG_FINTO)
        self.whisper = script(self.dir, "whisper-cli", WHISPER_FINTO)

    def tearDown(self):
        self._tmp.cleanup()

    def _t(self, **k):
        return Trascrittore(str(self.modello), k.get("whisper", self.whisper), k.get("ffmpeg", self.ffmpeg),
                            timeout_s=k.get("timeout", 20))

    def test_pulisce_i_marcatori(self):
        self.assertEqual(pulisci_testo(" Ciao  [BLANK_AUDIO] a (musica) tutti\n"), "Ciao a tutti")

    def test_trascrive_e_non_lascia_file(self):
        testo = asyncio.run(self._t().trascrivi(self.audio))
        self.assertEqual(testo, "Dentista il 15 alle 18")
        self.assertEqual([p.name for p in self.dir.iterdir() if p.suffix in (".wav", ".txt")], [])

    def test_cosa_manca(self):
        t = Trascrittore(str(self.dir / "non-c-e.bin"), "programma-inesistente", "ffmpeg-inesistente")
        problemi = t.problemi()
        self.assertEqual(len(problemi), 3)
        with self.assertRaises(ErroreTrascrizione):
            asyncio.run(t.trascrivi(self.audio))
        self.assertEqual(self._t().problemi(), [])

    def test_ffmpeg_o_whisper_che_falliscono(self):
        rotto = script(self.dir, "rotto", "#!/bin/sh\nexit 1\n")
        with self.assertRaises(ErroreTrascrizione) as c:
            asyncio.run(self._t(ffmpeg=rotto).trascrivi(self.audio))
        self.assertIn("file audio", str(c.exception))
        with self.assertRaises(ErroreTrascrizione) as c:
            asyncio.run(self._t(whisper=rotto).trascrivi(self.audio))
        self.assertIn("non è riuscita", str(c.exception))

    def test_troppo_lento(self):
        lento = script(self.dir, "lento", "#!/bin/sh\nexec sleep 5\n")
        with self.assertRaises(ErroreTrascrizione) as c:
            asyncio.run(self._t(whisper=lento, timeout=1).trascrivi(self.audio))
        self.assertIn("troppo", str(c.exception))

    def test_silenzio_da_testo_vuoto(self):
        muto = script(self.dir, "muto", WHISPER_FINTO.replace("' Dentista  il 15 [BLANK_AUDIO] alle 18\\n'", "' [BLANK_AUDIO]\\n'"))
        self.assertEqual(asyncio.run(self._t(whisper=muto).trascrivi(self.audio)), "")


if __name__ == "__main__":
    unittest.main()
