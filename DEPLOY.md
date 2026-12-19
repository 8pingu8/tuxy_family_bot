# Mettere Tuxy sul server (Debian/Ubuntu) con git

Guida in tre parti: A) sul Mac, B) sul server, C) dopo (aggiornare, log, backup).
Dove vedi `UTENTE`, `SERVER`, `UTENTEGITHUB`, `NOMEREPO` sostituisci con i tuoi valori.

Cosa NON va mai su GitHub: `.env` (token e chiave) e `data/` (il database). Sono già esclusi da `.gitignore`.
Il server li riceve in altro modo (vedi B4 e B7).

---

## A. Sul Mac (si può fare subito, senza server)

### A1. Creare il repository privato su GitHub
1. Su github.com, in alto a destra "+" → "New repository".
2. Nome a piacere (es. `tuxy-bot`), scegli **Private**.
3. **Non** spuntare "Add a README", ".gitignore" o licenza: il repository deve essere vuoto.
4. Premi "Create repository" e tieni aperta la pagina (ti mostra l'indirizzo, tipo `git@github.com:UTENTEGITHUB/NOMEREPO.git` o `https://github.com/UTENTEGITHUB/NOMEREPO.git`).

### A2. Mettere il codice in git (dal Terminale del Mac)
```bash
cd /Users/lja/Desktop/development/personale/Tux_FamilyToolbux/bot
git init -b main
git add .
```
**Controllo importante prima di continuare:**
```bash
git status
```
Nell'elenco NON devono comparire `.env`, `data/` né `venv/`. Devono esserci `.env.example`, `requirements.txt`, `tux_bot/`, `tests/`, `deploy/`, `README.md`, `DEPLOY.md`. Se vedi `.env` o `data/`, fermati e non fare il commit.

Poi:
```bash
git commit -m "Tuxy: primo commit"
git remote add origin https://github.com/8pingu8/tuxy_family_bot.git
git push -u origin main
```
Al push GitHub ti chiede l'accesso (con l'indirizzo https si usa un token personale o il login del browser; con l'indirizzo git@ serve una chiave SSH sul Mac). Se non sai quale scegliere, il modo più semplice è installare GitHub CLI (`brew install gh`) e lanciare `gh auth login`, poi riprovare il push.

---

## B. Sul server (quando hai accesso)

### B1. Controlli iniziali
```bash
uname -m          # architettura: x86_64 oppure aarch64 (Arm)
free -h           # memoria
python3 --version # deve essere 3.10 o più recente
```
Se Python è più vecchio di 3.10 il bot non parte: fermati e dimmelo.

### B2. Pacchetti
```bash
sudo apt update
sudo apt install -y git python3 python3-venv ffmpeg sqlite3
# solo se vuoi i vocali (serve per compilare whisper.cpp):
sudo apt install -y build-essential cmake
```

### B3. Chiave di sola lettura per scaricare il codice (deploy key)
Il server usa una chiave sua, che può solo leggere il repository.
```bash
ssh-keygen -t ed25519 -f ~/.ssh/tux_deploy -N "" -C "tuxy-server"
cat ~/.ssh/tux_deploy.pub
```
Copia la riga stampata. Su GitHub: repository → Settings → Deploy keys → "Add deploy key", incolla, **lascia NON spuntato** "Allow write access", salva.

Poi dì a ssh di usarla per GitHub:
```bash
cat >> ~/.ssh/config <<'CFG'
Host github-tux
    HostName github.com
    User git
    IdentityFile ~/.ssh/tux_deploy
    IdentitiesOnly yes
CFG
chmod 600 ~/.ssh/config
```

### B4. Scaricare il bot e installare le librerie
```bash
mkdir -p ~/tux && cd ~/tux
git clone git@github-tux:UTENTEGITHUB/NOMEREPO.git bot
cd bot
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```
La prima volta ssh chiede se fidarti dell'host github.com: rispondi `yes`.

### B5. Il file con i segreti
```bash
cp .env.example .env
nano .env        # TELEGRAM_BOT_TOKEN e ANTHROPIC_API_KEY; Ctrl+O salva, Ctrl+X esce
chmod 600 .env
```
Consigliato: compila anche `ALLOWED_USER_IDS` con i due ID Telegram (si scoprono scrivendo `/id` al bot).

**Importante:** se il bot sta già girando sul Mac con lo stesso token, fermalo PRIMA di avviare il server. Lo stesso token non può essere usato da due programmi insieme (Telegram dà errore di conflitto).

### B6. Prova a mano
```bash
venv/bin/python -m tux_bot
```
Su Telegram scrivi `/start` al bot. Se risponde, ferma con Ctrl+C.

### B7. (Facoltativo) Portare i dati di prova dal Mac
Solo se vuoi tenere calendario e turni già inseriti. Con il bot fermo su entrambe le macchine, dal Mac:
```bash
scp /Users/lja/Desktop/development/personale/Tux_FamilyToolbux/bot/data/tux.sqlite3 UTENTE@SERVER:~/tux/bot/data/
```
(Se la cartella `data/` sul server non esiste: `mkdir -p ~/tux/bot/data` prima.) Altrimenti si riparte da vuoto.

### B8. Farlo partire da solo (systemd)
Questo comando compila il file di servizio con il tuo utente e la cartella giusta, poi lo installa:
```bash
cd ~/tux/bot
sed -e "s|UTENTE_LINUX|$USER|" -e "s|/percorso/di/Tux/bot|$PWD|g" deploy/tux-bot.service | sudo tee /etc/systemd/system/tux-bot.service
sudo systemctl daemon-reload
sudo systemctl enable --now tux-bot
sudo systemctl status tux-bot
```
Deve comparire "active (running)". Se vedi errori: `journalctl -u tux-bot -n 50`.

### B9. (Facoltativo) Vocali su Linux
Il README descrive solo la versione per Mac (`brew`). Su Linux whisper.cpp si compila. **Questi comandi non li ho potuti provare su un server reale: se qualcosa non torna, incollami l'errore.**
```bash
cd ~
git clone https://github.com/ggml-org/whisper.cpp
cd whisper.cpp
cmake -B build
cmake --build build -j --config Release
sh ./models/download-ggml-model.sh small      # scarica circa 466 MB in models/ggml-small.bin
```
Prova: `build/bin/whisper-cli -m models/ggml-small.bin -f samples/jfk.wav` deve stampare una frase in inglese.

Poi nel `.env` del bot (percorsi completi, sostituisci UTENTE):
```
WHISPER_MODELLO=/home/UTENTE/whisper.cpp/models/ggml-small.bin
WHISPER_COMANDO=/home/UTENTE/whisper.cpp/build/bin/whisper-cli
```
e `sudo systemctl restart tux-bot`. Su un server piccolo (poca CPU o RAM) la trascrizione può essere lenta: prova con un vocale vero. Se è troppo lenta si può usare il modello `base` (più leggero, sbaglia di più).

---

## C. Dopo: gestione di tutti i giorni

### C1. Aggiornare il bot
Sul Mac, dopo le modifiche: `git add .`, `git commit -m "cosa ho cambiato"`, `git push`. Sul server:
```bash
cd ~/tux/bot
git pull
venv/bin/pip install -r requirements.txt
sudo systemctl restart tux-bot
```
Se un aggiornamento rompe qualcosa, dal Mac annulla l'ultima modifica con `git revert HEAD` e `git push`; poi sul server di nuovo `git pull` e riavvio.

### C2. Log e stato
```bash
sudo systemctl status tux-bot       # è attivo?
journalctl -u tux-bot -f            # log in tempo reale (Ctrl+C per uscire)
sudo systemctl restart tux-bot
```
Il log contiene le letture grezze dei turni: non condividerlo senza guardarlo.

### C3. Backup del database
Il database è `~/tux/bot/data/tux.sqlite3` e non è in git. Backup manuale sicuro (anche con il bot acceso):
```bash
mkdir -p ~/tux/backup
sqlite3 ~/tux/bot/data/tux.sqlite3 ".backup '$HOME/tux/backup/tux-$(date +%F).sqlite3'"
```
Per farlo ogni notte, `crontab -e` e aggiungi (sostituisci UTENTE):
```
30 3 * * * sqlite3 /home/UTENTE/tux/bot/data/tux.sqlite3 ".backup '/home/UTENTE/tux/backup/tux-$(date +\%F).sqlite3'"
```
Una copia sullo stesso server non protegge se il server si rompe: ogni tanto copiane una sul Mac con `scp UTENTE@SERVER:~/tux/backup/tux-DATA.sqlite3 .`. I backup vecchi non si cancellano da soli.

### C4. Problemi frequenti
- **Errore "Conflict" nel log:** c'è un altro programma che usa lo stesso token (il bot sul Mac, o una prova a mano ancora aperta). Fermalo.
- **Il bot non risponde dopo un riavvio del server:** `sudo systemctl status tux-bot`; se è "enabled" riparte da solo.
- **`git pull` dice che ci sono modifiche locali:** sul server non si modifica il codice a mano; di solito basta `git status` per vedere cosa è cambiato.
