import hashlib
import json
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy

import jwt


def future(hours=2):
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


def new_room(c, **kw):
    body = {"nom": "Comité de pilotage", "type": "programme", "debut": future(), "duree_min": 60,
            "invites": [{"email": "membre@opendevops-groupe.net"}, {"email": "client@exemple.ci", "nom": "Sarah Bédié"}]}
    body.update(kw)
    r = c.post("/api/rooms", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def mails(tmp):
    out = []
    for p in sorted((tmp / "mails").glob("*.eml")) if (tmp / "mails").exists() else []:
        out.append(message_from_bytes(p.read_bytes(), policy=policy.default))
    return out


def grants(token):
    return jwt.decode(token, options={"verify_signature": False})["video"]


# --- Rôles et visibilité -------------------------------------------------------

def test_membre_ne_cree_pas_de_salon(app_ctx):
    c = app_ctx["client"]("membre")
    r = c.post("/api/rooms", json={"nom": "Essai", "type": "immediat"})
    assert r.status_code == 403


def test_non_connecte_refuse(app_ctx):
    assert app_ctx["client"]().get("/api/rooms").status_code == 401


def test_organisateur_ne_voit_que_ses_salons(app_ctx):
    a, b = app_ctx["client"]("orga"), app_ctx["client"]("orga2")
    ra = new_room(a, nom="Salon A")
    new_room(b, nom="Salon B")
    assert [r["nom"] for r in a.get("/api/rooms").json()] == ["Salon A"]
    assert [r["nom"] for r in b.get("/api/rooms").json()] == ["Salon B"]
    # l'autre organisateur ne peut ni lire, ni modifier, ni démarrer, ni supprimer
    assert b.get(f"/api/rooms/{ra['id']}").status_code == 404
    assert b.patch(f"/api/rooms/{ra['id']}", json={"nom": "Pirate"}).status_code == 404
    assert b.post(f"/api/rooms/{ra['id']}/start").status_code == 404
    assert b.delete(f"/api/rooms/{ra['id']}").status_code == 404
    assert b.get(f"/api/rooms/{ra['id']}/waiting").status_code == 404


def test_membre_voit_seulement_ses_invitations(app_ctx):
    orga = app_ctx["client"]("orga")
    new_room(orga, nom="Avec membre")
    new_room(orga, nom="Sans membre", invites=[{"email": "autre@opendevops-groupe.net"}])
    noms = [r["nom"] for r in app_ctx["client"]("membre").get("/api/rooms").json()]
    assert noms == ["Avec membre"]
    room = app_ctx["client"]("membre").get("/api/rooms").json()[0]
    assert "code_acces" not in room and room["peut_gerer"] is False


def test_admin_voit_tous_les_salons(app_ctx):
    new_room(app_ctx["client"]("orga"), nom="S1")
    new_room(app_ctx["client"]("orga2"), nom="S2")
    admin = app_ctx["client"]("admin")
    assert {r["nom"] for r in admin.get("/api/admin/rooms").json()} == {"S1", "S2"}
    assert app_ctx["client"]("orga").get("/api/admin/rooms").status_code == 403


# --- Démarrage et participation ----------------------------------------------------

def test_seul_organisateur_demarre(app_ctx):
    orga, membre = app_ctx["client"]("orga"), app_ctx["client"]("membre")
    room = new_room(orga)
    assert membre.post(f"/api/rooms/{room['id']}/join").status_code == 409  # pas démarrée
    assert membre.post(f"/api/rooms/{room['id']}/start").status_code == 403
    r = orga.post(f"/api/rooms/{room['id']}/start")
    assert r.status_code == 200
    assert grants(r.json()["token"])["roomAdmin"] is True
    assert app_ctx["fake"].created
    r = membre.post(f"/api/rooms/{room['id']}/join")
    assert r.status_code == 200
    g = grants(r.json()["token"])
    assert g.get("roomAdmin", False) is False and g["roomJoin"] is True
    assert app_ctx["client"]("autre").post(f"/api/rooms/{room['id']}/join").status_code == 404


def test_admin_peut_demarrer_le_salon_d_un_organisateur(app_ctx):
    room = new_room(app_ctx["client"]("orga"))
    r = app_ctx["client"]("admin").post(f"/api/rooms/{room['id']}/start")
    assert r.status_code == 200 and grants(r.json()["token"])["roomAdmin"] is True


def test_partage_ecran_reserve_a_l_organisateur(app_ctx):
    orga = app_ctx["client"]("orga")
    room = new_room(orga, partage_ecran_tous=False)
    assert "screen_share" in grants(orga.post(f"/api/rooms/{room['id']}/start").json()["token"])["canPublishSources"]
    g = grants(app_ctx["client"]("membre").post(f"/api/rooms/{room['id']}/join").json()["token"])
    assert "screen_share" not in g["canPublishSources"] and "camera" in g["canPublishSources"]


def test_limite_de_reunions_simultanees(app_ctx):
    admin, orga = app_ctx["client"]("admin"), app_ctx["client"]("orga")
    assert admin.put("/api/admin/settings", json={"salons_simultanes": 1}).status_code == 200
    r1, r2 = new_room(orga, nom="Un"), new_room(orga, nom="Deux")
    assert orga.post(f"/api/rooms/{r1['id']}/start").status_code == 200
    assert orga.post(f"/api/rooms/{r2['id']}/start").status_code == 409
    assert orga.post(f"/api/rooms/{r1['id']}/end").status_code == 200
    assert orga.post(f"/api/rooms/{r2['id']}/start").status_code == 200


# --- Invités externes et salle d'attente ----------------------------------------------

def _invite_token(room):
    return room["lien"].rsplit("/", 1)[-1]


def test_invite_salle_d_attente(app_ctx):
    orga, anon = app_ctx["client"]("orga"), app_ctx["client"]()
    room = new_room(orga)
    tok, code = _invite_token(room), room["code_acces"]
    assert anon.get(f"/api/invitation/{tok}").json()["demarre"] is False
    assert anon.post(f"/api/invitation/{tok}/demande", json={"nom": "Sarah", "code": "000000" if code != "000000" else "111111"}).status_code == 403
    assert anon.post(f"/api/invitation/{tok}/demande", json={"nom": "Sarah", "code": code}).status_code == 409
    orga.post(f"/api/rooms/{room['id']}/start")
    r = anon.post(f"/api/invitation/{tok}/demande", json={"nom": "Sarah", "code": code}).json()
    assert r["statut"] == "attente" and "token" not in r
    attente = orga.get(f"/api/rooms/{room['id']}/waiting").json()
    assert [w["nom"] for w in attente] == ["Sarah"]
    assert orga.post(f"/api/rooms/{room['id']}/waiting/{attente[0]['id']}/admettre").status_code == 200
    s = anon.get(f"/api/invitation/{tok}/demande/{r['ticket']}").json()
    assert s["statut"] == "admis"
    g = grants(s["token"])
    assert g.get("roomAdmin", False) is False


def test_invite_refuse(app_ctx):
    orga, anon = app_ctx["client"]("orga"), app_ctx["client"]()
    room = new_room(orga)
    orga.post(f"/api/rooms/{room['id']}/start")
    r = anon.post(f"/api/invitation/{_invite_token(room)}/demande", json={"nom": "Intrus", "code": room["code_acces"]}).json()
    wid = orga.get(f"/api/rooms/{room['id']}/waiting").json()[0]["id"]
    orga.post(f"/api/rooms/{room['id']}/waiting/{wid}/refuser")
    assert anon.get(f"/api/invitation/{_invite_token(room)}/demande/{r['ticket']}").json() == {"statut": "refuse", "ticket": r["ticket"]}


def test_trop_de_codes_errones(app_ctx):
    room = new_room(app_ctx["client"]("orga"))
    anon = app_ctx["client"]()
    bad = "999999" if room["code_acces"] != "999999" else "888888"
    for _ in range(8):
        anon.post(f"/api/invitation/{_invite_token(room)}/demande", json={"nom": "X Y", "code": bad})
    r = anon.post(f"/api/invitation/{_invite_token(room)}/demande", json={"nom": "X Y", "code": room["code_acces"]})
    assert r.status_code == 429


# --- E-mails ------------------------------------------------------------------------

def test_invitations_modification_annulation_par_email(app_ctx):
    orga, tmp = app_ctx["client"]("orga"), app_ctx["tmp"]
    room = new_room(orga)
    m = mails(tmp)
    assert sorted(x["To"] for x in m) == ["client@exemple.ci", "membre@opendevops-groupe.net"]
    body = m[0].get_body(("plain",)).get_content()
    assert room["code_acces"] in body and room["lien"] in body
    ics = [p for p in m[0].iter_attachments() if p.get_content_type() == "text/calendar"]
    assert ics and "METHOD:REQUEST" in ics[0].get_content()
    assert all(i["notifie"] for i in orga.get(f"/api/rooms/{room['id']}").json()["invites"])

    orga.patch(f"/api/rooms/{room['id']}", json={"debut": future(5)})
    assert sum(1 for x in mails(tmp) if x["Subject"].startswith("Réunion modifiée")) == 2

    orga.delete(f"/api/rooms/{room['id']}")
    ann = [x for x in mails(tmp) if x["Subject"].startswith("Réunion annulée")]
    assert len(ann) == 2
    cal = [p for p in ann[0].iter_attachments() if p.get_content_type() == "text/calendar"][0].get_content()
    assert "METHOD:CANCEL" in cal


def test_nouvel_invite_seul_notifie(app_ctx):
    orga, tmp = app_ctx["client"]("orga"), app_ctx["tmp"]
    room = new_room(orga)
    before = set((tmp / "mails").glob("*.eml"))
    invites = [{"email": i["email"], "nom": i["nom"]} for i in room["invites"]] + [{"email": "nouveau@exemple.ci"}]
    orga.patch(f"/api/rooms/{room['id']}", json={"invites": invites})
    new = set((tmp / "mails").glob("*.eml")) - before
    assert [message_from_bytes(p.read_bytes(), policy=policy.default)["To"] for p in new] == ["nouveau@exemple.ci"]


def test_email_aux_invites_au_demarrage(app_ctx):
    orga, tmp = app_ctx["client"]("orga"), app_ctx["tmp"]
    room = new_room(orga)
    debut = lambda: [x for x in mails(tmp) if x["Subject"].startswith("La réunion a commencé")]  # noqa: E731
    assert debut() == []
    assert orga.post(f"/api/rooms/{room['id']}/start").status_code == 200
    m = debut()
    assert sorted(x["To"] for x in m) == ["client@exemple.ci", "membre@opendevops-groupe.net"]
    body = m[0].get_body(("plain",)).get_content()
    assert room["code_acces"] in body and room["lien"] in body
    assert not [p for p in m[0].iter_attachments() if p.get_content_type() == "text/calendar"]
    # rejoindre une réunion déjà démarrée (ou la redémarrer en cours) ne renvoie rien
    assert orga.post(f"/api/rooms/{room['id']}/start").status_code == 200
    assert len(debut()) == 2


def test_rappel_avant_reunion(app_ctx):
    from app.main import send_due_reminders
    orga, tmp = app_ctx["client"]("orga"), app_ctx["tmp"]
    new_room(orga, debut=(datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat())
    new_room(orga, nom="Plus tard", debut=future(3))
    assert send_due_reminders() == 1
    assert send_due_reminders() == 0  # une seule fois
    assert sum(1 for x in mails(tmp) if x["Subject"].startswith("Rappel")) == 2


# --- Comptes ------------------------------------------------------------------------

def test_creation_compte_et_activation(app_ctx):
    admin, tmp = app_ctx["client"]("admin"), app_ctx["tmp"]
    r = admin.post("/api/admin/users", json={"nom": "Jean Bamba", "identifiant": "jean.bamba",
                                             "email": "jean.bamba@opendevops-groupe.net", "role": "organisateur"})
    assert r.status_code == 201 and r.json()["statut"] == "invitation"
    m = [x for x in mails(tmp) if x["To"] == "jean.bamba@opendevops-groupe.net"][0]
    link = [w for w in m.get_body(("plain",)).get_content().split() if "/activer/" in w][0]
    token = link.rsplit("/", 1)[-1]
    anon = app_ctx["client"]()
    assert anon.post(f"/api/auth/activation/{token}", json={"mot_de_passe": "court"}).status_code == 400
    assert anon.post(f"/api/auth/activation/{token}", json={"mot_de_passe": "un-mot-de-passe-solide"}).status_code == 200
    assert anon.get("/api/auth/me").json()["role"] == "organisateur"
    assert anon.post(f"/api/auth/activation/{token}", json={"mot_de_passe": "un-autre-mot-de-passe"}).status_code == 404
    c = app_ctx["client"]()
    assert c.post("/api/auth/login", json={"identifiant": "jean.bamba", "mot_de_passe": "faux-mot-de-passe"}).status_code == 401
    assert c.post("/api/auth/login", json={"identifiant": "jean.bamba", "mot_de_passe": "un-mot-de-passe-solide"}).status_code == 200


def test_compte_desactive_ne_se_connecte_plus(app_ctx):
    admin = app_ctx["client"]("admin")
    membre = app_ctx["client"]("membre")
    admin.patch(f"/api/admin/users/{app_ctx['ids']['membre']}", json={"actif": False})
    assert membre.get("/api/auth/me").status_code == 401
    assert app_ctx["client"]().post("/api/auth/login", json={"identifiant": "membre", "mot_de_passe": "motdepasse-test"}).status_code == 401


def test_admin_ne_se_retire_pas_ses_droits(app_ctx):
    admin = app_ctx["client"]("admin")
    assert admin.patch(f"/api/admin/users/{app_ctx['ids']['admin']}", json={"role": "membre"}).status_code == 400


# --- Webhook et historique ------------------------------------------------------------

def _signed(body: dict):
    from livekit import api
    raw = json.dumps(body)
    sha = __import__("base64").b64encode(hashlib.sha256(raw.encode()).digest()).decode()
    tok = api.AccessToken("APItest", "secret-de-test-livekit-0123456789abcdef").with_sha256(sha).to_jwt()
    return raw, tok


def test_webhook_presence_et_historique(app_ctx):
    orga, admin = app_ctx["client"]("orga"), app_ctx["client"]("admin")
    room = new_room(orga)
    lk_room = None
    orga.post(f"/api/rooms/{room['id']}/start")
    lk_room = app_ctx["fake"].created[-1]
    anon = app_ctx["client"]()
    for ev in ("participant_joined", "participant_left"):
        raw, tok = _signed({"event": ev, "room": {"name": lk_room},
                            "participant": {"identity": "invite-1-ab", "name": "Sarah Bédié"}})
        r = anon.post("/api/livekit/webhook", content=raw, headers={"Authorization": tok, "Content-Type": "application/webhook+json"})
        assert r.status_code == 200, r.text
    r = anon.post("/api/livekit/webhook", content='{"event":"room_finished"}', headers={"Authorization": "faux"})
    assert r.status_code == 401
    hist = admin.get("/api/admin/history").json()
    assert hist[0]["salon"] == "Comité de pilotage" and hist[0]["presents"] == 1
    detail = admin.get(f"/api/admin/history/{hist[0]['id']}").json()
    assert detail["presences"][0]["nom"] == "Sarah Bédié" and detail["presences"][0]["depart"]
    raw, tok = _signed({"event": "room_finished", "room": {"name": lk_room}})
    anon.post("/api/livekit/webhook", content=raw, headers={"Authorization": tok})
    assert admin.get("/api/admin/history").json()[0]["en_cours"] is False
    csv = admin.get("/api/admin/history.csv")
    assert csv.status_code == 200 and "Comité de pilotage" in csv.text


def test_tableau_de_bord_et_parametres(app_ctx):
    admin = app_ctx["client"]("admin")
    d = admin.get("/api/admin/dashboard").json()
    assert set(d) >= {"salons_en_cours", "participants_connectes", "heures_mois", "ressources", "activite"}
    s = admin.get("/api/admin/settings").json()
    assert s["public_url"] == "http://localhost:8080"
    assert "secret" not in json.dumps(s) and s["livekit"]["cle_api"].startswith("API")
    assert admin.post("/api/admin/settings/test-email").status_code == 200


def test_moderation_reservee(app_ctx):
    orga, membre = app_ctx["client"]("orga"), app_ctx["client"]("membre")
    room = new_room(orga)
    orga.post(f"/api/rooms/{room['id']}/start")
    assert membre.post(f"/api/rooms/{room['id']}/participants/u9/exclure").status_code == 404
    assert orga.post(f"/api/rooms/{room['id']}/participants/u9/exclure").status_code == 200
    assert orga.post(f"/api/rooms/{room['id']}/participants/u9/couper-micro").status_code == 200
    assert app_ctx["fake"].removed == ["u9"] and app_ctx["fake"].muted == ["u9"]


# --- Enregistrements -----------------------------------------------------------

def _egress_ended(c, egress_id, filename, status="EGRESS_COMPLETE"):
    raw, tok = _signed({"event": "egress_ended", "egressInfo": {
        "egressId": egress_id, "status": status,
        "fileResults": [{"filename": f"/out/{filename}", "size": "11"}] if filename else []}})
    r = c.post("/api/livekit/webhook", content=raw, headers={"Authorization": tok})
    assert r.status_code == 200, r.text


def test_enregistrement_telechargeable_7_jours_puis_supprime(app_ctx):
    from datetime import timedelta as td

    from app.db import Recording, SessionLocal, utcnow
    from app.routes.recordings import purge_expired
    orga, membre, admin, anon = (app_ctx["client"](w) for w in ("orga", "membre", "admin", None))
    room = new_room(orga)
    assert orga.post(f"/api/rooms/{room['id']}/recording/start").status_code == 409  # réunion non démarrée
    orga.post(f"/api/rooms/{room['id']}/start")
    assert membre.post(f"/api/rooms/{room['id']}/recording/start").status_code == 404
    r = orga.post(f"/api/rooms/{room['id']}/recording/start").json()
    assert r["statut"] == "en_cours"
    assert orga.get(f"/api/rooms/{room['id']}").json()["enregistrement_en_cours"] is True
    orga.post(f"/api/rooms/{room['id']}/recording/stop")
    assert app_ctx["fake"].stopped == ["EG_1"]

    (app_ctx["tmp"] / "recordings" / "salon-x.mp4").write_bytes(b"video-test!")
    _egress_ended(anon, "EG_1", "salon-x.mp4")
    rec = orga.get(f"/api/rooms/{room['id']}/recordings").json()[0]
    assert rec["statut"] == "termine" and rec["disponible"] and rec["taille"] == 11
    db = SessionLocal()
    row = db.get(Recording, rec["id"])
    assert abs((row.expire_at - row.fin) - td(days=7)) < td(seconds=1)
    db.close()

    assert orga.get(rec["lien"]).content == b"video-test!"
    assert admin.get(rec["lien"]).status_code == 200
    assert membre.get(rec["lien"]).status_code == 404
    assert app_ctx["client"]("orga2").get(rec["lien"]).status_code == 404
    hist = admin.get("/api/admin/history").json()[0]
    assert hist["enregistrements"][0]["disponible"] is True

    # 7 jours plus tard : le fichier est supprimé et le lien ne marche plus
    db = SessionLocal()
    db.get(Recording, rec["id"]).expire_at = utcnow() - td(minutes=1)
    db.commit()
    db.close()
    assert purge_expired() == 1
    assert not (app_ctx["tmp"] / "recordings" / "salon-x.mp4").exists()
    assert orga.get(rec["lien"]).status_code == 410


def test_echec_d_enregistrement(app_ctx):
    orga = app_ctx["client"]("orga")
    room = new_room(orga)
    orga.post(f"/api/rooms/{room['id']}/start")
    orga.post(f"/api/rooms/{room['id']}/recording/start")
    _egress_ended(app_ctx["client"](), "EG_1", None, status="EGRESS_FAILED")
    assert orga.get(f"/api/rooms/{room['id']}/recordings").json()[0]["statut"] == "echec"


def test_enregistrement_auto_et_arret_en_fin_de_reunion(app_ctx):
    orga = app_ctx["client"]("orga")
    room = new_room(orga, enregistrement_auto=True)
    orga.post(f"/api/rooms/{room['id']}/start")
    assert app_ctx["fake"].recording
    orga.post(f"/api/rooms/{room['id']}/end")
    assert app_ctx["fake"].stopped == ["EG_1"]


def test_conservation_plafonnee_a_7_jours(env, tmp_path, monkeypatch):
    cfg = tmp_path / "meet.yaml"
    cfg.write_text("public_url: http://localhost:8080\nenregistrements:\n  conservation_jours: 30\n", encoding="utf-8")
    monkeypatch.setenv("MEET_CONFIG", str(cfg))
    from app.config import load_settings
    assert load_settings().recordings.conservation_jours == 7


def test_adresse_publique_avec_port(env, monkeypatch):
    from app.config import load_settings
    monkeypatch.setenv("MEET_PUBLIC_URL", "https://meet.opendevops-groupe.net:8443/")
    s = load_settings()
    assert s.public_url == "https://meet.opendevops-groupe.net:8443"
    assert s.ws_url == "wss://meet.opendevops-groupe.net:8443"
    assert s.link("/i/abc") == "https://meet.opendevops-groupe.net:8443/i/abc"
    assert s.secure_cookies is True
    monkeypatch.setenv("MEET_PUBLIC_URL", "")  # vide : on garde la valeur du fichier de configuration
    assert load_settings().public_url == "http://localhost:8080"


def test_invitation_part_meme_sans_base_des_fuseaux(app_ctx, monkeypatch):
    """Image Docker « slim » sans fuseaux horaires : l'invitation doit partir quand même."""
    from app import mailer

    def introuvable(key):
        raise mailer.ZoneInfoNotFoundError(key) if hasattr(mailer, "ZoneInfoNotFoundError") else KeyError(key)
    monkeypatch.setattr(mailer, "ZoneInfo", introuvable)
    orga, tmp = app_ctx["client"]("orga"), app_ctx["tmp"]
    new_room(orga)
    m = mails(tmp)
    assert sorted(x["To"] for x in m) == ["client@exemple.ci", "membre@opendevops-groupe.net"]
    assert "(UTC)" in m[0].get_body(("plain",)).get_content()


def test_fuseau_present_dans_l_image():
    """Le paquet tzdata fournit la base des fuseaux à l'image Docker."""
    import tzdata  # noqa: F401
    from zoneinfo import ZoneInfo
    assert ZoneInfo("Africa/Abidjan").key == "Africa/Abidjan"


def test_renvoyer_les_invitations_apres_un_echec(app_ctx, monkeypatch):
    from app import mailer
    orga = app_ctx["client"]("orga")
    vrai_envoi = mailer._send
    monkeypatch.setattr(mailer, "_send", lambda *a, **k: (_ for _ in ()).throw(OSError("553 expéditeur refusé")))
    room = new_room(orga, type="immediat", debut=None)
    assert not any(i["notifie"] for i in orga.get(f"/api/rooms/{room['id']}").json()["invites"])
    r = orga.post(f"/api/rooms/{room['id']}/notify")
    assert r.status_code == 200
    lot = orga.get(f"/api/envois/{r.json()['lot']}").json()
    # premier essai en échec : nouvel essai prévu (pas encore « échec »), erreur gardée
    assert lot["envoyes"] == 0 and lot["en_file"] == 2 and lot["reessais"] == 2 and lot["etat"] == "en_cours"
    assert all("553" in m["erreur"] and m["prochain_essai"] for m in lot["messages"])
    monkeypatch.setattr(mailer, "_send", vrai_envoi)
    r = orga.post(f"/api/rooms/{room['id']}/notify")
    assert r.json()["total"] == 2
    lot = orga.get(f"/api/envois/{r.json()['lot']}").json()
    assert lot["envoyes"] == 2 and lot["etat"] == "termine" and lot["pourcentage"] == 100
    assert all(i["notifie"] for i in orga.get(f"/api/rooms/{room['id']}").json()["invites"])
    assert app_ctx["client"]("orga2").post(f"/api/rooms/{room['id']}/notify").status_code == 404


def test_statut_d_un_salon_immediat(app_ctx):
    orga = app_ctx["client"]("orga")
    room = new_room(orga, type="immediat", debut=None)
    assert room["statut"] == "immediat"
    orga.post(f"/api/rooms/{room['id']}/start")
    assert orga.get(f"/api/rooms/{room['id']}").json()["statut"] == "en_cours"
    orga.post(f"/api/rooms/{room['id']}/end")
    assert orga.get(f"/api/rooms/{room['id']}").json()["statut"] == "termine"


# --- Mise en forme des e-mails -----------------------------------------------------

def _html(msg):
    return msg.get_body(("html",)).get_content()


def test_email_html_avec_logo_integre_et_texte(app_ctx):
    orga, tmp = app_ctx["client"]("orga"), app_ctx["tmp"]
    new_room(orga, description="Ordre <b>du jour</b>", invites=[{"email": "client@exemple.ci", "nom": "Sarah Bédié"}])
    m = mails(tmp)[0]
    html = _html(m)
    assert "Comité de pilotage" in html and "Rejoindre la réunion" in html and 'src="cid:logo"' in html
    assert "Ordre &lt;b&gt;du jour&lt;/b&gt;" in html          # contenu saisi échappé
    assert "Bonjour Sarah Bédié," in m.get_body(("plain",)).get_content()
    images = [p for p in m.walk() if p.get_content_type() == "image/png"]
    assert images and images[0]["Content-ID"] == "<logo>"
    assert m["Subject"].startswith("Invitation : Comité de pilotage, ")
    assert any(p.get_content_type() == "text/calendar" for p in m.iter_attachments())


def test_email_sans_nom_et_reunion_immediate(app_ctx):
    orga, tmp = app_ctx["client"]("orga"), app_ctx["tmp"]
    new_room(orga, type="immediat", debut=None, invites=[{"email": "client@exemple.ci"}])
    m = mails(tmp)[0]
    texte = m.get_body(("plain",)).get_content()
    assert texte.startswith("Bonjour,\n") and "Bonjour ," not in texte
    assert "Réunion immédiate" in texte and "Salon permanent" not in texte
    assert m["Subject"] == "Invitation : Comité de pilotage"
    assert not any(p.get_content_type() == "text/calendar" for p in m.iter_attachments())


def test_email_activation_mis_en_forme(app_ctx):
    admin, tmp = app_ctx["client"]("admin"), app_ctx["tmp"]
    admin.post("/api/admin/users", json={"nom": "Jean Bamba", "identifiant": "jean.bamba",
                                         "email": "jean.bamba@opendevops-groupe.net", "role": "organisateur"})
    m = [x for x in mails(tmp) if x["To"] == "jean.bamba@opendevops-groupe.net"][0]
    html = _html(m)
    assert "Choisir mon mot de passe" in html and "jean.bamba" in html and "Organisateur" in html


# --- Main levée et fichiers partagés ------------------------------------------------

def test_jeton_permet_de_lever_la_main(app_ctx):
    orga = app_ctx["client"]("orga")
    room = new_room(orga)
    tok = orga.post(f"/api/rooms/{room['id']}/start").json()["token"]
    assert grants(tok)["canUpdateOwnMetadata"] is True
    assert orga.post(f"/api/rooms/{room['id']}/participants/u9/baisser-main").status_code == 200
    assert app_ctx["fake"].muted == ["main:u9"]
    assert app_ctx["client"]("membre").post(f"/api/rooms/{room['id']}/participants/u9/baisser-main").status_code == 404


def _start_with_token(app_ctx):
    orga = app_ctx["client"]("orga")
    room = new_room(orga)
    return orga, room, orga.post(f"/api/rooms/{room['id']}/start").json()["token"]


def test_partage_de_fichier_entre_participants(app_ctx):
    orga, room, tok = _start_with_token(app_ctx)
    anon = app_ctx["client"]()
    assert anon.post("/api/meeting-files", files={"fichier": ("x.txt", b"a")}).status_code == 401
    assert anon.post("/api/meeting-files", files={"fichier": ("x.txt", b"a")}, headers={"Authorization": "Bearer faux"}).status_code == 401
    r = anon.post("/api/meeting-files", files={"fichier": ("../../Compte rendu.pdf", b"%PDF-1.4 essai", "application/pdf")},
                  headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 201, r.text
    f = r.json()
    assert f["nom"] == "Compte rendu.pdf" and f["taille"] == 14
    # un invité admis télécharge avec son propre jeton
    ticket = anon.post(f"/api/invitation/{room['lien'].rsplit('/', 1)[-1]}/demande", json={"nom": "Sarah", "code": room["code_acces"]}).json()["ticket"]
    wid = orga.get(f"/api/rooms/{room['id']}/waiting").json()[0]["id"]
    orga.post(f"/api/rooms/{room['id']}/waiting/{wid}/admettre")
    guest_tok = anon.get(f"/api/invitation/{room['lien'].rsplit('/', 1)[-1]}/demande/{ticket}").json()["token"]
    d = anon.get(f"/api/meeting-files/{f['id']}", headers={"Authorization": f"Bearer {guest_tok}"})
    assert d.status_code == 200 and d.content == b"%PDF-1.4 essai"
    assert "attachment" in d.headers["content-disposition"]
    # un participant d'une autre réunion ne peut pas le lire
    _, _, other = _start_with_token(app_ctx)
    assert anon.get(f"/api/meeting-files/{f['id']}", headers={"Authorization": f"Bearer {other}"}).status_code == 404


def test_fichier_trop_gros_et_purge(app_ctx, monkeypatch):
    from datetime import timedelta as td

    from app.db import Meeting, SessionLocal, utcnow
    from app.routes import files
    orga, room, tok = _start_with_token(app_ctx)
    monkeypatch.setattr(files, "MAX_BYTES", 10)
    h = {"Authorization": f"Bearer {tok}"}
    assert orga.post("/api/meeting-files", files={"fichier": ("gros.bin", b"x" * 11)}, headers=h).status_code == 413
    fid = orga.post("/api/meeting-files", files={"fichier": ("petit.txt", b"ok")}, headers=h).json()["id"]
    orga.post(f"/api/rooms/{room['id']}/end")
    assert orga.post("/api/meeting-files", files={"fichier": ("apres.txt", b"ok")}, headers=h).status_code == 409
    assert files.purge_files() == 0          # réunion terminée depuis moins de 24 h
    db = SessionLocal()
    for m in db.query(Meeting).all():
        m.fin = utcnow() - td(hours=25)
    db.commit()
    db.close()
    assert files.purge_files() == 1
    assert orga.get(f"/api/meeting-files/{fid}", headers=h).status_code == 404


def test_reunions_orphelines_fermees_apres_redemarrage(app_ctx):
    import asyncio
    from datetime import timedelta as td

    from app.db import Meeting, SessionLocal, utcnow
    from app.main import close_orphan_meetings
    orga = app_ctx["client"]("orga")
    room = new_room(orga)
    orga.post(f"/api/rooms/{room['id']}/start")
    assert asyncio.run(close_orphan_meetings()) == 0        # démarrée il y a moins de 2 minutes
    db = SessionLocal()
    for m in db.query(Meeting).all():
        m.debut = utcnow() - td(minutes=10)
    db.commit()
    db.close()
    assert asyncio.run(close_orphan_meetings()) == 1        # le faux LiveKit ne connaît aucun salon actif
    assert orga.get(f"/api/rooms/{room['id']}").json()["statut"] != "en_cours"


def test_autoriser_le_partage_d_ecran_a_un_participant(app_ctx):
    orga, membre = app_ctx["client"]("orga"), app_ctx["client"]("membre")
    room = new_room(orga, partage_ecran_tous=False)
    orga.post(f"/api/rooms/{room['id']}/start")
    g = grants(membre.post(f"/api/rooms/{room['id']}/join").json()["token"])
    assert "screen_share" not in g["canPublishSources"]
    assert orga.post(f"/api/rooms/{room['id']}/participants/u4/autoriser-ecran").status_code == 200
    assert orga.post(f"/api/rooms/{room['id']}/participants/u4/retirer-ecran").status_code == 200
    assert app_ctx["fake"].muted == ["ecran:u4:True", "ecran:u4:False"]
    assert membre.post(f"/api/rooms/{room['id']}/participants/u4/autoriser-ecran").status_code == 404


def test_suppression_definitive_d_une_salle_de_reunion(app_ctx):
    """Organisateur ou administrateur : la salle et tout ce qui s'y rattache sont effacés, fichiers compris ;
    refus pendant une réunion en cours ; une session de classe se supprime depuis sa classe."""
    from app.db import Meeting, Recording, Room, RoomInvite, SessionLocal
    orga, admin, anon = app_ctx["client"]("orga"), app_ctx["client"]("admin"), app_ctx["client"]()
    room = new_room(orga, type="permanent", debut=None)
    garde = new_room(orga, nom="Salle conservée")
    db = SessionLocal()
    numero = db.query(Room).filter_by(ref=room["id"]).one().id  # numéro interne, pour vérifier l'effacement
    db.close()
    orga.post(f"/api/rooms/{room['id']}/start")
    orga.post(f"/api/rooms/{room['id']}/recording/start")
    assert orga.delete(f"/api/rooms/{room['id']}").status_code == 409              # réunion en cours
    orga.post(f"/api/rooms/{room['id']}/recording/stop")
    orga.post(f"/api/rooms/{room['id']}/end")
    video = app_ctx["tmp"] / "recordings" / "salle-a-effacer.mp4"
    video.write_bytes(b"video")
    _egress_ended(anon, "EG_1", "salle-a-effacer.mp4")
    assert app_ctx["client"]("orga2").delete(f"/api/rooms/{room['id']}").status_code == 404
    assert app_ctx["client"]("membre").delete(f"/api/rooms/{room['id']}").status_code == 404

    assert orga.delete(f"/api/rooms/{room['id']}").json() == {"ok": True}
    assert not video.exists()
    assert orga.get(f"/api/rooms/{room['id']}").status_code == 404
    assert anon.get(f"/api/guest/{room['lien'].rsplit('/', 1)[1]}").status_code in (404, 410)
    db = SessionLocal()
    try:
        assert db.get(Room, numero) is None
        assert db.query(Meeting).filter(Meeting.room_id == numero).count() == 0
        assert db.query(Recording).count() == 0
        assert db.query(RoomInvite).filter(RoomInvite.room_id == numero).count() == 0
        assert db.query(Room).filter_by(ref=garde["id"]).first() is not None
    finally:
        db.close()
    # réunion programmée à venir : les invités sont prévenus ; l'administrateur supprime la salle d'un autre
    assert admin.delete(f"/api/rooms/{garde['id']}").status_code == 200
    assert sum(1 for x in mails(app_ctx["tmp"]) if x["Subject"].startswith("Réunion annulée")) == 2
    assert [r["id"] for r in admin.get("/api/admin/rooms").json()] == []


def test_reference_publique_de_la_salle_de_reunion(app_ctx):
    """L'adresse d'une salle de réunion porte une référence aléatoire, pas son numéro interne."""
    import re

    from app.db import Room, SessionLocal
    orga = app_ctx["client"]("orga")
    room = new_room(orga)
    assert re.fullmatch(r"[a-z0-9]{22}", room["id"]) and room["id"] != new_room(orga)["id"]
    db = SessionLocal()
    numero = db.query(Room).filter_by(ref=room["id"]).one().id
    db.close()
    assert orga.get(f"/api/rooms/{room['id']}").json()["id"] == room["id"]
    assert orga.get(f"/api/rooms/{numero}").json()["id"] == room["id"]       # ancien lien : renvoie la référence
    assert app_ctx["client"]("orga2").get(f"/api/rooms/{numero}").status_code == 404
    assert orga.post(f"/api/rooms/{numero}/start").status_code == 404
    assert orga.patch(f"/api/rooms/{numero}", json={"nom": "Pirate"}).status_code == 404
    assert any(x["id"] == room["id"] for x in orga.get("/api/rooms").json())
    lots = orga.get(f"/api/envois?room_id={room['id']}").json()
    assert lots and lots[0]["room_id"] == room["id"]
    orga.post(f"/api/rooms/{room['id']}/start")
    orga.post(f"/api/rooms/{room['id']}/end")
    h = app_ctx["client"]("admin").get(f"/api/admin/history?room_id={room['id']}").json()
    assert len(h) == 1 and h[0]["room_id"] == room["id"]
