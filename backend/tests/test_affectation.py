"""Affectation des apprenants aux sessions, import Excel/CSV, file d'envoi des e-mails."""

import io
import json
from email import message_from_bytes, policy

from test_classes import new_classe
from test_meet import future, new_room


def boite(tmp):
    """Fichiers .eml déjà écrits (l'ordre des noms n'est pas chronologique dans une même seconde)."""
    d = tmp / "mails"
    return set(d.glob("*.eml")) if d.exists() else set()


def nouveaux(tmp, avant):
    return [message_from_bytes(p.read_bytes(), policy=policy.default) for p in sorted(boite(tmp) - avant)]

APPRENANTS = [{"email": f"a{i}@client.example", "nom": f"Apprenant {i}"} for i in range(1, 7)]
SEANCES = [{"debut": future(24 * k), "duree_min": 120, "titre": f"Module {k}"} for k in range(1, 5)]


def classe_groupes(f):
    """Classe de 6 apprenants, 4 sessions ; groupes A (a1-a3) et B (a4-a6) ; S1 et S2 pour A, S3 pour B, S4 tous."""
    c = new_classe(f, apprenants=APPRENANTS, seances=SEANCES)
    cid = c["id"]
    g = f.post(f"/api/classes/{cid}/groupes", json={"nom": "A"}).json()
    g = f.post(f"/api/classes/{cid}/groupes", json={"nom": "B", "libelle": "Après-midi"}).json()
    ga, gb = (x["id"] for x in g["groupes"])
    assert f.put(f"/api/classes/{cid}/affectations", json={"changements": []}).json()["affectation"] is True
    for x in g["apprenants"]:
        n = int(x["email"][1])
        r = f.patch(f"/api/classes/{cid}/apprenants/{x['id']}", json={"groupe_id": ga if n <= 3 else gb})
        assert r.status_code == 200, r.text
    s = [x["id"] for x in c["seances"]]
    for rid, gid in ((s[0], ga), (s[1], ga), (s[2], gb)):
        assert f.patch(f"/api/classes/{cid}/seances/{rid}", json={"groupe_id": gid}).status_code == 200
    return cid, s, ga, gb


def nb(grille, rid):
    return next(x for x in grille["sessions"] if x["id"] == rid)


def test_activer_garde_toutes_les_sessions(app_ctx):
    f = app_ctx["client"]("formateur")
    c = new_classe(f)
    g = f.get(f"/api/classes/{c['id']}/affectations").json()
    assert g["affectation"] is False and g["affectations"] == 4
    g = f.patch(f"/api/classes/{c['id']}", json={"affectation": True}).json()
    g = f.get(f"/api/classes/{c['id']}/affectations").json()
    assert g["affectation"] is True and g["affectations"] == 4 and g["a_prevenir"] == 0
    assert f.patch(f"/api/classes/{c['id']}", json={"affectation": False}).status_code == 400
    assert app_ctx["client"]("membre").get(f"/api/classes/{c['id']}/affectations").status_code == 404


def test_groupes_et_sessions(app_ctx):
    f = app_ctx["client"]("formateur")
    cid, s, _ga, gb = classe_groupes(f)
    g = f.get(f"/api/classes/{cid}/affectations").json()
    assert [nb(g, r)["affectes"] for r in s] == [3, 3, 3, 6]
    a1 = next(x for x in g["apprenants"] if x["email"] == "a1@client.example")
    assert sorted(int(k) for k in a1["sessions"]) == sorted([s[0], s[1], s[3]])
    # changer de groupe recalcule les sessions « groupe »
    g = f.patch(f"/api/classes/{cid}/apprenants/{a1['id']}", json={"groupe_id": gb}).json()
    a1 = next(x for x in g["apprenants"] if x["id"] == a1["id"])
    assert sorted(int(k) for k in a1["sessions"]) == sorted([s[2], s[3]])
    assert f.post(f"/api/classes/{cid}/groupes", json={"nom": "a"}).status_code == 409
    # supprimer un groupe : ses sessions s'ouvrent à tous
    g = f.delete(f"/api/classes/{cid}/groupes/{gb}").json()
    assert [nb(g, r)["affectes"] for r in s] == [2, 2, 6, 6]


