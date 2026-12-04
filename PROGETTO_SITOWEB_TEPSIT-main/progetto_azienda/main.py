import os
import re
import secrets
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from functools import wraps
from io import BytesIO

import pymysql
from dotenv import load_dotenv
from flask import (Flask, abort, flash, redirect, render_template, request,
                   send_file, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

# Carica esplicitamente le impostazioni del progetto, indipendentemente dalla
# cartella da cui viene avviato Flask.
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

import DB_tool  # modulo con TUTTE le funzioni di accesso al database
DB_tool.inizializza_database()  # database vuoto -> crea tutto da database.sql
DB_tool.aggiorna_schema()       # database già esistente -> aggiunge solo le tabelle nuove

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "chiave_segreta_sessione_locale")
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024  # max 4 MB per richiesta

CODICE_MINUTI = 15        # il codice di verifica vale 15 minuti
CODICE_TENTATIVI = 5      # dopo 5 codici sbagliati serve un codice nuovo
ATTESA_REINVIO = 60       # secondi minimi tra due invii
MAX_IMMAGINE = 2 * 1024 * 1024  # 2 MB

# Dati fissi della pagina "Azienda" (testi, non dati gestiti dal database)
AZIENDA = {
    "nome": "Nordwave S.r.l.",
    "slogan": "Sensori e software per impianti che si controllano da soli.",
    "indirizzo": "Via dell'Industria 24, 20100 Milano",
    "telefono": "+39 02 1234 5678",
    "email": "info@nordwave.example",
    "orari": "Lun–Ven 8:30–18:00",
    "valori": [
        ("Misure affidabili", "Ogni sensore è tarato in laboratorio e viene consegnato con il suo certificato."),
        ("Dati sotto controllo", "I dati dei clienti restano in Europa e viaggiano sempre cifrati."),
        ("Assistenza vera", "Chi risponde al telefono conosce l'impianto e può intervenire subito."),
    ],
    "storia": [
        ("2012", "Nasce Nordwave in un garage di Monza, con due persone e un solo sensore di temperatura."),
        ("2015", "Primo gateway LoRa: i sensori comunicano senza cablaggi fino a 2 km."),
        ("2018", "Apre la sede di Milano con laboratorio di taratura e 15 dipendenti."),
        ("2021", "Esce la piattaforma cloud: allarmi, report e accesso via API."),
        ("2024", "Oltre 400 impianti monitorati in Italia, Francia e Germania."),
    ],
    "servizi": [
        ("Progettazione impianti", "Studiamo il tuo stabilimento e scegliamo dove posizionare i sensori."),
        ("Installazione e collaudo", "Un nostro tecnico installa, collega e verifica ogni punto di misura."),
        ("Monitoraggio cloud", "Controlli temperature, umidità e vibrazioni da browser o da telefono."),
        ("Manutenzione predittiva", "Ti avvisiamo prima che un motore si fermi, non dopo."),
    ],
    "faq": [
        ("Posso provare il sistema prima di acquistarlo?", "Sì: per 30 giorni puoi testare un kit con tre sensori e un gateway senza impegno."),
        ("Quanto dura la batteria dei sensori?", "Fino a 5 anni con una misura ogni 10 minuti."),
        ("I dati si possono esportare?", "Con il piano Plus puoi scaricare report PDF e collegarti alle API."),
        ("Come funziona l'assistenza?", "Rispondiamo entro 2 ore lavorative; con il contratto 24/7 anche di notte e nei festivi."),
    ],
}


