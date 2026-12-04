"""
DB_tool.py - modulo di accesso al database.

Tutte le query del progetto passano da qui. Ogni funzione usa query
PARAMETRIZZATE (%s): i valori non vengono mai concatenati nella stringa SQL,
quindi non è possibile la SQL injection.
"""
import os
import getpass
from pathlib import Path

import pymysql
from dotenv import load_dotenv
from pymysql.cursors import DictCursor

# Legge le credenziali dal file .env (nella stessa cartella di questo file)
load_dotenv(Path(__file__).resolve().parent / ".env")

# Due database tra cui scegliere. Nessuna credenziale è scritta nel codice:
# host, utente, password e nome arrivano dal file .env (variabili REMOTO_* e LOCALE_*).
PROFILI = ("remoto", "locale")

_config = None  # configurazione scelta (viene costruita una sola volta)
_profilo = None


def _chiedi_profilo():
    print("\nA quale database vuoi collegarti?")
    print("  1) remoto  (server della scuola)")
    print("  2) locale  (sul tuo computer)")
    while True:
        risposta = input("Scelta [1/2]: ").strip().lower()
        if risposta in ("1", "remoto"):
            return "remoto"
        if risposta in ("2", "locale"):
            return "locale"


def get_config():
    """Costruisce (una volta sola) la configurazione del database scelto.
    La scelta si fa con DB_ATTIVO=remoto|locale nel .env; se manca o è
    'chiedi' la domanda viene posta nel terminale."""
    global _config, _profilo
    if _config is not None:
        return _config

    scelta = (os.getenv("DB_ATTIVO") or "").strip().lower()
    if scelta not in PROFILI:
        scelta = _chiedi_profilo()
    p = scelta.upper()

    config = {
        "host": os.getenv(f"{p}_HOST"),
        "port": int(os.getenv(f"{p}_PORT") or "3306"),
        "user": os.getenv(f"{p}_USER"),
        "password": os.getenv(f"{p}_PASSWORD"),
        "database": os.getenv(f"{p}_NAME"),
        "charset": "utf8mb4",
        "cursorclass": DictCursor,
        "autocommit": True,
        "connect_timeout": 10,
    }
    mancanti = [f"{p}_{n}" for n, k in (("HOST", "host"), ("USER", "user"), ("NAME", "database"))
                if not config[k]]
    if mancanti:
        raise RuntimeError(
            "Configurazione database incompleta: manca " + ", ".join(mancanti) +
            " nel file .env (copia .env.example in .env e compilalo).")
    # Password assente dal .env -> la chiede nel terminale; "PASSWORD=" vuota -> nessuna password
    if config["password"] is None:
        config["password"] = getpass.getpass(
            f"Password MySQL per {config['user']}@{config['host']}: ")

    _config, _profilo = config, scelta
    print(f"Database in uso: {scelta} ({config['user']}@{config['host']}/{config['database']})")
    return _config


def profilo_attivo():
    """Nome del database in uso ('remoto' o 'locale'), None se non ancora scelto."""
    return _profilo


# Colonne per cui è consentito l'ordinamento (whitelist: ORDER BY non si può parametrizzare)
ORDINAMENTI = {
    "nome_asc": "p.nome ASC",
    "prezzo_asc": "p.prezzo ASC",
    "prezzo_desc": "p.prezzo DESC",
    "recenti": "p.creato_il DESC, p.id DESC",
}


# ---------------------------------------------------------------- base
def get_connection():
    return pymysql.connect(**get_config())


def _select(sql, params=(), one=False):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone() if one else cur.fetchall()
    finally:
        conn.close()


def _execute(sql, params=()):
    """INSERT/UPDATE/DELETE. Restituisce l'id inserito (se presente)."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.lastrowid
    finally:
        conn.close()


# ---------------------------------------------------------------- creazione tabelle
# Tabelle "storiche": se ci sono tutte il database esiste già e NON va ricreato
# (database.sql fa DROP TABLE). Le tabelle aggiunte dopo le crea aggiorna_schema().
TABELLE = ("utenti", "categorie", "prodotti", "dipendenti")


def inizializza_database():
    """Se nel database mancano le tabelle le crea e inserisce i dati di esempio
    eseguendo database.sql. Se le tabelle ci sono già non tocca nulla."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            segnaposti = ", ".join(["%s"] * len(TABELLE))
            cur.execute(
                "SELECT COUNT(*) AS n FROM information_schema.tables "
                f"WHERE table_schema = DATABASE() AND table_name IN ({segnaposti})",
                TABELLE,
            )
            if cur.fetchone()["n"] == len(TABELLE):
                return False
            percorso = os.path.join(os.path.dirname(os.path.abspath(__file__)), "database.sql")
            with open(percorso, encoding="utf-8") as f:
                righe = [r for r in f if not r.strip().startswith("--")]
            for istruzione in "".join(righe).split(";"):
                if istruzione.strip():
                    cur.execute(istruzione)
            print("Database inizializzato: tabelle create e dati di esempio inseriti.")
            return True
    finally:
        conn.close()