def test_retrait_manuel_resiste_au_recalcul(app_ctx):
    f = app_ctx["client"]("formateur")
    cid, s, ga, _gb = classe_groupes(f)
    g = f.get(f"/api/classes/{cid}/affectations").json()
    a2 = next(x for x in g["apprenants"] if x["email"] == "a2@client.example")
    g = f.put(f"/api/classes/{cid}/affectations",
              json={"changements": [{"apprenant_id": a2["id"], "room_id": s[1], "affecte": False},
                                    {"apprenant_id": a2["id"], "room_id": s[2], "affecte": True}]}).json()
    a2 = next(x for x in g["apprenants"] if x["id"] == a2["id"])
    assert set(a2["sessions"]) == {str(s[0]), str(s[2]), str(s[3])}
    assert a2["sessions"][str(s[2])]["source"] == "manuel" and a2["a_prevenir"]
    # un nouveau groupe pour la session 2 puis retour à A : a2 n'y revient pas (retrait manuel)
    f.patch(f"/api/classes/{cid}/seances/{s[1]}", json={"groupe_tous": True})
    g = f.patch(f"/api/classes/{cid}/seances/{s[1]}", json={"groupe_id": ga}).json()
    g = f.get(f"/api/classes/{cid}/affectations").json()
    a2 = next(x for x in g["apprenants"] if x["id"] == a2["id"])
    assert str(s[1]) not in a2["sessions"] and nb(g, s[1])["affectes"] == 2


def test_places_et_liste_d_attente(app_ctx):
    f = app_ctx["client"]("formateur")
    cid, s, _ga, _gb = classe_groupes(f)
    g = f.get(f"/api/classes/{cid}/affectations").json()
    ids = {x["email"]: x["id"] for x in g["apprenants"]}
    # S4 (tous) réduite à 4 places : les 2 derniers affectés passent en attente
    g = f.patch(f"/api/classes/{cid}/seances/{s[3]}", json={"places": 4})
    g = f.get(f"/api/classes/{cid}/affectations").json()
    s4 = nb(g, s[3])
    assert s4["affectes"] == 4 and s4["attente"] == 2 and s4["complete"]
    attente = [x for x in g["apprenants"] if x["sessions"].get(str(s[3]), {}).get("statut") == "attente"]
    assert sorted(x["sessions"][str(s[3])]["rang"] for x in attente) == [1, 2]
    premier = next(x for x in attente if x["sessions"][str(s[3])]["rang"] == 1)
    # une place se libère : le premier de la liste d'attente la prend
    sort = next(x for x in g["apprenants"] if x["sessions"].get(str(s[3]), {}).get("statut") == "affecte")
    g = f.put(f"/api/classes/{cid}/affectations",
              json={"changements": [{"apprenant_id": sort["id"], "room_id": s[3], "affecte": False}]}).json()
    p = next(x for x in g["apprenants"] if x["id"] == premier["id"])
    assert p["sessions"][str(s[3])]["statut"] == "affecte" and nb(g, s[3])["attente"] == 1
    # affecter à une session complète : liste d'attente
    r = f.put(f"/api/classes/{cid}/affectations",
              json={"changements": [{"apprenant_id": sort["id"], "room_id": s[3], "affecte": True}]}).json()
    assert r["resultat"][0]["statut"] == "attente"
    # retirer un apprenant de la classe libère sa place
    g = f.delete(f"/api/classes/{cid}/apprenants/{ids['a1@client.example']}")
    g = f.get(f"/api/classes/{cid}/affectations").json()
    assert nb(g, s[3])["affectes"] == 4


