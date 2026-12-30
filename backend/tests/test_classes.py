"""Classes virtuelles et arrière-plans de caméra."""

from datetime import timedelta

from test_meet import _egress_ended, _signed, future, grants, mails

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def new_classe(c, **kw):
    body = {"nom": "Kubernetes — administration", "description": "Promotion de mars",
            "apprenants": [{"email": "membre@opendevops-groupe.net"}, {"email": "stagiaire@client.example", "nom": "Dia Stagiaire"}],
            "seances": [{"debut": future(2), "duree_min": 180, "titre": "Introduction"},
                        {"debut": future(50), "duree_min": 180, "titre": "Stockage"}]}
    body.update(kw)
    r = c.post("/api/classes", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def externe(classe):
    return next(a for a in classe["apprenants"] if not a["compte"])


# --- Droits ---------------------------------------------------------------------------

def test_seuls_organisateurs_formateurs_et_admins_creent_une_classe(app_ctx):
    assert app_ctx["client"]("membre").post("/api/classes", json={"nom": "Essai"}).status_code == 403
    assert app_ctx["client"]("orga").post("/api/classes", json={"nom": "Essai orga"}).status_code == 201
    assert app_ctx["client"]("admin").post("/api/classes", json={"nom": "Essai admin"}).status_code == 201
    c = new_classe(app_ctx["client"]("formateur"))
    assert c["role"] == "formateur" and c["indicateurs"]["comptes"] == 1 and c["indicateurs"]["externes"] == 1
    assert [s["numero"] for s in c["seances"]] == [1, 2]


def test_visibilite_des_classes(app_ctx):
    f = app_ctx["client"]("formateur")
    c = new_classe(f)
    assert [x["id"] for x in f.get("/api/classes").json()["classes"]] == [c["id"]]
    membre = app_ctx["client"]("membre")
    vue = membre.get(f"/api/classes/{c['id']}").json()
    assert vue["role"] == "apprenant" and "apprenants" not in vue
    assert membre.get("/api/classes").json()["peut_creer"] is False
    assert app_ctx["client"]("autre").get(f"/api/classes/{c['id']}").status_code == 404
    assert app_ctx["client"]("formateur2").get(f"/api/classes/{c['id']}").status_code == 404
    assert app_ctx["client"]("admin").get(f"/api/classes/{c['id']}").json()["role"] == "formateur"
    # les sessions ne sont pas dans « Mes salons »
    assert f.get("/api/rooms").json() == [] and membre.get("/api/rooms").json() == []
    assert app_ctx["client"]("admin").get("/api/admin/rooms").json() == []


def test_co_formateur(app_ctx):
    f = app_ctx["client"]("formateur")
    c = new_classe(f, formateurs=[app_ctx["ids"]["formateur2"]])
    f2 = app_ctx["client"]("formateur2")
    assert f2.get(f"/api/classes/{c['id']}").json()["role"] == "formateur"
    seance = c["seances"][0]["id"]
    tok = f2.post(f"/api/rooms/{seance}/start").json()["token"]
    assert grants(tok)["roomAdmin"] is True
    assert f.post("/api/classes", json={"nom": "Autre classe", "formateurs": [app_ctx["ids"]["membre"]]}).status_code == 400


# --- Lien personnel et mode cours ---------------------------------------------------------

def test_apprenant_entre_par_son_lien_avec_le_code(app_ctx):
    f = app_ctx["client"]("formateur")
    c = new_classe(f)
    ext = externe(c)
    token = ext["lien"].rsplit("/c/", 1)[1]
    anon = app_ctx["client"]()
    vue = anon.get(f"/api/acces-classe/{token}").json()
    assert vue["externe"] and vue["moi"]["nom"] == "Dia Stagiaire" and vue["prochaine"]["numero"] == 1
    seance = c["seances"][0]["id"]
    assert anon.post(f"/api/acces-classe/{token}/seances/{seance}/rejoindre").status_code == 409  # pas démarrée
    tok_f = f.post(f"/api/rooms/{seance}/start").json()["token"]
    assert grants(tok_f)["canPublish"] is True
    code = f.get(f"/api/classes/{c['id']}").json()["seances"][0]["code_acces"]
    assert anon.post(f"/api/acces-classe/{token}/seances/{seance}/rejoindre", json={"code": "000000x"}).status_code == 403
    r = anon.post(f"/api/acces-classe/{token}/seances/{seance}/rejoindre", json={"code": code}).json()
    assert r["statut"] == "admis"
    g = grants(r["token"])
    assert g["canPublish"] is False and g["canPublishData"] is True and g["canUpdateOwnMetadata"] is True
    assert r["salon"]["mode_cours"] is True
    import jwt
    assert jwt.decode(r["token"], options={"verify_signature": False})["sub"] == f"a{ext['id']}"
    # le lien personnel est envoyé à tous les apprenants, avec ou sans compte Meet
    assert all(x["lien"] and "/c/" in x["lien"] for x in f.get(f"/api/classes/{c['id']}").json()["apprenants"])
    # apprenant avec compte : entre aussi sans pouvoir publier
    tok_m = app_ctx["client"]("membre").post(f"/api/rooms/{seance}/join").json()["token"]
    assert grants(tok_m)["canPublish"] is False
    # retrait de l'apprenant : le lien ne fonctionne plus
    f.delete(f"/api/classes/{c['id']}/apprenants/{ext['id']}")
    assert anon.get(f"/api/acces-classe/{token}").status_code == 404
    assert anon.get("/api/acces-classe/faux-lien").status_code == 404


def test_donner_et_reprendre_la_parole(app_ctx):
    f = app_ctx["client"]("formateur")
    c = new_classe(f)
    seance = c["seances"][0]["id"]
    f.post(f"/api/rooms/{seance}/start")
    assert f.post(f"/api/rooms/{seance}/participants/a2/donner-parole").status_code == 200
    assert f.post(f"/api/rooms/{seance}/participants/a2/donner-micro").status_code == 200
    assert f.post(f"/api/rooms/{seance}/participants/a2/reprendre-parole").status_code == 200
    assert app_ctx["fake"].muted == ["publier:a2:camera,microphone:micro-camera", "publier:a2:microphone:micro",
                                     "publier:a2:-:"]
    assert app_ctx["client"]("membre").post(f"/api/rooms/{seance}/participants/a2/donner-parole").status_code == 404
    assert f.post(f"/api/rooms/{seance}/mode-cours", json={"actif": False}).json() == {"mode_cours": False}
    tok = app_ctx["client"]("membre").post(f"/api/rooms/{seance}/join").json()["token"]
    assert grants(tok)["canPublish"] is True


def test_rejoindre_et_demarrage_par_e_mail(app_ctx):
    f = app_ctx["client"]("formateur")
    c = new_classe(f)
    sujets = [m["Subject"] for m in mails(app_ctx["tmp"])]
    assert sujets.count("Inscription : Kubernetes — administration") == 2
    corps = [m.get_body(("plain",)).get_content() for m in mails(app_ctx["tmp"]) if m["To"] == "stagiaire@client.example"]
    assert "/c/" in corps[0] and "personnel" in corps[0] and "code" in corps[0]
    membre = [m.get_body(("plain",)).get_content() for m in mails(app_ctx["tmp"]) if m["To"] == "membre@opendevops-groupe.net"]
    assert "/c/" in membre[0]  # même avec un compte Meet : lien personnel, sans connexion
    f.post(f"/api/rooms/{c['seances'][0]['id']}/start")
    assert sum(1 for m in mails(app_ctx["tmp"]) if m["Subject"].startswith("La session a commencé")) == 2
    assert app_ctx["client"]("membre").post(f"/api/rooms/{c['seances'][0]['id']}/start").status_code == 403


# --- Émargement --------------------------------------------------------------------------

def test_emargement_present_partiel_absent_et_correction(app_ctx):
    from app.db import Attendance, Meeting, SessionLocal, utcnow
    f = app_ctx["client"]("formateur")
    c = new_classe(f, apprenants=[{"email": "membre@opendevops-groupe.net"}, {"email": "stagiaire@client.example", "nom": "Dia"},
                                  {"email": "absent@client.example", "nom": "Absent"}])
    seance = c["seances"][0]["id"]
    f.post(f"/api/rooms/{seance}/start")
    ext = next(a for a in c["apprenants"] if a["email"] == "stagiaire@client.example")
    db = SessionLocal()
    from app.db import Room
    m = db.query(Meeting).join(Room, Room.id == Meeting.room_id).filter(Room.ref == seance).one()
    t0 = utcnow() - timedelta(minutes=100)
    m.debut = t0
    m.fin = t0 + timedelta(minutes=100)
    # membre : 80 min en deux connexions dont une qui chevauche ; externe : 30 min
    db.add_all([Attendance(meeting_id=m.id, identity=f"u{app_ctx['ids']['membre']}", nom="M", arrivee=t0, depart=t0 + timedelta(minutes=50)),
                Attendance(meeting_id=m.id, identity=f"u{app_ctx['ids']['membre']}", nom="M", arrivee=t0 + timedelta(minutes=40), depart=t0 + timedelta(minutes=80)),
                Attendance(meeting_id=m.id, identity=f"a{ext['id']}", nom="Dia", arrivee=t0, depart=t0 + timedelta(minutes=30))])
    db.commit()
    db.close()
    e = f.get(f"/api/classes/{c['id']}/seances/{seance}/emargement").json()
    par = {x["email"]: x for x in e["lignes"]}
    assert par["membre@opendevops-groupe.net"]["duree_min"] == 80 and par["membre@opendevops-groupe.net"]["statut"] == "present"
    assert par["stagiaire@client.example"]["statut"] == "partiel"
    assert par["absent@client.example"]["statut"] == "absent"
    assert (e["present"], e["partiel"], e["absent"]) == (1, 1, 1)
    e = f.put(f"/api/classes/{c['id']}/seances/{seance}/emargement/{ext['id']}", json={"statut": "present"}).json()
    assert next(x for x in e["lignes"] if x["apprenant_id"] == ext["id"])["corrige"] is True and e["present"] == 2
    csv = f.get(f"/api/classes/{c['id']}/seances/{seance}/emargement.csv")
    assert csv.status_code == 200 and "Présent" in csv.text and "Externe" in csv.text
    assert app_ctx["client"]("membre").get(f"/api/classes/{c['id']}/seances/{seance}/emargement").status_code == 404
    fiche = f.get(f"/api/classes/{c['id']}").json()
    assert fiche["indicateurs"]["terminees"] == 1 and fiche["indicateurs"]["assiduite"] == 67
    moi = app_ctx["client"]("membre").get(f"/api/classes/{c['id']}").json()
    assert moi["assiduite"]["suivies"] == 1 and moi["seances"][0]["ma_presence"] == "present"


def test_presence_en_direct(app_ctx, monkeypatch):
    f = app_ctx["client"]("formateur")
    c = new_classe(f)
    seance = c["seances"][0]["id"]
    f.post(f"/api/rooms/{seance}/start")
    ext = externe(c)

    async def participants(room):
        return [{"identity": f"a{ext['id']}", "metadata": "participant"}]
    monkeypatch.setattr(app_ctx["fake"], "list_participants", participants)
    p = f.get(f"/api/classes/{c['id']}/seances/{seance}/presence-direct").json()
    assert p["connectes"] == 1 and p["total"] == 2


# --- Supports et rediffusions ----------------------------------------------------------------

def test_supports_visibles_par_les_apprenants(app_ctx):
    f = app_ctx["client"]("formateur")
    c = new_classe(f)
    r = f.post(f"/api/classes/{c['id']}/supports", files={"fichier": ("01-intro.pdf", b"%PDF-1.4 test", "application/pdf")},
               data={"seance_id": str(c["seances"][0]["id"])})
    assert r.status_code == 201, r.text
    sup = r.json()
    assert app_ctx["client"]("membre").get(sup["lien"]).content == b"%PDF-1.4 test"
    assert app_ctx["client"]("autre").get(sup["lien"]).status_code == 404
    token = externe(c)["lien"].rsplit("/c/", 1)[1]
    vue = app_ctx["client"]().get(f"/api/acces-classe/{token}").json()
    assert app_ctx["client"]().get(vue["supports"][0]["lien"]).content == b"%PDF-1.4 test"
    assert app_ctx["client"]("membre").post(f"/api/classes/{c['id']}/supports",
                                            files={"fichier": ("x.txt", b"x", "text/plain")}).status_code == 404


def test_rediffusion_telechargeable_par_les_apprenants_7_jours(app_ctx):
    from app.db import Recording, SessionLocal, utcnow
    f, anon = app_ctx["client"]("formateur"), app_ctx["client"]()
    c = new_classe(f)
    seance = c["seances"][0]["id"]
    f.post(f"/api/rooms/{seance}/start")  # enregistrement automatique (réglage de la classe)
    assert app_ctx["fake"].recording, "la session doit être enregistrée automatiquement"
    f.post(f"/api/rooms/{seance}/end")
    (app_ctx["tmp"] / "recordings" / "seance.mp4").write_bytes(b"video-test!")
    _egress_ended(anon, "EG_1", "seance.mp4")
    membre = app_ctx["client"]("membre")
    s0 = membre.get(f"/api/classes/{c['id']}").json()["seances"][0]
    assert s0["rediffusion"]["etat"] == "disponible" and s0["rediffusion"]["jours_restants"] == 7
    assert membre.get(s0["rediffusion"]["lien"]).content == b"video-test!"
    assert app_ctx["client"]("autre").get(s0["rediffusion"]["lien"]).status_code == 404
    token = externe(c)["lien"].rsplit("/c/", 1)[1]
    lien_ext = anon.get(f"/api/acces-classe/{token}").json()["seances"][0]["rediffusion"]["lien"]
    assert anon.get(lien_ext).content == b"video-test!"
    db = SessionLocal()
    db.query(Recording).one().expire_at = utcnow() - timedelta(minutes=1)
    db.commit()
    db.close()
    assert anon.get(lien_ext).status_code == 410
    assert membre.get(f"/api/classes/{c['id']}").json()["seances"][0]["rediffusion"]["etat"] == "expiree"


def test_archiver_une_classe_annule_les_seances(app_ctx):
    f = app_ctx["client"]("formateur")
    c = new_classe(f)
    assert f.delete(f"/api/classes/{c['id']}").status_code == 200
    assert f.get("/api/classes").json()["classes"] == []
    assert any(m["Subject"].startswith("Session annulée") for m in mails(app_ctx["tmp"]))


def test_limite_de_participants_d_une_classe(app_ctx):
    admin = app_ctx["client"]("admin")
    admin.put("/api/admin/settings", json={"max_participants_par_salon": 3})
    f = app_ctx["client"]("formateur")
    r = f.post("/api/classes", json={"nom": "Trop grande", "apprenants": [{"email": f"a{i}@x.example"} for i in range(5)]})
    assert r.status_code == 400


# --- Arrière-plans -------------------------------------------------------------------------

def test_catalogue_des_arriere_plans(app_ctx):
    admin, anon, orga = app_ctx["client"]("admin"), app_ctx["client"](), app_ctx["client"]("orga")
    assert orga.post("/api/admin/arriere-plans", files={"fichier": ("fond.png", PNG, "image/png")}).status_code == 403
    assert admin.post("/api/admin/arriere-plans", files={"fichier": ("x.png", b"pas une image", "image/png")}).status_code == 400
    assert admin.post("/api/admin/arriere-plans", files={"fichier": ("x.gif", b"GIF89a", "image/gif")}).status_code == 400
    bg = admin.post("/api/admin/arriere-plans?nom=Charte%20sombre", files={"fichier": ("fond.png", PNG, "image/png")}).json()
    cat = anon.get("/api/arriere-plans").json()
    assert cat["reglages"] == {"flou": True, "catalogue": True, "image_perso": True, "flou_externes_defaut": False}
    assert cat["images"][0]["nom"] == "Charte sombre" and anon.get(cat["images"][0]["url"]).content == PNG
    room = orga.post("/api/rooms", json={"nom": "Point", "type": "permanent", "arriere_plan": f"image:{bg['id']}"}).json()
    assert room["arriere_plan"] == f"image:{bg['id']}"
    assert orga.post("/api/rooms", json={"nom": "Point", "type": "permanent", "arriere_plan": "image:999"}).status_code == 400
    assert admin.get("/api/admin/arriere-plans").json()[0]["utilisation"]["salons"] == 1
    admin.put("/api/admin/settings", json={"effets_catalogue": False, "flou_externes_defaut": True})
    cat = anon.get("/api/arriere-plans").json()
    assert cat["images"] == [] and cat["reglages"]["flou_externes_defaut"] is True
    assert admin.delete(f"/api/admin/arriere-plans/{bg['id']}").status_code == 200
    assert orga.get(f"/api/rooms/{room['id']}").json()["arriere_plan"] == ""
    assert anon.get(f"/api/arriere-plans/{bg['id']}/image").status_code == 404


def test_fond_par_defaut_d_une_classe_et_de_ses_seances(app_ctx):
    f = app_ctx["client"]("formateur")
    c = new_classe(f, arriere_plan="flou-leger")
    seance = c["seances"][0]["id"]
    r = f.post(f"/api/rooms/{seance}/start").json()
    assert r["salon"]["arriere_plan"] == "flou-leger" and r["salon"]["classe"]["numero"] == 1
    f.patch(f"/api/classes/{c['id']}", json={"arriere_plan": "flou-fort"})
    assert f.get(f"/api/rooms/{c['seances'][1]['id']}").json()["arriere_plan"] == "flou-fort"


def test_base_existante_recoit_les_nouvelles_colonnes(tmp_path):
    import sqlite3

    from app.db import init_db
    path = tmp_path / "ancienne.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE rooms (id INTEGER PRIMARY KEY, nom VARCHAR(160))")
    con.execute("INSERT INTO rooms (id, nom) VALUES (1, 'Ancien salon')")
    con.commit()
    con.close()
    init_db(f"sqlite:///{path}")
    con = sqlite3.connect(path)
    cols = {r[1] for r in con.execute("PRAGMA table_info(rooms)")}
    assert {"classe_id", "mode_cours", "arriere_plan"} <= cols
    assert con.execute("SELECT mode_cours, arriere_plan FROM rooms").fetchone() == (0, "")
    con.close()