# ================================================================ utilità
def invia_email(destinatario, oggetto, corpo, html=None, immagini=None):
    """Invia una mail via SMTP. Solleva RuntimeError se l'invio non riesce.
    corpo: versione solo testo (per i programmi che non mostrano l'HTML)
    html: versione grafica; immagini: {cid: (byte, sottotipo)} mostrate nell'HTML
    con <img src="cid:...">, allegate "inline" invece di essere scaricate da internet."""
    host = os.getenv("MAIL_HOST", "").strip()
    if not host:
        raise RuntimeError("Invio email non configurato: compila MAIL_HOST, MAIL_PORT, "
                           "MAIL_USER, MAIL_PASSWORD e MAIL_FROM nel file .env.")
    msg = EmailMessage()
    msg["Subject"] = oggetto
    mittente = (os.getenv("MAIL_FROM") or os.getenv("MAIL_USER") or "noreply@nordwave.example").strip()
    # "Nordwave <indirizzo>": nella casella del destinatario appare il nome dell'azienda
    msg["From"] = formataddr((os.getenv("MAIL_FROM_NAME", "Nordwave"), mittente))
    msg["To"] = destinatario
    msg.set_content(corpo)
    if html:
        msg.add_alternative(html, subtype="html")
        parte_html = msg.get_payload()[-1]
        for cid, (dati, sottotipo) in (immagini or {}).items():
            parte_html.add_related(dati, "image", sottotipo, cid=f"<{cid}>",
                                   disposition="inline")
    porta = int(os.getenv("MAIL_PORT", "587"))
    utente = os.getenv("MAIL_USER", "").strip()
    password = os.getenv("MAIL_PASSWORD", "").strip().replace(" ", "")
    timeout = int(os.getenv("MAIL_TIMEOUT", "20"))
    try:
        if porta == 465:
            smtp = smtplib.SMTP_SSL(host, porta, timeout=timeout)
        else:
            smtp = smtplib.SMTP(host, porta, timeout=timeout)
        with smtp:
            smtp.ehlo()
            if porta != 465:
                smtp.starttls()
                smtp.ehlo()
            if utente:
                if not password:
                    raise RuntimeError("MAIL_PASSWORD è vuota: controlla il file .env.")
                # Solo AUTH PLAIN: con smtp.login() Python, dopo un rifiuto, riprova
                # con AUTH LOGIN e Gmail chiude la connessione, nascondendo il vero
                # errore ("Username and Password not accepted").
                smtp.user, smtp.password = utente, password
                smtp.auth("PLAIN", smtp.auth_plain)
            smtp.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        suggerimento = ""
        if "gmail" in host.lower() and len(password) != 16:
            suggerimento = (f" MAIL_PASSWORD ha {len(password)} caratteri: una password per "
                            "le app di Google ne ha 16. Creala su "
                            "https://myaccount.google.com/apppasswords (serve la verifica in 2 passaggi).")
        raise RuntimeError(
            f"Il server SMTP ha rifiutato MAIL_USER/MAIL_PASSWORD ({exc.smtp_code}).{suggerimento}"
        ) from exc
    except (smtplib.SMTPException, OSError) as exc:
        # Errore più utile nel terminale senza esporre la password o i dati SMTP.
        raise RuntimeError(
            f"Invio email non riuscito ({host}:{porta}). Per Gmail usa una "
            "password per le app e verifica MAIL_USER/MAIL_PASSWORD nel file .env."
        ) from exc
    return True


def _logo_email():
    """Logo PNG da inserire nell'email (se il file manca la mail parte senza logo)."""
    try:
        with open(os.path.join(app.static_folder, "logo-email.png"), "rb") as f:
            return f.read()
    except OSError:
        return None


def invia_codice_verifica(utente):
    """Genera un codice di 6 cifre, ne salva SOLO l'hash nel database e lo
    spedisce all'email dell'utente. Rilancia RuntimeError se l'invio fallisce."""
    codice = f"{secrets.randbelow(1_000_000):06d}"  # casuale e sicuro (modulo secrets)
    DB_tool.salva_codice_verifica(utente["id"], generate_password_hash(codice), CODICE_MINUTI)
    logo = _logo_email()
    cid_logo = make_msgid(domain="nordwave")[1:-1] if logo else None
    html = render_template("email_verifica.html", username=utente["username"], codice=codice,
                           minuti=CODICE_MINUTI, cid_logo=cid_logo, azienda=AZIENDA,
                           link=url_for("verifica", _external=True))
    testo = (f"Ciao {utente['username']},\n\n"
             f"il tuo codice di verifica Nordwave è: {codice}\n\n"
             f"Inseriscilo nella pagina di verifica del sito. Il codice scade tra {CODICE_MINUTI} minuti.\n"
             "Se non hai richiesto tu la registrazione, ignora questa email.\n\n"
             f"— Il team {AZIENDA['nome']}")
    try:
        invia_email(utente["email"], f"{codice} è il tuo codice di verifica Nordwave", testo,
                    html=html, immagini={cid_logo: (logo, "png")} if logo else None)
    except RuntimeError:
        DB_tool.elimina_verifica(utente["id"])
        app.logger.exception("Invio email di verifica fallito")
        raise


