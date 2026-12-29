import { useEffect, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { api } from '../api.js';
import { useAuth } from '../auth.jsx';
import { Marque } from '../components/Layout.jsx';

const POINTS = [
  { titre: 'Salles de réunions permanentes ou programmées', texte: 'Invitation, rappel et fichier d’agenda envoyés aux participants.', court: 'Invitation, rappel et agenda envoyés.',
    icone: <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M16 3v4M8 3v4M3 10h18" /></> },
  { titre: 'Invités extérieurs par lien', texte: 'Sans compte, avec un code d’accès et une salle d’attente.', court: 'Code d’accès et salle d’attente.',
    icone: <><path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7" /><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7" /></> },
  { titre: 'Modération et enregistrement', texte: 'L’organisateur admet, coupe un micro, partage l’écran ou enregistre.', court: 'Admettre, couper un micro, enregistrer.',
    icone: <><path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z" /><path d="M9 12l2 2 4-4" /></> },
];

function Hero() {
  return (
    <section className="hero">
      <Marque />
      <div className="hero-texte">
        <h1>Vos réunions,<br className="br-large" /> sur vos serveurs.</h1>
        <p><span className="hero-court">La visioconférence interne d’OpenDevOps.</span><span className="hero-long"> Le son et la vidéo ne passent que par nos serveurs.</span></p>
        <ul className="hero-points">
          {POINTS.map((p) => (
            <li key={p.titre}>
              <span className="hero-picto" aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#FFB27A" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">{p.icone}</svg></span>
              <span><b>{p.titre}</b><span className="point-long">{p.texte}</span><span className="point-court">{p.court}</span></span>
            </li>
          ))}
        </ul>
      </div>
      <div className="hero-pied"><span>© OpenDevOps</span><span>OpenDevOps Meet</span></div>
    </section>
  );
}

function CarteInvite() {
  return (
    <div className="carte-invite">
      <span className="carte-invite-picto" aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#2F6A17" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="6" width="12" height="12" rx="2" /><path d="M15 10l6-3v10l-6-3" /></svg></span>
      <span><b>Vous êtes invité à une réunion ?</b><span>Ouvrez le lien reçu par e-mail : aucun compte n’est nécessaire.</span></span>
    </div>
  );
}

function MotDePasse({ value, onChange, autoComplete = 'current-password', minLength }) {
  const [voir, setVoir] = useState(false);
  return (
    <span className="mdp">
      <input type={voir ? 'text' : 'password'} autoComplete={autoComplete} minLength={minLength} value={value} onChange={onChange} required />
      <button type="button" onClick={() => setVoir((v) => !v)} aria-pressed={voir}>{voir ? 'Masquer' : 'Afficher'}</button>
    </span>
  );
}

export function Login() {
  const { login, user } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const [ident, setIdent] = useState('');
  const [pw, setPw] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const suite = params.get('suite') || '/';

  useEffect(() => { if (user) nav(suite, { replace: true }); }, [user, nav, suite]);

  const submit = async (e) => {
    e.preventDefault();
    setErr(''); setBusy(true);
    try {
      await login(ident, pw);
      nav(suite, { replace: true });
    } catch (ex) { setErr(ex.message); } finally { setBusy(false); }
  };

  return (
    <div className="auth">
      <Hero />
      <main className="form">
        <div className="form-pile">
          <form onSubmit={submit}>
            <div className="form-tete">
              <h2>Connexion</h2>
              <p>Espace réservé aux membres d’OpenDevOps.</p>
            </div>
            {err && <div className="error" role="alert">{err}</div>}
            <label className="field">Identifiant ou adresse e-mail
              <input autoComplete="username" placeholder="prenom.nom" value={ident} onChange={(e) => setIdent(e.target.value)} required autoFocus />
            </label>
            <label className="field">Mot de passe
              <MotDePasse value={pw} onChange={(e) => setPw(e.target.value)} />
            </label>
            <button className="btn primary block" disabled={busy}>{busy ? 'Connexion…' : 'Se connecter'}</button>
            <p className="help">Mot de passe oublié ? Un administrateur vous envoie un nouveau lien d’activation.</p>
          </form>
          <CarteInvite />
        </div>
      </main>
    </div>
  );
}

export function Activate() {
  const { token } = useParams();
  const { setUser } = useAuth();
  const nav = useNavigate();
  const [info, setInfo] = useState(null);
  const [err, setErr] = useState('');
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');

  useEffect(() => {
    api.get(`/api/auth/activation/${token}`).then(setInfo).catch((e) => setErr(e.message));
  }, [token]);

  const submit = async (e) => {
    e.preventDefault();
    if (pw !== pw2) { setErr('Les deux mots de passe diffèrent.'); return; }
    try {
      setUser(await api.post(`/api/auth/activation/${token}`, { mot_de_passe: pw }));
      nav('/', { replace: true });
    } catch (ex) { setErr(ex.message); }
  };

  return (
    <div className="auth">
      <Hero />
      <main className="form">
        <div className="form-pile">
        <form onSubmit={submit}>
          <div className="form-tete">
            <h2>Choisir mon mot de passe</h2>
            {info && <p>Bonjour {info.nom}. Votre identifiant : <b>{info.identifiant}</b></p>}
          </div>
          {err && <div className="error" role="alert">{err}</div>}
          {info && <>
            <label className="field">Nouveau mot de passe
              <MotDePasse autoComplete="new-password" minLength={10} value={pw} onChange={(e) => setPw(e.target.value)} />
              <span className="help">10 caractères minimum.</span>
            </label>
            <label className="field">Confirmation
              <MotDePasse autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} />
            </label>
            <button className="btn primary block">Activer mon compte</button>
          </>}
        </form>
        </div>
      </main>
    </div>
  );
}