def test_webhook_compte_la_presence_d_un_externe(app_ctx):
    f, anon = app_ctx["client"]("formateur"), app_ctx["client"]()
    c = new_classe(f)
    seance = c["seances"][0]["id"]
    f.post(f"/api/rooms/{seance}/start")
    lk_room = app_ctx["fake"].created[-1]
    ext = externe(c)
    for ev in ("participant_joined", "participant_left"):
        raw, tok = _signed({"event": ev, "room": {"name": lk_room}, "participant": {"identity": f"a{ext['id']}", "name": "Dia"}})
        assert anon.post("/api/livekit/webhook", content=raw, headers={"Authorization": tok}).status_code == 200
    e = f.get(f"/api/classes/{c['id']}/seances/{seance}/emargement").json()
    assert next(x for x in e["lignes"] if x["apprenant_id"] == ext["id"])["statut"] in ("partiel", "present")


def test_organisateur_voit_ses_classes_et_ses_salles(app_ctx):
    """Un organisateur crée et anime ses classes virtuelles, et garde ses salles de réunions ; il ne voit pas celles
    des autres organisateurs."""
    o = app_ctx["client"]("orga")
    salle = o.post("/api/rooms", json={"nom": "Point hebdo", "type": "permanent"})
    assert salle.status_code in (200, 201)
    c = new_classe(o)
    assert c["role"] == "formateur"
    vue = o.get("/api/classes").json()
    assert vue["peut_creer"] is True and [x["id"] for x in vue["classes"]] == [c["id"]]
    assert [r["nom"] for r in o.get("/api/rooms").json()] == ["Point hebdo"]       # sessions de classe à part
    tok = o.post(f"/api/rooms/{c['seances'][0]['id']}/start").json()["token"]
    assert grants(tok)["roomAdmin"] is True
    o2 = app_ctx["client"]("orga2")
    assert o2.get("/api/classes").json()["classes"] == [] and o2.get("/api/rooms").json() == []
    assert o2.get(f"/api/classes/{c['id']}").status_code == 404
    # un organisateur peut être co-formateur
    c2 = new_classe(app_ctx["client"]("formateur"), formateurs=[app_ctx["ids"]["orga2"]])
    assert [x["id"] for x in o2.get("/api/classes").json()["classes"]] == [c2["id"]]


