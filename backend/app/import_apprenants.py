"""Import d'une liste d'apprenants (Excel .xlsx ou CSV) dans une classe, avec leur groupe et leurs sessions.

Étapes : lecture du fichier, reconnaissance des colonnes (modifiable), vérification ligne par ligne,
puis validation (inscriptions, groupes, affectations). Le fichier n'est pas gardé sur le serveur :
l'analyse renvoie les lignes lues, que l'interface renvoie à la validation.

Colonne « Sessions » : numéros séparés par des virgules, avec des plages (« 1, 3, 5-8 »), ou « toutes ».
Vide : les sessions du groupe de l'apprenant (toutes s'il n'a pas de groupe).
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field

from email_validator import EmailNotValidError, validate_email

MAX_OCTETS = 5 * 1024 * 1024
MAX_LIGNES = 5000
CHAMPS = ("nom", "prenom", "nom_complet", "email", "organisation", "groupe", "sessions")
LIBELLES = {"nom": "Nom", "prenom": "Prénom", "nom_complet": "Nom complet", "email": "E-mail",
            "organisation": "Organisation", "groupe": "Groupe", "sessions": "Sessions"}

# en-têtes reconnus (sans accents, en minuscules)
SYNONYMES = {
    "email": ("e-mail", "email", "mail", "courriel", "adresse e-mail", "adresse email", "adresse mail", "e mail"),
    "nom": ("nom", "nom de famille", "last name", "lastname", "surname"),
    "prenom": ("prenom", "prenoms", "first name", "firstname", "given name"),
    "nom_complet": ("nom complet", "apprenant", "participant", "stagiaire", "name", "full name", "nom et prenom",
                    "nom prenom", "prenom nom"),
    "organisation": ("organisation", "organisme", "societe", "entreprise", "structure", "company", "employeur",
                     "service", "direction"),
    "groupe": ("groupe", "group", "cohorte", "promotion", "promo"),
    "sessions": ("sessions", "session", "seances", "seance", "sessions suivies", "numeros de session"),
}


class ImportErreur(ValueError):
    pass


def _norm(v) -> str:
    t = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().lower().strip()
    return re.sub(r"\s+", " ", t.replace("_", " "))


def lire(nom_fichier: str, contenu: bytes) -> tuple[list[str], list[list[str]]]:
    """(en-têtes, lignes) du premier tableau du fichier (feuille « Apprenants » si elle existe)."""
    if len(contenu) > MAX_OCTETS:
        raise ImportErreur("Fichier trop volumineux (5 Mo au plus).")
    ext = nom_fichier.lower().rsplit(".", 1)[-1] if "." in nom_fichier else ""
    if ext in ("xlsx", "xlsm") or contenu[:2] == b"PK":
        rows = _lire_xlsx(contenu)
    elif ext in ("csv", "txt", ""):
        rows = _lire_csv(contenu)
    elif ext == "xls":
        raise ImportErreur("Ancien format Excel (.xls) : enregistrez le fichier en .xlsx ou en CSV.")
    else:
        raise ImportErreur("Format attendu : Excel (.xlsx) ou CSV.")
    rows = [[("" if c is None else str(c)).strip() for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        raise ImportErreur("Le fichier est vide.")
    # ligne d'en-têtes : la première qui contient au moins un en-tête reconnu (titres au-dessus ignorés)
    debut = next((i for i, r in enumerate(rows[:10]) if any(_champ(c) for c in r)), 0)
    entetes, lignes = rows[debut], rows[debut + 1:]
    if len(lignes) > MAX_LIGNES:
        raise ImportErreur(f"Au plus {MAX_LIGNES} apprenants par import.")
    largeur = max([len(entetes)] + [len(r) for r in lignes])
    entetes = entetes + [""] * (largeur - len(entetes))
    return [e or f"Colonne {i + 1}" for i, e in enumerate(entetes)], [r + [""] * (largeur - len(r)) for r in lignes]


def _lire_xlsx(contenu: bytes) -> list[list]:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(contenu), read_only=True, data_only=True)
    except Exception as e:
        raise ImportErreur("Fichier Excel illisible (abîmé ou protégé par un mot de passe).") from e
    ws = next((w for w in wb.worksheets if _norm(w.title) == "apprenants"), wb.worksheets[0])
    rows = []
    for r in ws.iter_rows(values_only=True):
        rows.append(["" if v is None else (str(int(v)) if isinstance(v, float) and v.is_integer() else str(v))
                     for v in r])
        if len(rows) > MAX_LIGNES + 20:
            break
    wb.close()
    return rows


def _lire_csv(contenu: bytes) -> list[list]:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            texte = contenu.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportErreur("Encodage du CSV non reconnu (UTF-8 attendu).")
    premiere = texte.split("\n", 1)[0]
    sep = max((";", ",", "\t"), key=premiere.count)
    return list(csv.reader(io.StringIO(texte), delimiter=sep))


def _champ(entete: str) -> str | None:
    n = _norm(entete)
    for champ, noms in SYNONYMES.items():
        if n in noms:
            return champ
    return None


def deviner(entetes: list[str]) -> dict[str, int | None]:
    """Correspondance champ -> numéro de colonne, d'après les en-têtes."""
    out: dict[str, int | None] = dict.fromkeys(CHAMPS)
    for i, e in enumerate(entetes):
        c = _champ(e)
        if c and out[c] is None:
            out[c] = i
    if out["nom_complet"] is not None and (out["nom"] is not None or out["prenom"] is not None):
        out["nom_complet"] = None
    return out