def test_acces_limite_aux_sessions_affectees(app_ctx):
    f = app_ctx["client"]("formateur")
    c = new_classe(f, seances=SEANCES[:2])
    cid, s = c["id"], [x["id"] for x in c["seances"]]
    g = f.patch(f"/api/classes/{cid}", json={"affectation": True}).json()
    ext = next(a for a in g["apprenants"] if not a["compte"])
    membre = next(a for a in g["apprenants"] if a["compte"])
    f.put(f"/api/classes/{cid}/affectations",
          json={"changements": [{"apprenant_id": ext["id"], "room_id": s[1], "affecte": False},
                                {"apprenant_id": membre["id"], "room_id": s[0], "affecte": False}]})
    token = ext["lien"].rsplit("/", 1)[-1]
    anonyme = app_ctx["client"]()
    vue = anonyme.get(f"/api/acces-classe/{token}").json()
    assert [x["id"] for x in vue["seances"]] == [s[0]]
    f.post(f"/api/rooms/{s[1]}/start")
    assert anonyme.post(f"/api/acces-classe/{token}/seances/{s[1]}/rejoindre").status_code == 403
    m = app_ctx["client"]("membre")
    assert [x["id"] for x in m.get(f"/api/classes/{cid}").json()["seances"]] == [s[1]]
    assert m.post(f"/api/rooms/{s[1]}/join").status_code == 200
    f.post(f"/api/rooms/{s[0]}/start")
    assert m.post(f"/api/rooms/{s[0]}/join").status_code in (403, 404)
    # émargement : seulement les apprenants attendus
    e = f.get(f"/api/classes/{cid}/seances/{s[0]}/emargement").json()
    assert [x["email"] for x in e["lignes"]] == ["stagiaire@client.example"]


def test_prevenir_les_apprenants_par_la_file(app_ctx):
    f = app_ctx["client"]("formateur")
    cid, _s, _ga, _gb = classe_groupes(f)
    avant = boite(app_ctx["tmp"])
    r = f.post(f"/api/classes/{cid}/affectations/prevenir")
    assert r.status_code == 200, r.text
    total = r.json()["total"]
    assert total == 6
    lot = f.get(f"/api/envois/{r.json()['lot']}").json()
    assert lot["envoyes"] == 6 and lot["etat"] == "termine" and lot["pourcentage"] == 100
    recus = nouveaux(app_ctx["tmp"], avant)
    assert len(recus) == 6 and all(m["Subject"].startswith("Vos sessions") for m in recus)
    corps = next(m for m in recus if m["To"] == "a1@client.example").get_body(("plain",)).get_content()
    assert "Module 1" in corps and "Module 3" not in corps
    assert f.post(f"/api/classes/{cid}/affectations/prevenir").status_code == 400  # plus rien à prévenir
    assert app_ctx["client"]("formateur2").get(f"/api/envois/{lot['id']}").status_code == 404
    assert any(x["id"] == lot["id"] for x in f.get(f"/api/envois?classe_id={cid}").json())


def test_convocations_seulement_aux_affectes(app_ctx):
    f = app_ctx["client"]("formateur")
    cid, s, _ga, _gb = classe_groupes(f)
    avant = boite(app_ctx["tmp"])
    f.patch(f"/api/classes/{cid}/seances/{s[2]}", json={"debut": future(200)})
    m = nouveaux(app_ctx["tmp"], avant)
    assert sorted(x["To"] for x in m) == ["a4@client.example", "a5@client.example", "a6@client.example"]


# --- Import -----------------------------------------------------------------------------

