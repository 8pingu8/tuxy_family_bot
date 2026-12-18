# Tuxy Family Toolbox — bot Telegram

Cosa sa fare Tuxy:

- **Calendario condiviso**: `/nuovo_calendario [nome]` lo crea e ti dà un **codice invito**; `/collegati CODICE` collega il secondo genitore; `/codice_invito` ti ripete il codice.
- **Pulsanti al posto della tastiera**: in basso trovi Mamma e Papà, i due figli (con i nomi che imposti), Oggi, Settimana, Mese e «⚙️ Altro» (restano sempre visibili; la tastiera normale si può usare lo stesso, perché Telegram non permette di bloccarla). «Altro» trasforma i pulsanti in basso in Famiglia (i nomi), Bozze, Codice invito, Sigle, Aiuto e «⬅️ Indietro» (torna al menu principale). Ogni voce manda un messaggio nella chat: è normale. I pulsanti nuovi arrivano con `/start`. Il pulsante «Menu» di Telegram elenca solo `/oggi`, `/settimana`, `/mese`, `/mamma`, `/papa`, `/figlio1`, `/figlio2`, `/famiglia`, `/bozza`; `/sigle`, `/aiuto`, `/id`, `/nuovo_calendario`, `/collegati`, `/codice_invito` funzionano ma non sono in elenco (i comandi non possono avere accenti né nomi propri, quindi `/papa` e `/figlio1`).
- **Famiglia**: tocca «Famiglia» (o `/famiglia`) e poi una persona per scriverne il nome. Per mamma e papà il bot chiede anche il **cognome come è scritto nella tabella dei turni** (serve per cercare la riga; con `-` lo imposti più tardi). Quando cambi un nome, i pulsanti si aggiornano anche per l'altro genitore.
- **Turni**: tocca Mamma o Papà e manda la **foto della tabella**. Il cognome è già salvato, non serve la didascalia (se la scrivi vale e viene ricordata). Claude legge **solo quella riga**; il codice controlla che sia davvero quella; poi ti arriva una **bozza** (un giorno per riga) con **✅ Conferma** (verde) e **✏️ Correggi**; dopo la conferma arriva anche un messaggio breve in fondo alla chat. Con Correggi scrivi le correzioni e ricevi la bozza aggiornata, da confermare o correggere ancora. `/bozza` mostra le bozze in sospeso: l'altro genitore le trova lì e può confermarle (nessun controllo su chi conferma).
- **Modifiche a parole** (impegni e turni, anche più cose insieme): scrivi per esempio «dentista il 15 alle 18», «Luca ha calcio il 20 alle 17 per due ore», «togli il dentista del 15» oppure «togli il turno di mamma del 23 e aggiungi un turno di mamma il 21 mattina». Claude estrae le operazioni; il bot mostra un **riepilogo** (➕ aggiunge, ➖ toglie) con **✅ Conferma** e **↩️ Annulla** e salva **solo dopo Conferma**, tutto insieme. Se una cosa da togliere non si trova o è ambigua, la segnala (❔) e salta quella senza bloccare il resto. Regole: senza persona un impegno vale per tutta la famiglia; se tocchi prima un pulsante, vale per quella persona; senza durata è **un'ora**; senza mese si usa il mese corrente (o il prossimo se il giorno è già passato; oggi conta come non passato); con il mese ("il 5 gennaio") la prossima data futura; "domani", "lunedì prossimo" funzionano. Se mancano giorno, ora o fascia il bot chiede e unisce la tua risposta. I turni scritti a mano si salvano per fascia (mattino, pomeriggio, notte) e si vedono con ✏️.
- **Viste Oggi, Settimana, Mese** (pulsanti in basso, `/oggi`, `/settimana`, `/mese`): per ogni fascia (mattino 6–14, pomeriggio 14–22, notte 22–6) mostrano chi è libero: 🟢 entrambi i genitori, 🟡 uno solo, 🔴 nessuno, ⚪ non so (sigla non ancora spiegata); 🧒 = impegno da gestire; ⚠️ = impegno da gestire ma nessun genitore libero. Un turno occupa solo la sua fascia; la cella vuota vale «libero», e chi non ha nessun turno salvato è libero: partendo da zero è tutto verde e si segnalano solo gli impegni. ◀ ▶ si spostano, «Oggi» torna a oggi, nella settimana un pulsante per giorno apre il dettaglio.
- **Sigle** (`/sigle` o «Altro» → Sigle): elenca le sigle viste nei turni salvati e non ancora spiegate, con i giorni in cui compaiono. Tocchi una sigla e scegli in che fasce lavora (mattino, pomeriggio, notte: anche più di una) oppure «Libero» (riposo, ferie), poi **Salva**. Quelle che non conosci le lasci: restano ⚪ (non so) e non causano conflitti. «Già spiegate» mostra anche le sei sigle di partenza (S, Gm, Rim = mattino; Gp, Rip = pomeriggio; N = notte) e permette di cambiarle. Le sigle sono nel database, per calendario: le viste si aggiornano subito, senza rileggere le tabelle. Maiuscole e minuscole contano.
- **Routine dei bimbi** (`/routine` o «Altro» → Routine, solo lettura; si cambiano a parole): impegni che si ripetono ogni settimana, separati per figlio1 e figlio2. Esempi: «scuola dal lunedì al venerdì dalle 8 alle 16 per Luca», «calcio ogni martedì alle 16». Ogni routine ha un flag **copre**: sì per scuola, babysitter fissa, nonni (il bimbo è già con qualcuno, nessun genitore serve); no per calcio e visite (serve un genitore libero, altrimenti ⚠️). Se non lo scrivi, il bot lo chiede. **Pause**: «questo martedì niente calcio» (un giorno) o «niente scuola dal 23 dicembre al 6 gennaio» (vacanze); una pausa è un periodo dal–al, le eccezioni sono pause di un giorno. Tutto passa dal riepilogo con Conferma. Nella vista Giorno le routine hanno 🔁; Settimana e Mese non le elencano (le fasce sì le considerano).
- **Conflitti** (`/conflitti` o pulsante «⚠️ Conflitti»): regola di fondo, il bimbo non resta mai solo. In ogni fascia serve un genitore libero; i genitori si valutano a fasce, il bimbo alle ore vere. Esempio: scuola 8–16 con mamma e papà occupati mattino e pomeriggio dà due buchi, «6–8» e «16–22». Una routine che copre (scuola, babysitter fissa) toglie le sue ore dal buco. La schermata mostra i buchi del mese da oggi in poi, con ◀ ▶ fino a 12 mesi avanti e «📍 Questo mese». Controlla solo i bimbi con il nome impostato (⚙️ Altro → Famiglia). Avvisi in fondo: genitori senza turni salvati nel mese (considerati liberi), sigle non spiegate (quei giorni non si considerano). Nella vista Giorno compare anche «🚨 Bimbi senza nessuno». Le soluzioni sono descritte qui sotto.
- **Soluzioni e coperture** (da «⚠️ Conflitti»): toccando un buco 🔴 scegli una soluzione dall'elenco del calendario (tabella `soluzioni`; all'inizio: Babysitter, Amica, Nonni, Può stare solo; si cambia da «⚙️ Altro» → Soluzioni) oppure «✍️ Altra…» con una nota libera. Ogni uso è una copertura (tabella `coperture`: bimbo, fascia del giorno, ore, soluzione, nota, stato). Nasce **🟠 da confermare**; con «Confermata» diventa **✅**. Di norma copre tutto il buco; «🕐 Cambia orario» (es. `16-18`) copre solo quelle ore e il resto resta scoperto, così puoi aggiungere una seconda soluzione. «🗑 Togli» la cancella. Per scambiare davvero un turno c'è il pulsante «🔄 Cambia turno» (vedi la sezione «Cambio turno»). Simboli per fascia quando nessun genitore è libero: 🔴 bimbi scoperti, 🟠 soluzione da confermare, 🔵 bimbi coperti (routine che coprono o soluzioni confermate); 🟢 e 🟡 come prima. Una soluzione vale per **tutti i bimbi** (si salva come copertura «tutti»): se i nonni coprono il pomeriggio, coprono entrambi, e un buco comune ai due bimbi è un solo pulsante. Le coperture solo per un bimbo (eventi speciali) si gestiscono come routine o impegni del bimbo.
- `/id` mostra il tuo ID Telegram, `/aiuto` la guida.