def nascondi_email(email):
    """mario.rossi@gmail.com -> ma*******@gmail.com (da mostrare nella pagina di verifica)."""
    nome, _, dominio = email.partition("@")
    return nome[:2] + "*" * max(len(nome) - 2, 1) + "@" + dominio


def riconosci_immagine(dati):
    """Controlla i primi byte del file: non ci si fida dell'estensione."""
    if dati.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if dati.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if dati[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if dati[:4] == b"RIFF" and dati[8:12] == b"WEBP":
        return "image/webp"
    return None


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_id"):
            flash("Accedi per vedere questa pagina.", "info")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def gestore_required(f):
    """Solo utenti con ruolo 'gestore' (il ruolo viene riletto dal database)."""
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        utente = DB_tool.get_utente_by_id(session["user_id"])
        if not utente or utente["ruolo"] != "gestore":
            abort(403)
        return f(*args, **kwargs)
    return decorated


@app.context_processor
def inietta_utente():
    uid = session.get("user_id")
    return {
        "utente_loggato": session.get("username"),
        "is_gestore": session.get("ruolo") == "gestore",
        # numero di pezzi nel carrello, mostrato accanto alla voce "Carrello" del menu
        "pezzi_carrello": DB_tool.conta_articoli_carrello(uid) if uid else 0,
    }


@app.context_processor
def versione_statici():
    """static_v('style.css') aggiunge ?v=<data di modifica> all'URL: quando il file
    cambia il browser scarica la nuova versione invece di usare quella in cache."""
    def static_v(nome):
        try:
            v = int(os.path.getmtime(os.path.join(app.static_folder, nome)))
        except OSError:
            v = 0
        return url_for("static", filename=nome, v=v)
    return {"static_v": static_v}


@app.errorhandler(403)
def vietato(_):
    return render_template("errore.html", titolo="Accesso negato",
                           testo="Questa pagina è riservata agli utenti gestori."), 403


@app.errorhandler(413)
def troppo_grande(_):
    flash("Il file è troppo grande (massimo 2 MB).", "error")
    return redirect(request.referrer or url_for("dashboard"))


# ================================================================ pagine pubbliche
@app.route("/")
def index():
    return redirect(url_for("azienda"))


@app.route("/azienda")
def azienda():
    return render_template(
        "azienda.html",
        a=AZIENDA,
        stats=DB_tool.statistiche(),
        evidenza=DB_tool.prodotti_in_evidenza(3),
        team=DB_tool.lista_dipendenti(),
    )


# ================================================================ registrazione + conferma mail
@app.route("/registrazione", methods=["GET", "POST"])
def registrazione():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        conferma = request.form.get("conferma", "")

        errori = []
        if not re.fullmatch(r"[A-Za-z0-9_]{3,30}", username):
            errori.append("Lo username deve avere 3–30 caratteri tra lettere, numeri e _.")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            errori.append("Inserisci un indirizzo email valido.")
        if len(password) < 8:
            errori.append("La password deve avere almeno 8 caratteri.")
        if password != conferma:
            errori.append("Le due password non coincidono.")
        if not errori and DB_tool.get_utente_by_username(username):
            errori.append("Questo username è già in uso.")
        if not errori and DB_tool.get_utente_by_email(email):
            errori.append("Esiste già un account con questa email.")

        if errori:
            for e in errori:
                flash(e, "error")
            return render_template("registrazione.html", username=username, email=email)

        try:
            nuovo_id = DB_tool.crea_utente(username, email, generate_password_hash(password))
        except pymysql.err.IntegrityError:
            flash("Username o email già registrati.", "error")
            return render_template("registrazione.html", username=username, email=email)

        try:
            invia_codice_verifica({"id": nuovo_id, "username": username, "email": email})
        except RuntimeError as exc:
            # Senza mail l'account non potrebbe mai essere attivato: lo togliamo,
            # così l'utente può riprovare con gli stessi dati.
            DB_tool.elimina_utente(nuovo_id)
            flash("Non è stato possibile inviare l'email di conferma, quindi l'account "
                  "non è stato creato. Riprova più tardi.", "error")
            if app.debug:  # solo in sviluppo: mostra il motivo per sistemare il file .env
                flash(f"Dettaglio (solo in debug): {exc}", "error")
            return render_template("registrazione.html", username=username, email=email)
        session["verifica_uid"] = nuovo_id
        flash(f"Ti abbiamo inviato un codice di 6 cifre a {email}.", "success")
        return redirect(url_for("verifica"))

    return render_template("registrazione.html")


@app.route("/verifica", methods=["GET", "POST"])
def verifica():
    """Pagina in cui l'utente inserisce il codice ricevuto via email."""
    utente = DB_tool.get_utente_by_id(session.get("verifica_uid") or 0)
    if not utente:
        flash("Accedi con username e password per verificare il tuo account.", "info")
        return redirect(url_for("login"))
    if utente["attivo"]:
        session.pop("verifica_uid", None)
        return redirect(url_for("login"))

    errore = None
    if request.method == "POST":
        codice = re.sub(r"\D", "", request.form.get("codice", ""))  # tiene solo le cifre
        v = DB_tool.get_verifica(utente["id"])
        if not v:
            errore = "Nessun codice attivo: richiedine uno nuovo."
        elif v["scaduto"]:
            errore = "Il codice è scaduto: richiedine uno nuovo."
        elif v["tentativi"] >= CODICE_TENTATIVI:
            errore = "Troppi tentativi sbagliati: richiedi un nuovo codice."
        elif len(codice) != 6 or not check_password_hash(v["codice_hash"], codice):
            DB_tool.incrementa_tentativi(utente["id"])
            rimasti = CODICE_TENTATIVI - v["tentativi"] - 1
            errore = (f"Codice non corretto. Tentativi rimasti: {rimasti}." if rimasti > 0
                      else "Troppi tentativi sbagliati: richiedi un nuovo codice.")
        else:
            # Codice giusto: attiva l'account, elimina il codice ed esegue l'accesso
            DB_tool.attiva_utente_by_id(utente["id"])
            DB_tool.elimina_verifica(utente["id"])
            session.clear()
            session["user_id"] = utente["id"]
            session["username"] = utente["username"]
            session["ruolo"] = utente["ruolo"]
            flash("Email verificata! Il tuo account è attivo.", "success")
            return redirect(url_for("dashboard"))

    return render_template("verifica.html", email=nascondi_email(utente["email"]),
                           errore=errore, minuti=CODICE_MINUTI)


@app.route("/verifica/reinvia", methods=["POST"])
def verifica_reinvia():
    utente = DB_tool.get_utente_by_id(session.get("verifica_uid") or 0)
    if not utente or utente["attivo"]:
        return redirect(url_for("login"))
    v = DB_tool.get_verifica(utente["id"])
    if v and v["secondi_da_invio"] < ATTESA_REINVIO:
        flash(f"Aspetta {ATTESA_REINVIO - v['secondi_da_invio']} secondi prima di chiedere un nuovo codice.", "info")
        return redirect(url_for("verifica"))
    try:
        invia_codice_verifica(utente)
    except RuntimeError:
        flash("Invio dell'email non riuscito. Riprova più tardi.", "error")
        return redirect(url_for("verifica"))
    flash("Ti abbiamo inviato un nuovo codice.", "success")
    return redirect(url_for("verifica"))


# ================================================================ login / logout
@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))

    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        utente = DB_tool.get_utente_by_username(username)

        if not utente or not check_password_hash(utente["password_hash"], password):
            error = "Credenziali non valide."
        elif not utente["attivo"]:
            # Password corretta ma email non verificata: si passa alla pagina del codice.
            session["verifica_uid"] = utente["id"]
            v = DB_tool.get_verifica(utente["id"])
            if not v or v["scaduto"]:
                try:
                    invia_codice_verifica(utente)
                    flash(f"Account non ancora verificato: ti abbiamo inviato un nuovo codice a "
                          f"{nascondi_email(utente['email'])}.", "info")
                except RuntimeError:
                    flash("Account non ancora verificato e invio del codice non riuscito. "
                          "Riprova più tardi.", "error")
            else:
                flash("Account non ancora verificato: inserisci il codice che ti abbiamo inviato.", "info")
            return redirect(url_for("verifica"))
        else:
            session.clear()
            session["user_id"] = utente["id"]
            session["username"] = utente["username"]
            session["ruolo"] = utente["ruolo"]
            return redirect(url_for("dashboard"))

    return render_template("login.html", error=error)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