def test_suppression_definitive_d_une_classe(app_ctx):
    """Créateur ou administrateur : la classe et tout ce qui s'y rattache sont effacés, fichiers compris ; les
    apprenants des sessions à venir sont prévenus ; les co-formateurs ne peuvent qu'archiver."""
    from app.db import (Classe, ClasseApprenant, ClasseSupport, Meeting, Recording, Room, SessionLocal)
    f, anon = app_ctx["client"]("formateur"), app_ctx["client"]()
    c = new_classe(f, formateurs=[app_ctx["ids"]["formateur2"]])
    garde = new_classe(f, nom="Classe conservée")
    seance = c["seances"][0]["id"]
    assert f.post(f"/api/classes/{c['id']}/supports", files={"fichier": ("cours.pdf", b"%PDF-1.4", "application/pdf")},
                  data={"seance_id": str(seance)}).status_code == 201
    f.post(f"/api/rooms/{seance}/start")
    # session en cours : refus
    assert f.delete(f"/api/classes/{c['id']}/definitivement").status_code == 409
    f.post(f"/api/rooms/{seance}/end")
    video = app_ctx["tmp"] / "recordings" / "seance-a-effacer.mp4"
    video.write_bytes(b"video")
    _egress_ended(anon, "EG_1", "seance-a-effacer.mp4")
    supports = list((app_ctx["tmp"] / "supports").iterdir())
    assert supports and video.exists()
    vue = f.get(f"/api/classes/{c['id']}").json()
    assert vue["peut_supprimer"] is True
    f2 = app_ctx["client"]("formateur2")
    assert f2.get(f"/api/classes/{c['id']}").json()["peut_supprimer"] is False
    assert f2.delete(f"/api/classes/{c['id']}/definitivement").status_code == 403
    assert app_ctx["client"]("membre").delete(f"/api/classes/{c['id']}/definitivement").status_code == 404
    token = externe(c)["lien"].rsplit("/c/", 1)[1]
    annulations = lambda: [m["To"] for m in mails(app_ctx["tmp"]) if m["Subject"].startswith("Session annulée")]  # noqa: E731
    avant = annulations()

    assert f.delete(f"/api/classes/{c['id']}/definitivement").json() == {"ok": True}
    # session 2 à venir : annulation annoncée aux 2 apprenants
    assert avant == [] and sorted(annulations()) == ["membre@opendevops-groupe.net", "stagiaire@client.example"]
    assert f.get(f"/api/classes/{c['id']}").status_code == 404
    assert anon.get(f"/api/acces-classe/{token}").status_code == 404
    assert not video.exists() and not any(p.exists() for p in supports)
    db = SessionLocal()
    try:
        assert db.query(Classe).filter_by(ref=c["id"]).first() is None
        assert db.query(Room).filter(Room.classe_id == c["id"]).count() == 0
        assert db.query(ClasseApprenant).filter(ClasseApprenant.classe_id == c["id"]).count() == 0
        assert db.query(ClasseSupport).count() == 0 and db.query(Recording).count() == 0
        assert db.query(Meeting).count() == 0
        assert db.query(Classe).filter_by(ref=garde["id"]).first() is not None          # l'autre classe est intacte
    finally:
        db.close()
    # administrateur : supprime la classe d'un autre
    assert app_ctx["client"]("admin").delete(f"/api/classes/{garde['id']}/definitivement").status_code == 200
    assert f.get("/api/classes").json()["classes"] == []