def _xlsx(rows):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Apprenants"
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_import_excel_analyse_et_validation(app_ctx):
    f = app_ctx["client"]("formateur")
    c = new_classe(f, apprenants=[{"email": "a1@client.example", "nom": "Ancien"}], seances=SEANCES)
    cid = c["id"]
    f.patch(f"/api/classes/{cid}/seances/{c['seances'][3]['id']}", json={"places": 2})
    fichier = _xlsx([
        ["Liste des apprenants"],
        ["Prénom", "Nom", "Courriel", "Société", "Groupe", "Sessions"],
        ["Awa", "Kouassi", "awa@client.example", "Client SA", "A", "1, 3-4"],
        ["Yao", "Konan", "yao@client.example", "Client SA", "B", ""],
        ["", "Sans adresse", "", "", "", ""],
        ["Ali", "Mauvais", "ali@", "", "", ""],
        ["Awa", "Doublon", "AWA@client.example", "", "", ""],
        ["", "Ancien", "a1@client.example", "", "A", "toutes"],
        ["Bad", "Session", "bad@client.example", "", "", "9"],
        ["Mme", "Membre", "membre@opendevops-groupe.net", "", "", "4"],
    ])
    r = f.post(f"/api/classes/{cid}/import/analyse", files={"fichier": ("liste.xlsx", fichier)})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["correspondance"]["email"] == 2 and a["correspondance"]["prenom"] == 0
    st = {x["nom"]: x for x in a["lignes"]}
    assert st["Awa Kouassi"]["statut"] == "avertissement"  # groupe A créé à la validation
    assert st["Sans adresse"]["statut"] == "erreur" and st["Ali Mauvais"]["statut"] == "erreur"
    assert st["Awa Doublon"]["statut"] == "erreur" and "Doublon" in st["Awa Doublon"]["messages"][0]
    assert st["Ancien"]["deja_inscrit"] and st["Bad Session"]["statut"] == "erreur"
    assert st["Mme Membre"]["compte"] is True
    assert a["resume"]["a_importer"] == 4 and a["resume"]["nouveaux_groupes"] == ["A", "B"]
    # S4 (2 places) : a1, awa, puis yao (sans session de groupe : toutes) et membre → 2 en liste d'attente
    assert [x["nom"] for x in a["lignes"] if any("liste d'attente" in m for m in x["messages"])] == [
        "Yao Konan", "Mme Membre"]
    avant = boite(app_ctx["tmp"])
    v = f.post(f"/api/classes/{cid}/import/valider", json={"lignes": a["lignes"]}).json()
    assert v["nouveaux"] == 3 and v["mis_a_jour"] == 1 and v["ignores"] == 4 and len(v["lots"]) == 1
    g = v["grille"]
    assert [x["nom"] for x in g["groupes"]] == ["A", "B"]
    awa = next(x for x in g["apprenants"] if x["email"] == "awa@client.example")
    s = [x["id"] for x in g["sessions"]]
    assert set(awa["sessions"]) == {str(s[0]), str(s[2]), str(s[3])} and awa["organisation"] == "Client SA"
    a1 = next(x for x in g["apprenants"] if x["email"] == "a1@client.example")
    assert len(a1["sessions"]) == 4
    assert nb(g, s[3])["affectes"] == 2 and nb(g, s[3])["attente"] == 2
    envoyes = nouveaux(app_ctx["tmp"], avant)
    # inscription aux 3 nouveaux ; a1 suivait déjà toutes les sessions : rien n'a changé pour lui
    assert sorted(m["To"] for m in envoyes) == ["awa@client.example", "membre@opendevops-groupe.net",
                                                 "yao@client.example"]


def test_import_csv_et_correspondance(app_ctx):
    f = app_ctx["client"]("formateur")
    c = new_classe(f, apprenants=[], seances=SEANCES[:2])
    csv = "Participant;Adresse;Cohorte\nJean Dupont;jean@client.example;\nMarie Curie;marie@client.example;X\n"
    r = f.post(f"/api/classes/{c['id']}/import/analyse",
               files={"fichier": ("liste.csv", csv.encode("cp1252"))})
    assert r.status_code == 400  # « Adresse » seul n'est pas reconnu
    corr = {"nom_complet": 0, "email": 1, "groupe": 2}
    r = f.post(f"/api/classes/{c['id']}/import/analyse", files={"fichier": ("liste.csv", csv.encode("cp1252"))},
               data={"correspondance": json.dumps(corr), "creer_groupes": "false"})
    a = r.json()
    assert [x["nom"] for x in a["lignes"]] == ["Jean Dupont", "Marie Curie"]
    assert a["lignes"][1]["statut"] == "erreur"  # groupe inconnu, sans création
    v = f.post(f"/api/classes/{c['id']}/import/valider",
               json={"lignes": a["lignes"], "creer_groupes": False, "prevenir": False}).json()
    assert v["nouveaux"] == 1 and v["lots"] == []
    assert f.post(f"/api/classes/{c['id']}/import/analyse",
                  files={"fichier": ("liste.pdf", b"%PDF-1.4")}).status_code == 400


