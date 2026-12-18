"""Lettura della foto della tabella dei turni con Claude.

Questo modulo e' l'unico che parla con l'AI: se un giorno vorremo cambiare
modello o servizio, si cambia solo qui.

L'AI vede tutta la foto ma restituisce solo la riga richiesta (quella di un
cognome, oppure la prima), piu' l'elenco delle etichette di tutte le righe come
controllo. Cosi' la risposta e' corta e costa poco. Il codice poi verifica che la
riga restituita sia davvero quella chiesta (vedi `modelli.seleziona_riga`).
"""

from __future__ import annotations

import base64
import json
import logging

import anthropic

from .modelli import Cella, LetturaTabella, RigaDipendente, UsoToken

log = logging.getLogger(__name__)

FORMATI_SUPPORTATI = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_BYTE_IMMAGINE = 5 * 1024 * 1024  # limite dell'API di Claude: 5 MB per immagine

_NOME_STRUMENTO = "registra_lettura"

_SCHEMA = {
    "type": "object",
    "properties": {
        "mese": {"type": "integer", "description": "Numero del mese (1-12) letto nell'intestazione."},
        "anno": {"type": "integer", "description": "Anno letto nella seconda riga di intestazione."},
        "giorni": {
            "type": "array",
            "description": "Una voce per ogni colonna-giorno dell'intestazione, da sinistra a destra.",
            "items": {
                "type": "object",
                "properties": {
                    "numero": {"type": "integer"},
                    "nome": {"type": "string", "description": "Nome del giorno cosi' come scritto (es. 'LUN')."},
                },
                "required": ["numero", "nome"],
            },
        },
        "righe": {
            "type": "array",
            "description": "Solo le righe richieste dalle istruzioni (di norma una).",
            "items": {
                "type": "object",
                "properties": {
                    "etichetta": {
                        "type": "string",
                        "description": "Testo a sinistra della riga (numero e cognome), come scritto.",
                    },
                    "celle": {
                        "type": "array",
                        "description": "Una voce per OGNI giorno del mese, dal primo all'ultimo, anche se la cella e' vuota (vedi istruzioni).",
                        "items": {
                            "type": "object",
                            "properties": {
                                "giorno": {"type": "integer"},
                                "vuota": {
                                    "type": "boolean",
                                    "description": "true se la cella non contiene alcun testo (puo' avere un colore di sfondo). In tal caso ometti riga_alta e riga_bassa.",
                                },
                                "riga_alta": {"type": "string", "description": "Testo della riga superiore (omettilo se non c'e')."},
                                "riga_bassa": {"type": "string", "description": "Testo della riga inferiore (omettilo se la cella ha una sola riga)."},
                                "colore": {
                                    "type": "string",
                                    "description": "Colore di sfondo, solo se non e' bianco: 'giallo', 'arancione', 'verde', 'azzurro', 'viola' oppure 'altro: <descrizione>'.",
                                },
                            },
                            "required": ["giorno"],
                        },
                    },
                },
                "required": ["etichetta", "celle"],
            },
        },
        "cognomi_presenti": {
            "type": "array",
            "description": "Etichette (numero e cognome, come scritte) di TUTTE le righe di dipendente, dall'alto in basso. Solo etichette, senza celle.",
            "items": {"type": "string"},
        },
        "dubbi": {
            "type": "string",
            "description": "Elenco breve di cose poco leggibili o incerte, indicando riga e giorno. Stringa vuota se nessuna.",
        },
    },
    "required": ["mese", "anno", "giorni", "righe", "cognomi_presenti", "dubbi"],
}

