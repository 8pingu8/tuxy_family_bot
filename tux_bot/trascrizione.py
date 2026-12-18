"""Trascrizione dei vocali, tutta sul computer di casa: ffmpeg + whisper.cpp (nessun servizio online).

Il vocale di Telegram (.ogg, Opus) viene convertito da ffmpeg in un file WAV a 16 kHz mono,
poi il programma `whisper-cli` (whisper.cpp) lo trascrive con il modello scelto nel file .env.
Il testo che ne esce segue lo stesso percorso dei messaggi scritti.
"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

MAX_SECONDI_VOCALE = 60
_NOMI_WHISPER = ("whisper-cli", "whisper-cpp")      # il nome del programma cambia tra le versioni di Homebrew
_MARCATORI = re.compile(r"\[[A-Za-z_ ]+\]|\([A-Za-z_ ]+\)")   # es. [BLANK_AUDIO], (musica)


class ErroreTrascrizione(Exception):
    """Un problema spiegato in italiano, da mostrare cosi' com'e'."""


def _trova(comando: str | None, candidati: tuple[str, ...]) -> str | None:
    for nome in ([comando] if comando else list(candidati)):
        percorso = shutil.which(nome)
        if percorso:
            return percorso
    return None


def pulisci_testo(grezzo: str) -> str:
    """Toglie i marcatori che Whisper aggiunge ([BLANK_AUDIO]...) e gli spazi doppi."""
    return " ".join(_MARCATORI.sub(" ", grezzo).split())


class Trascrittore:
    def __init__(self, modello: str, comando: str | None = None, ffmpeg: str | None = None,
                 lingua: str = "it", timeout_s: int = 120):
        self._modello = Path(modello).expanduser()
        self._comando = comando
        self._ffmpeg = ffmpeg
        self._lingua = lingua
        self._timeout = timeout_s

    def problemi(self) -> list[str]:
        """Cosa manca per funzionare (vuoto = tutto a posto). Si controlla all'avvio."""
        mancano = []
        if not self._modello.is_file():
            mancano.append(f"il file del modello non esiste: {self._modello}")
        if _trova(self._comando, _NOMI_WHISPER) is None:
            mancano.append("non trovo il programma whisper (brew install whisper-cpp)")
        if _trova(self._ffmpeg, ("ffmpeg",)) is None:
            mancano.append("non trovo ffmpeg (brew install ffmpeg)")
        return mancano

    async def _esegui(self, *argomenti: str) -> tuple[int, str]:
        processo = await asyncio.create_subprocess_exec(
            *argomenti, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        try:
            fuori, errori = await asyncio.wait_for(processo.communicate(), timeout=self._timeout)
        except asyncio.TimeoutError:
            processo.kill()
            await processo.wait()
            raise ErroreTrascrizione("La trascrizione ci mette troppo: riprova con un vocale più corto.")
        if processo.returncode != 0:
            log.warning("Comando fallito (%s): %s", argomenti[0], errori.decode(errors="replace")[-500:])
        return processo.returncode, fuori.decode(errors="replace")

    async def trascrivi(self, file_audio: Path) -> str:
        """Il testo del vocale (puo' essere vuoto se non si sente niente)."""
        problemi = self.problemi()
        if problemi:
            log.error("Trascrizione non disponibile: %s", "; ".join(problemi))
            raise ErroreTrascrizione("La trascrizione dei vocali non è pronta su questo computer (vedi il README).")
        ffmpeg = _trova(self._ffmpeg, ("ffmpeg",))
        whisper = _trova(self._comando, _NOMI_WHISPER)
        with tempfile.TemporaryDirectory(prefix="tux-voce-") as cartella:
            wav = Path(cartella) / "audio.wav"
            codice, _ = await self._esegui(
                ffmpeg, "-y", "-loglevel", "error", "-i", str(file_audio), "-ar", "16000", "-ac", "1",
                "-c:a", "pcm_s16le", str(wav),
            )
            if codice != 0 or not wav.is_file():
                raise ErroreTrascrizione("Non riesco a leggere quel file audio.")
            base = Path(cartella) / "testo"
            codice, fuori = await self._esegui(
                whisper, "-m", str(self._modello), "-f", str(wav), "-l", self._lingua, "-nt", "-otxt", "-of", str(base),
            )
            if codice != 0:
                raise ErroreTrascrizione("La trascrizione non è riuscita. Riprova tra poco.")
            file_testo = base.with_suffix(".txt")
            grezzo = file_testo.read_text(encoding="utf-8", errors="replace") if file_testo.is_file() else fuori
        return pulisci_testo(grezzo)