# ================================================================ dashboard prodotti
def _numero(valore):
    try:
        return float(valore.replace(",", ".")) if valore else None
    except ValueError:
        return None


@app.route("/dashboard")
@login_required
def dashboard():
    # Ricerca e filtri arrivano dal form (GET) e vengono eseguiti nel database
    filtri = {
        "q": request.args.get("q", "").strip(),
        "categoria": request.args.get("categoria", type=int),
        "prezzo_min": request.args.get("prezzo_min", ""),
        "prezzo_max": request.args.get("prezzo_max", ""),
        "ordine": request.args.get("ordine", "nome_asc"),
    }
    prodotti = DB_tool.cerca_prodotti(
        testo=filtri["q"],
        categoria_id=filtri["categoria"],
        prezzo_min=_numero(filtri["prezzo_min"]),
        prezzo_max=_numero(filtri["prezzo_max"]),
        ordine=filtri["ordine"],
    )
    return render_template(
        "dashboard.html",
        username=session.get("username"),
        prodotti=prodotti,
        tag_prodotti=DB_tool.tag_per_prodotti([p["id"] for p in prodotti]),
        categorie=DB_tool.lista_categorie(),
        stats=DB_tool.statistiche(),
        filtri=filtri,
    )


# ---------------------------------------------------------------- CRUD prodotti (solo gestori)
def _tag_scelti():
    """Id dei tag spuntati nel form, tenendo solo quelli che esistono davvero."""
    validi = {t["id"] for t in DB_tool.lista_tag()}
    return [t for t in request.form.getlist("tag", type=int) if t in validi]


