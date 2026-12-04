# Nordwave – applicativo web Flask + MySQL

Sito di un'azienda (fittizia) che produce sensori IoT, con area riservata: registrazione con
**codice di verifica via email**, ruoli **base / gestore**, **dashboard** dei prodotti con ricerca e
filtri, gestione utenti, immagini salvate **nel database**, tema chiaro/scuro.

## Avvio in locale
1. Crea un database MySQL/MariaDB vuoto (es. `nordwave`) – le tabelle e i dati di esempio vengono
   creati da soli al primo avvio leggendo `database.sql` (oppure: phpMyAdmin → Importa → `database.sql`).
2. Copia `.env.example` in `.env` e compila i valori (database, `SECRET_KEY`, email).
3. Installa le dipendenze e avvia:
   ```
   python -m venv venv
   venv\Scripts\activate          (Windows)   |   source venv/bin/activate   (Linux/Mac)
   pip install -r requirements.txt
   python main.py                 → http://127.0.0.1:5000
   ```
4. (facoltativo) `python strumenti/genera_grafica.py` disegna il logo dell'email e un'immagine per
   ogni prodotto che non ne ha una, salvandola nel database (`--tutti` le rigenera tutte).
5. `python test_db.py` stampa i dati letti dal database.

### Utenti di prova
| username | password   | ruolo   |
|----------|------------|---------|
| admin    | Admin123!  | gestore |
| utente   | Utente123! | base    |

## Requisiti della consegna → dove sono nel codice
| Requisito | Implementazione |
|---|---|
| Registrazione con mail di conferma | `/registrazione` crea l'utente con `attivo = 0` e invia un'email HTML con un **codice di 6 cifre** (`invia_codice_verifica` in `main.py`, grafica in `templates/email_verifica.html`). Il codice si inserisce in `/verifica`: scade dopo 15 minuti, massimo 5 tentativi, reinvio al massimo una volta al minuto. Se l'email non parte l'account non viene creato. Senza verifica il login è bloccato. |
| Utenti con privilegi diversi | Colonna `utenti.ruolo` (`base` / `gestore`). Il decoratore `gestore_required` rilegge il ruolo **dal database** a ogni richiesta. Il **gestore** crea/modifica/elimina prodotti, cambia il ruolo degli utenti e li elimina; l'utente **base** può solo consultare. |
| Password crittografate + anti SQL injection | Password salvate con `generate_password_hash` (algoritmo **scrypt** con salt casuale), mai in chiaro. Anche il codice di verifica è salvato solo come hash. **Tutte** le query in `DB_tool.py` sono parametrizzate (`%s`); l'`ORDER BY`, che non si può parametrizzare, usa una whitelist (`ORDINAMENTI`). |
| Endpoint Dashboard | `/dashboard` (tutti gli utenti loggati): prodotti a griglia, ricerca, filtri per categoria e prezzo, ordinamento; i gestori vedono Modifica/Elimina/Nuovo. Endpoint **solo gestori**: `/prodotti/nuovo`, `/prodotti/<id>/modifica`, `/prodotti/<id>/elimina`, `/gestione/utenti`. |
| Immagini nel database | Colonna `prodotti.immagine` (`LONGBLOB`) + `immagine_mime`; servite da `/prodotti/<id>/immagine`. Il tipo è controllato leggendo i primi byte del file (`riconosci_immagine`), non dall'estensione; massimo 2 MB. |
| Carrello e ordini | `/carrello` (**solo utenti loggati**, decoratore `login_required`): aggiunta dalla dashboard, modifica quantità, rimozione, svuotamento e **conferma ordine** (`/carrello/ordina`). L'ordine è creato in una **transazione** (`crea_ordine_da_carrello` in `DB_tool.py`): controllo disponibilità con `SELECT … FOR UPDATE`, salvataggio di ordine e righe, scalo del magazzino e svuotamento del carrello, oppure rollback di tutto. |
| Registro ordini | `/ordini` mostra lo storico dell'utente collegato, `/ordini/<id>` il dettaglio (visibile solo al proprietario o a un gestore). `/gestione/ordini` (**solo gestori**) elenca tutti gli ordini della piattaforma con ricerca per username e riepilogo (numero ordini, clienti, incasso). |
| Credenziali non su GitHub | Tutte in `.env`, escluso da `.gitignore`. Su GitHub va solo `.env.example` senza valori. |

### Extra ("nice to have" e funzionalità aggiuntive)
- **Database con associazioni 1:N, N:M, 1:1** (10 tabelle):
  - 1:N `categorie` → `prodotti`
  - N:M `prodotti` ↔ `tag` tramite la tabella ponte `prodotti_tag` (caratteristiche come LoRa, IP67, 4G)
  - N:M `utenti` ↔ `prodotti` tramite `carrello` (con la quantità come attributo della relazione)
  - 1:N `utenti` → `ordini` → `ordini_dettagli` (nome e prezzo copiati al momento dell'acquisto)
  - 1:1 `utenti` ↔ `verifiche` (`utente_id` è chiave primaria **e** chiave esterna: al massimo un codice per utente)
- **Logo** (`static/logo.svg`, anche come icona della scheda) e logo nell'email (immagine inline `cid:`).
- **JavaScript nel frontend**: navbar dinamica (evidenziatore che scorre, si nasconde scorrendo,
  barra di avanzamento, menu mobile), tema chiaro/scuro salvato nel browser, sezione attiva
  evidenziata nella pagina Azienda, animazioni di comparsa, caselle del codice con avanzamento
  automatico e incolla del codice intero.
- Email HTML professionale con versione solo testo per i client che non mostrano l'HTML.
- Il database si aggiorna da solo: `aggiorna_schema()` aggiunge le tabelle nuove senza perdere i dati.

## Struttura
```
main.py              rotte Flask, ruoli, registrazione e verifica, CRUD, invio email
DB_tool.py           TUTTE le query (parametrizzate), creazione/aggiornamento tabelle
database.sql         schema + dati di esempio
templates/           pagine Jinja (base.html = layout con navbar) + email_verifica.html
static/              style.css (temi con variabili CSS), logo.svg, logo-email.png
strumenti/           genera_grafica.py (logo e immagini dei prodotti con Pillow)
test_db.py           stampa il contenuto del database
```

## Pubblicazione online (PythonAnywhere, piano gratuito)
1. Crea un account su pythonanywhere.com → **Databases**: imposta la password MySQL e crea un database.
2. **Consoles → Bash**: `git clone <url della repo>` e poi
   `cd <repo>/progetto_azienda && python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt`
3. Crea il file `.env` sul server (copia di `.env.example`) con i dati del database di PythonAnywhere
   (host tipo `<utente>.mysql.pythonanywhere-services.com`) e `DB_ATTIVO=remoto`.
4. **Web → Add a new web app → Manual configuration**; nel file WSGI:
   ```python
   import sys; sys.path.insert(0, "/home/<utente>/<repo>/progetto_azienda")
   from main import app as application
   ```
   e imposta il *virtualenv* sulla cartella `venv`. Poi **Reload**.
5. Nota: il piano gratuito di PythonAnywhere permette connessioni in uscita solo verso alcuni
   servizi; se l'invio delle email non funziona da lì, controlla le loro pagine di aiuto sull'SMTP.

## Pubblicare su GitHub
```
git status          # controlla che .env NON compaia nell'elenco
git add .
git commit -m "messaggio"
git push
```
