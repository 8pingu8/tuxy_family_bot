"""Configurazione: legge i valori dal file .env (o dalle variabili d'ambiente)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Numero massimo di persone collegate allo stesso calendario (i due genitori).
MAX_MEMBRI_PER_CALENDARIO = 2


@dataclass(frozen=True)
class Config:
    telegram_token: str
    anthropic_api_key: str
    anthropic_model: str
    db_path: Path
    allowed_user_ids: frozenset[int]
    # Tetto di risposta di Claude: la lettura di tutta la tabella e' lunga.
    anthropic_max_tokens: int = 32000
    # Trascrizione dei vocali (opzionale): file del modello whisper.cpp; i due programmi si cercano da soli.
    whisper_modello: str = ""
    whisper_comando: str = ""
    ffmpeg_comando: str = ""


def carica_config() -> Config:
    # Cerca ".env" nella cartella da cui lanci il bot (la cartella "bot").
    load_dotenv()

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Manca TELEGRAM_BOT_TOKEN nel file .env (vedi README).")

    # La chiave di Claude serve solo per leggere la tabella: senza, il bot parte
    # lo stesso, ma rifiuta le foto delle tabelle con un messaggio chiaro.
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()

    modello = os.environ.get("ANTHROPIC_MODEL", "").strip() or "claude-sonnet-5-5"
    db_path = Path(os.environ.get("DB_PATH", "").strip() or "data/tux.sqlite3")

    ids_grezzi = os.environ.get("ALLOWED_USER_IDS", "")
    try:
        ids = frozenset(int(x) for x in ids_grezzi.split(",") if x.strip())
    except ValueError:
        raise SystemExit("ALLOWED_USER_IDS deve contenere solo numeri separati da virgola.")

    try:
        max_tokens = int(os.environ.get("ANTHROPIC_MAX_TOKENS", "").strip() or 32000)
    except ValueError:
        raise SystemExit("ANTHROPIC_MAX_TOKENS deve essere un numero.")

    return Config(
        whisper_modello=os.environ.get("WHISPER_MODELLO", "").strip(),
        whisper_comando=os.environ.get("WHISPER_COMANDO", "").strip(),
        ffmpeg_comando=os.environ.get("FFMPEG_COMANDO", "").strip(),
        anthropic_max_tokens=max_tokens,
        telegram_token=token,
        anthropic_api_key=api_key,
        anthropic_model=modello,
        db_path=db_path,
        allowed_user_ids=ids,
    )