def _render_form(p, nuovo, scelti):
    return render_template("prodotto_form.html", p=p, nuovo=nuovo,
                           categorie=DB_tool.lista_categorie(),
                           tutti_tag=DB_tool.lista_tag(), tag_scelti=set(scelti))


def _leggi_form_prodotto():
    """Valida il form e restituisce (dati, errori)."""
    nome = request.form.get("nome", "").strip()
    descrizione = request.form.get("descrizione", "").strip()
    categoria_id = request.form.get("categoria_id", type=int)
    errori = []
    try:
        prezzo = round(float(request.form.get("prezzo", "").replace(",", ".")), 2)
        if prezzo < 0:
            raise ValueError
    except ValueError:
        prezzo = None
        errori.append("Il prezzo deve essere un numero maggiore o uguale a 0.")
    quantita = request.form.get("quantita", type=int)
    if quantita is None or quantita < 0:
        errori.append("La quantità deve essere un numero intero maggiore o uguale a 0.")
    if not nome or len(nome) > 100:
        errori.append("Il nome è obbligatorio (massimo 100 caratteri).")

    immagine, mime = None, None
    file = request.files.get("immagine")
    if file and file.filename:
        immagine = file.read()
        mime = riconosci_immagine(immagine)
        if len(immagine) > MAX_IMMAGINE:
            errori.append("L'immagine supera i 2 MB.")
        elif not mime:
            errori.append("Formato immagine non valido (usa PNG, JPG, GIF o WEBP).")

    dati = dict(nome=nome, descrizione=descrizione, prezzo=prezzo, quantita=quantita,
                categoria_id=categoria_id, immagine=immagine, immagine_mime=mime)
    return dati, errori


@app.route("/prodotti/nuovo", methods=["GET", "POST"])
@gestore_required
def prodotto_nuovo():
    if request.method == "POST":
        dati, errori = _leggi_form_prodotto()
        if not errori:
            nuovo_id = DB_tool.crea_prodotto(**dati)
            DB_tool.imposta_tag_prodotto(nuovo_id, _tag_scelti())
            flash("Prodotto creato.", "success")
            return redirect(url_for("dashboard"))
        for e in errori:
            flash(e, "error")
        return _render_form(dati, True, _tag_scelti())
    return _render_form({}, True, [])


