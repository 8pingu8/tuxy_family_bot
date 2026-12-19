"""Comandi e messaggi di Telegram."""

from __future__ import annotations

import asyncio
import datetime as dt
import io
from dataclasses import dataclass
import logging
import tempfile
from pathlib import Path

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from .config import MAX_MEMBRI_PER_CALENDARIO, Config
from .db import (
    CalendarioPieno,
    CodiceNonValido,
    Database,
    GiaCollegato,
)
from .confronto import leggi_con_conferma
from .bozza import Bozza, applica_correzioni
from .famiglia import GENITORI, RUOLI, Persona
from .formato import (
    ISTRUZIONI_CORREZIONE, data_breve, descrizione_pausa, descrizione_routine, messaggio_bozza, riga_consumo,
    testo_conferma_turni,
)
from .impegni import oggi as oggi_in_italia
from .trascrizione import MAX_SECONDI_VOCALE, ErroreTrascrizione, Trascrittore, pulisci_testo
from .modifiche import messaggio_fatto, messaggio_riepilogo, prepara, testo_conferma_modifiche
from .modelli import pulisci_cognome, seleziona_riga
from .interprete_impegni import InterpreteModifiche
from . import viste
from .calendario_pdf import DatiStampa, genera_pdf, stato_conflitti
from .cambio_turno import (
    FASCE_CAMBIO, interpreta_giorno_fascia, opzioni_sigla, proponi_cambi, turno_da_lasciare,
)
from .buchi import APERTO, CONFERMATA, PROPOSTA, TUTTI, applica_buchi, interpreta_orario, trova_buchi
from .timeline import FASCE, costruisci_giorni, fascia_di, intervallo_fascia
from .lettura_tabella import (
    FORMATI_SUPPORTATI,
    MAX_BYTE_IMMAGINE,
    ErroreLettura,
    LettoreTabella,
)

log = logging.getLogger(__name__)

PULSANTE_FAMIGLIA = "👨‍👩‍👧 Famiglia"   # non e' piu' in tastiera (sta sotto «Altro»), ma le vecchie tastiere lo mandano
PULSANTE_ALTRO = "⚙️ Altro"
PULSANTE_CONFLITTI = "⚠️ Conflitti"
PULSANTE_BOZZE = "📝 Bozze"
PULSANTE_CODICE = "🔑 Codice invito"
PULSANTE_SIGLE = "🔤 Sigle"
PULSANTE_ROUTINE = "🔁 Routine"
PULSANTE_SOLUZIONI = "🛟 Soluzioni"
PULSANTE_REPORT = "📋 Report mese"
PULSANTE_IMPEGNI_BIMBI = "🧒 Impegni bimbi"
PULSANTE_STAMPA = "🖨 Calendario PDF"
PULSANTE_AIUTO = "❓ Aiuto"
PULSANTE_ESCI = "🚪 Esci dal calendario"
PULSANTE_INDIETRO = "⬅️ Indietro"
# I tre pulsanti delle viste, con la vista che aprono (g = giorno, s = settimana, m = mese).
PULSANTI_VISTE = (("📅 Oggi", "g"), ("📆 Settimana", "s"), ("🗓 Mese", "m"))
MAX_CARATTERI_MESSAGGIO = 1000

AIUTO = (
    "Come si usa:\n"
    "• Tocca il pulsante di una persona (in basso), poi scrivimi l'impegno "
    "(«dentista il 15 alle 18») oppure, per mamma e papà, mandami la foto della tabella dei turni.\n"
    "• ⚙️ Altro → 🖨 Calendario PDF: il calendario del mese da stampare (A4 orizzontale), con turni, impegni, conflitti e soluzioni; "
    "la seconda pagina è il promemoria. Il 1° del mese guardi il riquadro in alto: «Nessun conflitto» o «Da sistemare».\n"
    "• Su un conflitto scoperto puoi scegliere «🔄 Cambia turno»: un genitore lascia il suo turno e ne prende un altro in un giorno del mese in cui non crea buchi (mattino o pomeriggio, mai la notte), oppure lo scrivi tu. Resta «in attesa» (🟠) finché tocchi «Approvato»: solo allora cambio davvero i turni.\n"
    "• Puoi anche mandarmi un vocale (massimo 60 secondi): lo trascrivo e lo tratto come se l'avessi scritto.\n"
    "• Puoi anche scrivere direttamente, senza toccare nulla, anche più cose insieme: "
    "«dentista il 15 alle 18» (vale per tutta la famiglia), «Luca ha calcio il 20 alle 17 per due ore», "
    "«togli il dentista del 15», «togli il turno di mamma del 23 e aggiungi un turno di mamma il 21 mattina». "
    "Ti mostro sempre il riepilogo (➕ aggiunge, ➖ toglie) e cambio qualcosa solo dopo il tuo Conferma. "
    "Se non scrivo il mese, uso quello corrente (o il prossimo se il giorno è già passato); "
    "se non scrivi la durata di un impegno, è un'ora.\n"
    "• Routine dei bimbi (ogni settimana): «scuola dal lunedì al venerdì dalle 8 alle 16 per Luca», "
    "«calcio ogni martedì alle 16»; per le vacanze «niente scuola dal 23 dicembre al 6 gennaio», "
    "per una volta sola «questo martedì niente calcio». La scuola o la babysitter fissa «coprono» il bimbo, "
    "il calcio no: ti chiedo quale dei due è. Le vedi in «⚙️ Altro» → Routine.\n"
    "• Per le tabelle dei turni, meglio inviarle come FILE (graffetta → File/Documento): "
    "come foto Telegram le comprime e si legge peggio.\n"
    "• Per vedere chi è libero e chi è occupato: «Oggi», «Settimana» o «Mese» (pulsanti in basso). "
    "🟢 sono liberi entrambi i genitori, 🟡 uno solo; se nessun genitore è libero: 🔵 i bimbi sono coperti "
    "(routine o soluzione confermata), 🟠 c'è una soluzione da confermare, 🔴 i bimbi restano senza nessuno.\n"
    "• «⚠️ Conflitti»: tocca un buco rosso e scegli come coprirlo (babysitter, nonni, cambio turno, «Altra…» "
    "con una nota). Nasce 🟠 da confermare; quando la persona ti risponde sì premi «Confermata» e diventa 🔵. "
    "Puoi anche cambiarne l'orario (per coprire solo 16–18) e usare una seconda soluzione per il resto. "
    "Di norma una soluzione vale per tutti i bimbi; per uno solo tocca «Solo <nome>». "
    "Le soluzioni confermate spariscono dalla lista (le trovi in «✅ Risolti»). "
    "Puoi anche scrivere a parole: «mercoledì pomeriggio vengono i nonni» o «venerdì dalle 19 alle 23 babysitter» "
    "(la soluzione scritta e confermata nel riepilogo nasce già confermata).\n"
    "• Un impegno di un bimbo che lo lascia con qualcuno (gita, «dorme dall'amico») si scrive a parole: "
    "il bimbo risulta coperto in quelle ore.\n"
    "• «⚙️ Altro» → «📋 Report mese»: turni e impegni personali di mamma, papà o di tutti e due, un giorno per riga, "
    "anche dei mesi passati. «🧒 Impegni bimbi»: gli impegni dei bimbi del mese (senza routine). "
    "«🛟 Soluzioni»: aggiungi o togli le soluzioni tra cui scegliere.\n\n"
    "Comandi (anche dal pulsante «Menu»):\n"
    "/oggi /settimana /mese – la timeline della famiglia\n"
    "/mamma /papa /figlio1 /figlio2 – scegli per chi è l'impegno\n"
    "/famiglia – nomi della famiglia\n"
    "/bozza – bozze dei turni ancora da confermare\n"
    "/conflitti – quando i bimbi resterebbero senza nessuno (nessun genitore libero e nessuna routine che copre)\n"
    "Il pulsante «⚙️ Altro» cambia i pulsanti in basso: Famiglia, Bozze, Codice invito, Sigle, Routine, Soluzioni, Report mese, Impegni bimbi, Aiuto e «⬅️ Indietro».\n"
    "Altri comandi (non nel menu): /sigle – spiega le sigle dei turni; /routine – le routine dei bimbi; "
    "/nuovo_calendario [nome] – crea il calendario di famiglia\n"
    "/collegati CODICE – ti collega a un calendario già creato dall'altro genitore\n"
    "/codice_invito – ti ricorda il codice del tuo calendario\n"
    "/id – mostra il tuo ID Telegram\n"
    "/aiuto – questo messaggio"
)

# Elenco che Telegram mostra dal pulsante "Menu" (i nomi: solo minuscole, numeri e _).
COMANDI_MENU = [
    ("oggi", "Chi è libero oggi"),
    ("settimana", "La settimana della famiglia"),
    ("mese", "Il mese della famiglia"),
    ("mamma", "Impegno o turni della mamma"),
    ("papa", "Impegno o turni del papà"),
    ("figlio1", "Impegno del primo figlio"),
    ("figlio2", "Impegno del secondo figlio"),
    ("famiglia", "Vedi e cambia i nomi della famiglia"),
    ("bozza", "Bozze dei turni da confermare"),
    ("conflitti", "Quando i bimbi restano senza nessuno"),
]
# Fuori dall'elenco ma sempre utilizzabili se scritti: /aiuto /id /nuovo_calendario /collegati /codice_invito /esci_calendario


# ---------- utilità ----------

def _db(context: ContextTypes.DEFAULT_TYPE) -> Database:
    return context.application.bot_data["db"]


def _config(context: ContextTypes.DEFAULT_TYPE) -> Config:
    return context.application.bot_data["config"]


def _oggi(context: ContextTypes.DEFAULT_TYPE):
    """La data di oggi (si puo' sostituire nei test)."""
    return context.application.bot_data.get("oggi", oggi_in_italia)()


def _contesto_calendario(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """(calendario, repo) di chi scrive, oppure (None, None) se non e' collegato."""
    cal = _db(context).calendario_di_utente(update.effective_user.id)
    if cal is None:
        return None, None
    return cal, _db(context).per_calendario(cal.id)


def _tastiera_persone(famiglia: dict[str, Persona]) -> ReplyKeyboardMarkup:
    """I pulsanti fissi in basso, al posto della tastiera: le quattro persone + Famiglia."""
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton(famiglia["mamma"].pulsante), KeyboardButton(famiglia["papa"].pulsante)],
            [KeyboardButton(famiglia["figlio1"].pulsante), KeyboardButton(famiglia["figlio2"].pulsante)],
            [KeyboardButton(testo) for testo, _ in PULSANTI_VISTE],
            [KeyboardButton(PULSANTE_CONFLITTI), KeyboardButton(PULSANTE_ALTRO)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Scrivi un impegno o scegli qui sopra",
    )


def _e_pulsante(testo: str, famiglia: dict[str, Persona]) -> bool:
    etichette = [PULSANTE_FAMIGLIA, PULSANTE_ALTRO, PULSANTE_CONFLITTI, PULSANTE_BOZZE, PULSANTE_CODICE,
                 PULSANTE_SIGLE, PULSANTE_ROUTINE, PULSANTE_SOLUZIONI, PULSANTE_REPORT, PULSANTE_IMPEGNI_BIMBI,
                 PULSANTE_STAMPA, PULSANTE_AIUTO, PULSANTE_ESCI, PULSANTE_INDIETRO]
    etichette += [e for e, _ in PULSANTI_VISTE] + [famiglia[r].pulsante for r in RUOLI]
    return _norm(testo) in {_norm(e) for e in etichette}


def _norm(testo: str) -> str:
    """Per confrontare il testo di un pulsante con quello che Telegram rimanda indietro."""
    return testo.replace("\ufe0f", "").strip()


def _azzera_stati(context: ContextTypes.DEFAULT_TYPE) -> None:
    for chiave in ("correzione", "modifica", "sospeso", "destinatario"):
        context.user_data.pop(chiave, None)


