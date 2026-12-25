"""Mise en forme des e-mails (HTML + texte), d'après les maquettes « E-mails ».

Le HTML suit les règles des messageries (Outlook, Gmail) : tableaux, styles en
ligne, largeur 600 px, logo en image jointe (cid:logo) car le SVG n'est pas affiché.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from html import escape

ORANGE, VERT, ROUGE = "#FF6600", "#669933", "#C62828"
FONT = "Inter, 'Segoe UI', Arial, Helvetica, sans-serif"
TITLE_FONT = "'Space Grotesk', 'Segoe UI', Arial, Helvetica, sans-serif"


@dataclass
class Bouton:
    libelle: str
    url: str
    fond: str = ORANGE
    texte: str = "#1C1D21"


@dataclass
class Email:
    sujet: str
    sur_titre: str          # « INVITATION », « RAPPEL »…
    titre: str
    salutation: str         # « Bonjour Sarah, » ou « Bonjour, »
    intro: str              # texte simple (échappé)
    lignes: list[tuple[str, str]] = field(default_factory=list)  # (libellé, valeur) texte simple
    code: str | None = None
    bouton: Bouton | None = None
    lien_secours: str | None = None
    notes: list[str] = field(default_factory=list)
    raison: str = ""
    accent: str = ORANGE
    couleur_sur_titre: str = "#B34700"
    barrer_valeurs: bool = False


def salutation(nom: str | None) -> str:
    nom = (nom or "").strip()
    return f"Bonjour {nom}," if nom else "Bonjour,"


def _p(text: str, size: int = 15, color: str = "#3A3833", top: int = 14) -> str:
    return (f'<p style="margin:{top}px 0 0;font-family:{FONT};font-size:{size}px;line-height:1.6;color:{color}">'
            f'{text}</p>')


def html(m: Email) -> str:
    e = escape
    rows = "".join(
        f'<tr><td style="padding:9px 12px 9px 0;width:120px;vertical-align:top;font-family:{FONT};font-size:13px;color:#6B6860">{e(k)}</td>'
        f'<td style="padding:9px 0;font-family:{FONT};font-size:14px;font-weight:600;color:#1C1D21'
        f'{";text-decoration:line-through;color:#6B6860" if m.barrer_valeurs and i == 0 else ""}">{e(v)}</td></tr>'
        for i, (k, v) in enumerate(m.lignes))
    details = (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:22px;'
               f'background:#FAF9F6;border:1px solid #EFEDE7;border-radius:12px"><tr><td style="padding:6px 18px">'
               f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{rows}</table></td></tr></table>'
               ) if rows else ""
    code = (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:18px;'
            f'background:#FFF8F2;border:1px dashed #F0B48A;border-radius:12px"><tr>'
            f'<td style="padding:16px 18px;font-family:{FONT};font-size:13px;line-height:1.4;color:#6B6860">Code d’accès<br>'
            f'<span style="font-size:12px">à saisir sur la page de la réunion</span></td>'
            f'<td align="right" style="padding:16px 18px;font-family:{TITLE_FONT};font-size:28px;font-weight:700;'
            f'letter-spacing:6px;color:#1C1D21;white-space:nowrap">{e(m.code)}</td></tr></table>') if m.code else ""
    bouton = ""
    if m.bouton:
        b = m.bouton
        bouton = (f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin-top:26px"><tr>'
                  f'<td style="border-radius:10px;background:{b.fond}">'
                  f'<a href="{e(b.url)}" style="display:inline-block;padding:14px 26px;font-family:{FONT};font-size:15px;'
                  f'font-weight:600;color:{b.texte};text-decoration:none;border-radius:10px">{e(b.libelle)}</a>'
                  f'</td></tr></table>')
    secours = (_p(f'Le bouton ne fonctionne pas ? Copiez ce lien dans votre navigateur :<br>'
                  f'<a href="{e(m.lien_secours)}" style="color:#B34700;word-break:break-all">{e(m.lien_secours)}</a>',
                  size=12, color="#6B6860", top=10) if m.lien_secours else "")
    notes = "".join(_p(e(n), size=13, top=16) for n in m.notes)
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>{e(m.sujet)}</title></head>
<body style="margin:0;padding:0;background:#E9E6DF">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">{e(m.titre)} · {e(m.intro)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#E9E6DF"><tr><td align="center" style="padding:32px 12px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;background:#FFFFFF;border-radius:14px;overflow:hidden">
<tr><td style="height:4px;line-height:4px;font-size:0;background:{m.accent}">&nbsp;</td></tr>
<tr><td style="background:#141518;padding:22px 32px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
  <td><img src="cid:logo" alt="OpenDevOps" width="132" height="26" style="display:block;border:0;height:26px;width:auto"></td>
  <td align="right" style="font-family:{FONT};font-size:12px;letter-spacing:.4px;color:#A3A098">MEET</td></tr></table>
</td></tr>
<tr><td style="padding:32px 32px 8px">
  <div style="font-family:{FONT};font-size:12px;font-weight:700;letter-spacing:.8px;text-transform:uppercase;color:{m.couleur_sur_titre}">{e(m.sur_titre)}</div>
  <h1 style="margin:8px 0 0;font-family:{TITLE_FONT};font-size:26px;line-height:1.25;font-weight:700;color:#1C1D21">{e(m.titre)}</h1>
  {_p(e(m.salutation) + "<br>" + e(m.intro))}
  {details}{code}{bouton}{secours}{notes}
</td></tr>
<tr><td style="padding:20px 32px 26px;border-top:1px solid #EFEDE7">
  <p style="margin:12px 0 0;font-family:{FONT};font-size:12px;line-height:1.6;color:#6B6860">{e(m.raison)}<br>
  Ceci est un message automatique, merci de ne pas y répondre. Pour toute question, contactez l’organisateur.<br>
  <span style="color:#8F8C84">OpenDevOps · visioconférence hébergée sur nos serveurs</span></p>
</td></tr>
</table></td></tr></table>
</body></html>
"""


def text(m: Email) -> str:
    out = [m.salutation, "", m.intro, ""]
    out += [f"{k} : {v}" for k, v in m.lignes]
    if m.code:
        out += ["", f"Code d'accès : {m.code}"]
    if m.bouton:
        out += ["", f"{m.bouton.libelle} : {m.bouton.url}"]
    if m.notes:
        out += [""] + m.notes
    out += ["", "—", m.raison, "Message automatique, merci de ne pas y répondre.", "OpenDevOps Meet"]
    return "\n".join(out) + "\n"