_PROMPT_BASE = """\
L'immagine e' la tabella mensile dei turni di lavoro di un'azienda.

Struttura: in alto, sopra la tabella vera e propria, possono esserci righe di note da ignorare. La tabella inizia con DUE righe di intestazione (la prima con il mese e i numeri dei giorni, la seconda con l'anno e i nomi dei giorni). Sotto iniziano le righe dei dipendenti, ciascuna con numero e cognome a sinistra.

{compito}
Ignora tutte le altre righe e le sezioni che stanno sotto l'ultimo dipendente (per esempio reperibilita', note, consulenti). Di tutte le righe di dipendente, invece, riporta in "cognomi_presenti" solo l'etichetta (numero e cognome, come scritta), dall'alto in basso: serve a controllare che tu abbia visto la tabella per intero.

Regole di trascrizione:
- Trascrivi le sigle ESATTAMENTE come sono scritte, rispettando maiuscole e minuscole e i trattini. Non correggere, non normalizzare, non interpretare.
- Alcune celle hanno due righe di testo sovrapposte: metti la riga superiore in riga_alta e quella inferiore in riga_bassa. Se la cella ha una riga sola, usa solo riga_alta.
- Per la riga richiesta devi restituire una voce per OGNI giorno del mese, dal primo all'ultimo, senza saltarne nessuno. Una cella vuota e' un risultato valido e importante quanto una cella piena: segnala "vuota": true (e il colore di sfondo, se c'e') e non scrivere altro.
- Non inventare contenuti per riempire una cella vuota e non copiare il contenuto di celle vicine, ne' della stessa riga ne' delle righe sopra e sotto. Per ogni giorno segui in verticale la colonna dall'intestazione fino alla riga richiesta e leggi solo cio' che sta nell'incrocio: se li' non c'e' scritto nulla, la cella e' vuota. Controlla di non essere finito in una colonna o in una riga adiacente.
- Indica il colore di sfondo della singola cella solo se non e' bianco. Se un'intera colonna ha lo stesso colore (per esempio una colonna di festivi), riporta comunque il colore della cella.
- Se un testo non e' leggibile con sicurezza, scrivi "?" al suo posto (anche accanto a lettere certe, es. "G?") e segnalalo in "dubbi" con giorno. Non indovinare.
- Usa sempre il numero del giorno scritto nell'intestazione della colonna in cui si trova la cella.

Rispondi SOLO chiamando lo strumento "registra_lettura": non scrivere altro testo, né prima né dopo.
"""

_COMPITO_PRIMA_RIGA = (
    "Il tuo compito: leggere SOLO la PRIMA riga di dipendente, cioe' la prima riga "
    "subito sotto le due righe di intestazione."
)
_COMPITO_COGNOME = (
    "Il tuo compito: leggere SOLO la riga del dipendente il cui cognome e' \u00ab{cognome}\u00bb "
    "(l'etichetta a sinistra contiene numero e cognome). Se nessuna riga ha quel cognome, "
    'lascia "righe" vuoto e spiegalo in "dubbi": non scegliere una riga simile. '
    "Se piu' righe hanno quel cognome, leggile tutte."
)


def costruisci_prompt(cognome: str | None) -> str:
    compito = _COMPITO_COGNOME.format(cognome=cognome) if cognome else _COMPITO_PRIMA_RIGA
    return _PROMPT_BASE.format(compito=compito)


# Prezzi in dollari per milione di token (ingresso, uscita), dalla pagina ufficiale
# dei prezzi al 13 dicembre 2026. Possono cambiare: se un modello non e' qui, il bot
# mostra solo i token. Per Haiku 5.5 vale il prezzo per richieste fino a 100.000 token.
PREZZI_USD_PER_MILIONE = {
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.0, 40.0),
}


def calcola_uso(modello: str, token_ingresso: int, token_uscita: int) -> UsoToken:
    prezzi = PREZZI_USD_PER_MILIONE.get(modello)
    costo = None
    if prezzi:
        costo = (token_ingresso * prezzi[0] + token_uscita * prezzi[1]) / 1_000_000
    return UsoToken(token_ingresso, token_uscita, costo)


class ErroreLettura(Exception):
    """Errore che si puo' spiegare all'utente a parole."""


def _a_int(valore) -> int | None:
    try:
        return int(valore)
    except (TypeError, ValueError):
        return None


def _testo(valore) -> str:
    return str(valore or "").strip()


def interpreta_risposta(dati: dict) -> LetturaTabella:
    """Trasforma il dizionario restituito dall'AI in LetturaTabella (tollerante)."""
    giorni = {}
    for g in dati.get("giorni") or []:
        n = _a_int(g.get("numero"))
        if n is not None:
            giorni[n] = _testo(g.get("nome"))

    righe = []
    for r in dati.get("righe") or []:
        celle = []
        for c in r.get("celle") or []:
            n = _a_int(c.get("giorno"))
            if n is None:
                continue
            celle.append(
                Cella(
                    giorno=n,
                    riga_alta=_testo(c.get("riga_alta")),
                    riga_bassa=_testo(c.get("riga_bassa")),
                    colore=_testo(c.get("colore")),
                )
            )
        righe.append(RigaDipendente(etichetta=_testo(r.get("etichetta")), celle=celle))

    return LetturaTabella(
        mese=_a_int(dati.get("mese")),
        anno=_a_int(dati.get("anno")),
        giorni_letti=giorni,
        righe=righe,
        dubbi=_testo(dati.get("dubbi")),
        etichette_tutte=[_testo(e) for e in (dati.get("cognomi_presenti") or []) if _testo(e)],
    )