async def _autorizzato(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Se ALLOWED_USER_IDS e' impostato, solo quegli utenti possono usare il bot."""
    permessi = _config(context).allowed_user_ids
    utente = update.effective_user
    if not permessi or (utente and utente.id in permessi):
        return True
    log.warning("Accesso negato all'utente %s", utente.id if utente else "?")
    if update.effective_message:
        await update.effective_message.reply_text("Questo bot è privato.")
    return False


# ---------- comandi ----------

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _autorizzato(update, context):
        return
    cal, repo = _contesto_calendario(update, context)
    if cal:
        saluto = f"Ciao, sono Tuxy! 🐧 Sei collegato al calendario «{cal.nome}»."
        tastiera = _tastiera_persone(repo.famiglia())
        if len(saluto) + 2 + len(AIUTO) <= 4096:  # limite di Telegram per un messaggio
            await update.message.reply_text(f"{saluto}\n\n{AIUTO}", reply_markup=tastiera)
        else:
            await update.message.reply_text(saluto, reply_markup=tastiera)
            await update.message.reply_text(AIUTO)
    else:
        # Messaggio breve separato: AIUTO da solo e' ~4000 caratteri, aggiungerci il
        # saluto supera il limite di 4096 di Telegram ("Message is too long").
        await update.message.reply_text(
            "Ciao, sono Tuxy! 🐧 Non sei ancora collegato a nessun calendario.\n"
            "• Se sei il primo genitore: /nuovo_calendario\n"
            "• Se l'altro genitore l'ha già creato: /collegati CODICE"
        )
        await update.message.reply_text(AIUTO)


async def cmd_aiuto(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _autorizzato(update, context):
        return
    await update.effective_message.reply_text(AIUTO)


async def cmd_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    # Volutamente senza controllo di autorizzazione: serve per scoprire il proprio ID
    # prima di metterlo in ALLOWED_USER_IDS.
    await update.message.reply_text(f"Il tuo ID Telegram è: {update.effective_user.id}")


async def cmd_nuovo_calendario(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _autorizzato(update, context):
        return
    utente = update.effective_user
    nome = " ".join(context.args).strip() or "Famiglia"
    if len(nome) > 60:
        await update.message.reply_text("Il nome è troppo lungo (massimo 60 caratteri).")
        return
    try:
        cal = _db(context).crea_calendario(nome, utente.id, utente.full_name)
    except GiaCollegato:
        await update.message.reply_text(
            "Sei già collegato a un calendario. Usa /codice_invito per rivedere il codice.\n"
            "Se hai sbagliato calendario, usa /esci_calendario."
        )
        return
    await update.message.reply_text(
        f"Calendario «{cal.nome}» creato.\n\n"
        f"Codice invito: {cal.codice_leggibile}\n\n"
        "Passalo all'altro genitore: dovrà scrivere al bot\n"
        f"/collegati {cal.codice_leggibile}\n\n"
        "Potrai rivederlo in qualsiasi momento con /codice_invito.\n"
        "Qui sotto trovi i pulsanti: per cominciare tocca «Famiglia» e scrivi i nomi.",
        reply_markup=_tastiera_persone(_db(context).per_calendario(cal.id).famiglia()),
    )


async def cmd_collegati(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _autorizzato(update, context):
        return
    if not context.args:
        await update.message.reply_text("Scrivi il codice dopo il comando, per esempio:\n/collegati K7M2-QX9P")
        return
    utente = update.effective_user
    try:
        cal = _db(context).collega_con_codice(" ".join(context.args), utente.id, utente.full_name)
    except GiaCollegato:
        await update.message.reply_text(
            "Sei già collegato a un calendario. Se hai sbagliato, usa /esci_calendario."
        )
        return
    except CodiceNonValido:
        await update.message.reply_text("Codice non valido. Controlla di averlo scritto giusto e riprova.")
        return
    except CalendarioPieno:
        await update.message.reply_text(
            f"Questo calendario ha già {MAX_MEMBRI_PER_CALENDARIO} persone collegate."
        )
        return
    membri = _db(context).per_calendario(cal.id).membri()
    altri = [m["nome"] for m in membri if m["telegram_user_id"] != utente.id]
    extra = f" Insieme a te: {', '.join(altri)}." if altri else ""
    await update.message.reply_text(
        f"Fatto! Sei collegato al calendario «{cal.nome}».{extra}",
        reply_markup=_tastiera_persone(_db(context).per_calendario(cal.id).famiglia()),
    )


async def _mostra_codice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cal = _db(context).calendario_di_utente(update.effective_user.id)
    if cal is None:
        await update.effective_message.reply_text(
            "Non sei ancora collegato a nessun calendario. Usa /nuovo_calendario oppure /collegati CODICE."
        )
        return
    await update.effective_message.reply_text(
        f"Calendario «{cal.nome}»\nCodice invito: {cal.codice_leggibile}"
    )


async def cmd_codice_invito(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _mostra_codice(update, context)


# ---------- uscire da un calendario (per rimediare a uno sbagliato) ----------

async def cmd_esci_calendario(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _autorizzato(update, context):
        return
    cal = _db(context).calendario_di_utente(update.effective_user.id)
    if cal is None:
        await update.message.reply_text(
            "Non sei collegato a nessun calendario. Usa /nuovo_calendario oppure /collegati CODICE."
        )
        return
    tastiera = InlineKeyboardMarkup([[
        InlineKeyboardButton("Sì, esci", callback_data="ec:ok", style="danger"),
        InlineKeyboardButton("No, resto", callback_data="ec:no"),
    ]])
    await update.message.reply_text(
        f"Vuoi uscire dal calendario «{cal.nome}»?\n"
        "Non cancello niente: il calendario e i suoi dati restano al loro posto "
        f"e puoi rientrare con /collegati {cal.codice_leggibile}\n"
        "Dopo l'uscita potrai crearne un altro o collegarti a quello dell'altro genitore.",
        reply_markup=tastiera,
    )


async def bottone_esci_calendario(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    azione = query.data.split(":")[1]
    if azione == "no":
        await query.answer()
        await query.edit_message_text("Ok, resti nel calendario.")
        return
    cal = _db(context).scollega_utente(query.from_user.id)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        await query.edit_message_text("Non sei collegato a nessun calendario.")
        return
    _azzera_stati(context)
    log.info("L'utente %s è uscito dal calendario %s", query.from_user.id, cal.id)
    await query.answer("Fatto!")
    await query.edit_message_text(f"Sei uscito dal calendario «{cal.nome}».")
    await query.message.reply_text(
        "Ora puoi:\n"
        "• creare un nuovo calendario: /nuovo_calendario\n"
        "• collegarti a quello dell'altro genitore: /collegati CODICE\n"
        f"• tornare in quello che hai lasciato: /collegati {cal.codice_leggibile}",
        reply_markup=ReplyKeyboardRemove(),
    )


# ---------- foto della tabella ----------

async def ricevi_immagine(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _autorizzato(update, context):
        return
    msg = update.message
    if _db(context).calendario_di_utente(update.effective_user.id) is None:
        await msg.reply_text("Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE.")
        return

    lettore: LettoreTabella | None = context.application.bot_data.get("lettore")
    if lettore is None:
        await msg.reply_text(
            "La chiave di Claude non è configurata (ANTHROPIC_API_KEY nel file .env): "
            "non posso leggere la tabella."
        )
        return

    if msg.photo:
        file_info, media_type, dimensione = msg.photo[-1], "image/jpeg", msg.photo[-1].file_size
    else:
        doc = msg.document
        file_info, media_type, dimensione = doc, doc.mime_type or "", doc.file_size
    if media_type not in FORMATI_SUPPORTATI:
        await msg.reply_text("Formato non supportato: invia un'immagine JPEG, PNG o WebP.")
        return
    if dimensione and dimensione > MAX_BYTE_IMMAGINE:
        await msg.reply_text("L'immagine pesa più di 5 MB: mandane una più piccola.")
        return

    cal, repo = _contesto_calendario(update, context)
    ruolo = context.user_data.pop("destinatario", None)
    if ruolo is None:
        await msg.reply_text("Prima tocca «Mamma» o «Papà» (i pulsanti in basso), poi mandami la foto.")
        return
    famiglia = repo.famiglia()
    persona = famiglia[ruolo]
    if ruolo not in GENITORI:
        await msg.reply_text(
            f"La tabella dei turni è solo per mamma e papà. Per {persona.etichetta} scrivimi l'impegno a parole."
        )
        return

    try:
        cognome_scritto = pulisci_cognome(getattr(msg, "caption", None))
    except ValueError:
        context.user_data["destinatario"] = ruolo
        await msg.reply_text(
            "La didascalia, se la scrivi, deve contenere solo il cognome (lettere, massimo 40 caratteri), "
            "per esempio: Rossi. Rimanda la foto."
        )
        return
    if cognome_scritto:  # il cognome scritto nella didascalia vale e viene ricordato
        repo.imposta_persona(ruolo, cognome=cognome_scritto)
        persona = repo.famiglia()[ruolo]
    cognome = persona.cognome
    if not cognome:
        context.user_data["destinatario"] = ruolo  # resta scelta: basta rimandare la foto
        await msg.reply_text(
            f"Non so ancora il cognome di {persona.etichetta} come è scritto nella tabella. "
            "Scrivilo nella didascalia della foto (lo ricordo per le prossime volte) e rimandala, "
            "oppure impostalo da «Famiglia»."
        )
        return

    _azzera_stati(context)  # una nuova foto annulla correzioni e domande in corso
    await msg.reply_text(f"Leggo la riga «{cognome}» di {persona.etichetta}… può volerci un po'.")
    try:
        telegram_file = await file_info.get_file()
        dati = bytes(await telegram_file.download_as_bytearray())
        lettura = await leggi_con_conferma(lettore, dati, media_type, cognome)
    except ErroreLettura as e:
        context.user_data["destinatario"] = ruolo  # basta rimandare la foto
        await msg.reply_text(str(e))
        return
    if lettura.uso is not None:
        log.info(riga_consumo(lettura))  # il consumo resta nel log, non nel messaggio

    # Controllo fatto dal codice, non dall'AI: la riga restituita deve essere quella chiesta.
    riga = seleziona_riga(lettura, cognome=cognome)
    if riga is None:
        testo = f"Non ho trovato nessuna riga con il cognome «{cognome}»."
        if lettura.etichette_tutte:
            testo += "\nRighe che ho visto: " + ", ".join(lettura.etichette_tutte)
        testo += (
            "\nControlla il cognome (puoi riscriverlo nella didascalia) e che la foto mostri "
            "la tabella intera, poi riprova."
        )
        context.user_data["destinatario"] = ruolo
        await msg.reply_text(testo)
        return

    bozza = Bozza.da_lettura(lettura, riga, ruolo, persona.etichetta)
    if bozza is None:
        context.user_data["destinatario"] = ruolo
        await msg.reply_text(
            "Non sono riuscito a leggere con sicurezza il mese e l'anno della tabella. "
            "Rimanda la foto con l'intestazione ben visibile."
        )
        return
    if lettura.dubbi:
        log.info("Dubbi dichiarati dalla lettura: %s", lettura.dubbi)

    bozza_id = repo.salva_bozza(bozza, update.effective_user.id)
    await msg.reply_text(messaggio_bozza(bozza), reply_markup=_tastiera_bozza(bozza_id))


# ---------- bozze: conferma e correzione ----------

def _tastiera_bozza(bozza_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        # style="success" = pulsante verde (Telegram aggiornato dopo il 9 febbraio 2026;
        # sui client piu' vecchi il pulsante resta senza colore ma funziona uguale).
        InlineKeyboardButton("✅ Conferma", callback_data=f"bz:ok:{bozza_id}", style="success"),
        InlineKeyboardButton("✏️ Correggi", callback_data=f"bz:fix:{bozza_id}"),
    ]])


async def _togli_tastiera_bozza(bot, chat_id, message_id) -> None:
    try:
        await bot.edit_message_reply_markup(chat_id=chat_id, message_id=message_id, reply_markup=None)
    except Exception:  # noqa: BLE001 - messaggio troppo vecchio o gia' modificato: non e' grave
        log.info("Non sono riuscito a togliere i pulsanti dal messaggio %s", message_id)


async def _conferma_in_fondo(
    context: ContextTypes.DEFAULT_TYPE, chat_id: int, testo: str, tastiera: InlineKeyboardMarkup | None = None
) -> None:
    """Un messaggio nuovo e breve in fondo alla chat: il riepilogo sopra puo' essere lungo e non essere riletto."""
    try:
        if tastiera is None:
            await context.bot.send_message(chat_id=chat_id, text=testo)
        else:
            await context.bot.send_message(chat_id=chat_id, text=testo, reply_markup=tastiera)
    except Exception:  # noqa: BLE001 - e' gia' tutto salvato: il messaggio e' solo una comodita'
        log.warning("Non sono riuscito a mandare il messaggio di conferma", exc_info=True)


def _con_avviso_buchi(repo, testo: str, mesi: list[dt.date], oggi: dt.date):
    """Aggiunge al messaggio di conferma l'avviso sui bimbi ancora senza nessuno (se ce ne sono).

    Conta le fasce (giorno + fascia) con un buco aperto, da oggi in poi, nei mesi indicati.
    Restituisce (testo, tastiera o None). Se qualcosa va storto restituisce il testo di prima.
    """
    try:
        primo_mese = oggi.replace(day=1)
        fasce: set[tuple[dt.date, str]] = set()
        primo_con_buchi = None
        for mese in dict.fromkeys(m.replace(day=1) for m in mesi):
            if mese < primo_mese:
                continue
            aperti = [b for b in _dati_conflitti(repo, mese, oggi).buchi if b.stato == APERTO]
            if aperti and primo_con_buchi is None:
                primo_con_buchi = mese
            fasce |= {(b.giorno, b.fascia) for b in aperti}
        if not fasce:
            return testo, None
        n = len(fasce)
        avviso = f"⚠️ Restano {n} fasce senza nessuno per i bimbi." if n > 1 else "⚠️ Resta 1 fascia senza nessuno per i bimbi."
        tastiera = InlineKeyboardMarkup([[InlineKeyboardButton(
            "🛠 Sistema", callback_data=f"cf:{primo_con_buchi.year:04d}-{primo_con_buchi.month:02d}")]])
        return f"{testo}\n{avviso}", tastiera
    except Exception:  # noqa: BLE001 - l'avviso e' una comodita': il salvataggio e' gia' fatto
        log.warning("Non sono riuscito a calcolare l'avviso sui buchi", exc_info=True)
        return testo, None


async def bottone_bozza(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    _, azione, testo_id = query.data.split(":")
    cal = _db(context).calendario_di_utente(query.from_user.id)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        return
    repo = _db(context).per_calendario(cal.id)
    bozza_id = int(testo_id)

    if azione == "ok":
        bozza = repo.conferma_bozza(bozza_id)
        if bozza is None:
            await query.answer("Questa bozza non c'è più: è già stata confermata o sostituita.", show_alert=True)
            await _togli_tastiera_bozza(context.bot, query.message.chat_id, query.message.message_id)
            return
        await query.answer("Salvato!")
        try:
            await query.edit_message_text(messaggio_bozza(bozza, salvata=True))
        except Exception:  # noqa: BLE001 - i turni sono gia' salvati: il resto e' solo cosmetico
            log.warning("Non sono riuscito ad aggiornare il messaggio della bozza", exc_info=True)
        testo, tastiera = _con_avviso_buchi(
            repo, testo_conferma_turni(bozza), [dt.date(bozza.anno, bozza.mese, 1)], _oggi(context))
        await _conferma_in_fondo(context, query.message.chat_id, testo, tastiera)
        return

    # azione == "fix"
    if repo.bozza(bozza_id) is None:
        await query.answer("Questa bozza non c'è più: è già stata confermata o sostituita.", show_alert=True)
        await _togli_tastiera_bozza(context.bot, query.message.chat_id, query.message.message_id)
        return
    context.user_data["correzione"] = {
        "id": bozza_id,
        "chat": query.message.chat_id,
        "messaggio": query.message.message_id,
    }
    await query.answer()
    await query.message.reply_text(ISTRUZIONI_CORREZIONE)


async def _applica_correzione(update: Update, context: ContextTypes.DEFAULT_TYPE, stato: dict) -> None:
    msg = update.message
    testo = msg.text or ""
    if testo.strip().lower() in {"annulla", "esci"}:
        context.user_data.pop("correzione", None)
        await msg.reply_text("Ok, nessuna correzione. La bozza resta in attesa: usa i pulsanti per confermarla.")
        return
    cal = _db(context).calendario_di_utente(update.effective_user.id)
    repo = _db(context).per_calendario(cal.id) if cal else None
    bozza = repo.bozza(stato["id"]) if repo else None
    if bozza is None:
        context.user_data.pop("correzione", None)
        await msg.reply_text("Questa bozza non c'è più: è già stata confermata o sostituita.")
        return

    applicate, non_capite = applica_correzioni(bozza, testo)
    if non_capite:
        elenco = "; ".join(non_capite)
        if len(elenco) > 300:
            elenco = elenco[:299] + "…"
        await msg.reply_text(f"Non ho capito: {elenco}")
    if applicate == 0:
        await msg.reply_text(ISTRUZIONI_CORREZIONE)  # la correzione resta aperta: riprova
        return
    repo.aggiorna_bozza(stato["id"], bozza)
    context.user_data.pop("correzione", None)
    await _togli_tastiera_bozza(context.bot, stato["chat"], stato["messaggio"])
    await msg.reply_text(messaggio_bozza(bozza), reply_markup=_tastiera_bozza(stato["id"]))


async def _mostra_bozze(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cal = _db(context).calendario_di_utente(update.effective_user.id)
    if cal is None:
        await update.effective_message.reply_text(
            "Non sei ancora collegato a nessun calendario. Usa /nuovo_calendario oppure /collegati CODICE."
        )
        return
    bozze = _db(context).per_calendario(cal.id).bozze_aperte()
    if not bozze:
        await update.effective_message.reply_text("Non ci sono bozze in attesa di conferma.")
        return
    for bozza_id, bozza in bozze:
        await update.effective_message.reply_text(messaggio_bozza(bozza), reply_markup=_tastiera_bozza(bozza_id))


async def cmd_bozza(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _mostra_bozze(update, context)


# ---------- famiglia: nomi e scelta di "per chi" ----------

async def _scegli_destinatario(update: Update, context: ContextTypes.DEFAULT_TYPE, ruolo: str) -> None:
    """Pulsante o comando di una persona: il messaggio (o la foto) successivo e' per lei."""
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await update.effective_message.reply_text(
            "Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE."
        )
        return
    persona = repo.famiglia()[ruolo]
    _azzera_stati(context)
    context.user_data["destinatario"] = ruolo
    esempio = "scrivimi l'impegno (per esempio «dentista il 15 alle 18»)"
    if persona.e_genitore:
        testo = f"{persona.pulsante}: {esempio} oppure mandami la foto della tabella dei turni."
    else:
        testo = f"{persona.pulsante}: {esempio}."
    await update.effective_message.reply_text(testo)


async def cmd_mamma(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _scegli_destinatario(update, context, "mamma")


async def cmd_papa(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _scegli_destinatario(update, context, "papa")


async def cmd_figlio1(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _scegli_destinatario(update, context, "figlio1")


async def cmd_figlio2(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _scegli_destinatario(update, context, "figlio2")


def _riga_persona(p: Persona) -> str:
    riga = p.pulsante if p.nome else f"{p.pulsante} (nome da impostare)"
    if p.e_genitore:
        riga += f" — cognome nella tabella: {p.cognome or 'da impostare'}"
    return riga


async def _mostra_famiglia(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await update.effective_message.reply_text(
            "Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE."
        )
        return
    famiglia = repo.famiglia()
    _azzera_stati(context)
    righe = ["👨‍👩‍👧 La famiglia", ""] + [_riga_persona(famiglia[r]) for r in RUOLI]
    righe += ["", "Tocca una persona per cambiarne il nome."]
    tasti = [
        [InlineKeyboardButton(f"✏️ {famiglia[r].pulsante}", callback_data=f"fam:{r}") for r in coppia]
        for coppia in (("mamma", "papa"), ("figlio1", "figlio2"))
    ]
    await update.effective_message.reply_text("\n".join(righe), reply_markup=InlineKeyboardMarkup(tasti))


async def cmd_famiglia(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _mostra_famiglia(update, context)


async def bottone_famiglia(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        return
    ruolo = query.data.split(":")[1]
    persona = repo.famiglia()[ruolo]
    _azzera_stati(context)
    context.user_data["modifica"] = {"ruolo": ruolo, "fase": "nome"}
    await query.answer()
    await query.message.reply_text(
        f"Scrivi il nome di {persona.pulsante} (per tornare indietro scrivi: annulla)."
    )


async def _applica_modifica(update: Update, context: ContextTypes.DEFAULT_TYPE, stato: dict) -> None:
    msg = update.message
    testo = (msg.text or "").strip()
    if testo.lower() in {"annulla", "esci"}:
        context.user_data.pop("modifica", None)
        await msg.reply_text("Ok, non ho cambiato niente.")
        return
    cal, repo = _contesto_calendario(update, context)
    ruolo = stato["ruolo"]
    persona = repo.famiglia()[ruolo]

    if stato["fase"] == "cognome" and testo == "-":
        valore = ""  # "-" = lo imposto piu' tardi
    else:
        try:
            valore = pulisci_cognome(testo) or ""
        except ValueError:
            valore = ""
        if not valore:
            await msg.reply_text("Scrivi solo lettere (massimo 40 caratteri), oppure «annulla».")
            return

    if stato["fase"] == "nome" and persona.e_genitore:
        stato["nome"], stato["fase"] = valore, "cognome"
        await msg.reply_text(
            f"E il cognome di {valore}, come è scritto nella tabella dei turni? "
            "(Se non lo sai ora scrivi «-»: lo chiederò al primo caricamento.)"
        )
        return

    if stato["fase"] == "nome":
        repo.imposta_persona(ruolo, nome=valore)
    else:
        repo.imposta_persona(ruolo, nome=stato["nome"], cognome=valore)
    context.user_data.pop("modifica", None)

    famiglia = repo.famiglia()
    tastiera = _tastiera_persone(famiglia)
    await msg.reply_text(f"✅ Salvato: {_riga_persona(famiglia[ruolo])}", reply_markup=tastiera)
    # L'altro genitore ha ancora i pulsanti con i nomi vecchi: gli mandiamo quelli nuovi.
    for membro in repo.membri():
        if membro["telegram_user_id"] != update.effective_user.id:
            try:
                await context.bot.send_message(
                    chat_id=membro["telegram_user_id"],
                    text=f"ℹ️ Nomi aggiornati: {famiglia[ruolo].pulsante}",
                    reply_markup=tastiera,
                )
            except Exception:  # noqa: BLE001 - magari non ha ancora scritto al bot
                log.info("Non sono riuscito ad aggiornare i pulsanti di un membro")


# ---------- menu «Altro» ----------

def _tastiera_altro() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👨‍👩‍👧 Famiglia", callback_data="alt:famiglia"),
         InlineKeyboardButton("📝 Bozze", callback_data="alt:bozze")],
        [InlineKeyboardButton("🔑 Codice invito", callback_data="alt:codice"),
         InlineKeyboardButton("🔤 Sigle", callback_data="alt:sigle")],
        [InlineKeyboardButton("❓ Aiuto", callback_data="alt:aiuto")],
    ])


def _tastiera_sottomenu() -> ReplyKeyboardMarkup:
    """La tastiera in basso si trasforma nel menu «Altro», con il ritorno al menu principale."""
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton(PULSANTE_FAMIGLIA), KeyboardButton(PULSANTE_BOZZE)],
            [KeyboardButton(PULSANTE_CODICE), KeyboardButton(PULSANTE_SIGLE)],
            [KeyboardButton(PULSANTE_ROUTINE), KeyboardButton(PULSANTE_SOLUZIONI)],
            [KeyboardButton(PULSANTE_REPORT), KeyboardButton(PULSANTE_IMPEGNI_BIMBI)],
            [KeyboardButton(PULSANTE_STAMPA), KeyboardButton(PULSANTE_AIUTO)],
            [KeyboardButton(PULSANTE_ESCI), KeyboardButton(PULSANTE_INDIETRO)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Scegli qui sotto, o «Indietro»",
    )


async def _mostra_altro(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text("⚙️ Altro", reply_markup=_tastiera_sottomenu())


async def _torna_al_menu(update: Update, context: ContextTypes.DEFAULT_TYPE, famiglia) -> None:
    await update.effective_message.reply_text("Menu principale", reply_markup=_tastiera_persone(famiglia))


async def bottone_altro(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    await query.answer()
    azione = query.data.split(":")[1]
    if azione == "famiglia":
        await _mostra_famiglia(update, context)
    elif azione == "bozze":
        await _mostra_bozze(update, context)
    elif azione == "codice":
        await _mostra_codice(update, context)
    elif azione == "sigle":
        await _mostra_sigle(update, context)
    else:
        await query.message.reply_text(AIUTO)


# ---------- routine dei bimbi (sola lettura: si cambiano a parole) ----------

def _testo_routine_schermata(repo, oggi: dt.date) -> str:
    famiglia = repo.famiglia()
    routine, pause = repo.routine(), repo.pause_routine()
    if not routine:
        return (
            "🔁 Nessuna routine.\n"
            "Scrivile a parole, per esempio: «scuola dal lunedì al venerdì dalle 8 alle 16 per "
            f"{famiglia['figlio1'].etichetta}» oppure «calcio ogni martedì alle 16»."
        )
    righe = ["🔁 Routine dei bimbi"]
    for ruolo in ("figlio1", "figlio2"):
        proprie = [r for r in routine if r.persona == ruolo]
        righe += ["", famiglia[ruolo].pulsante]
        if not proprie:
            righe.append("nessuna routine")
        for r in proprie:
            descrizione = descrizione_routine(r.persona, r.giorni, r.ora, r.durata_min, r.titolo, r.copre, famiglia)
            righe.append("• " + descrizione.split(" · ", 1)[1])
            for p in pause:
                if p.routine_id == r.id and p.al >= oggi:
                    righe.append("   ⏸ " + descrizione_pausa(r.persona, r.titolo, p.dal, p.al, famiglia, oggi).split(" · ", 2)[2])
    righe += [
        "", "Per cambiare scrivi a parole: «togli il calcio», «niente scuola dal 23 dicembre al 6 gennaio», "
        "«questo martedì niente calcio».",
    ]
    return "\n".join(righe)


async def _mostra_routine(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await update.effective_message.reply_text(
            "Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE."
        )
        return
    await update.effective_message.reply_text(_testo_routine_schermata(repo, _oggi(context)))


async def cmd_routine(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _mostra_routine(update, context)


# ---------- sigle: cosa significa ogni sigla dei turni ----------

_MAX_BYTE_DATO = 64          # limite di Telegram per il dato di un pulsante
_MAX_PULSANTI_SIGLE = 60


def _maschera(fasce: tuple[str, ...], libero: bool = False) -> str:
    """Le scelte in corso come 4 caratteri: mattino, pomeriggio, notte, libero (1 = acceso)."""
    return "".join("1" if f in fasce else "0" for f in FASCE) + ("1" if libero else "0")


def _fasce_da_maschera(maschera: str) -> tuple[str, ...]:
    return tuple(f for f, c in zip(FASCE, maschera[:3]) if c == "1")


def _dato_sigla(azione: str, sigla: str, maschera: str | None = None) -> str | None:
    """Il dato di un pulsante di /sigle, oppure None se supera il limite di Telegram."""
    dato = f"sg:{azione}:{maschera}:{sigla}" if maschera is not None else f"sg:{azione}:{sigla}"
    return dato if len(dato.encode()) <= _MAX_BYTE_DATO else None


def _pulsanti_sigle(voci: list[tuple[str, str]], per_riga: int = 3) -> tuple[list[list[InlineKeyboardButton]], list[str]]:
    """Righe di pulsanti (etichetta, sigla) e le sigle troppo lunghe per avere un pulsante."""
    pulsanti, escluse = [], []
    for etichetta, sigla in voci[:_MAX_PULSANTI_SIGLE]:
        dato = _dato_sigla("o", sigla)
        if dato is None or _dato_sigla("e", sigla, "0000") is None:  # serve anche nella schermata di scelta
            escluse.append(sigla)
        else:
            pulsanti.append(InlineKeyboardButton(etichetta, callback_data=dato))
    righe = [pulsanti[i:i + per_riga] for i in range(0, len(pulsanti), per_riga)]
    return righe, escluse


def _schermata_da_spiegare(repo, avviso: str = ""):
    """Elenco delle sigle viste nei turni e non ancora spiegate."""
    da_spiegare = repo.sigle_da_spiegare()
    testa = (avviso + "\n\n") if avviso else ""
    if not da_spiegare:
        testo = testa + "🔤 Sigle\nTutte le sigle viste nei turni salvati sono spiegate ✅"
        righe, escluse = [], []
    else:
        testo = (
            testa + "🔤 Sigle da spiegare\n"
            "Tocca una sigla e dimmi in che fasce lavora. Quelle che non conosci lasciale: restano ⚪ (non so)."
        )
        righe, escluse = _pulsanti_sigle([(f"{s} · {n} gg", s) for s, n in da_spiegare])
        if escluse:
            testo += "\nTroppo lunghe per un pulsante: " + ", ".join(escluse)
    righe.append([InlineKeyboardButton("📖 Già spiegate", callback_data="sg:k")])
    return testo, InlineKeyboardMarkup(righe)


def _schermata_spiegate(repo):
    sigle = repo.sigle()
    if not sigle:
        testo = "📖 Nessuna sigla spiegata."
        righe = []
    else:
        testo = "📖 Sigle già spiegate (toccane una per cambiarla)\n" + "\n".join(
            f"{s}: {viste.descrizione_fasce(f)}" for s, f in sigle.items()
        )
        righe, escluse = _pulsanti_sigle([(s, s) for s in sigle])
        if escluse:
            testo += "\nTroppo lunghe per un pulsante: " + ", ".join(escluse)
    righe.append([InlineKeyboardButton("↩️ Indietro", callback_data="sg:l")])
    return testo, InlineKeyboardMarkup(righe)


def _schermata_scelta(sigla: str, maschera: str):
    """La scelta delle fasce per una sigla: toccando si accende e si spegne."""
    fasce = _fasce_da_maschera(maschera)
    libero = maschera[3] == "1"
    if libero:
        scelta = "🏠 libero (non lavora)"
    elif fasce:
        scelta = viste.descrizione_fasce(fasce)
    else:
        scelta = "nessuna ancora"
    testo = f"🔤 «{sigla}» — in che fasce lavora?\nTocca per accendere o spegnere. Scelta: {scelta}"

    def pulsante(etichetta: str, nuova: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(etichetta, callback_data=_dato_sigla("e", sigla, nuova))

    fasce_tasti = []
    for i, f in enumerate(FASCE):
        nuova = list(maschera[:3]) + ["0"]
        nuova[i] = "0" if maschera[i] == "1" else "1"
        fasce_tasti.append(pulsante(
            f"{viste.icona_fascia(f)} {viste.nome_fascia(f)}" + (" ✔" if maschera[i] == "1" and not libero else ""),
            "".join(nuova),
        ))
    righe = [fasce_tasti, [pulsante("🏠 Libero (non lavora)" + (" ✔" if libero else ""), "0001")]]
    ultima = []
    if maschera != "0000":
        ultima.append(InlineKeyboardButton("💾 Salva", callback_data=_dato_sigla("s", sigla, maschera), style="success"))
    ultima.append(InlineKeyboardButton("↩️ Indietro", callback_data="sg:l"))
    righe.append(ultima)
    return testo, InlineKeyboardMarkup(righe)


async def _mostra_sigle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await update.effective_message.reply_text(
            "Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE."
        )
        return
    testo, tastiera = _schermata_da_spiegare(repo)
    await update.effective_message.reply_text(testo, reply_markup=tastiera)


async def cmd_sigle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _mostra_sigle(update, context)


async def bottone_sigle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        return
    parti = query.data.split(":", 3)
    azione = parti[1]
    avviso = ""
    if azione == "l":
        testo, tastiera = _schermata_da_spiegare(repo)
    elif azione == "k":
        testo, tastiera = _schermata_spiegate(repo)
    elif azione == "o":    # apre una sigla: se e' gia' spiegata parte dalla sua scelta
        sigla = query.data.split(":", 2)[2]
        note = repo.sigle()
        if sigla in note:
            testo, tastiera = _schermata_scelta(sigla, _maschera(note[sigla], libero=not note[sigla]))
        else:
            testo, tastiera = _schermata_scelta(sigla, "0000")
    elif azione == "e":
        testo, tastiera = _schermata_scelta(parti[3], parti[2])
    else:                  # "s": salva
        maschera, sigla = parti[2], parti[3]
        if sigla not in repo.sigle() and not repo.sigla_nei_turni(sigla):
            await query.answer("Questa sigla non c'è nei turni salvati.", show_alert=True)
            return
        if maschera == "0000":
            await query.answer("Scegli almeno una fascia, oppure «Libero».", show_alert=True)
            return
        fasce = () if maschera[3] == "1" else _fasce_da_maschera(maschera)
        repo.imposta_sigla(sigla, fasce)
        avviso = f"✅ «{sigla}»: {viste.descrizione_fasce(fasce)}"
        testo, tastiera = _schermata_da_spiegare(repo, avviso)
    await query.answer("Salvato!" if avviso else None)
    try:
        await query.edit_message_text(testo, reply_markup=tastiera)
    except Exception:  # noqa: BLE001 - tipico: "message is not modified"
        log.info("Schermata sigle non aggiornata (probabilmente identica a prima)")


# ---------- viste: Oggi, Settimana, Mese ----------

def _tastiera_vista(vista: str, ancora: dt.date, oggi: dt.date) -> InlineKeyboardMarkup:
    def dato(v: str, d: dt.date) -> str:
        return f"tl:{v}:{d.isoformat()}"

    righe = [
        [
            InlineKeyboardButton("◀", callback_data=dato(vista, viste.sposta(vista, ancora, -1))),
            InlineKeyboardButton("📍 Oggi", callback_data=dato(vista, oggi)),
            InlineKeyboardButton("▶", callback_data=dato(vista, viste.sposta(vista, ancora, 1))),
        ],
        [
            InlineKeyboardButton(("● " if v == vista else "") + nome, callback_data=dato(v, ancora))
            for v, nome in (("g", "Giorno"), ("s", "Settimana"), ("m", "Mese"))
        ],
    ]
    if vista == "s":  # un pulsante per giorno, per aprirne il dettaglio
        righe.append([
            InlineKeyboardButton(f"{viste._GIORNI[g.weekday()]} {g.day}", callback_data=dato("g", g))
            for g in viste.giorni_della_vista("s", ancora)
        ])
    return InlineKeyboardMarkup(righe)


def _costruisci_vista(repo, vista: str, ancora: dt.date, oggi: dt.date):
    """(testo, tastiera) della vista, con i dati del calendario."""
    giorni_chiesti = viste.giorni_della_vista(vista, ancora)
    turni = repo.turni_tra(giorni_chiesti[0], giorni_chiesti[-1])
    # gli impegni del giorno prima servono per la notte che finisce alle 6 del primo giorno
    impegni = repo.impegni_con_routine_tra(giorni_chiesti[0] - dt.timedelta(days=1), giorni_chiesti[-1])
    giorni = costruisci_giorni(giorni_chiesti, turni, impegni, repo.sigle())
    famiglia = repo.famiglia()
    bimbi = _bimbi(famiglia)
    buchi = trova_buchi(
        giorni, impegni, bimbi, oggi,
        repo.coperture_tra(giorni_chiesti[0] - dt.timedelta(days=1), giorni_chiesti[-1]),
    )
    applica_buchi(giorni, buchi, bimbi, oggi)
    testo = {"g": lambda: viste.testo_giorno(giorni[0], famiglia, oggi, buchi),
             "s": lambda: viste.testo_settimana(giorni, famiglia, oggi),
             "m": lambda: viste.testo_mese(giorni, famiglia, oggi)}[vista]()
    return testo, _tastiera_vista(vista, ancora, oggi)


def _bimbi(famiglia: dict[str, Persona]) -> list[str]:
    """I bimbi da controllare: quelli con il nome impostato (senza nome non si sa se esistono)."""
    return [r for r in ("figlio1", "figlio2") if famiglia[r].nome]


@dataclass
class _DatiConflitti:
    mese: dt.date
    corrente: dt.date
    famiglia: dict
    giorni: list
    turni_mese: list
    bimbi: list
    buchi: list
    orfane: list          # coperture che non servono piu' (nessun buco in quelle ore)


def _dati_conflitti(repo, mese: dt.date, oggi: dt.date) -> _DatiConflitti:
    """I buchi del mese `mese` (primo giorno), da oggi in poi, e le coperture rimaste senza buco."""
    corrente = oggi.replace(day=1)
    mese = min(max(mese.replace(day=1), corrente), viste.sposta("m", corrente, 12))
    ultimo = viste.giorni_della_vista("m", mese)[-1]
    primo = max(mese, oggi)
    famiglia = repo.famiglia()
    turni_mese = repo.turni_tra(mese, ultimo)
    impegni = repo.impegni_con_routine_tra(primo - dt.timedelta(days=1), ultimo)
    giorni = costruisci_giorni([primo + dt.timedelta(days=n) for n in range((ultimo - primo).days + 1)],
                               turni_mese, impegni, repo.sigle())
    bimbi = _bimbi(famiglia)
    coperture = repo.coperture_tra(primo - dt.timedelta(days=1), ultimo)
    buchi = trova_buchi(giorni, impegni, bimbi, oggi, coperture)
    orfane = []
    if bimbi:
        usate = {b.copertura_id for b in buchi}
        incerti = {g.data for g in giorni if g.sconosciute}     # sigle non spiegate: non so se c'e' un buco
        orfane = [c for c in coperture
                  if c.id not in usate and primo <= c.data <= ultimo and c.data not in incerti]
    return _DatiConflitti(mese, corrente, famiglia, giorni, turni_mese, bimbi, buchi, orfane)


def _costruisci_conflitti(repo, mese: dt.date, oggi: dt.date, risolti: bool = False):
    """(testo, tastiera) dei buchi del mese `mese` (primo giorno), da oggi in poi.

    Di norma solo quelli da sistemare; con `risolti=True` quelli con la soluzione confermata.
    """
    d = _dati_conflitti(repo, mese, oggi)
    mese, corrente, famiglia, giorni, turni_mese, bimbi, buchi = (
        d.mese, d.corrente, d.famiglia, d.giorni, d.turni_mese, d.bimbi, d.buchi)
    note = []
    if not bimbi:
        note.append("ℹ️ Non hai ancora scritto i nomi dei bimbi (⚙️ Altro → Famiglia): per ora non li controllo.")
    for ruolo in GENITORI:
        if not any(t["ruolo"] == ruolo for t in turni_mese):
            note.append(
                f"ℹ️ Per {famiglia[ruolo].pulsante} non ci sono turni salvati a {viste._MESI[mese.month]}: lo considero libero."
            )
    sconosciute = sorted({s for g in giorni for s in g.sconosciute})
    if sconosciute:
        note.append(
            f"⚪ Sigle non ancora spiegate ({', '.join(sconosciute)}): dove l'altro genitore non è libero "
            "non posso dire se i bimbi restano soli. /sigle"
        )
    if d.orfane and not risolti:
        n = len(d.orfane)
        note.append(
            f"ℹ️ {n} {'soluzione non serve' if n == 1 else 'soluzioni non servono'} più: "
            "in quelle ore c'è già qualcuno (turni o impegni cambiati)."
        )
    testo = viste.testo_conflitti(buchi, famiglia, mese, oggi, note, risolti)

    def dato(d_: dt.date) -> str:
        return f"cf:{d_.year:04d}-{d_.month:02d}" + (":r" if risolti else "")

    confermati = [b for b in buchi if b.stato == CONFERMATA]
    if risolti:
        righe = _pulsanti_buchi(confermati, famiglia, oggi)
        righe.append([InlineKeyboardButton("↩️ Da sistemare", callback_data=f"cf:{mese.year:04d}-{mese.month:02d}")])
    else:
        righe = _pulsanti_buchi([b for b in buchi if b.stato != CONFERMATA], famiglia, oggi)
        if confermati:
            n = len(viste.raggruppa_buchi(confermati))
            righe.append([InlineKeyboardButton(f"✅ Risolti ({n})",
                                               callback_data=f"cf:{mese.year:04d}-{mese.month:02d}:r")])
        if d.orfane:
            righe.append([InlineKeyboardButton("🗑 Togli quelle che non servono",
                                               callback_data=f"cs:z:{mese.year:04d}-{mese.month:02d}")])
    riga = []
    if mese > corrente:
        riga.append(InlineKeyboardButton("◀", callback_data=dato(viste.sposta("m", mese, -1))))
    riga.append(InlineKeyboardButton("📍 Questo mese", callback_data=dato(corrente)))
    if mese < viste.sposta("m", corrente, 12):
        riga.append(InlineKeyboardButton("▶", callback_data=dato(viste.sposta("m", mese, 1))))
    return testo, InlineKeyboardMarkup(righe + [riga])


_MAX_PULSANTI_BUCHI = 10
_FORMATO_ORA = "%Y%m%d%H%M"


def _maschera_bimbi(gruppo) -> int:
    """1 = figlio1, 2 = figlio2, 3 = entrambi."""
    return sum({"figlio1": 1, "figlio2": 2}[b.figlio] for b in gruppo)


def _bimbi_da_maschera(maschera: int) -> list[str]:
    return [r for r, bit in (("figlio1", 1), ("figlio2", 2)) if maschera & bit]


def _pulsanti_buchi(buchi, famiglia, oggi: dt.date) -> list[list[InlineKeyboardButton]]:
    """Un pulsante per ogni buco da sistemare: prima i scoperti, poi le soluzioni da confermare, poi il resto."""
    ordine = {APERTO: 0, PROPOSTA: 1, CONFERMATA: 2}
    gruppi = sorted(viste.raggruppa_buchi(buchi), key=lambda g: (ordine[g[0].stato], g[0].dal))
    righe = []
    for gruppo in gruppi[:_MAX_PULSANTI_BUCHI]:
        b = gruppo[0]
        nomi = " e ".join(famiglia[x.figlio].etichetta for x in gruppo)
        testo = f"{viste.simbolo_buco(b)} {data_breve(b.giorno, oggi)} {b.dal:%H}–{b.al:%H} {nomi}"
        if b.stato != APERTO:
            testo += f" · {b.soluzione}"
        if b.stato == APERTO:
            dato = f"cs:o:{_maschera_bimbi(gruppo)}:{b.dal.strftime(_FORMATO_ORA)}:{b.al.strftime(_FORMATO_ORA)}"
        else:
            dato = "cs:m:" + ",".join(str(i) for i in dict.fromkeys(x.copertura_id for x in gruppo))
        righe.append([InlineKeyboardButton(testo[:60], callback_data=dato)])
    return righe


def _figlio_da_bit(solo: int) -> str:
    """Il figlio a cui vale una soluzione: 1 = figlio1, 2 = figlio2, 0 = tutti."""
    return {1: "figlio1", 2: "figlio2"}.get(solo, TUTTI)


MAX_RIGHE_GIORNATA = 12


def _riquadro_giornata(repo, famiglia, giorno: dt.date, oggi: dt.date) -> str:
    """Il contesto di un giorno per chi gestisce un conflitto: turni dei genitori, stato delle tre fasce e tutto
    quello che succede quel giorno (impegni, routine, soluzioni gia' scelte). Mai un errore: al peggio, niente."""
    try:
        turni = repo.turni_tra(giorno, giorno)
        impegni = repo.impegni_con_routine_tra(giorno - dt.timedelta(days=1), giorno)
        coperture = repo.coperture_tra(giorno - dt.timedelta(days=1), giorno)
        bimbi = _bimbi(famiglia)
        (g,) = costruisci_giorni([giorno], turni, impegni, repo.sigle())
        applica_buchi([g], trova_buchi([g], impegni, bimbi, giorno, coperture), bimbi, giorno)
        righe = [f"📅 {data_breve(giorno, oggi)}"]
        righe.append(" · ".join(f"{famiglia[r].pulsante}: {'/'.join(g.sigle.get(r, [])) or '—'}" for r in GENITORI))
        righe.append("   ".join(f"{viste._ICONE[f]}{g.fasce[f].simbolo}" for f in FASCE))
        voci = []
        for i in sorted((i for i in impegni if i.data == giorno), key=lambda x: (x.ora, x.titolo)):
            chi = famiglia[i.persona].pulsante if i.persona in famiglia else "👥 Tutti"
            voci.append(f"{i.ora}–{i.fine:%H:%M} {chi} · {i.titolo}" + (" 🛟" if i.copre else ""))
        for c in sorted((c for c in coperture if c.data == giorno), key=lambda x: (x.dal, x.id)):
            stato = "" if c.stato == CONFERMATA else " (da confermare)"
            dettaglio = f" — {c.nota}" if c.nota else ""
            voci.append(f"🛟 {viste._ICONE[c.fascia]} {c.soluzione}{dettaglio}{stato}")
        if len(voci) > MAX_RIGHE_GIORNATA:
            resto = len(voci) - (MAX_RIGHE_GIORNATA - 1)
            voci = voci[: MAX_RIGHE_GIORNATA - 1] + [f"… e altri {resto}"]
        return "\n".join(righe + voci)
    except Exception:  # noqa: BLE001 - il riquadro e' un aiuto in piu': non deve mai rompere la schermata
        log.warning("Riquadro della giornata non riuscito", exc_info=True)
        return ""


def _con_giornata(testo: str, repo, famiglia, giorno: dt.date, oggi: dt.date) -> str:
    riquadro = _riquadro_giornata(repo, famiglia, giorno, oggi)
    return f"{testo}\n\n{riquadro}" if riquadro else testo


def _schermata_buco(repo, famiglia, oggi, maschera: int, dal: dt.datetime, al: dt.datetime, solo: int = 0):
    """Cosa fare per un buco ancora aperto: le soluzioni tra cui scegliere.

    Di norma una soluzione vale per tutti i bimbi; con «Solo <nome>» vale per uno solo (`solo` = 1 o 2).
    """
    giorno, fascia = fascia_di(dal)
    nomi = " e ".join(famiglia[r].pulsante for r in _bimbi_da_maschera(maschera))
    if solo:
        vale = f"La soluzione vale solo per {famiglia[_figlio_da_bit(solo)].pulsante}."
    else:
        vale = "La soluzione vale per tutti i bimbi."
    testo = (
        f"🔴 {data_breve(giorno, oggi)} · {viste._ICONE[fascia]} {dal:%H:%M}–{al:%H:%M} · {nomi}\n"
        f"Come lo copri? {vale} Resta «da confermare» finché non la confermi."
    )
    testo = _con_giornata(testo, repo, famiglia, giorno, oggi)
    fine = f"{maschera}:{dal.strftime(_FORMATO_ORA)}:{al.strftime(_FORMATO_ORA)}"
    coda = f":{solo}" if solo else ""
    pulsanti = [InlineKeyboardButton(nome, callback_data=f"cs:s:{fine}:{sid}{coda}") for sid, nome in repo.soluzioni()]
    righe = [pulsanti[i:i + 2] for i in range(0, len(pulsanti), 2)]
    righe.append([InlineKeyboardButton("✍️ Altra…", callback_data=f"cs:x:{fine}{coda}")])
    if len(_bimbi(famiglia)) >= 2:       # con un solo bimbo la scelta non ha senso
        if solo:
            righe.append([InlineKeyboardButton("👥 Per tutti i bimbi", callback_data=f"cs:o:{fine}")])
        else:
            righe.append([
                InlineKeyboardButton(f"Solo {famiglia[r].etichetta}", callback_data=f"cs:o:{fine}:{bit}")
                for r, bit in (("figlio1", 1), ("figlio2", 2)) if maschera & bit
            ])
    if not solo and fascia in FASCE_CAMBIO:
        cambi = [
            InlineKeyboardButton(f"🔄 Cambia turno {famiglia[r].etichetta}", callback_data=f"ct:v:{g}:{fine}")
            for r, g in (("mamma", "m"), ("papa", "p")) if _dati_cambio(repo, r, giorno, fascia, oggi) is not None
        ]
        if cambi:
            righe.append(cambi)
    righe.append([InlineKeyboardButton("↩️ Indietro", callback_data=f"cf:{giorno.year:04d}-{giorno.month:02d}")])
    return testo, InlineKeyboardMarkup(righe)


def _giorno_corto(d: dt.date) -> str:
    return f"{viste._GIORNI[d.weekday()]} {d.day}"


def _schermata_cambio(c, cambio, famiglia, oggi, repo):
    """Un cambio turno in attesa: quando e' approvato si conferma e il bot cambia davvero i turni."""
    nome = famiglia[cambio["ruolo"]].pulsante
    testo = (
        f"🔄 Cambio turno · {nome}\n"
        f"Lascia «{cambio['sigla_vecchia']}» di {data_breve(cambio['data_vecchia'], oggi)} "
        f"e fa «{cambio['sigla_nuova']}» di {data_breve(cambio['data_nuova'], oggi)}.\n"
        f"Stato: 🟠 in attesa. Quando il cambio è approvato, tocca «Approvato»: tolgo il turno vecchio e scrivo il nuovo."
    )
    testo = _con_giornata(testo, repo, famiglia, c.data, oggi)
    righe = [
        [InlineKeyboardButton("✅ Approvato: applica", callback_data=f"cs:c:{c.id}", style="success")],
        [InlineKeyboardButton("🗑 Annulla il cambio", callback_data=f"cs:t:{c.id}")],
        [InlineKeyboardButton("↩️ Indietro", callback_data=f"cf:{c.data.year:04d}-{c.data.month:02d}")],
    ]
    return testo, InlineKeyboardMarkup(righe)


def _schermata_copertura(coperture, famiglia, oggi, repo=None):
    """Una soluzione gia' scelta: confermarla, cambiarne l'orario o toglierla."""
    c = coperture[0]
    if repo is not None:
        cambio = repo.cambio_turno_di_copertura(c.id)
        if cambio is not None:
            return _schermata_cambio(c, cambio, famiglia, oggi, repo)
    nomi = " e ".join(
        famiglia[r].pulsante for r in (_bimbi(famiglia) if c.figlio == TUTTI else [c.figlio])
    ) or "tutti i bimbi"
    stato = "✅ confermata" if c.stato == CONFERMATA else "🟠 da confermare"
    testo = (
        f"🛟 {c.soluzione}" + (f" ({c.nota})" if c.nota else "") + f" · {nomi}\n"
        f"{data_breve(c.data, oggi)} · {viste._ICONE[c.fascia]} {c.dal:%H:%M}–{c.al:%H:%M}\n"
        f"Stato: {stato}"
    )
    if repo is not None:
        testo = _con_giornata(testo, repo, famiglia, c.data, oggi)
    ids = ",".join(str(x.id) for x in coperture)
    righe = []
    if c.stato != CONFERMATA:
        righe.append([InlineKeyboardButton("✅ Confermata", callback_data=f"cs:c:{ids}", style="success")])
    righe.append([InlineKeyboardButton("🕐 Cambia orario", callback_data=f"cs:h:{ids}"),
                  InlineKeyboardButton("🗑 Togli", callback_data=f"cs:t:{ids}")])
    righe.append([InlineKeyboardButton("↩️ Indietro", callback_data=f"cf:{c.data.year:04d}-{c.data.month:02d}")])
    return testo, InlineKeyboardMarkup(righe)


async def bottone_copertura(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        return
    context.user_data.pop("altra_copertura", None)
    context.user_data.pop("orario_copertura", None)
    oggi = _oggi(context)
    famiglia = repo.famiglia()
    parti = query.data.split(":")
    azione = parti[1]
    avviso = ""

    if azione == "z":      # togli le coperture che non servono piu' (nessun buco in quelle ore)
        mese = _mese_da_dato(parti[2], oggi)
        orfane = _dati_conflitti(repo, mese, oggi).orfane
        if orfane:
            repo.togli_coperture([c.id for c in orfane])
        testo, tastiera = _costruisci_conflitti(repo, mese, oggi)
        await query.answer(f"Tolte {len(orfane)}" if orfane else "Non ce n'erano")
        try:
            await query.edit_message_text(testo, reply_markup=tastiera)
        except Exception:  # noqa: BLE001
            log.info("Conflitti non aggiornati (probabilmente identici a prima)")
        return

    if azione in ("o", "s", "x"):
        maschera = int(parti[2])
        dal = dt.datetime.strptime(parti[3], _FORMATO_ORA)
        al = dt.datetime.strptime(parti[4], _FORMATO_ORA)
        giorno, fascia = fascia_di(dal)
        if not dal < al <= intervallo_fascia(giorno, fascia)[1]:
            await query.answer("Questo buco non è più valido: riapri Conflitti.", show_alert=True)
            return
        posto_solo = 6 if azione == "s" else 5       # dopo l'id della soluzione, se c'e'
        solo = int(parti[posto_solo]) if len(parti) > posto_solo else 0
        if solo not in (0, 1, 2):
            solo = 0
        if azione == "o":
            testo, tastiera = _schermata_buco(repo, famiglia, oggi, maschera, dal, al, solo)
        elif azione == "x":
            context.user_data["altra_copertura"] = {
                "maschera": maschera, "dal": dal.isoformat(), "al": al.isoformat(), "solo": solo}
            await query.answer()
            per_chi = (f"vale solo per {famiglia[_figlio_da_bit(solo)].pulsante}" if solo
                       else "vale per tutti i bimbi")
            await query.message.reply_text(
                "Scrivi cosa copre il buco, per esempio «dai nonni» o «dorme dall'amichetto» "
                f"({per_chi}, massimo 60 caratteri)."
            )
            return
        else:
            nome = dict(repo.soluzioni()).get(int(parti[5]))
            if nome is None:
                await query.answer("Questa soluzione non c'è più: riapri Conflitti.", show_alert=True)
                return
            ids = [repo.aggiungi_copertura(_figlio_da_bit(solo), giorno, fascia, dal, al, nome, "",
                                           update.effective_user.id)]
            testo, tastiera = _schermata_copertura(repo.coperture(ids), famiglia, oggi, repo)
    else:
        ids = [int(x) for x in parti[2].split(",") if x]
        coperture = repo.coperture(ids)
        if not coperture:
            await query.answer("Questa soluzione non c'è più: riapri Conflitti.", show_alert=True)
            return
        if azione == "m":
            testo, tastiera = _schermata_copertura(coperture, famiglia, oggi, repo)
        elif azione == "c":
            cambio = repo.cambio_turno_di_copertura(ids[0]) if len(ids) == 1 else None
            if cambio is not None:
                if not repo.applica_cambio_turno(ids[0], famiglia[cambio["ruolo"]].etichetta):
                    await query.answer(
                        f"Il turno «{cambio['sigla_vecchia']}» di {_giorno_corto(cambio['data_vecchia'])} non c'è più "
                        "(la tabella è cambiata?): non posso applicare il cambio. Puoi annullarlo.",
                        show_alert=True,
                    )
                    return
                testo, tastiera = _costruisci_conflitti(repo, coperture[0].data.replace(day=1), oggi)
                testo = (
                    f"✅ Cambio applicato: tolto «{cambio['sigla_vecchia']}» di {_giorno_corto(cambio['data_vecchia'])}, "
                    f"scritto «{cambio['sigla_nuova']}» di {_giorno_corto(cambio['data_nuova'])}.\n\n" + testo
                )[:4000]
                avviso = "Cambio applicato!"
            else:
                repo.conferma_coperture(ids)
                testo, tastiera = _schermata_copertura(repo.coperture(ids), famiglia, oggi, repo)
                avviso = "Confermata!"
        elif azione == "h":
            context.user_data["orario_copertura"] = ids
            c = coperture[0]
            inizio, fine = intervallo_fascia(c.data, c.fascia)
            await query.answer()
            await query.message.reply_text(
                f"Scrivi l'orario che copre, dentro {inizio:%H:%M}–{fine:%H:%M}: per esempio «16-18» o «16:30-18»."
            )
            return
        else:  # "t": togli
            repo.togli_coperture(ids)
            testo, tastiera = _costruisci_conflitti(repo, coperture[0].data.replace(day=1), oggi)
            avviso = "Tolta"
    await query.answer(avviso or None)
    try:
        await query.edit_message_text(testo, reply_markup=tastiera)
    except Exception:  # noqa: BLE001 - tipico: "message is not modified"
        log.info("Schermata coperture non aggiornata (probabilmente identica a prima)")


async def _risposta_copertura(update: Update, context: ContextTypes.DEFAULT_TYPE, repo, famiglia, testo: str) -> bool:
    """Le frasi che seguono una domanda su una copertura («dorme dall'amico», «16-18»). True se l'ha usata."""
    msg = update.message
    oggi = _oggi(context)
    altra = context.user_data.pop("altra_copertura", None)
    if altra:
        nota = " ".join(testo.split())[:60]
        dal, al = dt.datetime.fromisoformat(altra["dal"]), dt.datetime.fromisoformat(altra["al"])
        giorno, fascia = fascia_di(dal)
        ids = [repo.aggiungi_copertura(_figlio_da_bit(altra.get("solo", 0)), giorno, fascia, dal, al, "Altra", nota,
                                       update.effective_user.id)]
        t, tastiera = _schermata_copertura(repo.coperture(ids), famiglia, oggi, repo)
        await msg.reply_text(t, reply_markup=tastiera)
        return True
    ids = context.user_data.pop("orario_copertura", None)
    if ids:
        coperture = repo.coperture(ids)
        if not coperture:
            await msg.reply_text("Questa soluzione non c'è più.")
            return True
        c = coperture[0]
        orario = interpreta_orario(testo, c.data, c.fascia)
        if orario is None:
            inizio, fine = intervallo_fascia(c.data, c.fascia)
            context.user_data["orario_copertura"] = ids       # riprova alla prossima frase
            await msg.reply_text(
                f"Non ho capito l'orario. Scrivilo dentro {inizio:%H:%M}–{fine:%H:%M}, per esempio «16-18». "
                "(Per lasciare com'è, tocca un altro pulsante.)"
            )
            return True
        repo.cambia_orario_coperture(ids, *orario)
        t, tastiera = _schermata_copertura(repo.coperture(ids), famiglia, oggi, repo)
        await msg.reply_text(t, reply_markup=tastiera)
        return True
    return False


# ---------- cambio turno (da un conflitto) ----------

_GENITORE_DA_LETTERA = {"m": "mamma", "p": "papa"}
_FASCIA_DA_LETTERA = {"m": "mattino", "p": "pomeriggio"}


def _dati_cambio(repo, ruolo: str, giorno: dt.date, fascia: str, oggi: dt.date):
    """(sigla del turno da lasciare, giorni proposti) oppure None se lasciare quel turno non chiude il buco."""
    primo = giorno.replace(day=1)
    ultimo = viste.giorni_della_vista("m", primo)[-1]
    turni = repo.turni_tra(primo, ultimo)
    sigle = repo.sigle()
    sigla = turno_da_lasciare(turni, sigle, ruolo, giorno, fascia)
    if sigla is None:
        return None
    impegni = repo.impegni_con_routine_tra(primo - dt.timedelta(days=1), ultimo)
    coperture = repo.coperture_tra(primo - dt.timedelta(days=1), ultimo)
    proposte = proponi_cambi(turni, impegni, sigle, coperture, _bimbi(repo.famiglia()), ruolo, giorno, fascia, oggi)
    if proposte is None:
        return None
    return sigla, proposte


def _parti_cambio(dato: str):
    """Smonta «ct:<azione>:<g>:<maschera>:<dal>:<al>[:...]»."""
    p = dato.split(":")
    return p[1], _GENITORE_DA_LETTERA[p[2]], p[2], int(p[3]), dt.datetime.strptime(p[4], _FORMATO_ORA), \
        dt.datetime.strptime(p[5], _FORMATO_ORA), p[6:]


async def _scelta_sigla_o_crea(repo, famiglia, oggi, ruolo, g, fine, dal, al, d2, f2, sigla_vecchia, utente, rispondi):
    """Dopo aver scelto giorno e fascia nuovi: se la sigla e' una sola crea il cambio, altrimenti la chiede."""
    opzioni = opzioni_sigla(sigla_vecchia, f2, repo.sigle())
    if len(opzioni) > 1:
        lettera = "m" if f2 == "mattino" else "p"
        pulsanti = [InlineKeyboardButton(o, callback_data=f"ct:s:{g}:{fine}:{d2:%Y%m%d}:{lettera}:{i}")
                    for i, o in enumerate(opzioni[:12])]
        await rispondi(
            f"Quale sigla scrivo per {_giorno_corto(d2)} ({f2})?",
            InlineKeyboardMarkup([pulsanti[i:i + 4] for i in range(0, len(pulsanti), 4)]),
        )
        return
    cid = _crea_cambio_e_id(repo, famiglia, ruolo, dal, al, d2, f2, opzioni[0], sigla_vecchia, utente)
    testo, tastiera = _schermata_copertura(repo.coperture([cid]), famiglia, oggi, repo)
    await rispondi(testo, tastiera)


def _crea_cambio_e_id(repo, famiglia, ruolo, dal, al, d2, f2, sigla_nuova, sigla_vecchia, utente) -> int:
    giorno, fascia = fascia_di(dal)
    nota = f"lascia {sigla_vecchia} {_giorno_corto(giorno)}, fa {sigla_nuova} {_giorno_corto(d2)}"
    cid = repo.aggiungi_copertura(TUTTI, giorno, fascia, dal, al, f"Cambio turno {famiglia[ruolo].etichetta}", nota, utente)
    repo.aggiungi_cambio_turno(cid, ruolo, giorno, sigla_vecchia, d2, sigla_nuova)
    return cid


async def bottone_cambio_turno(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        return
    context.user_data.pop("altra_copertura", None)
    context.user_data.pop("orario_copertura", None)
    context.user_data.pop("cambio_scrivi", None)
    oggi = _oggi(context)
    famiglia = repo.famiglia()
    azione, ruolo, g, maschera, dal, al, resto = _parti_cambio(query.data)
    giorno, fascia = fascia_di(dal)
    fine = f"{maschera}:{dal.strftime(_FORMATO_ORA)}:{al.strftime(_FORMATO_ORA)}"
    if not dal < al <= intervallo_fascia(giorno, fascia)[1]:
        await query.answer("Questo buco non è più valido: riapri Conflitti.", show_alert=True)
        return
    dati = _dati_cambio(repo, ruolo, giorno, fascia, oggi)
    if dati is None:
        await query.answer("Questo cambio non è più possibile: riapri Conflitti.", show_alert=True)
        return
    sigla_vecchia, proposte = dati
    indietro = [InlineKeyboardButton("↩️ Indietro", callback_data=f"cs:o:{fine}")]

    async def rispondi(testo, tastiera):
        await query.answer()
        try:
            await query.edit_message_text(testo, reply_markup=tastiera)
        except Exception:  # noqa: BLE001
            await query.message.reply_text(testo, reply_markup=tastiera)

    if azione == "v":
        nome = famiglia[ruolo].pulsante
        testa = (
            f"🔄 Cambio turno · {nome} lascia «{sigla_vecchia}» di {data_breve(giorno, oggi)} "
            f"({viste._ICONE[fascia]} {fascia}): quel giorno è libera e il buco si chiude.\n"
        )
        pulsanti = [
            InlineKeyboardButton(f"{data_breve(d, oggi)} · {viste._ICONE[f]} {f}",
                                 callback_data=f"ct:n:{g}:{fine}:{d:%Y%m%d}:{'m' if f == 'mattino' else 'p'}")
            for d, f in proposte
        ]
        righe = [[b] for b in pulsanti]
        righe.append([InlineKeyboardButton("✍️ Scelgo io", callback_data=f"ct:w:{g}:{fine}")])
        righe.append(indietro)
        if proposte:
            testo = (testa + f"In questi giorni di {viste._MESI[giorno.month]} {nome} è a casa e, se andasse al lavoro, "
                     "i bimbi resterebbero comunque con qualcuno. Quale giorno prenderebbe al posto suo? "
                     "(mattino o pomeriggio, mai la notte)")
        else:
            testo = (testa + f"Nel mese di {viste._MESI[giorno.month]} non trovo un giorno in cui possa andare al lavoro "
                     "senza lasciare i bimbi scoperti. Puoi scegliere tu un giorno.")
        await rispondi(testo, InlineKeyboardMarkup(righe))
        return
    if azione == "w":
        context.user_data["cambio_scrivi"] = {"g": g, "fine": fine}
        await query.answer()
        await query.message.reply_text(
            f"Scrivi quale giorno prende {famiglia[ruolo].etichetta}, con mattino o pomeriggio: per esempio "
            "«22 mattino» o «5 gennaio pomeriggio». Non controllo se crea buchi: ti fidi tu."
        )
        return
    d2 = dt.datetime.strptime(resto[0], "%Y%m%d").date()
    f2 = _FASCIA_DA_LETTERA[resto[1]]
    if d2 < oggi:
        await query.answer("Quel giorno è già passato.", show_alert=True)
        return
    if azione == "n":
        await _scelta_sigla_o_crea(repo, famiglia, oggi, ruolo, g, fine, dal, al, d2, f2, sigla_vecchia,
                                   update.effective_user.id, rispondi)
        return
    # azione == "s": la sigla scelta tra quelle possibili
    opzioni = opzioni_sigla(sigla_vecchia, f2, repo.sigle())
    indice = int(resto[2])
    if indice >= len(opzioni):
        await query.answer("Questa scelta non c'è più: riprova.", show_alert=True)
        return
    cid = _crea_cambio_e_id(repo, famiglia, ruolo, dal, al, d2, f2, opzioni[indice], sigla_vecchia,
                            update.effective_user.id)
    testo, tastiera = _schermata_copertura(repo.coperture([cid]), famiglia, oggi, repo)
    await rispondi(testo, tastiera)


async def _risposta_cambio_turno(update: Update, context: ContextTypes.DEFAULT_TYPE, repo, famiglia, testo: str) -> bool:
    """«22 mattino» dopo «✍️ Scelgo io». True se la frase e' stata usata."""
    stato = context.user_data.pop("cambio_scrivi", None)
    if not stato:
        return False
    msg = update.message
    oggi = _oggi(context)
    _, ruolo, g, maschera, dal, al, _ = _parti_cambio(f"ct:w:{stato['g']}:{stato['fine']}")
    giorno, fascia = fascia_di(dal)
    dati = _dati_cambio(repo, ruolo, giorno, fascia, oggi)
    if dati is None:
        await msg.reply_text("Questo cambio non è più possibile: riapri Conflitti.")
        return True
    esito = interpreta_giorno_fascia(testo, giorno.replace(day=1), oggi)
    if isinstance(esito, str):
        context.user_data["cambio_scrivi"] = stato           # riprova alla prossima frase
        await msg.reply_text(esito + " (Per lasciar perdere, tocca un altro pulsante.)")
        return True

    async def rispondi(t, tastiera):
        await msg.reply_text(t, reply_markup=tastiera)

    d2, f2 = esito
    await _scelta_sigla_o_crea(repo, famiglia, oggi, ruolo, g, stato["fine"], dal, al, d2, f2, dati[0],
                               update.effective_user.id, rispondi)
    return True


async def _manda_conflitti(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await update.effective_message.reply_text(
            "Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE."
        )
        return
    oggi = _oggi(context)
    testo, tastiera = _costruisci_conflitti(repo, oggi, oggi)
    await update.effective_message.reply_text(testo, reply_markup=tastiera)


async def cmd_conflitti(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _manda_conflitti(update, context)


async def bottone_conflitti(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        return
    anno, mese = query.data.split(":")[1].split("-")
    testo, tastiera = _costruisci_conflitti(
        repo, dt.date(int(anno), int(mese), 1), _oggi(context), risolti=query.data.endswith(":r")
    )
    await query.answer()
    try:
        await query.edit_message_text(testo, reply_markup=tastiera)
    except Exception:  # noqa: BLE001 - tipico: "message is not modified"
        log.info("Conflitti non aggiornati (probabilmente identici a prima)")


async def _manda_vista(update: Update, context: ContextTypes.DEFAULT_TYPE, vista: str) -> None:
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await update.effective_message.reply_text(
            "Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE."
        )
        return
    oggi = _oggi(context)
    testo, tastiera = _costruisci_vista(repo, vista, oggi, oggi)
    await update.effective_message.reply_text(testo, reply_markup=tastiera)


async def cmd_oggi(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _manda_vista(update, context, "g")


async def cmd_settimana(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _manda_vista(update, context, "s")


async def cmd_mese(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _autorizzato(update, context):
        await _manda_vista(update, context, "m")


async def bottone_vista(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        return
    _, vista, testo_data = query.data.split(":")
    try:
        ancora = dt.date.fromisoformat(testo_data)
    except ValueError:
        await query.answer()
        return
    testo, tastiera = _costruisci_vista(repo, vista, ancora, _oggi(context))
    await query.answer()
    try:
        await query.edit_message_text(testo, reply_markup=tastiera)
    except Exception:  # noqa: BLE001 - tipico: "message is not modified" (stessa vista di prima)
        log.info("Vista non aggiornata (probabilmente identica a prima)")


# ---------- modifiche a parole: impegni e turni ----------

def _tastiera_modifica(modifica_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Conferma", callback_data=f"md:ok:{modifica_id}", style="success"),
        InlineKeyboardButton("↩️ Annulla", callback_data=f"md:no:{modifica_id}"),
    ]])


async def _messaggio_libero(
    update: Update, context: ContextTypes.DEFAULT_TYPE, repo, famiglia: dict[str, Persona], testo: str
) -> None:
    """Un messaggio scritto a parole: una o piu' operazioni su impegni e turni, da confermare."""
    msg = update.message
    interprete: InterpreteModifiche | None = context.application.bot_data.get("interprete")
    if interprete is None:
        await msg.reply_text(
            "La chiave di Claude non è configurata (ANTHROPIC_API_KEY nel file .env): "
            "non posso leggere i messaggi scritti a parole."
        )
        return
    if len(testo) > MAX_CARATTERI_MESSAGGIO:
        await msg.reply_text(f"Il messaggio è troppo lungo (massimo {MAX_CARATTERI_MESSAGGIO} caratteri).")
        return

    destinatario = context.user_data.pop("destinatario", None)
    sospeso = context.user_data.pop("sospeso", None)
    giri = 0
    if sospeso:  # il messaggio e' la risposta a una mia domanda: lo unisco a quello di prima
        testo = f"{sospeso['testo']}. {testo}"[:MAX_CARATTERI_MESSAGGIO]
        destinatario = destinatario or sospeso["destinatario"]
        giri = sospeso["giri"] + 1

    oggi = _oggi(context)
    # Gli impegni che si possono togliere: quelli di una settimana fa fino a sei mesi avanti.
    noti = repo.impegni_tra(oggi - dt.timedelta(days=7), oggi + dt.timedelta(days=180))
    try:
        routine = repo.routine()
        coperture = repo.coperture_tra(oggi, oggi + dt.timedelta(days=180))
        nomi_soluzioni = [nome for _, nome in repo.soluzioni()]
        lettura = await interprete.interpreta(
            testo, oggi, {r: famiglia[r].nome for r in RUOLI}, noti, routine, coperture, nomi_soluzioni)
    except ErroreLettura as e:
        await msg.reply_text(str(e))
        return
    if lettura.uso is not None:
        costo = lettura.uso.costo_usd
        log.info(
            "Messaggio a parole: %s token in ingresso, %s in uscita, costo stimato %s USD",
            lettura.uso.token_ingresso, lettura.uso.token_uscita,
            f"{costo:.4f}" if costo is not None else "n.d.",
        )

    esito = prepara(
        lettura.operazioni, oggi, destinatario, famiglia, dict(noti), repo.sigle_del_giorno, repo.sigle(),
        {r.id: r for r in routine}, {c.id: c for c in coperture}, nomi_soluzioni,
    )
    if not esito.passi:
        if esito.aspetta and giri < 2:
            context.user_data["sospeso"] = {"testo": testo, "destinatario": destinatario, "giri": giri}
        await msg.reply_text(esito.messaggio)
        return

    modifica_id = repo.salva_modifica(esito.passi, update.effective_user.id)
    await msg.reply_text(
        messaggio_riepilogo(esito.passi, esito.avvisi), reply_markup=_tastiera_modifica(modifica_id)
    )


async def bottone_modifica(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        return
    _, azione, testo_id = query.data.split(":")
    modifica_id = int(testo_id)

    if azione == "no":
        if repo.annulla_modifica(modifica_id):
            await query.answer("Annullato")
            nuovo_testo = "↩️ Annullato: non ho cambiato niente."
        else:
            await query.answer("Questa modifica non c'è più: è già stata confermata o annullata.", show_alert=True)
            await _togli_tastiera_bozza(context.bot, query.message.chat_id, query.message.message_id)
            return
    else:
        esito = repo.applica_modifica(modifica_id)
        if esito is None:
            await query.answer("Questa modifica non c'è più: è già stata confermata o annullata.", show_alert=True)
            await _togli_tastiera_bozza(context.bot, query.message.chat_id, query.message.message_id)
            return
        await query.answer("Fatto!")
        passi, saltati = esito
        nuovo_testo = messaggio_fatto(passi, saltati)
    try:
        await query.edit_message_text(nuovo_testo)
    except Exception:  # noqa: BLE001 - il cambiamento e' gia' fatto: il resto e' solo cosmetico
        log.warning("Non sono riuscito ad aggiornare il messaggio della modifica", exc_info=True)
    if azione == "ok":
        oggi = _oggi(context)
        testo, tastiera = _con_avviso_buchi(
            repo, testo_conferma_modifiche(passi, saltati), [oggi, viste.sposta("m", oggi.replace(day=1), 1)], oggi)
        await _conferma_in_fondo(context, query.message.chat_id, testo, tastiera)


# ---------- report mensile dei genitori, impegni dei bimbi, catalogo soluzioni ----------

_GENITORI_REPORT = {"m": ("mamma",), "p": ("papa",), "i": ("mamma", "papa")}


def _limiti_mesi(oggi: dt.date) -> tuple[dt.date, dt.date, dt.date]:
    """(primo mese consultabile, mese corrente, ultimo): un anno indietro e un anno avanti."""
    corrente = oggi.replace(day=1)
    return viste.sposta("m", corrente, -12), corrente, viste.sposta("m", corrente, 12)


def _mese_da_dato(testo: str, oggi: dt.date) -> dt.date:
    anno, mese = testo.split("-")
    primo, _, ultimo = _limiti_mesi(oggi)
    return min(max(dt.date(int(anno), int(mese), 1), primo), ultimo)


def _riga_mesi(prefisso: str, mese: dt.date, oggi: dt.date) -> list[InlineKeyboardButton]:
    """Le frecce ◀ 📍 ▶ per cambiare mese; `prefisso` e' tutto il dato prima dell'AAAA-MM."""
    primo, corrente, ultimo = _limiti_mesi(oggi)

    def dato(d: dt.date) -> str:
        return f"{prefisso}{d.year:04d}-{d.month:02d}"

    riga = []
    if mese > primo:
        riga.append(InlineKeyboardButton("◀", callback_data=dato(viste.sposta("m", mese, -1))))
    riga.append(InlineKeyboardButton("📍 Questo mese", callback_data=dato(corrente)))
    if mese < ultimo:
        riga.append(InlineKeyboardButton("▶", callback_data=dato(viste.sposta("m", mese, 1))))
    return riga


def _costruisci_report(repo, chi: str | None, mese: dt.date, oggi: dt.date):
    famiglia = repo.famiglia()
    scelte = [("m", famiglia["mamma"].pulsante), ("p", famiglia["papa"].pulsante), ("i", "👥 Insieme")]
    prima_riga = [
        InlineKeyboardButton(("• " if c == chi else "") + nome, callback_data=f"rp:{c}:{mese.year:04d}-{mese.month:02d}")
        for c, nome in scelte
    ]
    if chi is None:
        return "📋 Report del mese: di chi?", InlineKeyboardMarkup([prima_riga])
    impegni = [i for _, i in repo.impegni_del_mese(mese.year, mese.month)]
    testo = viste.testo_report(
        _GENITORI_REPORT[chi], famiglia, mese, repo.turni_del_mese(mese.year, mese.month), impegni, oggi
    )
    return testo, InlineKeyboardMarkup([prima_riga, _riga_mesi(f"rp:{chi}:", mese, oggi)])


async def _mostra_report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await update.effective_message.reply_text(
            "Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE."
        )
        return
    oggi = _oggi(context)
    testo, tastiera = _costruisci_report(repo, None, oggi.replace(day=1), oggi)
    await update.effective_message.reply_text(testo, reply_markup=tastiera)


async def bottone_report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        return
    oggi = _oggi(context)
    _, chi, mese = query.data.split(":")
    testo, tastiera = _costruisci_report(repo, chi, _mese_da_dato(mese, oggi), oggi)
    await query.answer()
    try:
        await query.edit_message_text(testo, reply_markup=tastiera)
    except Exception:  # noqa: BLE001 - tipico: "message is not modified"
        log.info("Report non aggiornato (probabilmente identico a prima)")


def _costruisci_impegni_bimbi(repo, mese: dt.date, oggi: dt.date):
    famiglia = repo.famiglia()
    impegni = [i for _, i in repo.impegni_del_mese(mese.year, mese.month)]
    testo = viste.testo_impegni_bimbi(impegni, famiglia, mese, oggi)
    return testo, InlineKeyboardMarkup([_riga_mesi("ib:", mese, oggi)])


async def _mostra_impegni_bimbi(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await update.effective_message.reply_text(
            "Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE."
        )
        return
    oggi = _oggi(context)
    testo, tastiera = _costruisci_impegni_bimbi(repo, oggi.replace(day=1), oggi)
    await update.effective_message.reply_text(testo, reply_markup=tastiera)


async def bottone_impegni_bimbi(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        return
    oggi = _oggi(context)
    testo, tastiera = _costruisci_impegni_bimbi(repo, _mese_da_dato(query.data.split(":")[1], oggi), oggi)
    await query.answer()
    try:
        await query.edit_message_text(testo, reply_markup=tastiera)
    except Exception:  # noqa: BLE001
        log.info("Impegni dei bimbi non aggiornati (probabilmente identici a prima)")


MAX_CARATTERI_SOLUZIONE = 30


def _costruisci_soluzioni(repo):
    soluzioni = repo.soluzioni()
    if soluzioni:
        testo = (
            "🛟 Soluzioni tra cui scegliere per coprire un buco:\n"
            + "\n".join(f"• {nome}" for _, nome in soluzioni)
            + "\n\nTocca 🗑 per toglierne una dall'elenco (le coperture già fatte restano come sono)."
        )
    else:
        testo = "🛟 Non hai soluzioni nell'elenco: in un buco potrai usare solo «Altra…». Aggiungine una."
    righe = [[InlineKeyboardButton(f"🗑 {nome}"[:60], callback_data=f"so:t:{sid}")] for sid, nome in soluzioni]
    righe.append([InlineKeyboardButton("➕ Aggiungi", callback_data="so:a")])
    return testo, InlineKeyboardMarkup(righe)


async def _mostra_soluzioni(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await update.effective_message.reply_text(
            "Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE."
        )
        return
    testo, tastiera = _costruisci_soluzioni(repo)
    await update.effective_message.reply_text(testo, reply_markup=tastiera)


async def bottone_soluzioni(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        return
    context.user_data.pop("nuova_soluzione", None)
    parti = query.data.split(":")
    if parti[1] == "a":
        context.user_data["nuova_soluzione"] = True
        await query.answer()
        await query.message.reply_text(
            f"Scrivi il nome della nuova soluzione (per esempio «Zia Maria»), massimo {MAX_CARATTERI_SOLUZIONE} caratteri."
        )
        return
    avviso = "Tolta" if repo.togli_soluzione(int(parti[2])) else "Era già stata tolta"
    testo, tastiera = _costruisci_soluzioni(repo)
    await query.answer(avviso)
    try:
        await query.edit_message_text(testo, reply_markup=tastiera)
    except Exception:  # noqa: BLE001
        log.info("Soluzioni non aggiornate (probabilmente identiche a prima)")


async def _risposta_nuova_soluzione(update: Update, context: ContextTypes.DEFAULT_TYPE, repo, testo: str) -> bool:
    """Il nome della soluzione che si sta aggiungendo. True se la frase e' stata usata."""
    if not context.user_data.pop("nuova_soluzione", None):
        return False
    nome = " ".join(testo.split())
    if not nome or len(nome) > MAX_CARATTERI_SOLUZIONE:
        context.user_data["nuova_soluzione"] = True       # riprova alla prossima frase
        await update.message.reply_text(
            f"Il nome deve avere da 1 a {MAX_CARATTERI_SOLUZIONE} caratteri. Riscrivilo, o tocca un pulsante per lasciar perdere."
        )
        return True
    if not repo.aggiungi_soluzione(nome):
        await update.message.reply_text(f"«{nome}» c'è già nell'elenco.")
    else:
        await update.message.reply_text(f"✅ Aggiunta «{nome}».")
    testo_s, tastiera = _costruisci_soluzioni(repo)
    await update.message.reply_text(testo_s, reply_markup=tastiera)
    return True


# ---------- calendario da stampare (PDF) ----------

def _dati_stampa(repo, mese: dt.date) -> DatiStampa:
    """Tutto quello che serve al PDF del mese: turni, impegni veri (senza routine), coperture e conflitti.

    I conflitti si calcolano su tutto il mese (anche i giorni gia' passati), cosi' il foglio e' sempre completo.
    """
    mese = mese.replace(day=1)
    date = viste.giorni_della_vista("m", mese)
    primo, ultimo = date[0], date[-1]
    famiglia = repo.famiglia()
    bimbi = _bimbi(famiglia)
    impegni_tutti = repo.impegni_con_routine_tra(primo - dt.timedelta(days=1), ultimo)
    giorni = costruisci_giorni(date, repo.turni_tra(primo, ultimo), impegni_tutti, repo.sigle())
    coperture = repo.coperture_tra(primo - dt.timedelta(days=1), ultimo)
    buchi = trova_buchi(giorni, impegni_tutti, bimbi, primo, coperture)
    applica_buchi(giorni, buchi, bimbi, primo)
    veri = [i for _, i in repo.impegni_del_mese(mese.year, mese.month)]
    coperture = [c for c in coperture if primo <= c.data <= ultimo]
    return DatiStampa(mese, famiglia, giorni, veri, coperture, buchi, bimbi)


def _tastiera_stampa(oggi: dt.date) -> InlineKeyboardMarkup:
    corrente = oggi.replace(day=1)
    mesi = [viste.sposta("m", corrente, n) for n in (0, 1, 2)]
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(f"{viste._MESI[m.month]} {m.year}" if m.month == 1 else viste._MESI[m.month],
                             callback_data=f"pd:{m.year:04d}-{m.month:02d}")
        for m in mesi
    ]])


async def _mostra_stampa(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await update.effective_message.reply_text(
            "Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE."
        )
        return
    await update.effective_message.reply_text(
        "🖨 Calendario da stampare (PDF, A4 orizzontale): di quale mese?", reply_markup=_tastiera_stampa(_oggi(context))
    )


async def bottone_stampa(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not await _autorizzato(update, context):
        await query.answer()
        return
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await query.answer("Non sei collegato a nessun calendario.", show_alert=True)
        return
    oggi = _oggi(context)
    mese = _mese_da_dato(query.data.split(":", 1)[1], oggi)
    await query.answer("Preparo il PDF…")
    try:
        dati = _dati_stampa(repo, mese)
        pdf = await asyncio.to_thread(genera_pdf, dati)
    except ImportError:
        await query.message.reply_text(
            "Per fare il PDF manca la libreria reportlab. Nel Terminale, nella cartella del bot: "
            "venv/bin/pip install reportlab, poi riavvia il bot."
        )
        return
    except Exception:  # noqa: BLE001 - un problema nel disegno non deve fermare il bot
        log.warning("PDF del calendario non riuscito", exc_info=True)
        await query.message.reply_text("Non sono riuscito a fare il PDF. Riprova tra poco.")
        return
    frase, _ = stato_conflitti(dati.buchi, dati.bimbi)
    await query.message.reply_document(
        document=io.BytesIO(pdf),
        filename=f"Calendario-{mese.year:04d}-{mese.month:02d}.pdf",
        caption=f"🖨 {viste._MESI[mese.month].capitalize()} {mese.year}: {frase}\nStampalo in A4 orizzontale (la seconda pagina è il promemoria).",
    )


# ---------- vocali ----------

MAX_BYTE_VOCALE = 10 * 1024 * 1024


async def ricevi_vocale(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Un vocale (o un file audio): lo trascrivo sul computer di casa e lo tratto come un messaggio scritto."""
    if not await _autorizzato(update, context):
        return
    msg = update.message
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await msg.reply_text("Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE.")
        return
    trascrittore: Trascrittore | None = context.application.bot_data.get("trascrittore")
    if trascrittore is None:
        await msg.reply_text(
            "I vocali non sono attivi: manca WHISPER_MODELLO nel file .env (le istruzioni sono nel README). "
            "Intanto puoi scrivermi il messaggio."
        )
        return
    audio = getattr(msg, "voice", None) or getattr(msg, "audio", None)
    if audio is None:
        return
    durata = getattr(audio, "duration", None)
    if durata is not None and durata > MAX_SECONDI_VOCALE:
        await msg.reply_text(
            f"Il vocale dura {durata} secondi: il massimo è {MAX_SECONDI_VOCALE}. Spezzalo in due, o scrivimelo."
        )
        return
    if (getattr(audio, "file_size", None) or 0) > MAX_BYTE_VOCALE:
        await msg.reply_text("Il file audio è troppo grande. Mandami un vocale più corto.")
        return

    with tempfile.TemporaryDirectory(prefix="tux-audio-") as cartella:
        percorso = Path(cartella) / "vocale"
        try:
            file = await audio.get_file()
            await file.download_to_drive(custom_path=percorso)
            testo = await trascrittore.trascrivi(percorso)
        except ErroreTrascrizione as e:
            await msg.reply_text(str(e))
            return
        except Exception:  # noqa: BLE001 - rete di Telegram o altro: il vocale non va perso in silenzio
            log.warning("Vocale non elaborato", exc_info=True)
            await msg.reply_text("Non sono riuscito a scaricare o capire il vocale. Riprova, o scrivimelo.")
            return
    testo = pulisci_testo(testo)[:MAX_CARATTERI_MESSAGGIO]
    if not testo:
        await msg.reply_text("Non ho sentito niente di chiaro. Riprova, o scrivimelo.")
        return
    await msg.reply_text(f"🎙️ Ho capito: «{testo}»")
    await _gestisci_testo(update, context, testo)


# ---------- messaggi di testo ----------

async def altro_messaggio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _autorizzato(update, context):
        return
    await _gestisci_testo(update, context, (update.message.text or "").strip())


async def _gestisci_testo(update: Update, context: ContextTypes.DEFAULT_TYPE, testo: str) -> None:
    """Un testo scritto (o trascritto da un vocale): pulsanti, risposte a domande, impegni a parole."""
    cal, repo = _contesto_calendario(update, context)
    if cal is None:
        await update.message.reply_text(
            "Prima collegati a un calendario: /nuovo_calendario oppure /collegati CODICE."
        )
        return
    famiglia = repo.famiglia()

    # 1) i pulsanti in basso arrivano come testo e hanno la precedenza su tutto
    if _e_pulsante(testo, famiglia):  # chi tocca un pulsante lascia perdere la domanda in sospeso
        context.user_data.pop("altra_copertura", None)
        context.user_data.pop("orario_copertura", None)
        context.user_data.pop("nuova_soluzione", None)
        context.user_data.pop("cambio_scrivi", None)
    if _norm(testo) == _norm(PULSANTE_FAMIGLIA):
        await _mostra_famiglia(update, context)
        return
    if _norm(testo) == _norm(PULSANTE_CONFLITTI):
        await _manda_conflitti(update, context)
        return
    if _norm(testo) == _norm(PULSANTE_ALTRO):
        await _mostra_altro(update, context)
        return
    if _norm(testo) == _norm(PULSANTE_INDIETRO):
        await _torna_al_menu(update, context, famiglia)
        return
    if _norm(testo) == _norm(PULSANTE_BOZZE):
        await _mostra_bozze(update, context)
        return
    if _norm(testo) == _norm(PULSANTE_CODICE):
        await _mostra_codice(update, context)
        return
    if _norm(testo) == _norm(PULSANTE_SIGLE):
        await _mostra_sigle(update, context)
        return
    if _norm(testo) == _norm(PULSANTE_ROUTINE):
        await _mostra_routine(update, context)
        return
    if _norm(testo) == _norm(PULSANTE_SOLUZIONI):
        await _mostra_soluzioni(update, context)
        return
    if _norm(testo) == _norm(PULSANTE_REPORT):
        await _mostra_report(update, context)
        return
    if _norm(testo) == _norm(PULSANTE_IMPEGNI_BIMBI):
        await _mostra_impegni_bimbi(update, context)
        return
    if _norm(testo) == _norm(PULSANTE_STAMPA):
        await _mostra_stampa(update, context)
        return
    if _norm(testo) == _norm(PULSANTE_AIUTO):
        await update.message.reply_text(AIUTO)
        return
    if _norm(testo) == _norm(PULSANTE_ESCI):
        await cmd_esci_calendario(update, context)
        return
    for etichetta, vista in PULSANTI_VISTE:
        if _norm(testo) == _norm(etichetta):
            await _manda_vista(update, context, vista)
            return
    for ruolo in RUOLI:
        if _norm(testo) == _norm(famiglia[ruolo].pulsante):
            await _scegli_destinatario(update, context, ruolo)
            return

    # 2) risposte a cio' che il bot ha appena chiesto
    if await _risposta_copertura(update, context, repo, famiglia, testo):
        return
    if await _risposta_cambio_turno(update, context, repo, famiglia, testo):
        return
    if await _risposta_nuova_soluzione(update, context, repo, testo):
        return
    if context.user_data.get("correzione"):
        await _applica_correzione(update, context, context.user_data["correzione"])
        return
    if context.user_data.get("modifica"):
        await _applica_modifica(update, context, context.user_data["modifica"])
        return

    # 3) tutto il resto e' un impegno scritto a parole
    await _messaggio_libero(update, context, repo, famiglia, testo)


async def errore(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Errore non gestito", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text("Qualcosa è andato storto. Riprova tra poco.")
        except Exception:  # noqa: BLE001 - non vogliamo errori dentro il gestore errori
            pass


# ---------- avvio ----------

async def _imposta_menu(app: Application) -> None:
    """All'avvio mette l'elenco comandi nel pulsante «Menu» di Telegram."""
    try:
        await app.bot.set_my_commands([BotCommand(nome, descrizione) for nome, descrizione in COMANDI_MENU])
    except Exception:  # noqa: BLE001 - senza menu il bot funziona lo stesso
        log.warning("Non sono riuscito a impostare il menu dei comandi", exc_info=True)


def costruisci_app(
    config: Config,
    db: Database,
    lettore: LettoreTabella | None,
    interprete: InterpreteModifiche | None = None,
    trascrittore: Trascrittore | None = None,
) -> Application:
    app = ApplicationBuilder().token(config.telegram_token).post_init(_imposta_menu).build()
    app.bot_data["config"] = config
    app.bot_data["db"] = db
    if lettore is not None:
        app.bot_data["lettore"] = lettore
    if interprete is not None:
        app.bot_data["interprete"] = interprete
    if trascrittore is not None:
        app.bot_data["trascrittore"] = trascrittore

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("aiuto", cmd_aiuto))
    app.add_handler(CommandHandler("id", cmd_id))
    app.add_handler(CommandHandler("nuovo_calendario", cmd_nuovo_calendario))
    app.add_handler(CommandHandler("collegati", cmd_collegati))
    app.add_handler(CommandHandler("codice_invito", cmd_codice_invito))
    app.add_handler(CommandHandler("esci_calendario", cmd_esci_calendario))
    app.add_handler(CallbackQueryHandler(bottone_esci_calendario, pattern=r"^ec:(ok|no)$"))
    app.add_handler(CommandHandler("bozza", cmd_bozza))
    app.add_handler(CommandHandler("sigle", cmd_sigle))
    app.add_handler(CommandHandler("routine", cmd_routine))
    app.add_handler(CommandHandler("conflitti", cmd_conflitti))
    app.add_handler(CallbackQueryHandler(bottone_conflitti, pattern=r"^cf:\d{4}-\d{2}(:r)?$"))
    app.add_handler(CallbackQueryHandler(
        bottone_cambio_turno,
        pattern=r"^ct:(v|w):[mp]:\d:\d{12}:\d{12}$|^ct:n:[mp]:\d:\d{12}:\d{12}:\d{8}:[mp]$"
                r"|^ct:s:[mp]:\d:\d{12}:\d{12}:\d{8}:[mp]:\d+$",
    ))
    app.add_handler(CallbackQueryHandler(bottone_stampa, pattern=r"^pd:\d{4}-\d{2}$"))
    app.add_handler(CallbackQueryHandler(bottone_report, pattern=r"^rp:[mpi]:\d{4}-\d{2}$"))
    app.add_handler(CallbackQueryHandler(bottone_impegni_bimbi, pattern=r"^ib:\d{4}-\d{2}$"))
    app.add_handler(CallbackQueryHandler(bottone_soluzioni, pattern=r"^so:(a|t:\d+)$"))
    app.add_handler(CallbackQueryHandler(
        bottone_copertura, pattern=r"^cs:((o|x):[123]:\d{12}:\d{12}(:[12])?|s:[123]:\d{12}:\d{12}:\d+(:[12])?|[mcth]:\d+(,\d+)*|z:\d{4}-\d{2})$"
    ))
    app.add_handler(CommandHandler("famiglia", cmd_famiglia))
    app.add_handler(CommandHandler("oggi", cmd_oggi))
    app.add_handler(CommandHandler("settimana", cmd_settimana))
    app.add_handler(CommandHandler("mese", cmd_mese))
    app.add_handler(CommandHandler("mamma", cmd_mamma))
    app.add_handler(CommandHandler("papa", cmd_papa))
    app.add_handler(CommandHandler("figlio1", cmd_figlio1))
    app.add_handler(CommandHandler("figlio2", cmd_figlio2))
    app.add_handler(CallbackQueryHandler(bottone_famiglia, pattern=r"^fam:(mamma|papa|figlio1|figlio2)$"))
    app.add_handler(CallbackQueryHandler(bottone_sigle, pattern=r"^sg:(l|k|o:.+|[es]:[01]{4}:.+)$"))
    app.add_handler(CallbackQueryHandler(bottone_altro, pattern=r"^alt:(famiglia|bozze|codice|sigle|aiuto)$"))
    app.add_handler(CallbackQueryHandler(bottone_vista, pattern=r"^tl:[gsm]:\d{4}-\d{2}-\d{2}$"))
    app.add_handler(CallbackQueryHandler(bottone_modifica, pattern=r"^md:(ok|no):\d+$"))
    app.add_handler(CallbackQueryHandler(bottone_bozza, pattern=r"^bz:(ok|fix):\d+$"))
    app.add_handler(MessageHandler(filters.UpdateType.MESSAGE & (filters.PHOTO | filters.Document.IMAGE), ricevi_immagine))
    app.add_handler(MessageHandler(filters.UpdateType.MESSAGE & (filters.VOICE | filters.AUDIO), ricevi_vocale))
    app.add_handler(MessageHandler(filters.UpdateType.MESSAGE & ~filters.COMMAND, altro_messaggio))
    app.add_error_handler(errore)
    return app