def aggiorna_schema():
    """Database creato con una versione precedente del progetto: aggiunge le
    tabelle nuove (verifiche, tag, prodotti_tag, carrello, ordini, ordini_dettagli)
    senza toccare i dati esistenti. L'ordine conta: ordini va creata prima di
    ordini_dettagli, che la usa come chiave esterna."""
    percorso = os.path.join(os.path.dirname(os.path.abspath(__file__)), "database.sql")
    with open(percorso, encoding="utf-8") as f:
        testo = "".join(r for r in f if not r.strip().startswith("--"))
    istruzioni = [i.strip() for i in testo.split(";") if i.strip()]
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            for nome in ("verifiche", "tag", "prodotti_tag", "carrello", "ordini", "ordini_dettagli"):
                cur.execute("SELECT COUNT(*) AS n FROM information_schema.tables "
                            "WHERE table_schema = DATABASE() AND table_name = %s", (nome,))
                if cur.fetchone()["n"]:
                    continue
                for i in istruzioni:  # CREATE TABLE e dati di esempio di quella tabella
                    if i.startswith(f"CREATE TABLE `{nome}`") or i.startswith(f"INSERT INTO `{nome}`"):
                        cur.execute(i)
                print(f"Database aggiornato: creata la tabella {nome}.")
    finally:
        conn.close()


# ---------------------------------------------------------------- utenti
def crea_utente(username, email, password_hash, ruolo="base", attivo=0):
    return _execute(
        "INSERT INTO utenti (username, email, password_hash, ruolo, attivo) "
        "VALUES (%s, %s, %s, %s, %s)",
        (username, email, password_hash, ruolo, attivo),
    )


def get_utente_by_username(username):
    return _select("SELECT * FROM utenti WHERE username = %s", (username,), one=True)


def get_utente_by_email(email):
    return _select("SELECT * FROM utenti WHERE email = %s", (email,), one=True)


def get_utente_by_id(user_id):
    return _select("SELECT * FROM utenti WHERE id = %s", (user_id,), one=True)


def attiva_utente(email):
    _execute("UPDATE utenti SET attivo = 1 WHERE email = %s", (email,))


def lista_utenti():
    return _select(
        "SELECT id, username, email, ruolo, attivo, creato_il FROM utenti ORDER BY id"
    )


def aggiorna_ruolo(user_id, ruolo):
    if ruolo not in ("base", "gestore"):
        raise ValueError("Ruolo non valido")
    _execute("UPDATE utenti SET ruolo = %s WHERE id = %s", (ruolo, user_id))


def elimina_utente(user_id):
    _execute("DELETE FROM utenti WHERE id = %s", (user_id,))


def conta_gestori():
    return _select(
        "SELECT COUNT(*) AS n FROM utenti WHERE ruolo = 'gestore' AND attivo = 1", one=True
    )["n"]


# ---------------------------------------------------------------- verifiche email (1:1 con utenti)
def salva_codice_verifica(utente_id, codice_hash, minuti_validita):
    """Crea o sostituisce il codice dell'utente (un solo codice attivo per utente)."""
    _execute(
        "REPLACE INTO verifiche (utente_id, codice_hash, scadenza, tentativi, inviato_il) "
        "VALUES (%s, %s, NOW() + INTERVAL %s MINUTE, 0, NOW())",
        (utente_id, codice_hash, minuti_validita),
    )


def get_verifica(utente_id):
    """Restituisce il codice con due campi calcolati dal database:
    scaduto (0/1) e secondi_da_invio (per limitare i reinvii)."""
    return _select(
        "SELECT utente_id, codice_hash, tentativi, (scadenza < NOW()) AS scaduto, "
        "TIMESTAMPDIFF(SECOND, inviato_il, NOW()) AS secondi_da_invio "
        "FROM verifiche WHERE utente_id = %s",
        (utente_id,), one=True,
    )


