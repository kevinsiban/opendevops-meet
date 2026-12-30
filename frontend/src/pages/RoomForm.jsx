import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api, colorFor, fromLocalInput, initials, toLocalInput } from '../api.js';
import { useConfirm } from '../components/Dialog.jsx';
import { BandeauEnvois } from '../components/Envois.jsx';
import { RecordingLine } from '../components/Recording.jsx';
import { useAuth } from '../auth.jsx';
import { ChoixArrierePlan } from './ClasseForm.jsx';

const TYPES = [
  ['permanent', 'Permanent', 'Toujours ouvert'],
  ['programme', 'Programmé', 'Date et heure fixées'],
  ['immediat', 'Immédiat', 'Fermé après usage'],
];

const OPTIONS = [
  ['salle_attente', 'Salle d’attente', 'Les invités externes attendent que l’organisateur les fasse entrer'],
  ['micros_coupes', 'Micros coupés à l’entrée', 'Chacun active son micro quand il prend la parole'],
  ['partage_ecran_tous', 'Partage d’écran pour tous', 'Sinon, réservé à l’organisateur'],
  ['enregistrement_auto', 'Enregistrement automatique', 'Démarre avec la réunion ; les participants voient l’indicateur. Fichier téléchargeable 7 jours, puis supprimé'],
];

function defaultStart() {
  const d = new Date(Date.now() + 60 * 60000);
  d.setMinutes(Math.ceil(d.getMinutes() / 15) * 15, 0, 0);
  return toLocalInput(d.toISOString());
}

