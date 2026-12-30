"""Fichiers Excel d'une classe : modèle d'import des apprenants, export des affectations."""

from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from .affectation import ATTENTE, occupees, sessions_actives, statut
from .common import seance_numero

POLICE = "Arial"
ENTETE = PatternFill("solid", fgColor="FF6600")
SAISIE = PatternFill("solid", fgColor="FFF4EC")
FIN = Side(style="thin", color="D9D9D9")
BORD = Border(left=FIN, right=FIN, top=FIN, bottom=FIN)
COLONNES = ("Nom", "Prénom", "E-mail", "Organisation", "Groupe", "Sessions")


def _quand(r) -> tuple[str, str]:
    from .mailer import local
    if not r.debut:
        return "", ""
    d = local(r.debut)
    return d.strftime("%d/%m/%Y"), d.strftime("%H:%M")


def _entete(ws, valeurs, ligne=1):
    for i, v in enumerate(valeurs, 1):
        c = ws.cell(row=ligne, column=i, value=v)
        c.font = Font(name=POLICE, bold=True, color="FFFFFF")
        c.fill = ENTETE
        c.alignment = Alignment(vertical="center", wrap_text=True)
        c.border = BORD
    ws.row_dimensions[ligne].height = 22


def _largeurs(ws, largeurs):
    for i, w in enumerate(largeurs, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _police(ws):
    for row in ws.iter_rows():
        for c in row:
            if c.value is not None and (c.font is None or c.font.name != POLICE):
                c.font = Font(name=POLICE, bold=c.font.bold if c.font else False,
                              italic=c.font.italic if c.font else False,
                              color=c.font.color if c.font else None, size=c.font.size if c.font else 11)


def _octets(wb) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _feuille_sessions(wb, classe, db=None):
    ws = wb.create_sheet("Sessions")
    groupes = {g.id: g.nom for g in classe.groupes}
    _entete(ws, ["N°", "Titre", "Date", "Heure", "Durée (min)", "Groupe", "Places", "Affectés"])
    for k, r in enumerate(sessions_actives(classe), 2):
        date, heure = _quand(r)
        vals = [seance_numero(r), r.description, date, heure, r.duree_min, groupes.get(r.groupe_id, "Tous"),
                r.places if r.places is not None else "sans limite", occupees(db, r) if db else None]
        for i, v in enumerate(vals, 1):
            c = ws.cell(row=k, column=i, value=v)
            c.border = BORD
    _largeurs(ws, [6, 34, 12, 8, 12, 12, 12, 10])
    ws.freeze_panes = "A2"
    _police(ws)
    return ws


def modele(classe) -> bytes:
    wb = Workbook()
    aide = wb.active
    aide.title = "Mode d'emploi"
    lignes = [
        (f"Import des apprenants · {classe.nom}", True),
        ("", False),
        ("1. Remplissez la feuille « Apprenants » : une ligne par apprenant (cellules orange clair).", False),
        ("2. E-mail est obligatoire ; Nom, Prénom, Organisation, Groupe et Sessions sont facultatifs.", False),
        ("3. Groupe : le nom d'un groupe de la classe (un groupe inconnu est créé à l'import).", False),
        ("4. Sessions : numéros de la feuille « Sessions », séparés par des virgules, avec des plages : 1, 3, 5-8.", False),
        ("    « toutes » : toutes les sessions. Vide : les sessions de son groupe (toutes s'il n'a pas de groupe).", False),
        ("5. Une session complète (voir Places) met les suivants en liste d'attente.", False),
        ("6. Dans Meet : classe > Apprenants > Importer, puis déposez ce fichier.", False),
        ("", False),
        ("Exemple de ligne (données fictives, à ne pas recopier) :", True),
    ]
    for k, (texte, gras) in enumerate(lignes, 1):
        aide.cell(row=k, column=1, value=texte).font = Font(name=POLICE, bold=gras, size=13 if k == 1 else 11)
    debut = len(lignes) + 1
    _entete(aide, COLONNES, debut)
    for i, v in enumerate(("Kouassi", "Awa", "awa.kouassi@exemple.ci", "Société Exemple", "A", "1, 3, 5-8"), 1):
        c = aide.cell(row=debut + 1, column=i, value=v)
        c.font = Font(name=POLICE, italic=True, color="666666")
        c.border = BORD
    _largeurs(aide, [18, 16, 30, 22, 10, 16])

    ws = wb.create_sheet("Apprenants")
    _entete(ws, COLONNES)
    for k in range(2, 202):
        for i in range(1, len(COLONNES) + 1):
            c = ws.cell(row=k, column=i)
            c.fill, c.border = SAISIE, BORD
    if classe.groupes:
        dv = DataValidation(type="list", formula1='"' + ",".join(g.nom for g in classe.groupes)[:250] + '"',
                            allow_blank=True, showErrorMessage=False)
        dv.add("E2:E1000")
        ws.add_data_validation(dv)
    _largeurs(ws, [18, 16, 30, 22, 10, 16])
    ws.freeze_panes = "A2"
    _feuille_sessions(wb, classe)
    wb.active = 1
    _police(aide)
    return _octets(wb)


def affectations(db, classe) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Affectations"
    sessions = sessions_actives(classe)
    groupes = {g.id: g.nom for g in classe.groupes}
    _entete(ws, ["Nom", "E-mail", "Organisation", "Groupe", "Accès"] + [f"S{seance_numero(r)}" for r in sessions]
            + ["Sessions"])
    vert, orange = PatternFill("solid", fgColor="E7F1DE"), PatternFill("solid", fgColor="FFE8D6")
    derniere = len(sessions) + 6
    for k, a in enumerate(classe.apprenants, 2):
        vals = [a.nom, a.email, a.organisation, groupes.get(a.groupe_id, ""), "Compte Meet" if a.user_id else "Lien personnel"]
        for i, v in enumerate(vals, 1):
            ws.cell(row=k, column=i, value=v).border = BORD
        for j, r in enumerate(sessions, 6):
            st = statut(a, r)
            c = ws.cell(row=k, column=j, value="✓" if st and st != ATTENTE else ("attente" if st else ""))
            c.alignment = Alignment(horizontal="center")
            c.border = BORD
            if st:
                c.fill = orange if st == ATTENTE else vert
        if sessions:
            de, a_ = get_column_letter(6), get_column_letter(5 + len(sessions))
            ws.cell(row=k, column=derniere, value=f'=COUNTIF({de}{k}:{a_}{k},"✓")').border = BORD
    total = len(classe.apprenants) + 2
    ws.cell(row=total, column=1, value="Affectés par session").font = Font(name=POLICE, bold=True)
    for j in range(6, 6 + len(sessions)):
        col = get_column_letter(j)
        c = ws.cell(row=total, column=j, value=f'=COUNTIF({col}2:{col}{total - 1},"✓")')
        c.font, c.alignment = Font(name=POLICE, bold=True), Alignment(horizontal="center")
    _largeurs(ws, [24, 30, 22, 10, 15] + [7] * len(sessions) + [10])
    ws.freeze_panes = "F2"
    _police(ws)
    _feuille_sessions(wb, classe, db)
    return _octets(wb)