def test_suppression_d_un_compte(app_ctx):
    """Administrateur uniquement ; ses salles et classes passent à l'administrateur ; ses inscriptions restent
    valables par e-mail ; jamais son propre compte ni le dernier administrateur."""
    from app.db import Classe, ClasseApprenant, ClasseFormateur, Room, SessionLocal, User
    ids, adm = app_ctx["ids"], app_ctx["client"]("admin")
    o = app_ctx["client"]("orga")
    salle = o.post("/api/rooms", json={"nom": "Point du lundi", "type": "permanent",
                                       "invites": [{"email": "membre@opendevops-groupe.net"}]}).json()
    classe = new_classe(o, formateurs=[ids["formateur2"]])
    c_f = new_classe(app_ctx["client"]("formateur"), formateurs=[ids["orga"]])        # orga co-formateur
    # le membre (compte) est apprenant de la classe de l'organisateur
    assert app_ctx["client"]("membre").get(f"/api/classes/{classe['id']}").json()["role"] == "apprenant"

    assert app_ctx["client"]("orga2").delete(f"/api/admin/users/{ids['orga']}").status_code == 403
    assert adm.delete(f"/api/admin/users/{ids['admin']}").status_code == 400            # son propre compte
    r = adm.delete(f"/api/admin/users/{ids['orga']}")
    assert r.status_code == 200 and r.json() == {"ok": True, "salles_reprises": 1, "classes_reprises": 1}
    assert o.get("/api/rooms").status_code == 401                                        # session ouverte : refusée
    db = SessionLocal()
    try:
        assert db.get(User, ids["orga"]) is None
        assert db.query(Room).filter_by(ref=salle["id"]).one().owner_id == ids["admin"]
        assert db.query(ClasseFormateur).filter(ClasseFormateur.user_id == ids["orga"]).count() == 0
        assert db.query(ClasseApprenant).filter(ClasseApprenant.user_id == ids["orga"]).count() == 0
    finally:
        db.close()
    assert adm.get(f"/api/classes/{classe['id']}").json()["createur"]["id"] == ids["admin"]
    assert app_ctx["client"]("formateur").get(f"/api/classes/{c_f['id']}").status_code == 200
    # le membre supprimé à son tour reste inscrit par son adresse e-mail (lien personnel)
    assert adm.delete(f"/api/admin/users/{ids['membre']}").status_code == 200
    db = SessionLocal()
    try:
        a = db.query(ClasseApprenant).filter(ClasseApprenant.email == "membre@opendevops-groupe.net",
                                             ClasseApprenant.classe_id == db.query(Classe).filter_by(ref=classe["id"]).one().id).one()
        assert a.user_id is None and a.nom
        token = a.token
    finally:
        db.close()
    assert app_ctx["client"]().get(f"/api/acces-classe/{token}").status_code == 200
    # un autre administrateur (inactif) peut être supprimé ; la règle « dernier administrateur actif » est un filet :
    # celui qui supprime est lui-même administrateur actif et ne peut pas se supprimer
    db = SessionLocal()
    try:
        db.add(User(identifiant="admin2", nom="Second Admin", email="admin2@opendevops-groupe.net", role="admin"))
        db.commit()
        id2 = db.query(User).filter(User.identifiant == "admin2").one().id
        db.get(User, id2).actif = False
        db.commit()
    finally:
        db.close()
    assert adm.delete(f"/api/admin/users/{id2}").status_code == 200                      # inactif : possible