def _log_diagnostica(risposta) -> None:
    """Scrive nel log com'e' fatta la risposta: serve a capire dove vanno i token.

    Confrontando i caratteri della tabella restituita con i token in uscita
    (circa 3 caratteri a token per il JSON) si vede quanti token sono ragionamento.
    """
    try:
        tipi = [getattr(b, "type", "?") for b in risposta.content]
        caratteri = 0
        righe = 0
        for b in risposta.content:
            if getattr(b, "type", "") == "tool_use" and isinstance(b.input, dict):
                caratteri += len(json.dumps(b.input, ensure_ascii=False))
                righe += len(b.input.get("righe") or [])
        for b in risposta.content:
            if getattr(b, "type", "") == "tool_use":
                log.info("Risposta grezza di Claude: %s", json.dumps(b.input, ensure_ascii=False))
        log.info(
            "Diagnostica lettura: stop_reason=%s, blocchi=%s, righe=%s, caratteri tabella=%s (circa %s token)",
            risposta.stop_reason, tipi, righe, caratteri, caratteri // 3,
        )
    except Exception:  # noqa: BLE001 - la diagnostica non deve mai rompere la lettura
        log.exception("Diagnostica non riuscita")


class LettoreTabella:
    def __init__(self, api_key: str, modello: str, max_tokens: int = 32000):
        self._modello = modello
        self._max_tokens = max_tokens
        # Timeout lungo: leggere tutta la tabella puo' richiedere un paio di minuti.
        self._client = anthropic.AsyncAnthropic(api_key=api_key, timeout=300.0)

    async def leggi_tabella(
        self, immagine: bytes, media_type: str, cognome: str | None = None
    ) -> LetturaTabella:
        if media_type not in FORMATI_SUPPORTATI:
            raise ErroreLettura("Formato immagine non supportato. Usa JPEG, PNG o WebP.")
        if len(immagine) > MAX_BYTE_IMMAGINE:
            raise ErroreLettura("L'immagine pesa più di 5 MB: mandane una più piccola.")

        try:
            # Streaming: per risposte lunghe l'API lo richiede.
            async with self._client.messages.stream(
                model=self._modello,
                max_tokens=self._max_tokens,
                tools=[
                    {
                        "name": _NOME_STRUMENTO,
                        "description": "Registra la lettura della riga richiesta della tabella.",
                        "input_schema": _SCHEMA,
                    }
                ],
                # Claude Sonnet 5.5 (e Opus 5.5) rifiutano la scelta forzata dello strumento
                # ("tool"/"any"): si usa "auto" e il prompt dice di usare lo strumento.
                tool_choice={"type": "auto"},
                # Sonnet 5.5 ragiona di default prima di rispondere: per ricopiare una
                # tabella non serve e consuma token in uscita (a pagamento).
                # "between_tools" e' l'impostazione di ragionamento piu' bassa.
                thinking={"type": "between_tools"},
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": media_type,
                                    "data": base64.b64encode(immagine).decode("ascii"),
                                },
                            },
                            {"type": "text", "text": costruisci_prompt(cognome)},
                        ],
                    }
                ],
            ) as stream:
                risposta = await stream.get_final_message()
        except anthropic.AuthenticationError:
            raise ErroreLettura("La chiave di Claude non è valida: controlla ANTHROPIC_API_KEY nel file .env.")
        except anthropic.BadRequestError as e:
            log.exception("Richiesta rifiutata da Claude")
            raise ErroreLettura(
                "Claude ha rifiutato la richiesta. Se il messaggio parla di max_tokens, "
                f"abbassa ANTHROPIC_MAX_TOKENS nel .env. Dettaglio: {getattr(e, 'message', e)}"
            )
        except anthropic.APIError as e:
            log.exception("Errore API Claude")
            raise ErroreLettura(f"Claude non ha risposto correttamente ({type(e).__name__}). Riprova tra poco.")

        uso = None
        usage = getattr(risposta, "usage", None)
        if usage is not None:
            uso = calcola_uso(
                self._modello,
                int(getattr(usage, "input_tokens", 0) or 0),
                int(getattr(usage, "output_tokens", 0) or 0),
            )
            log.info(
                "Lettura tabella: %s token in ingresso, %s in uscita, costo stimato %s USD",
                uso.token_ingresso, uso.token_uscita,
                f"{uso.costo_usd:.4f}" if uso.costo_usd is not None else "n.d.",
            )

        _log_diagnostica(risposta)

        if risposta.stop_reason == "max_tokens":
            raise ErroreLettura(
                "La risposta di Claude è stata troncata perché troppo lunga: la lettura è incompleta. "
                "Se ti serve, alza ANTHROPIC_MAX_TOKENS nel .env."
            )

        for blocco in risposta.content:
            if blocco.type == "tool_use" and blocco.name == _NOME_STRUMENTO:
                lettura = interpreta_risposta(blocco.input)
                lettura.uso = uso
                return lettura
        raise ErroreLettura("Claude non ha restituito una lettura utilizzabile: riprova.")
