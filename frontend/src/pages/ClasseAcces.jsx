// Apprenant externe : /c/:token (lien personnel reçu par e-mail). Pas de compte, pas de code,
// pas de salle d'attente : le lien identifie l'apprenant et sert à compter sa présence.
import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { api } from '../api.js';
import { Marque } from '../components/Layout.jsx';
import { Apercu, Fin, MeetingRoom, useAppareils } from '../components/Meeting.jsx';
import { useEffet } from '../effets.js';
import { VueApprenant } from './Classe.jsx';

export default function ClasseAcces() {
  const { token } = useParams();
  const [c, setC] = useState(null);
  const [err, setErr] = useState('');
  const [seance, setSeance] = useState(null);   // session choisie : écran avant d'entrer
  const [conn, setConn] = useState(null);
  const [choices, setChoices] = useState(null);
  const [fin, setFin] = useState(null);
  const app = useAppareils({ micOff: true });
  const effet = useEffet({ cle: `classe-${token}`, defaut: seance?.arriere_plan || '', externe: true, attendre: !seance });

  const charger = () => api.get(`/api/acces-classe/${token}`).then(setC).catch((e) => setErr(e.message));
  useEffect(() => {
    charger();
    const t = setInterval(() => { if (!conn) charger(); }, 20000);
    return () => clearInterval(t);
  }, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  const entrer = async (e) => {
    e?.preventDefault();
    setErr('');
    try {
      const r = await api.post(`/api/acces-classe/${token}/seances/${seance.id}/rejoindre`);
      setChoices(app.choix(c.moi.nom)); setConn(r);
    } catch (ex) { setErr(ex.message); }
  };

  if (err && !c) {
    return (
      <div className="prejoin-page"><header className="topbar simple"><Marque /></header>
        <main className="fin"><section className="fin-carte"><h1>Lien non valable</h1><p>{err}</p><p className="muted">Demandez un nouveau lien à votre formateur.</p></section></main></div>
    );
  }
  if (!c) return <div className="waiting"><div className="spinner" /></div>;
  const titre = seance ? `${c.nom} · session ${seance.numero}` : c.nom;
  if (fin) {
    return <Fin info={fin} titre={titre} organisateur={c.formateur} invite
      rejoindre={fin.raison !== 'terminee' ? () => { setFin(null); entrer(); } : null}
      actions={<button className="btn grand" onClick={() => { setFin(null); setSeance(null); charger(); }}>Retour à ma classe</button>} />;
  }
  if (conn && choices) {
    return <MeetingRoom conn={conn} title={titre} roomId={seance.id} manage={false} choices={choices} depuis={conn.salon?.en_cours_depuis}
      effet={effet} onLeave={(i) => { setConn(null); setFin(i); charger(); }} />;
  }
  if (seance) {
    return (
      <div className="prejoin-page">
        <header className="topbar simple"><Marque /><button className="btn" onClick={() => setSeance(null)}>Ma classe</button></header>
        <main className="prejoin">
          <Apercu app={app} nom={c.moi.nom} effet={effet} />
          <form className="prejoin-carte" onSubmit={entrer}>
            {err && <div className="error" role="alert">{err}</div>}
            <div className="prejoin-tete">
              <span className="eyebrow">Classe virtuelle</span>
              <h1>{titre}</h1>
              <p>Formateur : {c.formateur}</p>
            </div>
            <div className="field">Vous entrez sous le nom<span className="readonly">{c.moi.nom}</span></div>
            <p className="help">Mode cours : votre micro et votre caméra restent coupés. Levez la main pour demander la parole.</p>
            <button className="btn primary block grand">Rejoindre la session</button>
          </form>
        </main>
      </div>
    );
  }
  return (
    <div>
      <header className="topbar simple"><Marque /><span className="small muted">{c.moi.nom} · lien personnel</span></header>
      {err && <div className="page"><div className="error">{err}</div></div>}
      <VueApprenant c={c} rejoindre={(s) => setSeance(s)} />
    </div>
  );
}