def test_reference_publique_de_la_classe(app_ctx):
    """L'adresse d'une classe porte une référence aléatoire, pas son numéro interne."""
    import re

    from app.db import Classe, SessionLocal
    f = app_ctx["client"]("formateur")
    c = new_classe(f)
    assert re.fullmatch(r"[a-z0-9]{22}", c["id"])
    autre = new_classe(app_ctx["client"]("formateur2"), nom="Autre classe")
    assert autre["id"] != c["id"]
    db = SessionLocal()
    numero = db.query(Classe).filter_by(ref=c["id"]).one().id
    db.close()
    # la référence ouvre la classe ; le numéro n'ouvre rien d'autre que l'ancien lien d'un membre
    assert f.get(f"/api/classes/{c['id']}").json()["id"] == c["id"]
    assert f.get(f"/api/classes/{numero}").json()["id"] == c["id"]  # ancien lien : renvoie la référence
    assert app_ctx["client"]("autre").get(f"/api/classes/{numero}").status_code == 404
    assert f.get(f"/api/classes/{numero}/affectations").status_code == 404
    assert f.patch(f"/api/classes/{numero}", json={"nom": "Pirate"}).status_code == 404
    # e-mails, supports, sessions : la référence partout
    membre = app_ctx["client"]("membre")
    vue = membre.get(f"/api/classes/{c['id']}").json()
    assert vue["id"] == c["id"]
    from test_meet import mails
    corps = [m.get_body(("plain",)).get_content() for m in mails(app_ctx["tmp"]) if m["To"] == "membre@opendevops-groupe.net"]
    assert any("/c/" in x for x in corps) and not any(f"/classes/{numero}" in x for x in corps)
    room = membre.get(f"/api/rooms/{c['seances'][0]['id']}").json()
    assert room["classe"]["id"] == c["id"]