Il database è un solo file SQLite (`data/tux.sqlite3`) con `calendario_id` su ogni dato; tutte le query sui dati di un calendario stanno in `RepoCalendario` (`tux_bot/db.py`) e filtrano sempre per calendario.

Requisiti sul server: Linux, **Python 3.10 o più recente**, accesso a internet in uscita. Niente Docker, niente porte da aprire (il bot interroga Telegram, non è Telegram a chiamare il bot).

---

## 1. Creare il bot su Telegram (una volta sola)

Serve un bot **nuovo**: non riutilizzare quello che gira già sul server, perché lo stesso token non può essere usato da due programmi insieme.

1. Su Telegram cerca **@BotFather** (quello con la spunta blu) e premi Avvia.
2. Scrivi `/newbot`.
3. Ti chiede un **nome** (quello che vedi nella chat, es. "Tuxy Famiglia") e poi uno **username** che deve finire con `bot` (es. `tuxy_famiglia_bot`).
4. BotFather risponde con un messaggio che contiene il **token**: una riga tipo `123456789:AAH...`. Copiala.
5. Il token è come una password del bot: chi lo ha può comandarlo. Non incollarlo in chat o in file condivisi.

## 2. Ottenere la chiave di Claude

1. Vai su <https://console.anthropic.com> e accedi (o crea un account).
2. Nella sezione **API Keys** crea una nuova chiave e copiala subito (poi non si rivede).
3. L'uso dell'API si paga a consumo e richiede credito caricato nell'account. Il nome esatto dei menu può cambiare nel tempo.

