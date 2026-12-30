"""Affectation des apprenants aux sessions d'une classe virtuelle.

Une classe sans affectation (classe.affectation False, cas des classes créées avant) : chaque apprenant
suit toutes les sessions. Avec affectation : un apprenant ne voit, ne rejoint, n'est convoqué et n'est compté
que pour les sessions qui lui sont affectées.

Règles :
- une session réservée à un groupe (room.groupe_id) reçoit les apprenants de ce groupe ; une session sans
  groupe reçoit tous les apprenants. Ces affectations ont la source « groupe » et suivent le groupe ;
- une affectation choisie à la main (source « manuel ») n'est jamais recalculée ;
- retirer un apprenant d'une session de son groupe la marque « exclu » (source manuel) : elle ne revient pas ;
- une session a un nombre de places (None : sans limite) : au-delà, l'apprenant passe en liste d'attente,
  et le premier en attente prend la place qui se libère.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from .db import Classe, ClasseAffectation, ClasseApprenant, Room

AFFECTE, ATTENTE = "affecte", "attente"
EXCLU = "exclu"  # retiré à la main d'une session de son groupe : le recalcul ne le remet pas


def sessions_actives(classe: Classe) -> list[Room]:
    rs = [r for r in classe.seances if not r.annule]
    rs.sort(key=lambda r: (r.debut is None, r.debut, r.id))
    return rs


def _aff(a: ClasseApprenant, room_id: int) -> ClasseAffectation | None:
    return next((x for x in a.affectations if x.room_id == room_id), None)


def statut(a: ClasseApprenant, room: Room) -> str | None:
    """« affecte », « attente » ou None (pas concerné)."""
    if not a.classe.affectation:
        return AFFECTE
    x = _aff(a, room.id)
    return x.statut if x and x.statut != EXCLU else None


def suit(a: ClasseApprenant, room: Room) -> bool:
    """L'apprenant est attendu à cette session (et peut la rejoindre)."""
    return statut(a, room) == AFFECTE


def apprenants_de(room: Room) -> list[ClasseApprenant]:
    return [a for a in room.classe.apprenants if suit(a, room)]


def sessions_de(a: ClasseApprenant) -> list[Room]:
    return [r for r in sessions_actives(a.classe) if suit(a, r)]


def occupees(db: Session, room: Room) -> int:
    if not room.classe.affectation:
        return len(room.classe.apprenants)
    return sum(1 for a in room.classe.apprenants if statut(a, room) == AFFECTE)


def _attente(room: Room) -> list[ClasseAffectation]:
    xs = [x for a in room.classe.apprenants for x in a.affectations if x.room_id == room.id and x.statut == ATTENTE]
    xs.sort(key=lambda x: (x.created_at, x.id))
    return xs


def _place_libre(db: Session, room: Room) -> bool:
    return room.places is None or occupees(db, room) < room.places


def promouvoir(db: Session, room: Room) -> list[ClasseApprenant]:
    """Donne les places libres aux premiers de la liste d'attente ; renvoie les apprenants promus."""
    promus = []
    for x in _attente(room):
        if not _place_libre(db, room):
            break
        x.statut = AFFECTE
        x.apprenant.a_prevenir = True
        promus.append(x.apprenant)
    return promus


def affecter(db: Session, a: ClasseApprenant, room: Room, *, source: str = "manuel") -> str:
    """Affecte (ou met en attente si la session est complète). Renvoie le statut obtenu."""
    x = _aff(a, room.id)
    if x and x.statut == AFFECTE:
        if source == "manuel":
            x.source = "manuel"
        return AFFECTE
    libre = _place_libre(db, room)
    if x:
        if x.statut == EXCLU and source != "manuel":
            return EXCLU  # retiré à la main : le groupe ne le remet pas
        avant = x.statut
        x.source = source if source == "manuel" else x.source
        if libre:
            x.statut = AFFECTE
        elif x.statut == EXCLU:
            x.statut = ATTENTE
        if x.statut != avant:
            a.a_prevenir = True
        return x.statut
    x = ClasseAffectation(room_id=room.id, statut=AFFECTE if libre else ATTENTE, source=source)
    a.affectations.append(x)
    a.a_prevenir = True
    return x.statut


def retirer(db: Session, a: ClasseApprenant, room: Room, *, manuel: bool = True) -> list[ClasseApprenant]:
    """Retire l'apprenant de la session (ou de sa liste d'attente) ; renvoie les promus.
    manuel : choix du formateur ; si la session est celle de son groupe, elle reste marquée « exclu »."""
    x = _aff(a, room.id)
    if not x or x.statut == EXCLU:
        if not x and manuel and vise(a, room) and a.classe.affectation:
            a.affectations.append(ClasseAffectation(room_id=room.id, statut=EXCLU, source="manuel"))
        return []
    etait = x.statut
    if manuel and vise(a, room):
        x.statut, x.source = EXCLU, "manuel"
    else:
        a.affectations.remove(x)
    db.flush()
    a.a_prevenir = True
    return promouvoir(db, room) if etait == AFFECTE else []


