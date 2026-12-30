import { useEffect, useMemo, useState } from 'react';
import { ROLE_LABEL, api, fmt } from '../api.js';
import { useAuth } from '../auth.jsx';
import { useConfirm } from '../components/Dialog.jsx';

const ROLES = [
  ['membre', 'Membre', 'Rejoint les réunions auxquelles il est invité ; ne crée pas de salle de réunion'],
  ['organisateur', 'Organisateur', 'Crée ses salles de réunions, démarre ses réunions et invite ; ne voit que ses propres salles de réunions'],
  ['formateur', 'Formateur', 'Crée ses classes virtuelles, anime les sessions et suit l’assiduité de ses apprenants'],
  ['admin', 'Administrateur', 'Voit et gère toutes les salles de réunions, les comptes et les paramètres'],
];
const STATUT = { actif: ['Actif', '#2F6A17'], invitation: ['Invitation envoyée', '#8A3707'], desactive: ['Désactivé', '#616161'] };
const EMPTY = { nom: '', identifiant: '', email: '', role: 'membre' };

export default function Users() {
  const { user: me } = useAuth();
  const confirm = useConfirm();
  const [users, setUsers] = useState([]);
  const [q, setQ] = useState('');
  const [form, setForm] = useState(EMPTY);
  const [edit, setEdit] = useState(null);
  const [err, setErr] = useState('');
  const [ok, setOk] = useState('');

  const load = () => api.get('/api/admin/users').then(setUsers).catch((e) => setErr(e.message));
  // Suppression définitive : ses salles de réunions et ses classes passent à l'administrateur connecté
  const supprimer = async (u) => {
    if (!(await confirm({
      titre: `Supprimer le compte de ${u.nom} ?`,
      message: `${u.email} ne pourra plus se connecter et le compte est effacé. Ses salles de réunions et ses classes virtuelles vous sont transférées (réunions, enregistrements et apprenants conservés). Ses inscriptions comme apprenant restent valables par son adresse e-mail. Cette action ne peut pas être annulée : pour une interruption temporaire, désactivez plutôt le compte.`,
      confirmer: 'Supprimer le compte', danger: true
    }))) return;
    setErr('');
    try {
      const r = await api.del(`/api/admin/users/${u.id}`);
      const repris = [r.salles_reprises && `${r.salles_reprises} salle${r.salles_reprises > 1 ? 's' : ''} de réunions`,
        r.classes_reprises && `${r.classes_reprises} classe${r.classes_reprises > 1 ? 's' : ''}`].filter(Boolean);
      flash(`Compte de ${u.nom} supprimé.${repris.length ? ` Repris par vous : ${repris.join(' et ')}.` : ''}`);
      load();
    } catch (ex) { setErr(ex.message); }
  };
  useEffect(() => { load(); }, []);

  const shown = useMemo(() => users.filter((u) => `${u.nom} ${u.identifiant} ${u.email}`.toLowerCase().includes(q.toLowerCase())), [users, q]);
  const flash = (t) => { setOk(t); setErr(''); setTimeout(() => setOk(''), 3000); };

  const create = async (e) => {
    e.preventDefault();
    const role = ROLES.find(([k]) => k === form.role)[1];
    if (!(await confirm({ titre: `Créer le compte de ${form.nom} ?`, message: `Rôle : ${role}. Un lien d’activation sera envoyé à ${form.email} pour choisir le mot de passe.`, confirmer: 'Créer le compte' }))) return;
    try {
      await api.post('/api/admin/users', form);
      setForm(EMPTY);
      flash('Compte créé : un lien d’activation a été envoyé par e-mail.');
      load();
    } catch (ex) { setErr(ex.message); }
  };
  const patch = async (u, body, msg) => {
    try { await api.patch(`/api/admin/users/${u.id}`, body); flash(msg); load(); setEdit(null); } catch (ex) { setErr(ex.message); }
  };
  const resend = async (u) => {
    const invite = u.statut === 'invitation';
    if (!(await confirm({ titre: invite ? `Renvoyer l’invitation à ${u.nom} ?` : `Envoyer un lien de mot de passe à ${u.nom} ?`, message: invite ? `Un nouveau lien d’activation, valable 72 heures, sera envoyé à ${u.email}.` : `Un lien pour choisir un nouveau mot de passe, valable 72 heures, sera envoyé à ${u.email}. L’ancien mot de passe reste valable tant que le lien n’est pas utilisé.`, confirmer: 'Envoyer' }))) return;
    try { await api.post(`/api/admin/users/${u.id}/activation`); flash(`Nouveau lien envoyé à ${u.email}.`); } catch (ex) { setErr(ex.message); }
  };
  const nbAdmin = users.filter((u) => u.role === 'admin').length;

  return (
    <>
      <div className="page-head">
        <div><h1>Comptes</h1><p>{users.length} comptes · {nbAdmin} administrateur{nbAdmin > 1 ? 's' : ''} · les invités externes n’ont pas de compte</p></div>
        <input className="input" style={{ minWidth: 280 }} placeholder="Rechercher un nom ou un identifiant" aria-label="Rechercher" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {err && <div className="error" role="alert">{err}</div>}
      {ok && <div className="notice" role="status">{ok}</div>}
      <div className="row">
        <section className="card flush wide">
          <table className="t">
            <thead><tr><th>Nom</th><th>Rôle</th><th>Statut</th><th>Dernière connexion</th><th>Actions</th></tr></thead>
            <tbody>
              {shown.map((u) => (
                <tr key={u.id}>
                  <td><b>{u.nom}</b><span className="sub">{u.email}</span></td>
                  <td>
                    {edit === u.id ? (
                      <select className="input" style={{ height: 34 }} defaultValue={u.role} autoFocus onBlur={() => setEdit(null)} onChange={async (e) => {
                        const r = e.target.value;
                        const label = ROLES.find(([k]) => k === r)[1];
                        if (await confirm({ titre: `Passer ${u.nom} en ${label.toLowerCase()} ?`, message: ROLES.find(([k]) => k === r)[2] + '.', confirmer: 'Changer le rôle' })) patch(u, { role: r }, 'Rôle modifié.');
                        else setEdit(null);
                      }}>
                        {ROLES.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
                      </select>
                    ) : <span className={`badge role-${u.role}`}>{ROLE_LABEL[u.role]}</span>}
                  </td>
                  <td style={{ color: STATUT[u.statut][1], fontWeight: 600, fontSize: 12 }}>{STATUT[u.statut][0]}</td>
                  <td>{fmt.relatif(u.derniere_connexion)}</td>
                  <td>
                    <select className="input" style={{ height: 34, fontSize: 13, width: 112, padding: '0 6px' }} aria-label={`Actions pour ${u.nom}`} value=""
                      onChange={(e) => { const a = e.target.value; e.target.value = '';
                        if (a === 'role') setEdit(u.id);
                        if (a === 'lien') resend(u);
                        if (a === 'off') confirm({ titre: `Désactiver le compte de ${u.nom} ?`, message: 'La personne ne pourra plus se connecter. Ses salles de réunions et l’historique sont conservés ; vous pourrez réactiver le compte plus tard.', confirmer: 'Désactiver', danger: true })
                          .then((ok) => ok && patch(u, { actif: false }, 'Compte désactivé.'));
                        if (a === 'del') supprimer(u);
                        if (a === 'on') confirm({ titre: `Réactiver le compte de ${u.nom} ?`, message: 'La personne pourra de nouveau se connecter avec son mot de passe.', confirmer: 'Réactiver' })
                          .then((ok) => ok && patch(u, { actif: true }, 'Compte réactivé.')); }}>
                      <option value="">Actions…</option>
                      {u.id !== me.id && <option value="role">Changer le rôle</option>}
                      {u.statut !== 'desactive' && <option value="lien">{u.statut === 'invitation' ? 'Renvoyer l’invitation' : 'Envoyer un lien de mot de passe'}</option>}
                      {u.id !== me.id && u.statut !== 'desactive' && <option value="off">Désactiver</option>}
                      {u.statut === 'desactive' && <option value="on">Réactiver</option>}
                      {u.id !== me.id && <option value="del">Supprimer le compte</option>}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        <form className="card" onSubmit={create}>
          <h2>Nouveau compte</h2>
          <label className="field">Nom complet<input placeholder="Prénom Nom" value={form.nom} onChange={(e) => setForm({ ...form, nom: e.target.value })} required minLength={2} /></label>
          <label className="field">Identifiant<input placeholder="prenom.nom" value={form.identifiant} pattern="[a-z0-9._\-]+" title="minuscules, chiffres, point, tiret" onChange={(e) => setForm({ ...form, identifiant: e.target.value.toLowerCase() })} required /></label>
          <label className="field">Adresse e-mail<input type="email" placeholder="prenom.nom@opendevops-groupe.net" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required /></label>
          <fieldset style={{ border: 0, margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 8 }}>
            <legend style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>Rôle</legend>
            {ROLES.map(([k, t, d]) => (
              <label key={k} className="radio-role"><input type="radio" name="role" checked={form.role === k} onChange={() => setForm({ ...form, role: k })} />
                <span><b>{t}</b><span className="help" style={{ display: 'block' }}>{d}</span></span></label>
            ))}
          </fieldset>
          <p className="help" style={{ margin: 0 }}>Un lien d’activation est envoyé par e-mail : la personne choisit elle-même son mot de passe.</p>
          <button className="btn primary">Créer le compte</button>
        </form>
      </div>
    </>
  );
}