def test_sans_le_code_le_formateur_admet_l_apprenant(app_ctx):
    import jwt
    f = app_ctx["client"]("formateur")
    c = new_classe(f)
    ext = externe(c)
    token = ext["lien"].rsplit("/c/", 1)[1]
    seance = c["seances"][0]["id"]
    anon = app_ctx["client"]()
    f.post(f"/api/rooms/{seance}/start")
    d = anon.post(f"/api/acces-classe/{token}/seances/{seance}/rejoindre").json()  # sans corps : demande d'accès
    assert d["statut"] == "attente"
    assert anon.post(f"/api/acces-classe/{token}/seances/{seance}/rejoindre", json={"code": ""}).json()["ticket"] == d["ticket"]
    assert anon.get(f"/api/acces-classe/{token}/demande/{d['ticket']}").json() == {"statut": "attente", "ticket": d["ticket"]}
    attente = f.get(f"/api/rooms/{seance}/waiting").json()
    assert [w["nom"] for w in attente] == ["Dia Stagiaire"]
    assert app_ctx["client"]("membre").post(f"/api/rooms/{seance}/waiting/{attente[0]['id']}/admettre").status_code in (403, 404)
    assert f.post(f"/api/rooms/{seance}/waiting/{attente[0]['id']}/admettre").status_code == 200
    r = anon.get(f"/api/acces-classe/{token}/demande/{d['ticket']}").json()
    assert r["statut"] == "admis" and jwt.decode(r["token"], options={"verify_signature": False})["sub"] == f"a{ext['id']}"
    # un autre lien ne lit pas la demande ; un refus est rendu à l'apprenant
    autre = new_classe(f, apprenants=[{"email": "x@client.example"}])
    t2 = autre["apprenants"][0]["lien"].rsplit("/c/", 1)[1]
    assert anon.get(f"/api/acces-classe/{t2}/demande/{d['ticket']}").status_code == 404
    d = anon.post(f"/api/acces-classe/{token}/seances/{seance}/rejoindre").json()
    w = f.get(f"/api/rooms/{seance}/waiting").json()[0]
    f.post(f"/api/rooms/{seance}/waiting/{w['id']}/refuser")
    assert anon.get(f"/api/acces-classe/{token}/demande/{d['ticket']}").json()["statut"] == "refuse"