def lire_sessions(texte: str, numeros: set[int]) -> tuple[list[int] | None, list[str]]:
    """« 1, 3, 5-8 » -> [1, 3, 5, 6, 7, 8] ; « toutes » -> tous les numéros ; vide -> None (selon le groupe)."""
    t = _norm(texte)
    if not t:
        return None, []
    if t in ("toutes", "tous", "all", "*"):
        return sorted(numeros), []
    vus, inconnus = [], []
    for morceau in re.split(r"[,;/ ]+", t):
        morceau = re.sub(r"^(sessions?|s)(?=\d|$)", "", morceau)
        if not morceau:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", morceau)
        if not m:
            inconnus.append(morceau)
            continue
        a, b = int(m[1]), int(m[2] or m[1])
        for n in range(min(a, b), max(a, b) + 1):
            if n not in numeros:
                inconnus.append(str(n))
            elif n not in vus:
                vus.append(n)
    return sorted(vus), inconnus


@dataclass
class Ligne:
    n: int  # numéro de ligne du fichier (en-tête = 1)
    nom: str = ""
    email: str = ""
    organisation: str = ""
    groupe: str = ""
    sessions: str = ""
    statut: str = "ok"  # ok | avertissement | erreur
    messages: list[str] = field(default_factory=list)
    compte: bool = False
    deja_inscrit: bool = False
    numeros: list[int] | None = None

    def out(self) -> dict:
        return {"n": self.n, "nom": self.nom, "email": self.email, "organisation": self.organisation,
                "groupe": self.groupe, "sessions": self.sessions, "statut": self.statut, "messages": self.messages,
                "compte": self.compte, "deja_inscrit": self.deja_inscrit, "numeros": self.numeros}

    def erreur(self, m: str) -> None:
        self.statut = "erreur"
        self.messages.append(m)

    def avertir(self, m: str) -> None:
        if self.statut == "ok":
            self.statut = "avertissement"
        self.messages.append(m)


def extraire(entetes: list[str], lignes: list[list[str]], corr: dict[str, int | None]) -> list[dict]:
    """Applique la correspondance : une ligne par apprenant, valeurs brutes."""
    def val(r, champ):
        i = corr.get(champ)
        return r[i].strip() if i is not None and 0 <= i < len(r) else ""
    out = []
    for k, r in enumerate(lignes, 2):
        nom = " ".join(x for x in (val(r, "prenom"), val(r, "nom")) if x) or val(r, "nom_complet")
        out.append({"n": k, "nom": nom, "email": val(r, "email"), "organisation": val(r, "organisation"),
                    "groupe": val(r, "groupe"), "sessions": val(r, "sessions")})
    return out