def test_modele_et_export_excel(app_ctx):
    from openpyxl import load_workbook
    f = app_ctx["client"]("formateur")
    cid, _s, _ga, _gb = classe_groupes(f)
    r = f.get(f"/api/classes/{cid}/import/modele.xlsx")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Mode d'emploi", "Apprenants", "Sessions"]
    assert [c.value for c in wb["Apprenants"][1]] == ["Nom", "Prénom", "E-mail", "Organisation", "Groupe", "Sessions"]
    assert wb["Sessions"].max_row == 5
    r = f.get(f"/api/classes/{cid}/affectations.xlsx")
    ws = load_workbook(io.BytesIO(r.content))["Affectations"]
    assert ws.cell(row=1, column=6).value == "S1" and ws.max_row == 8
    # le modèle se réimporte tel quel (feuille vide : erreur claire)
    r = f.post(f"/api/classes/{cid}/import/analyse",
               files={"fichier": ("modele.xlsx", f.get(f"/api/classes/{cid}/import/modele.xlsx").content)})
    assert r.status_code == 200 and r.json()["lignes"] == []


# --- File d'envoi ---------------------------------------------------------------------

def test_salle_de_reunion_par_la_file_pause_annulation_relance(app_ctx, monkeypatch):
    from app import mailer, mailqueue
    orga = app_ctx["client"]("orga")
    monkeypatch.setattr(mailqueue, "INLINE", False)
    mailqueue.reinitialiser()
    room = new_room(orga)  # 2 invités : le lot est en file, pas encore envoyé (file en mémoire)
    b = mailqueue.backend()
    assert b.attendre(10)
    lots = orga.get(f"/api/envois?room_id={room['id']}").json()
    assert lots and lots[0]["envoyes"] == 2 and lots[0]["etat"] == "termine"
    # pause puis annulation d'un lot : rien ne part
    b.suspendre()  # on retient la file le temps de mettre en pause
    r = orga.post(f"/api/rooms/{room['id']}/notify").json()
    assert orga.post(f"/api/envois/{r['lot']}/pause").json()["etat"] == "pause"
    b.relancer()
    assert b.attendre(5)
    lot = orga.get(f"/api/envois/{r['lot']}").json()
    assert lot["etat"] == "pause" and lot["envoyes"] == 0
    lot = orga.post(f"/api/envois/{r['lot']}/annuler").json()
    assert lot["etat"] == "annule" and lot["annules"] == 2
    # échecs : 3 essais puis « échec », relance
    monkeypatch.setattr(mailqueue, "INLINE", True)
    monkeypatch.setattr(mailer, "_send", lambda *a, **k: (_ for _ in ()).throw(OSError("421 occupé")))
    cfg = __import__("app.config", fromlist=["get_settings"]).get_settings().file_envoi
    monkeypatch.setattr(cfg, "essais", 1)
    r = orga.post(f"/api/rooms/{room['id']}/notify").json()
    lot = orga.get(f"/api/envois/{r['lot']}").json()
    assert lot["echecs"] == 2 and lot["etat"] == "termine" and "421" in lot["messages"][0]["erreur"]
    monkeypatch.undo()
    monkeypatch.setattr(mailqueue, "INLINE", True)
    lot = orga.post(f"/api/envois/{r['lot']}/relancer").json()
    lot = orga.get(f"/api/envois/{r['lot']}").json()
    assert lot["envoyes"] == 2 and lot["echecs"] == 0
    assert app_ctx["client"]("orga2").post(f"/api/envois/{r['lot']}/pause").status_code == 404