export default function RoomForm({ adminBack = false }) {
  const { id } = useParams();
  const { user } = useAuth();
  const nav = useNavigate();
  const confirm = useConfirm();
  const editing = Boolean(id);
  const [room, setRoom] = useState({
    nom: '', description: '', type: 'programme', debut: defaultStart(), duree_min: 60,
    salle_attente: true, micros_coupes: true, partage_ecran_tous: true, enregistrement_auto: false, max_participants: 20, invites: [],
    arriere_plan: '',
  });
  const [saved, setSaved] = useState(null);
  const [recs, setRecs] = useState([]);
  const [annuaire, setAnnuaire] = useState([]);
  const [ajout, setAjout] = useState('');
  const [err, setErr] = useState('');
  const [ok, setOk] = useState('');
  const [busy, setBusy] = useState(false);
  const back = adminBack ? '/admin/salons' : '/';

  useEffect(() => {
    api.get('/api/annuaire').then(setAnnuaire).catch(() => {});
    if (editing) {
      api.get(`/api/rooms/${id}`).then((r) => {
        // ancien lien /salons/<numéro>/modifier : l'adresse est remplacée par la référence
        if (r.id !== id) { nav(adminBack ? `/admin/salons/${r.id}/modifier` : `/salons/${r.id}/modifier`, { replace: true }); return; }
        setSaved(r);
        api.get(`/api/rooms/${id}/recordings`).then(setRecs).catch(() => {});
        setRoom({ ...r, arriere_plan: r.arriere_plan || '', debut: toLocalInput(r.debut) || defaultStart(), invites: r.invites.map((i) => ({ email: i.email, nom: i.nom })) });
      }).catch((e) => setErr(e.message));
    }
  }, [id, editing, adminBack, nav]);

  const set = (k, v) => setRoom((r) => ({ ...r, [k]: v }));

  const addInvite = () => {
    const v = ajout.trim();
    if (!v) return;
    const member = annuaire.find((u) => u.email === v.toLowerCase() || u.nom.toLowerCase() === v.toLowerCase());
    const email = member ? member.email : v.toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { setErr('Adresse e-mail invalide : ' + v); return; }
    if (room.invites.some((i) => i.email === email)) { setAjout(''); return; }
    set('invites', [...room.invites, { email, nom: member ? member.nom : '' }]);
    setAjout(''); setErr('');
  };

  const submit = async (e) => {
    e.preventDefault();
    const n = room.invites.length;
    const ok = await confirm(editing
      ? { titre: 'Enregistrer les modifications ?', message: n ? 'Si la date, l’heure ou la durée change, les invités recevront un e-mail de mise à jour. Les nouveaux invités recevront leur invitation.' : 'Les modifications seront appliquées à la salle de réunion.', confirmer: 'Enregistrer' }
      : { titre: `Créer la salle de réunion « ${room.nom || 'sans nom'} » ?`, message: n ? `${n} invité${n > 1 ? 's' : ''} recevr${n > 1 ? 'ont' : 'a'} une invitation par e-mail avec le lien et le code d’accès.` : 'Aucun invité pour l’instant : vous pourrez en ajouter plus tard.', confirmer: n ? 'Créer et notifier' : 'Créer la salle de réunion' });
    if (!ok) return;
    setErr(''); setBusy(true);
    const body = {
      nom: room.nom, description: room.description, duree_min: Number(room.duree_min),
      salle_attente: room.salle_attente, micros_coupes: room.micros_coupes,
      partage_ecran_tous: room.partage_ecran_tous, enregistrement_auto: room.enregistrement_auto, max_participants: Number(room.max_participants),
      invites: room.invites, debut: room.type === 'programme' ? fromLocalInput(room.debut) : null,
      arriere_plan: room.arriere_plan,
    };
    try {
      if (editing) await api.patch(`/api/rooms/${id}`, body);
      else await api.post('/api/rooms', { ...body, type: room.type });
      nav(back);
    } catch (ex) { setErr(ex.message); } finally { setBusy(false); }
  };

  const remove = async () => {
    const ok = await confirm({
      titre: `Supprimer « ${room.nom} » ?`,
      message: 'La salle et tout ce qui s’y rattache sont effacés : réunions passées, présences, enregistrements et fichiers partagés. ' + (room.invites.length ? 'Les invités d’une réunion à venir recevront un e-mail d’annulation. ' : '') + 'Cette action ne peut pas être annulée.',
      confirmer: 'Supprimer la salle de réunion', danger: true,
    });
    if (!ok) return;
    try { await api.del(`/api/rooms/${id}`); nav(back); } catch (ex) { setErr(ex.message); }
  };

  const resend = async () => {
    const n = saved?.invites?.length || 0;
    if (!(await confirm({ titre: 'Renvoyer les invitations ?', message: `Les ${n} invité${n > 1 ? 's' : ''} recevr${n > 1 ? 'ont' : 'a'} de nouveau l’e-mail d’invitation, avec le lien et le code d’accès.`, confirmer: 'Renvoyer' }))) return;
    setErr(''); setOk('');
    try {
      const r = await api.post(`/api/rooms/${id}/notify`);
      setOk(`${r.total} invitation${r.total > 1 ? 's' : ''} mise${r.total > 1 ? 's' : ''} en file d’envoi : la progression s’affiche ci-dessous.`);
      setSaved(await api.get(`/api/rooms/${id}`));
    } catch (ex) { setErr(ex.message); }
  };

  const nameOf = (i) => i.nom || annuaire.find((u) => u.email === i.email)?.nom || i.email;
  const isMember = (i) => annuaire.some((u) => u.email === i.email);

  return (
    <div className={adminBack ? '' : 'page'} style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      <div>
        <Link to={back} className="small" style={{ fontWeight: 600, textDecoration: 'none' }}>← Salles de réunions</Link>
        <h1 style={{ marginTop: 6 }}>{editing ? 'Modifier la salle de réunion' : 'Créer une salle de réunion'}</h1>
      </div>
      {err && <div className="error" role="alert">{err}</div>}
      {ok && <div className="notice" role="status">{ok}</div>}
      {editing && <BandeauEnvois roomId={id} />}
      <form onSubmit={submit} className="row">
        <div className="wide" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
          <section className="card">
            <h2>Informations</h2>
            <label className="field">Nom de la salle de réunion
              <input value={room.nom} onChange={(e) => set('nom', e.target.value)} required minLength={2} maxLength={160} />
            </label>
            <label className="field">Description
              <textarea value={room.description} onChange={(e) => set('description', e.target.value)} />
            </label>
            <fieldset style={{ border: 0, padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: 8 }}>
              <legend style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>Type de salle de réunion</legend>
              <div className="grid3">
                {TYPES.map(([k, t, d]) => (
                  <label key={k} style={{ display: 'flex', gap: 10, padding: 12, borderRadius: 10, cursor: editing ? 'default' : 'pointer',
                    border: `1px solid ${room.type === k ? '#FF6600' : '#DCD8CF'}`, background: room.type === k ? '#FFF8F2' : '#fff', opacity: editing && room.type !== k ? 0.5 : 1 }}>
                    <input type="radio" name="type" checked={room.type === k} disabled={editing} onChange={() => set('type', k)} style={{ accentColor: '#FF6600' }} />
                    <span><b style={{ display: 'block', fontSize: 14 }}>{t}</b><span className="help">{d}</span></span>
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="grid2">
              {room.type === 'programme' && (
                <label className="field">Date et heure
                  <input type="datetime-local" value={room.debut} onChange={(e) => set('debut', e.target.value)} required />
                </label>
              )}
              {room.type !== 'permanent' && (
                <label className="field">Durée prévue
                  <select value={room.duree_min} onChange={(e) => set('duree_min', e.target.value)}>
                    {[15, 30, 45, 60, 90, 120, 180, 240].map((m) => <option key={m} value={m}>{m < 60 ? `${m} min` : `${m / 60} heure${m > 60 ? 's' : ''}`}</option>)}
                  </select>
                </label>
              )}
            </div>
          </section>

          <section className="card" style={{ gap: 0 }}>
            <h2 style={{ marginBottom: 6 }}>Accès et options</h2>
            {OPTIONS.map(([k, t, d]) => (
              <label key={k} className="switch-row">
                <span><b>{t}</b><span className="help">{d}</span></span>
                <input type="checkbox" role="switch" checked={room[k]} onChange={(e) => set(k, e.target.checked)} />
              </label>
            ))}
            <div className="grid2" style={{ paddingTop: 12, borderTop: '1px solid #EFEDE7' }}>
              <label className="field">Participants maximum
                <input type="number" min={2} max={500} value={room.max_participants} onChange={(e) => set('max_participants', e.target.value)} />
              </label>
              <div className="field">Code d’accès des invités
                <span className="readonly">{saved?.code_acces || 'Généré à la création'}</span>
              </div>
            </div>
            <div style={{ paddingTop: 12 }}><ChoixArrierePlan value={room.arriere_plan} onChange={(v) => set('arriere_plan', v)} /></div>
          </section>
        </div>

        <div style={{ flex: '1 1 320px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 20 }}>
          <section className="card">
            <h2>Organisateur et invités</h2>
            <div className="chips">
              <span className="person-chip"><span className="avatar" style={{ background: colorFor(saved?.organisateur?.nom || user.nom) }}>{initials(saved?.organisateur?.nom || user.nom)}</span>{saved?.organisateur?.nom || user.nom}<span className="help">organisateur</span></span>
              {room.invites.map((i) => (
                <span key={i.email} className="person-chip" title={i.email}>
                  <span className="avatar" style={{ background: colorFor(nameOf(i)) }}>{initials(nameOf(i))}</span>
                  {nameOf(i)}<span className="help">{isMember(i) ? 'membre' : 'externe'}</span>
                  <button type="button" aria-label={`Retirer ${nameOf(i)}`} onClick={() => set('invites', room.invites.filter((x) => x.email !== i.email))}>×</button>
                </span>
              ))}
            </div>
            <label className="field">Ajouter un invité (membre ou adresse e-mail externe)
              <div style={{ display: 'flex', gap: 8 }}>
                <input list="annuaire" style={{ flex: 1, minWidth: 0 }} placeholder="nom ou adresse@client.ci" value={ajout}
                  onChange={(e) => setAjout(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addInvite(); } }} />
                <button type="button" className="btn" onClick={addInvite}>Ajouter</button>
              </div>
              <datalist id="annuaire">{annuaire.map((u) => <option key={u.id} value={u.email}>{u.nom}</option>)}</datalist>
            </label>
          </section>

          <section className="card" style={{ background: '#141518', color: '#F1EFEA', border: 0 }}>
            <h2>Notification par e-mail</h2>
            {saved?.lien && <div style={{ fontFamily: 'ui-monospace, Menlo, Consolas, monospace', fontSize: 13, background: '#24262B', borderRadius: 8, padding: 12, color: '#FFB27A', wordBreak: 'break-all' }}>{saved.lien}</div>}
            {editing && saved?.invites?.length > 0 && (
              <p className="small" style={{ margin: 0, color: saved.invites.every((i) => i.notifie) ? '#9BD27A' : '#FFB27A' }}>
                {saved.invites.filter((i) => i.notifie).length} invité(s) sur {saved.invites.length} prévenu(s) par e-mail
              </p>
            )}
            <p className="small" style={{ margin: 0, lineHeight: 1.5, color: '#A3A098' }}>
              Chaque invité reçoit l’objet, la date, l’heure, le lien et le code d’accès, avec un fichier d’agenda. Un nouvel e-mail part si la date change ou si la réunion est annulée, un rappel avant le début, et un e-mail « La réunion a commencé » dès que vous la démarrez.
            </p>
            {editing && saved?.invites?.length > 0 && (
              <button type="button" className="btn small" style={{ alignSelf: 'flex-start', background: '#24262B', borderColor: '#3A3C42', color: '#F1EFEA' }} onClick={resend}>
                Renvoyer les invitations
              </button>
            )}
          </section>

          <div style={{ display: 'flex', gap: 12 }}>
            <Link to={back} className="btn" style={{ flex: 1 }}>Annuler</Link>
            <button className="btn primary" style={{ flex: 2 }} disabled={busy}>
              {editing ? 'Enregistrer' : room.invites.length ? 'Créer et notifier les invités' : 'Créer la salle de réunion'}
            </button>
          </div>
          {editing && recs.length > 0 && (
            <section className="card">
              <h2>Enregistrements</h2>
              {recs.map((r) => <RecordingLine key={r.id} r={r} />)}
              <p className="help" style={{ margin: 0 }}>Chaque enregistrement reste téléchargeable 7 jours, puis il est supprimé du serveur.</p>
            </section>
          )}
          {editing && <button type="button" className="btn danger" onClick={remove}>Supprimer la salle de réunion</button>}
        </div>
      </form>
    </div>
  );
}