def verifier(db, classe, rows: list[dict], *, creer_groupes: bool = True) -> dict:
    """Vérifie chaque ligne (adresse, doublon, déjà inscrit, compte Meet, groupe, sessions, places)."""
    from sqlalchemy import select

    from .affectation import occupees, sessions_actives, statut
    from .common import seance_numero
    from .db import User
    sessions = [r for r in sessions_actives(classe) if not r.meetings]
    par_numero = {seance_numero(r): r for r in sessions}
    groupes = {_norm(g.nom): g for g in classe.groupes}
    inscrits = {(a.email or "").lower(): a for a in classe.apprenants}
    vus: dict[str, int] = {}
    lignes: list[Ligne] = []
    nouveaux_groupes: set[str] = set()
    for row in rows:
        lg = Ligne(n=int(row.get("n") or 0), nom=str(row.get("nom") or "").strip()[:160],
                   email=str(row.get("email") or "").strip().lower(),
                   organisation=str(row.get("organisation") or "").strip()[:160],
                   groupe=str(row.get("groupe") or "").strip()[:40], sessions=str(row.get("sessions") or "").strip())
        lignes.append(lg)
        if not lg.email:
            lg.erreur("Adresse e-mail manquante.")
            continue
        try:
            lg.email = validate_email(lg.email, check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            lg.erreur(f"Adresse e-mail invalide : « {lg.email} ».")
            continue
        if lg.email in vus:
            lg.erreur(f"Doublon de la ligne {vus[lg.email]} : ignorée.")
            continue
        vus[lg.email] = lg.n
        if lg.email in inscrits:
            lg.deja_inscrit = True
            lg.avertir("Déjà inscrit : groupe et sessions mis à jour.")
        lg.compte = db.scalar(select(User.id).where(User.email == lg.email, User.actif.is_(True))) is not None
        if lg.groupe and _norm(lg.groupe) not in groupes:
            if creer_groupes:
                nouveaux_groupes.add(lg.groupe)
                lg.avertir(f"Groupe « {lg.groupe} » créé à la validation.")
            else:
                lg.erreur(f"Groupe inconnu : « {lg.groupe} ».")
                continue
        nums, inconnus = lire_sessions(lg.sessions, set(par_numero))
        if inconnus:
            lg.erreur("Session inconnue : " + ", ".join(inconnus) + (
                f" (sessions à venir : {', '.join(str(n) for n in sorted(par_numero))})." if par_numero else "."))
            continue
        lg.numeros = nums
    # places : projection de l'affectation pour signaler les listes d'attente
    projet = {r.id: occupees(db, r) for r in sessions}
    attente: dict[int, int] = {}
    for lg in lignes:
        if lg.statut == "erreur":
            continue
        if lg.numeros is not None:
            cibles = [par_numero[n] for n in lg.numeros]
        else:
            g = groupes.get(_norm(lg.groupe)) if lg.groupe else None
            gid = g.id if g else None  # groupe nouveau : seulement les sessions ouvertes à tous
            cibles = [r for r in sessions if r.groupe_id is None or r.groupe_id == gid]
        deja = inscrits.get(lg.email)
        pleines = []
        for r in cibles:
            if deja is not None and (not classe.affectation or statut(deja, r) == "affecte"):
                continue  # place déjà comptée
            projet[r.id] += 1
            if r.places is not None and projet[r.id] > r.places:
                attente[r.id] = attente.get(r.id, 0) + 1
                pleines.append(str(seance_numero(r)))
        if pleines:
            lg.avertir(f"Session{'s' if len(pleines) > 1 else ''} {', '.join(pleines)} complète"
                       f"{'s' if len(pleines) > 1 else ''} : liste d'attente.")
    compte = {s: sum(1 for x in lignes if x.statut == s) for s in ("ok", "avertissement", "erreur")}
    return {"lignes": [x.out() for x in lignes], "resume": {
        **compte, "total": len(lignes), "a_importer": compte["ok"] + compte["avertissement"],
        "nouveaux": sum(1 for x in lignes if x.statut != "erreur" and not x.deja_inscrit),
        "mis_a_jour": sum(1 for x in lignes if x.statut != "erreur" and x.deja_inscrit),
        "comptes": sum(1 for x in lignes if x.statut != "erreur" and x.compte),
        "nouveaux_groupes": sorted(nouveaux_groupes),
        "attente": {str(k): v for k, v in attente.items()}}}