## 3. Installare sul server

Copia la cartella `bot` sul server (per esempio con `scp -r bot utente@server:/home/utente/tux/`), poi sul server:

```bash
cd /home/utente/tux/bot

# Crea un ambiente Python isolato (se il comando dà errore su Debian/Ubuntu: sudo apt install python3-venv)
python3 -m venv venv

# Installa le librerie
venv/bin/pip install -r requirements.txt

# Crea il file con i segreti
cp .env.example .env
nano .env          # incolla TELEGRAM_BOT_TOKEN e ANTHROPIC_API_KEY, salva con Ctrl+O, esci con Ctrl+X
chmod 600 .env     # solo il tuo utente può leggerlo
```

Prova a mano:

```bash
venv/bin/python -m tux_bot
```

Se tutto va bene vedi un log che si ferma in attesa. Su Telegram apri il tuo bot e scrivi `/start`. Per fermarlo premi Ctrl+C.

## 4. Farlo partire da solo (systemd)

1. Apri `deploy/tux-bot.service` e sostituisci i tre valori segnati con `MODIFICA` (utente Linux e percorsi).
2. Poi:

```bash
sudo cp deploy/tux-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now tux-bot
```

Comandi utili:

```bash
sudo systemctl status tux-bot     # è attivo?
journalctl -u tux-bot -f          # log in tempo reale (Ctrl+C per uscire)
sudo systemctl restart tux-bot    # dopo aver cambiato .env o il codice
```

Non lasciare acceso il bot a mano mentre gira anche come servizio: Telegram darebbe errore di conflitto.

## 5. Primo giro di prova