@app.route("/prodotti/<int:pid>/modifica", methods=["GET", "POST"])
@gestore_required
def prodotto_modifica(pid):
    esistente = DB_tool.get_prodotto(pid)
    if not esistente:
        abort(404)
    if request.method == "POST":
        dati, errori = _leggi_form_prodotto()
        if not errori:
            DB_tool.aggiorna_prodotto(
                pid, **dati, rimuovi_immagine=bool(request.form.get("rimuovi_immagine")))
            DB_tool.imposta_tag_prodotto(pid, _tag_scelti())
            flash("Prodotto aggiornato.", "success")
            return redirect(url_for("dashboard"))
        for e in errori:
            flash(e, "error")
        dati.update(id=pid, ha_immagine=esistente["ha_immagine"])
        return _render_form(dati, False, _tag_scelti())
    attuali = [t["id"] for t in DB_tool.tag_per_prodotti([pid]).get(pid, [])]
    return _render_form(esistente, False, attuali)


@app.route("/prodotti/<int:pid>/elimina", methods=["POST"])
@gestore_required
def prodotto_elimina(pid):
    DB_tool.elimina_prodotto(pid)
    flash("Prodotto eliminato.", "success")
    return redirect(url_for("dashboard"))


@app.route("/prodotti/<int:pid>/immagine")
def prodotto_immagine(pid):
    riga = DB_tool.get_immagine_prodotto(pid)
    if not riga or not riga["immagine"]:
        abort(404)
    return send_file(BytesIO(riga["immagine"]), mimetype=riga["immagine_mime"] or "image/jpeg")


# ================================================================ gestione utenti (solo gestori)
@app.route("/gestione/utenti")
@gestore_required
def gestione_utenti():
    return render_template("utenti.html", utenti=DB_tool.lista_utenti())


@app.route("/gestione/utenti/<int:uid>/ruolo", methods=["POST"])
@gestore_required
def utente_ruolo(uid):
    nuovo = request.form.get("ruolo")
    utente = DB_tool.get_utente_by_id(uid)
    if not utente or nuovo not in ("base", "gestore"):
        abort(400)
    if utente["ruolo"] == "gestore" and nuovo == "base" and DB_tool.conta_gestori() <= 1:
        flash("Deve restare almeno un gestore attivo.", "error")
    else:
        DB_tool.aggiorna_ruolo(uid, nuovo)
        if uid == session["user_id"]:
            session["ruolo"] = nuovo
        flash(f"Ruolo di {utente['username']} aggiornato.", "success")
    return redirect(url_for("gestione_utenti"))


@app.route("/gestione/utenti/<int:uid>/elimina", methods=["POST"])
@gestore_required
def utente_elimina(uid):
    if uid == session["user_id"]:
        flash("Non puoi eliminare il tuo account.", "error")
    else:
        DB_tool.elimina_utente(uid)
        flash("Utente eliminato.", "success")
    return redirect(url_for("gestione_utenti"))


# ================================================================ carrello (solo utenti loggati)
# Tutte le route del carrello hanno @login_required: chi non ha eseguito l'accesso
# viene rimandato alla pagina di login. Il carrello è salvato nel database (tabella
# carrello), quindi resta anche dopo il logout o cambiando dispositivo.
MAX_PEZZI = 99  # limite per singola riga del carrello


@app.route("/carrello")
@login_required
def carrello():
    voci = DB_tool.contenuto_carrello(session["user_id"])
    totale = sum(v["subtotale"] for v in voci)
    # Avvisa se nel frattempo un prodotto è stato esaurito o ridotto dal gestore
    problemi = any(v["quantita"] > v["disponibili"] for v in voci)
    return render_template("carrello.html", voci=voci, totale=totale, problemi=problemi)