def vise(a: ClasseApprenant, room: Room) -> bool:
    """La session correspond au groupe de l'apprenant (session sans groupe : tous)."""
    return room.groupe_id is None or room.groupe_id == a.groupe_id


def recalculer(db: Session, classe: Classe, apprenants: list[ClasseApprenant] | None = None,
               sessions: list[Room] | None = None) -> None:
    """Recalcule les affectations « groupe » (les affectations manuelles ne bougent pas)."""
    if not classe.affectation:
        return
    db.flush()
    apprenants = classe.apprenants if apprenants is None else apprenants
    sessions = sessions_actives(classe) if sessions is None else sessions
    for room in sessions:
        for a in apprenants:
            x = _aff(a, room.id)
            if vise(a, room):
                if not x:
                    affecter(db, a, room, source="groupe")
            elif x and x.source == "groupe":
                retirer(db, a, room, manuel=False)
            elif x and x.statut == EXCLU:
                a.affectations.remove(x)  # plus de son groupe : la marque n'a plus d'objet


def activer(db: Session, classe: Classe) -> None:
    """Passage d'une classe à l'affectation : chacun garde les sessions qu'il suivait (toutes)."""
    if classe.affectation:
        return
    classe.affectation = True
    db.flush()
    recalculer(db, classe)
    for a in classe.apprenants:
        a.a_prevenir = False  # rien ne change pour eux


def ajuster_places(db: Session, room: Room) -> tuple[list[ClasseApprenant], list[ClasseApprenant]]:
    """Après un changement de places : promeut l'attente, ou renvoie en attente les derniers affectés en trop.
    Renvoie (promus, mis_en_attente)."""
    if not room.classe.affectation:
        return [], []
    promus = promouvoir(db, room)
    en_attente = []
    if room.places is not None:
        affectes = [x for a in room.classe.apprenants for x in a.affectations
                    if x.room_id == room.id and x.statut == AFFECTE]
        affectes.sort(key=lambda x: (x.created_at, x.id))
        for x in affectes[room.places:]:
            x.statut = ATTENTE
            x.apprenant.a_prevenir = True
            en_attente.append(x.apprenant)
    return promus, en_attente


def _rang(room: Room, a: ClasseApprenant) -> int | None:
    return next((i for i, x in enumerate(_attente(room), 1) if x.apprenant_id == a.id), None)


def appliquer_liste(db: Session, a: ClasseApprenant, rooms: list[Room]) -> None:
    """Import : l'apprenant suit exactement ces sessions (choix manuel), et plus celles de son groupe."""
    voulues = {r.id for r in rooms}
    for r in sessions_actives(a.classe):
        if r.meetings:
            continue  # session passée ou en cours : on n'y touche pas
        if r.id in voulues:
            affecter(db, a, r)
        elif statut(a, r):
            retirer(db, a, r)
        elif vise(a, r) and not _aff(a, r.id):
            a.affectations.append(ClasseAffectation(room_id=r.id, statut=EXCLU, source="manuel"))


def grille(db: Session, classe: Classe) -> dict:
    """Tableau apprenants × sessions pour l'écran d'affectation."""
    sessions = sessions_actives(classe)
    from .common import iso, seance_numero
    out_sessions = []
    for r in sessions:
        n = occupees(db, r)
        out_sessions.append({
            "id": r.id, "numero": seance_numero(r), "titre": r.description, "debut": iso(r.debut),
            "duree_min": r.duree_min, "groupe_id": r.groupe_id, "places": r.places, "affectes": n,
            "attente": len(_attente(r)) if classe.affectation else 0,
            "complete": r.places is not None and n >= r.places,
            "termine": bool(r.meetings) and all(m.fin for m in r.meetings)})
    lignes = []
    for a in classe.apprenants:
        cells = {}
        for r in sessions:
            st = statut(a, r)
            if st:
                x = _aff(a, r.id)
                cells[str(r.id)] = {"statut": st, "source": x.source if x else "groupe",
                                    "rang": _rang(r, a) if st == ATTENTE else None}
        lignes.append({"id": a.id, "nom": a.nom, "email": a.email, "organisation": a.organisation,
                       "groupe_id": a.groupe_id, "compte": a.user_id is not None, "a_prevenir": a.a_prevenir,
                       "sessions": cells, "nb": sum(1 for c in cells.values() if c["statut"] == AFFECTE)})
    return {"classe": {"id": classe.ref, "nom": classe.nom}, "affectation": classe.affectation,
            "groupes": [{"id": g.id, "nom": g.nom, "libelle": g.libelle,
                         "apprenants": sum(1 for a in classe.apprenants if a.groupe_id == g.id)} for g in classe.groupes],
            "sessions": out_sessions, "apprenants": lignes,
            "a_prevenir": sum(1 for a in classe.apprenants if a.a_prevenir),
            "affectations": sum(x["nb"] for x in lignes)}


def par_email(db: Session, classe: Classe) -> dict[str, ClasseApprenant]:
    return {(a.email or "").lower(): a for a in classe.apprenants}