1. Tu: `/nuovo_calendario Casa` → il bot ti dà il codice invito.
2. Il secondo genitore: `/collegati CODICE`.
3. Chiunque: `/codice_invito` ripete il codice.
4. Tocca **Famiglia** e imposta i nomi (e il cognome dei genitori, come sta nella tabella).
5. Tocca **Papà** (o Mamma) e manda la foto della tabella, **meglio come File** (graffetta → File), perché come "foto" Telegram la comprime. Se il cognome non è ancora salvato, scrivilo nella didascalia.
6. Confronta la bozza con l'originale. Se c'è un errore premi **Correggi** e scrivi, una per riga: `28 vuoto`, `29 Nr`, `5 cMC / PC` (per la sigla solo nella riga bassa: `29 / Nr`; per tornare indietro: `annulla`). Quando è tutto giusto premi **Conferma**.
7. Carichi di nuovo la tabella dello stesso mese e della stessa persona? La nuova bozza sostituisce quella non confermata; alla conferma i vecchi turni di quella persona in quel mese vengono cancellati e al loro posto vengono salvati i nuovi (così non restano celle vecchie).
8. Scrivi un impegno a parole, per esempio «dentista il 15 alle 18», e controlla il riepilogo: premi **Annulla** (non cambia niente) e poi riprova con **Conferma**.
9. Apri **Oggi**, **Settimana** e **Mese** per vedere gli effetti di turni e impegni salvati; prova anche «togli il dentista del 15» e un turno a mano («turno di mamma il 21 mattina»).

## Nota sulla lettura

Claude vede tutta la foto ma restituisce solo la riga richiesta, più l'elenco delle etichette (numero e cognome) di tutte le righe, che serve a controllare che abbia visto la tabella per intero. Così la risposta è corta e la lettura costa pochi centesimi. Claude deve restituire ogni giorno del mese, anche le celle vuote (segnate come vuote, una cella vuota è un risultato valido): il bot le mostra come «—» e, se Claude salta un giorno, te lo segnala. Nel log trovi la risposta grezza di Claude (`Risposta grezza di Claude`): contiene i turni letti, quindi non condividere il log senza guardarlo. Se non trova il cognome, il bot te lo dice e ti elenca le righe che ha visto.

Per ridurre i token usati il bot chiede a Sonnet 5.5 il ragionamento al minimo (`thinking: between_tools`). In caso di problemi, nel log trovi una riga `Diagnostica lettura`. Se la risposta viene troncata, regola `ANTHROPIC_MAX_TOKENS` nel `.env`.

## Doppia lettura con conferma

Ogni foto viene letta **due volte in modo indipendente** (due chiamate separate a Claude, in parallelo: la seconda non sa nulla della prima). Cella per cella:

- se le due letture concordano, la cella è confermata;
- se ci sono celle in disaccordo, il bot fa una **terza lettura** e sceglie a maggioranza, ma segna comunque la cella con ❓ e mostra cosa hanno letto le altre letture;
- se una lettura fallisce, ne rifà una (al massimo 3 chiamate in tutto); se alla fine ne resta una sola valida, lo scrive.