@app.route("/carrello/aggiungi/<int:pid>", methods=["POST"])
@login_required
def carrello_aggiungi(pid):
    prodotto = DB_tool.get_prodotto(pid)
    if not prodotto:
        abort(404)
    quantita = request.form.get("quantita", 1, type=int) or 1
    gia_presenti = DB_tool.get_quantita_nel_carrello(session["user_id"], pid)
    if quantita < 1:
        flash("La quantità deve essere almeno 1.", "error")
    elif gia_presenti + quantita > min(prodotto["quantita"], MAX_PEZZI):
        disponibili = prodotto["quantita"] - gia_presenti
        if disponibili <= 0:
            flash(f"Non puoi aggiungere altri pezzi di {prodotto['nome']}.", "error")
        else:
            flash(f"Puoi aggiungere al massimo altri {disponibili} pezzi di {prodotto['nome']}.", "error")
    else:
        DB_tool.aggiungi_al_carrello(session["user_id"], pid, quantita)
        flash(f"{prodotto['nome']} aggiunto al carrello.", "success")
    # Torna alla pagina da cui si è partiti (di solito la dashboard con i suoi filtri),
    # ma solo se è una pagina di questo sito
    indietro = request.referrer or ""
    return redirect(indietro if indietro.startswith(request.host_url) else url_for("dashboard"))


@app.route("/carrello/<int:pid>/aggiorna", methods=["POST"])
@login_required
def carrello_aggiorna(pid):
    quantita = request.form.get("quantita", type=int)
    prodotto = DB_tool.get_prodotto(pid)
    if not prodotto or quantita is None:
        abort(400)
    if quantita <= 0:
        DB_tool.rimuovi_dal_carrello(session["user_id"], pid)
        flash(f"{prodotto['nome']} rimosso dal carrello.", "info")
    elif quantita > min(prodotto["quantita"], MAX_PEZZI):
        flash(f"Di {prodotto['nome']} sono disponibili solo {prodotto['quantita']} pezzi.", "error")
    else:
        DB_tool.imposta_quantita_carrello(session["user_id"], pid, quantita)
    return redirect(url_for("carrello"))


@app.route("/carrello/<int:pid>/rimuovi", methods=["POST"])
@login_required
def carrello_rimuovi(pid):
    DB_tool.rimuovi_dal_carrello(session["user_id"], pid)
    flash("Prodotto rimosso dal carrello.", "info")
    return redirect(url_for("carrello"))


@app.route("/carrello/svuota", methods=["POST"])
@login_required
def carrello_svuota():
    DB_tool.svuota_carrello(session["user_id"])
    flash("Carrello svuotato.", "info")
    return redirect(url_for("carrello"))


@app.route("/carrello/ordina", methods=["POST"])
@login_required
def carrello_ordina():
    """Conferma l'ordine: il lavoro vero è nella transazione di DB_tool."""
    try:
        ordine_id = DB_tool.crea_ordine_da_carrello(session["user_id"], session["username"])
    except DB_tool.OrdineNonValido as exc:
        flash(str(exc), "error")
        return redirect(url_for("carrello"))
    flash(f"Ordine n. {ordine_id} confermato. Grazie per l'acquisto!", "success")
    return redirect(url_for("ordine_dettaglio", oid=ordine_id))


# ================================================================ ordini
@app.route("/ordini")
@login_required
def miei_ordini():
    """Registro degli ordini dell'utente collegato."""
    return render_template("ordini.html", ordini=DB_tool.ordini_utente(session["user_id"]),
                           tutti=False)


@app.route("/ordini/<int:oid>")
@login_required
def ordine_dettaglio(oid):
    ordine = DB_tool.get_ordine(oid)
    if not ordine:
        abort(404)
    # Un utente base vede solo i propri ordini, un gestore li vede tutti.
    # Il ruolo viene riletto dal database, come in gestore_required.
    utente = DB_tool.get_utente_by_id(session["user_id"])
    if ordine["utente_id"] != session["user_id"] and (not utente or utente["ruolo"] != "gestore"):
        abort(403)
    return render_template("ordine.html", ordine=ordine, righe=DB_tool.dettagli_ordine(oid))


@app.route("/gestione/ordini")
@gestore_required
def gestione_ordini():
    """Tutti gli ordini fatti sulla piattaforma (solo gestori)."""
    q = request.args.get("q", "").strip()
    return render_template("ordini.html", ordini=DB_tool.tutti_gli_ordini(q), tutti=True,
                           q=q, stats=DB_tool.statistiche_ordini())


@app.errorhandler(404)
def non_trovato(_):
    return render_template("errore.html", titolo="Pagina non trovata",
                           testo="La pagina o l'elemento che cerchi non esiste."), 404


if __name__ == "__main__":
    app.run(debug=True)