def incrementa_tentativi(utente_id):
    _execute("UPDATE verifiche SET tentativi = tentativi + 1 WHERE utente_id = %s", (utente_id,))


def elimina_verifica(utente_id):
    _execute("DELETE FROM verifiche WHERE utente_id = %s", (utente_id,))


def attiva_utente_by_id(utente_id):
    _execute("UPDATE utenti SET attivo = 1 WHERE id = %s", (utente_id,))


# ---------------------------------------------------------------- tag (N:M con prodotti)
def lista_tag():
    return _select("SELECT id, nome FROM tag ORDER BY nome")


def tag_per_prodotti(id_prodotti):
    """{prodotto_id: [nomi dei tag]} per una lista di prodotti, con una sola query."""
    if not id_prodotti:
        return {}
    segnaposti = ", ".join(["%s"] * len(id_prodotti))
    righe = _select(
        "SELECT pt.prodotto_id, t.id, t.nome FROM prodotti_tag pt JOIN tag t ON t.id = pt.tag_id "
        f"WHERE pt.prodotto_id IN ({segnaposti}) ORDER BY t.nome",
        tuple(id_prodotti),
    )
    risultato = {}
    for r in righe:
        risultato.setdefault(r["prodotto_id"], []).append(r)
    return risultato


def imposta_tag_prodotto(prodotto_id, id_tag):
    """Sostituisce i tag di un prodotto con quelli scelti nel form."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM prodotti_tag WHERE prodotto_id = %s", (prodotto_id,))
            if id_tag:
                cur.executemany(
                    "INSERT INTO prodotti_tag (prodotto_id, tag_id) VALUES (%s, %s)",
                    [(prodotto_id, t) for t in id_tag],
                )
    finally:
        conn.close()


def imposta_immagine_prodotto(prodotto_id, immagine, immagine_mime):
    _execute("UPDATE prodotti SET immagine = %s, immagine_mime = %s WHERE id = %s",
             (immagine, immagine_mime, prodotto_id))


# ---------------------------------------------------------------- categorie
def lista_categorie():
    return _select("SELECT id, nome FROM categorie ORDER BY nome")


# ---------------------------------------------------------------- prodotti
def cerca_prodotti(testo="", categoria_id=None, prezzo_min=None, prezzo_max=None,
                   ordine="nome_asc"):
    """Ricerca + filtri + ordinamento. Non carica il BLOB dell'immagine."""
    sql = (
        "SELECT p.id, p.nome, p.descrizione, p.prezzo, p.quantita, p.categoria_id, "
        "c.nome AS categoria, (p.immagine IS NOT NULL) AS ha_immagine "
        "FROM prodotti p LEFT JOIN categorie c ON c.id = p.categoria_id WHERE 1=1"
    )
    params = []
    if testo:
        sql += " AND (p.nome LIKE %s OR p.descrizione LIKE %s)"
        like = f"%{testo}%"
        params += [like, like]
    if categoria_id:
        sql += " AND p.categoria_id = %s"
        params.append(categoria_id)
    if prezzo_min is not None:
        sql += " AND p.prezzo >= %s"
        params.append(prezzo_min)
    if prezzo_max is not None:
        sql += " AND p.prezzo <= %s"
        params.append(prezzo_max)
    sql += " ORDER BY " + ORDINAMENTI.get(ordine, ORDINAMENTI["nome_asc"])
    return _select(sql, tuple(params))


def prodotti_in_evidenza(limite=3):
    return _select(
        "SELECT p.id, p.nome, p.descrizione, p.prezzo, c.nome AS categoria, "
        "(p.immagine IS NOT NULL) AS ha_immagine "
        "FROM prodotti p LEFT JOIN categorie c ON c.id = p.categoria_id "
        "ORDER BY p.prezzo DESC LIMIT %s",
        (limite,),
    )


def get_prodotto(prodotto_id):
    return _select(
        "SELECT id, nome, descrizione, prezzo, quantita, categoria_id, "
        "(immagine IS NOT NULL) AS ha_immagine FROM prodotti WHERE id = %s",
        (prodotto_id,), one=True,
    )


def get_immagine_prodotto(prodotto_id):
    return _select(
        "SELECT immagine, immagine_mime FROM prodotti WHERE id = %s",
        (prodotto_id,), one=True,
    )


