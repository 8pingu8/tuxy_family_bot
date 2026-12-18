"""Avvio del bot:  python -m tux_bot   (dalla cartella "bot")."""

import logging

from .bot import costruisci_app
from .config import carica_config
from .db import Database
from .interprete_impegni import InterpreteModifiche
from .lettura_tabella import LettoreTabella
from .trascrizione import Trascrittore


def main() -> None:
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO
    )
    # Il token compare negli indirizzi delle richieste: teniamo muta la libreria HTTP.
    for nome in ("httpx", "httpx2", "httpcore"):
        logging.getLogger(nome).setLevel(logging.WARNING)

    config = carica_config()
    db = Database(config.db_path)
    lettore = (
        LettoreTabella(config.anthropic_api_key, config.anthropic_model, config.anthropic_max_tokens)
        if config.anthropic_api_key
        else None
    )
    if lettore is None:
        logging.warning("ANTHROPIC_API_KEY mancante: la lettura delle tabelle e degli impegni a parole e' disattivata.")

    interprete = (
        InterpreteModifiche(config.anthropic_api_key, config.anthropic_model)
        if config.anthropic_api_key
        else None
    )
    trascrittore = None
    if config.whisper_modello:
        trascrittore = Trascrittore(
            config.whisper_modello, config.whisper_comando or None, config.ffmpeg_comando or None
        )
        for problema in trascrittore.problemi():
            logging.warning("Vocali: %s", problema)
    else:
        logging.info("WHISPER_MODELLO non impostato: i vocali non vengono trascritti.")
    app = costruisci_app(config, db, lettore, interprete, trascrittore)
    app.run_polling()  # il bot chiede lui gli aggiornamenti a Telegram: non servono porte aperte


if __name__ == "__main__":
    main()