Si confronta solo il testo delle celle, non il colore (che Claude descrive a parole in modo diverso da una lettura all'altra) e, per ora, non la riga della cella: una sigla vista in alto in una lettura e in basso in un'altra conta come la stessa lettura (se la cella ha due sigle conta l'ordine). Il caso che il confronto non può scoprire: se Claude sbaglia sempre nello stesso modo, le letture concordano e l'errore passa. Il confronto con la tabella originale resta necessario.

## Consumo e costo

Dopo ogni lettura di tabella e ogni impegno scritto a parole il bot scrive nel log (non in chat) quanti token ha usato e il costo stimato in dollari. Un messaggio a parole costa una frazione di centesimo (poche migliaia di token con l'elenco degli impegni esistenti; non verificato su dati reali); la lettura di una tabella costa di più. I prezzi sono scritti in `tux_bot/lettura_tabella.py` (`PREZZI_USD_PER_MILIONE`, aggiornati al 13 dicembre 2026): se cambiano o usi un modello non elencato, aggiorna quella tabella, altrimenti il bot mostra solo i token.

## Sicurezza e privacy

- Con `ALLOWED_USER_IDS` nel `.env` (i vostri due ID, ottenibili con `/id`) il bot ignora chiunque altro. Consigliato, appena avete i due ID.
- I messaggi dei bot Telegram **non sono cifrati end-to-end**: passano dai server di Telegram.
- Le foto delle tabelle e i messaggi con gli impegni vengono inviati all'API di Claude per essere letti. Per l'ora di oggi il bot usa il fuso Europe/Rome (su Linux serve il database dei fusi orari, normalmente già presente; se manca usa la data del server).
- Backup: basta copiare il file `data/tux.sqlite3`.

## Come sono salvati i turni

Tabella `turni`: una riga per ogni sigla, per giorno e per persona (ruolo mamma/papa, data, posizione 1 = riga alta della cella / 2 = riga bassa, sigla). Le celle vuote non hanno righe. Colori e fasce orarie non sono salvati: la fascia (mattino, pomeriggio, notte) si ricaverà dalla sigla nel codice, così completare la legenda non richiede di rileggere le foto. Le bozze non confermate stanno nella tabella `bozze`, le soluzioni in `soluzioni` e le loro coperture in `coperture`, le routine in `routine` e le loro pause in `pause_routine`, le sigle spiegate in `sigle` (per calendario: sigla e fasce che occupa, vuote = libero), gli impegni a parole in `impegni` (una riga per impegno: data, ora, durata, persona o tutti, titolo), le modifiche in attesa di Conferma in `modifiche` (si cancellano dopo una settimana), i nomi in `famiglia`. I turni scritti a mano hanno come sigla il nome della fascia («mattino», «pomeriggio», «notte»). I turni di prova salvati con la versione precedente (legati al cognome e non al ruolo) restano nel file ma non vengono più letti: se ne hai, carica di nuovo la tabella.

## Struttura

```
bot/
  tux_bot/
    __main__.py        avvio
    bot.py             comandi e gestione foto
    config.py          lettura di .env
    db.py              database + filtro per calendario
    lettura_tabella.py chiamata a Claude (unico punto che parla con l'AI)
    bozza.py           bozza dei turni, correzioni scritte a mano, righe da salvare
    famiglia.py        mamma, papà, due figli: nomi, cognomi, testo dei pulsanti
    impegni.py         impegni a parole: regole per completare date e ore
    interprete_impegni.py  chiamata a Claude per i messaggi liberi (una o più operazioni)
    modifiche.py       dalle operazioni capite al piano da confermare (➕/➖)
    buchi.py           le ore in cui un bimbo resterebbe senza nessuno (funzioni pure)
    routine.py         routine settimanali dei bimbi e pause (funzioni pure)
    timeline.py        fasce, chi è libero/occupato, conflitti semplici (le sigle arrivano dal database)
    viste.py           testi di Oggi, Settimana, Mese
    formato.py         testo della bozza e controlli di coerenza
    modelli.py         strutture dati
  tests/               prove automatiche:  python -m unittest discover -s tests -t .
  deploy/              file per systemd
```

## Conflitti: da sistemare e risolti
«⚠️ Conflitti» mostra solo i buchi ancora da sistemare (🔴 e 🟠). I buchi con la soluzione confermata si vedono dal pulsante «✅ Risolti (N)», dove si possono ancora cambiare o togliere.

## Novità: soluzioni, report, catalogo
- Soluzione per un solo bimbo: «Solo <nome>» nella schermata del buco.
- Impegni di un bimbo «già coperti» (colonna `copre`; i database vecchi si aggiornano da soli).
- «⚙️ Altro»: Soluzioni (catalogo), Report mese (genitori), Impegni bimbi.
- Avviso «Restano N fasce senza nessuno» dopo il salvataggio; coperture senza buco segnalate e rimovibili.
- Frasi libere sulle soluzioni («mercoledì pomeriggio vengono i nonni»).

## Vocali (trascrizione in locale)

Il bot trascrive i vocali (e i file audio) **sul tuo Mac**, senza mandarli a servizi online: `ffmpeg` converte l'audio,
`whisper.cpp` lo trasforma in testo, e il testo passa dallo stesso percorso dei messaggi scritti
(compreso il riepilogo con «Conferma»). Massimo 60 secondi; oltre, il bot chiede di spezzarlo.

Installazione (una volta sola, dal Terminale del Mac):

1. `brew install whisper-cpp ffmpeg`
2. Scarica un modello (consigliato `small`, circa 466 MB; `base` è più leggero ma sbaglia di più):
   `mkdir -p ~/whisper && curl -L -o ~/whisper/ggml-small.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin`
3. Nel file `bot/.env` aggiungi la riga `WHISPER_MODELLO=/Users/TUONOME/whisper/ggml-small.bin` (percorso completo).
4. Riavvia il bot. All'avvio, se manca qualcosa, nel terminale compare un avviso «Vocali: …».

Il programma si cerca da solo come `whisper-cli` o `whisper-cpp`; se non lo trova, imposta `WHISPER_COMANDO` (e `FFMPEG_COMANDO`)
con il percorso completo (`which whisper-cli`).

Nota: il codice è testato con programmi finti; l'installazione vera su Mac va verificata con un vocale di prova.

## Pallino giallo con sigla ignota

Una fascia in cui la sigla di un genitore è sconosciuta ma l'altro genitore è certamente libero è 🟡 (⚪ solo se l'altro è impegnato o anch'esso ignoto).

## Calendario da stampare (PDF)

⚙️ Altro → «🖨 Calendario PDF» → scegli il mese (questo, il prossimo, quello dopo): il bot manda un PDF A4 orizzontale.
- Pagina 1: griglia lunedì–domenica; in ogni giorno le sigle dei turni di mamma e papà, tre simboli per i bimbi (mattino, pomeriggio, notte) e gli impegni / le soluzioni in breve. In alto un riquadro: «Nessun conflitto», «Nessun conflitto aperto: tutti risolti» oppure «DA SISTEMARE».
- Pagina 2: promemoria completo (impegni, soluzioni per i bimbi, fasce, simboli). Le routine non compaiono.
- A colori (verde, giallo, rosso, arancione, blu, grigio come nel bot) e leggibile anche in bianco e nero, perché ogni stato ha una forma diversa: cerchio pieno = tutti e due i genitori liberi; mezzo pieno = uno solo; vuoto con X = bimbi scoperti; con ? = soluzione da confermare; con C = bimbi coperti; tratteggiato = sigla da spiegare. Il riquadro in alto è verde o rosso.
- Lo possono chiedere tutti. Serve la libreria `reportlab` (già in requirements.txt: `venv/bin/pip install -r requirements.txt`).

## Cambio turno (da un conflitto)

Dalla schermata di un conflitto scoperto (mattino o pomeriggio, mai la notte): «🔄 Cambia turno <nome>» per mamma o papà, se lasciare il loro turno chiude il buco.
- Il bot propone fino a 10 giorni **del mese del conflitto**, da oggi, in cui quel genitore è libero e, andando al lavoro, non si crea un buco (l'altro è libero o i bimbi sono già coperti). Mattino o pomeriggio, mai la notte. Sigla da spiegare = non si propone.
- Oppure «✍️ Scelgo io»: scrivi «22 mattino» o «5 gennaio pomeriggio» (anche altri mesi); in questo caso il bot non controlla i buchi.
- La sigla del turno nuovo è la stessa di quello lasciato se copre solo quella fascia; altrimenti una sigla spiegata che occupa solo quella fascia (se ce ne sono più d'una la chiede); se non ce n'è, il turno si chiama come la fascia («mattino»).
- Il cambio resta una soluzione 🟠 «da confermare» nell'elenco dei conflitti. Con «✅ Approvato: applica» il bot toglie il turno vecchio, scrive il nuovo e la soluzione sparisce (il buco è chiuso davvero). «🗑 Annulla il cambio» non cambia niente. Se il turno vecchio non c'è più (tabella ricaricata) non applica nulla.

## Contesto della giornata nel dettaglio del conflitto
Nella schermata di un conflitto (nuovo, con soluzione da confermare, già confermato, cambio turno in attesa) in fondo c'è il riquadro del giorno: turni dei genitori, stato di mattino/pomeriggio/notte, impegni e routine in ordine di orario (🛟 = copre il bimbo) e le soluzioni già scelte. Al massimo 12 righe, poi «… e altri N».