def test_file_redis_priorites_reessais_idempotence(app_ctx, monkeypatch):
    import fakeredis

    from app import mailer, mailqueue
    from app.db import EnvoiLot, SessionLocal
    from app.email_templates import Email
    from app.mailqueue import Courrier, FileRedis
    r = fakeredis.FakeRedis(decode_responses=True)
    file = FileRedis("redis://fake", client=r)
    monkeypatch.setattr(mailqueue, "_backend", file)
    envoyes = []
    monkeypatch.setattr(mailer, "_send", lambda to, sujet, *a, **k: envoyes.append(sujet))
    db = SessionLocal()
    normal = mailqueue.envoyer_lot(db, "normal", [Courrier(f"n{i}@x.example", "", Email("N", "", "", "", "")) for i in range(3)])
    db.commit()
    urgent = mailqueue.envoyer_lot(db, "urgent", [Courrier("u@x.example", "", Email("U", "", "", "", ""))],
                                   priorite=mailqueue.URGENT)
    db.commit()
    assert r.xlen(mailqueue.FLUX[mailqueue.NORMAL]) == 3 and r.xlen(mailqueue.FLUX[mailqueue.URGENT]) == 1
    file.tour(bloquer_ms=10)
    assert envoyes[0] == "U"  # l'urgent passe devant
    while file.tour(bloquer_ms=10):
        pass
    assert envoyes == ["U", "N", "N", "N"]
    # copie en double dans la file : pas de second envoi
    file.publier([normal.messages[0].id], mailqueue.NORMAL)
    file.tour(bloquer_ms=10)
    assert len(envoyes) == 4
    # échec : réessai différé dans l'ensemble trié, puis envoi quand il arrive à échéance
    monkeypatch.setattr(mailer, "_send", lambda *a, **k: (_ for _ in ()).throw(OSError("panne")))
    lot = mailqueue.envoyer_lot(db, "reessai", [Courrier("r@x.example", "", Email("R", "", "", "", ""))])
    db.commit()
    file.tour(bloquer_ms=10)
    assert r.zcard(mailqueue.RETARD) == 1
    monkeypatch.setattr(mailer, "_send", lambda to, sujet, *a, **k: envoyes.append(sujet))
    membre = r.zrange(mailqueue.RETARD, 0, 0)[0]
    r.zadd(mailqueue.RETARD, {membre: 0})  # échéance atteinte
    db2 = SessionLocal()
    m = db2.get(EnvoiLot, lot.id).messages[0]
    m.prochain_essai = None
    db2.commit()
    file.tour(bloquer_ms=10)
    assert envoyes[-1] == "R"
    assert SessionLocal().get(EnvoiLot, lot.id).etat == "termine" and urgent.id
    db.close()
    db2.close()


# --- E-mails choisis : immédiats ou programmés ---------------------------------------------------

def test_envoyer_a_des_apprenants_maintenant_ou_plus_tard(app_ctx):
    from datetime import datetime, timedelta, timezone

    from app import mailqueue
    from app.db import EnvoiLot, SessionLocal
    f = app_ctx["client"]("formateur")
    c = new_classe(f, apprenants=APPRENANTS[:3], seances=SEANCES[:2])
    cid = c["id"]
    ids = [a["id"] for a in c["apprenants"]]
    # maintenant : 2 apprenants, e-mail d'inscription
    avant = boite(app_ctx["tmp"])
    r = f.post(f"/api/classes/{cid}/apprenants/envoyer", json={"apprenant_ids": ids[:2], "modele": "inscription"})
    assert r.status_code == 200 and r.json()["total"] == 2 and r.json()["planifie_le"] is None
    assert sorted(m["To"] for m in nouveaux(app_ctx["tmp"], avant)) == ["a1@client.example", "a2@client.example"]
    # programmé : rien ne part avant l'heure
    quand = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    avant = boite(app_ctx["tmp"])
    r = f.post(f"/api/classes/{cid}/apprenants/envoyer", json={"apprenant_ids": ids, "modele": "sessions", "quand": quand})
    lot = r.json()["lot"]
    assert f.get(f"/api/envois/{lot}").json()["etat"] == "planifie" and not nouveaux(app_ctx["tmp"], avant)
    assert any(x["id"] == lot for x in f.get(f"/api/envois?classe_id={cid}&actifs=true").json())
    assert mailqueue.lancer_planifies() == 0
    # une session ajoutée entre-temps figure dans l'e-mail (contenu recalculé au départ),
    # un apprenant retiré entre-temps ne reçoit rien
    f.post(f"/api/classes/{cid}/seances", json=[{"debut": future(300), "duree_min": 60, "titre": "Module ajouté"}])
    f.delete(f"/api/classes/{cid}/apprenants/{ids[2]}")
    db = SessionLocal()
    db.get(EnvoiLot, lot).planifie_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
    db.commit()
    db.close()
    assert mailqueue.lancer_planifies() == 2
    recus = nouveaux(app_ctx["tmp"], avant)
    assert sorted(m["To"] for m in recus) == ["a1@client.example", "a2@client.example"]
    assert "Module ajouté" in recus[0].get_body(("plain",)).get_content()
    e = f.get(f"/api/envois/{lot}").json()
    assert e["etat"] == "termine" and e["envoyes"] == 2 and e["annules"] == 1
    # programmer puis annuler, ou faire partir tout de suite
    r = f.post(f"/api/classes/{cid}/apprenants/envoyer", json={"apprenant_ids": ids[:1], "quand": quand}).json()
    assert f.post(f"/api/envois/{r['lot']}/annuler").json()["etat"] == "annule"
    r = f.post(f"/api/classes/{cid}/apprenants/envoyer", json={"apprenant_ids": ids[:1], "quand": quand}).json()
    assert f.post(f"/api/envois/{r['lot']}/lancer").json()["envoyes"] == 1
    # refus : date passée, trop lointaine, modèle inconnu, apprenant d'une autre classe
    passe = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    loin = (datetime.now(timezone.utc) + timedelta(days=400)).isoformat()
    assert f.post(f"/api/classes/{cid}/apprenants/envoyer", json={"apprenant_ids": ids[:1], "quand": passe}).status_code == 400
    assert f.post(f"/api/classes/{cid}/apprenants/envoyer", json={"apprenant_ids": ids[:1], "quand": loin}).status_code == 400
    assert f.post(f"/api/classes/{cid}/apprenants/envoyer", json={"apprenant_ids": ids[:1], "modele": "x"}).status_code == 400
    assert f.post(f"/api/classes/{cid}/apprenants/envoyer", json={"apprenant_ids": [9999]}).status_code == 404
    assert app_ctx["client"]("formateur2").post(f"/api/classes/{cid}/apprenants/envoyer",
                                                 json={"apprenant_ids": ids[:1]}).status_code == 404