def test_le_formateur_telecharge_l_enregistrement_depuis_la_classe(app_ctx):
    from test_meet import _egress_ended
    f, anon = app_ctx["client"]("formateur"), app_ctx["client"]()
    c = new_classe(f)
    seance = c["seances"][0]["id"]
    f.post(f"/api/rooms/{seance}/start")
    f.post(f"/api/rooms/{seance}/end")
    (app_ctx["tmp"] / "recordings" / "session-1.mp4").write_bytes(b"video-session")
    _egress_ended(anon, "EG_1", "session-1.mp4")
    s0 = f.get(f"/api/classes/{c['id']}").json()["seances"][0]
    assert s0["rediffusion"]["etat"] == "disponible" and s0["rediffusion"]["lien"]
    assert f.get(s0["rediffusion"]["lien"]).content == b"video-session"
    assert app_ctx["client"]("formateur2").get(s0["rediffusion"]["lien"]).status_code == 404


# --- Sondages -----------------------------------------------------------------------------

def test_sondage_prepare_lance_repondu_et_exporte(app_ctx):
    from io import BytesIO

    from openpyxl import load_workbook
    f = app_ctx["client"]("formateur")
    c = new_classe(f)
    seance = c["seances"][0]["id"]
    assert f.post(f"/api/classes/{c['id']}/sondages", json={"question": "Une seule ?", "options": ["Oui"]}).status_code == 400
    brouillon = f.post(f"/api/classes/{c['id']}/sondages", json={"question": "Quel module préférez-vous ?",
                                                                 "options": ["Pods", "Réseau", "Stockage"]}).json()
    assert brouillon["etat"] == "brouillon"
    tok_f = f.post(f"/api/rooms/{seance}/start").json()["token"]
    H = lambda t: {"Authorization": f"Bearer {t}"}  # noqa: E731
    anon = app_ctx["client"]()
    vue = anon.get("/api/meeting-sondages", headers=H(tok_f)).json()
    assert vue["anime"] and [x["id"] for x in vue["brouillons"]] == [brouillon["id"]] and vue["actif"] is None
    # apprenant externe entré avec le code, apprenant avec compte
    ext = externe(c)
    code = f.get(f"/api/classes/{c['id']}").json()["seances"][0]["code_acces"]
    tok_e = anon.post(f"/api/acces-classe/{ext['lien'].rsplit('/c/', 1)[1]}/seances/{seance}/rejoindre", json={"code": code}).json()["token"]
    tok_m = app_ctx["client"]("membre").post(f"/api/rooms/{seance}/join").json()["token"]
    assert anon.post(f"/api/meeting-sondages/{brouillon['id']}/lancer", headers=H(tok_e)).status_code == 403
    lance = anon.post(f"/api/meeting-sondages/{brouillon['id']}/lancer", headers=H(tok_f)).json()
    assert lance["etat"] == "ouvert"
    vue_e = anon.get("/api/meeting-sondages", headers=H(tok_e)).json()
    assert vue_e["actif"]["question"] == "Quel module préférez-vous ?" and "resultats" not in vue_e["actif"]
    assert "brouillons" not in vue_e
    sid = lance["id"]
    assert anon.put(f"/api/meeting-sondages/{sid}/reponse", json={"choix": [0, 1]}, headers=H(tok_e)).status_code == 400
    anon.put(f"/api/meeting-sondages/{sid}/reponse", json={"choix": [0]}, headers=H(tok_e))
    r = anon.put(f"/api/meeting-sondages/{sid}/reponse", json={"choix": [1]}, headers=H(tok_e)).json()  # change d'avis
    assert r["ma_reponse"] == {"choix": [1], "texte": ""}
    anon.put(f"/api/meeting-sondages/{sid}/reponse", json={"choix": [1]}, headers=H(tok_m))
    res = anon.get("/api/meeting-sondages", headers=H(tok_f)).json()["actif"]["resultats"]
    assert res["total"] == 2 and res["compte"] == [0, 2, 0] and {x["nom"] for x in res["detail"]} == {"Dia Stagiaire", "Moussa Membre"}
    # résultats montrés à tous, puis fermeture
    anon.post(f"/api/meeting-sondages/{sid}/montrer", json={"montrer": True}, headers=H(tok_f))
    vue_e = anon.get("/api/meeting-sondages", headers=H(tok_e)).json()["actif"]
    assert vue_e["resultats"]["compte"] == [0, 2, 0] and "detail" not in vue_e["resultats"]
    anon.post(f"/api/meeting-sondages/{sid}/fermer", headers=H(tok_f))
    assert anon.put(f"/api/meeting-sondages/{sid}/reponse", json={"choix": [2]}, headers=H(tok_m)).status_code == 409
    # question anonyme, réponse libre, créée et lancée pendant la session, avec compte à rebours
    q = anon.post("/api/meeting-sondages?lancer=true", json={"question": "Une remarque ?", "type": "texte", "anonyme": True,
                                                             "duree_s": 30}, headers=H(tok_f)).json()
    assert q["etat"] == "ouvert" and 0 < q["reste_s"] <= 30
    anon.put(f"/api/meeting-sondages/{q['id']}/reponse", json={"texte": "Très clair"}, headers=H(tok_e))
    res = anon.get("/api/meeting-sondages", headers=H(tok_f)).json()["actif"]["resultats"]
    assert res["textes"] == [{"texte": "Très clair"}] and "detail" not in res
    # dans la fiche de la classe : sondages posés et export
    liste = f.get(f"/api/classes/{c['id']}/sondages").json()
    assert len(liste["poses"]) == 2 and [x["id"] for x in liste["brouillons"]] == [brouillon["id"]]  # reste prête
    assert liste["poses"][1]["session"]["numero"] == 1
    wb = load_workbook(BytesIO(f.get(f"/api/classes/{c['id']}/sondages.xlsx").content))
    assert wb.sheetnames == ["Synthèse", "Réponses"]
    valeurs = [[c.value for c in row] for row in wb["Réponses"].iter_rows(min_row=2)]
    assert ["Session 1", "Quel module préférez-vous ?", "Dia Stagiaire", "Réseau"] == valeurs[0][:4]
    assert valeurs[-1][2] == "anonyme"
    assert app_ctx["client"]("formateur2").get(f"/api/classes/{c['id']}/sondages").status_code == 404