def crea_prodotto(nome, descrizione, prezzo, quantita, categoria_id,
                  immagine=None, immagine_mime=None):
    return _execute(
        "INSERT INTO prodotti (nome, descrizione, prezzo, quantita, categoria_id, "
        "immagine, immagine_mime) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (nome, descrizione, prezzo, quantita, categoria_id, immagine, immagine_mime),
    )


def aggiorna_prodotto(prodotto_id, nome, descrizione, prezzo, quantita, categoria_id,
                      immagine=None, immagine_mime=None, rimuovi_immagine=False):
    """Se immagine è None l'immagine esistente resta invariata."""
    if immagine is not None:
        _execute(
            "UPDATE prodotti SET nome=%s, descrizione=%s, prezzo=%s, quantita=%s, "
            "categoria_id=%s, immagine=%s, immagine_mime=%s WHERE id=%s",
            (nome, descrizione, prezzo, quantita, categoria_id,
             immagine, immagine_mime, prodotto_id),
        )
    elif rimuovi_immagine:
        _execute(
            "UPDATE prodotti SET nome=%s, descrizione=%s, prezzo=%s, quantita=%s, "
            "categoria_id=%s, immagine=NULL, immagine_mime=NULL WHERE id=%s",
            (nome, descrizione, prezzo, quantita, categoria_id, prodotto_id),
        )
    else:
        _execute(
            "UPDATE prodotti SET nome=%s, descrizione=%s, prezzo=%s, quantita=%s, "
            "categoria_id=%s WHERE id=%s",
            (nome, descrizione, prezzo, quantita, categoria_id, prodotto_id),
        )


def elimina_prodotto(prodotto_id):
    _execute("DELETE FROM prodotti WHERE id = %s", (prodotto_id,))


# ---------------------------------------------------------------- azienda
def lista_dipendenti():
    return _select("SELECT nome, ruolo, bio FROM dipendenti ORDER BY id")


def statistiche():
    """Numeri mostrati nella pagina Azienda e nella dashboard."""
    return _select(
        "SELECT (SELECT COUNT(*) FROM prodotti)   AS n_prodotti, "
        "       (SELECT COUNT(*) FROM categorie)  AS n_categorie, "
        "       (SELECT COUNT(*) FROM utenti WHERE attivo = 1) AS n_utenti, "
        "       (SELECT COALESCE(SUM(prezzo * quantita), 0) FROM prodotti) AS valore_magazzino",
        one=True,
    )


# ---------------------------------------------------------------- carrello (N:M utenti <-> prodotti)
def aggiungi_al_carrello(utente_id, prodotto_id, quantita):
    """Se il prodotto è già nel carrello somma la quantità (ON DUPLICATE KEY UPDATE
    sfrutta la chiave primaria composta utente_id + prodotto_id)."""
    _execute(
        "INSERT INTO carrello (utente_id, prodotto_id, quantita) VALUES (%s, %s, %s) "
        "ON DUPLICATE KEY UPDATE quantita = quantita + %s",
        (utente_id, prodotto_id, quantita, quantita),
    )


def get_quantita_nel_carrello(utente_id, prodotto_id):
    riga = _select("SELECT quantita FROM carrello WHERE utente_id = %s AND prodotto_id = %s",
                   (utente_id, prodotto_id), one=True)
    return riga["quantita"] if riga else 0


def imposta_quantita_carrello(utente_id, prodotto_id, quantita):
    _execute("UPDATE carrello SET quantita = %s WHERE utente_id = %s AND prodotto_id = %s",
             (quantita, utente_id, prodotto_id))


def rimuovi_dal_carrello(utente_id, prodotto_id):
    _execute("DELETE FROM carrello WHERE utente_id = %s AND prodotto_id = %s",
             (utente_id, prodotto_id))


def svuota_carrello(utente_id):
    _execute("DELETE FROM carrello WHERE utente_id = %s", (utente_id,))


def contenuto_carrello(utente_id):
    """Prodotti nel carrello con prezzo attuale, disponibilità e subtotale."""
    return _select(
        "SELECT c.prodotto_id, c.quantita, p.nome, p.prezzo, p.quantita AS disponibili, "
        "(p.immagine IS NOT NULL) AS ha_immagine, (p.prezzo * c.quantita) AS subtotale "
        "FROM carrello c JOIN prodotti p ON p.id = c.prodotto_id "
        "WHERE c.utente_id = %s ORDER BY c.aggiunto_il, p.nome",
        (utente_id,),
    )