def test_rapport_d_envoi_de_la_classe(app_ctx, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app import mailer
    f = app_ctx["client"]("formateur")
    c = new_classe(f, apprenants=APPRENANTS[:3], seances=SEANCES[:2])  # 3 inscriptions envoyées
    cid, ids = c["id"], [a["id"] for a in c["apprenants"]]
    quand = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    f.post(f"/api/classes/{cid}/apprenants/envoyer", json={"apprenant_ids": ids[:1], "quand": quand})
    vrai = mailer._send
    monkeypatch.setattr(mailer, "_send", lambda to, *a, **k: vrai(to, *a, **k) if to != "a2@client.example"
                        else (_ for _ in ()).throw(OSError("550 boîte inconnue")))
    cfg = __import__("app.config", fromlist=["get_settings"]).get_settings().file_envoi
    monkeypatch.setattr(cfg, "essais", 1)
    f.post(f"/api/classes/{cid}/apprenants/envoyer", json={"apprenant_ids": ids[1:], "modele": "sessions"})
    f.post(f"/api/classes/{cid}/apprenants", json=[{"email": "jamais@client.example"}])  # inscription envoyée
    r = f.get(f"/api/classes/{cid}/rapport-envois").json()
    res = r["resume"]
    assert res["lots"] == 4 and res["programmes"] == 1 and res["echecs"] == 1 and res["envoyes"] == 5
    par = {a["email"]: a for a in r["apprenants"]}
    assert par["a1@client.example"]["programme_le"] and par["a1@client.example"]["recus"] == 1
    assert par["a2@client.example"]["etat"] == "echec" and "550" in par["a2@client.example"]["derniere_erreur"]
    assert par["a3@client.example"]["recus"] == 2 and par["a3@client.example"]["dernier_sujet"].startswith("Vos sessions")
    csv = f.get(f"/api/classes/{cid}/rapport-envois.csv")
    lignes = csv.text.lstrip("\ufeff").strip().splitlines()
    assert len(lignes) == 1 + 7 and "Programmé" in csv.text and "550 boîte inconnue" in csv.text
    assert app_ctx["client"]("formateur2").get(f"/api/classes/{cid}/rapport-envois").status_code == 404