def conta_articoli_carrello(utente_id):
    """Numero totale di pezzi nel carrello (per il contatore nella barra in alto)."""
    return _select("SELECT COALESCE(SUM(quantita), 0) AS n FROM carrello WHERE utente_id = %s",
                   (utente_id,), one=True)["n"]


# ---------------------------------------------------------------- ordini (1:N utenti, 1:N righe)
class OrdineNonValido(Exception):
    """Il carrello è vuoto o un prodotto non è più disponibile nella quantità chiesta."""


def crea_ordine_da_carrello(utente_id, username):
    """Trasforma il carrello in un ordine con una TRANSAZIONE: o riescono tutte
    le operazioni (ordine, righe, scalo del magazzino, svuotamento carrello)
    o non ne viene salvata nessuna.
    SELECT ... FOR UPDATE blocca le righe dei prodotti fino al COMMIT: se due
    utenti comprano l'ultimo pezzo nello stesso momento, il secondo aspetta e poi
    trova la quantità già aggiornata. Restituisce l'id del nuovo ordine."""
    conn = get_connection()
    try:
        conn.begin()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT c.prodotto_id, c.quantita, p.nome, p.prezzo, p.quantita AS disponibili "
                "FROM carrello c JOIN prodotti p ON p.id = c.prodotto_id "
                "WHERE c.utente_id = %s ORDER BY c.prodotto_id FOR UPDATE",
                (utente_id,),
            )
            righe = cur.fetchall()
            if not righe:
                raise OrdineNonValido("Il carrello è vuoto.")
            for r in righe:
                if r["quantita"] > r["disponibili"]:
                    raise OrdineNonValido(
                        f"{r['nome']}: disponibili solo {r['disponibili']} pezzi, "
                        f"nel carrello ne hai {r['quantita']}.")

            totale = sum(r["prezzo"] * r["quantita"] for r in righe)
            cur.execute("INSERT INTO ordini (utente_id, username, totale) VALUES (%s, %s, %s)",
                        (utente_id, username, totale))
            ordine_id = cur.lastrowid
            cur.executemany(
                "INSERT INTO ordini_dettagli (ordine_id, prodotto_id, nome_prodotto, "
                "prezzo_unitario, quantita) VALUES (%s, %s, %s, %s, %s)",
                [(ordine_id, r["prodotto_id"], r["nome"], r["prezzo"], r["quantita"]) for r in righe],
            )
            cur.executemany(
                "UPDATE prodotti SET quantita = quantita - %s WHERE id = %s",
                [(r["quantita"], r["prodotto_id"]) for r in righe],
            )
            cur.execute("DELETE FROM carrello WHERE utente_id = %s", (utente_id,))
        conn.commit()
        return ordine_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _lista_ordini(where="", params=()):
    return _select(
        "SELECT o.id, o.utente_id, o.username, o.totale, o.creato_il, "
        "COALESCE(SUM(d.quantita), 0) AS n_pezzi, COUNT(d.id) AS n_righe "
        "FROM ordini o LEFT JOIN ordini_dettagli d ON d.ordine_id = o.id "
        f"{where} GROUP BY o.id ORDER BY o.creato_il DESC, o.id DESC",
        params,
    )


def ordini_utente(utente_id):
    """Storico ordini di un solo utente (pagina "I miei ordini")."""
    return _lista_ordini("WHERE o.utente_id = %s", (utente_id,))


def tutti_gli_ordini(testo=""):
    """Tutti gli ordini della piattaforma (solo gestori), filtrabili per username."""
    if testo:
        return _lista_ordini("WHERE o.username LIKE %s", (f"%{testo}%",))
    return _lista_ordini()


def get_ordine(ordine_id):
    return _select("SELECT id, utente_id, username, totale, creato_il FROM ordini WHERE id = %s",
                   (ordine_id,), one=True)


def dettagli_ordine(ordine_id):
    return _select(
        "SELECT prodotto_id, nome_prodotto, prezzo_unitario, quantita, "
        "(prezzo_unitario * quantita) AS subtotale "
        "FROM ordini_dettagli WHERE ordine_id = %s ORDER BY id",
        (ordine_id,),
    )


def statistiche_ordini():
    """Riepilogo per la pagina degli ordini dei gestori."""
    return _select(
        "SELECT COUNT(*) AS n_ordini, COALESCE(SUM(totale), 0) AS incasso, "
        "COUNT(DISTINCT utente_id) AS n_clienti FROM ordini",
        one=True,
    )
