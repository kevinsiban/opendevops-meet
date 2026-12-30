import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api, fmt } from '../api.js';

// File d'envoi des e-mails : barre de progression d'un lot, bandeau des envois en cours
// (fiche d'une classe, salle de réunion, liste des salles), et suivi détaillé (page /envois/:id).

const ETAT = {
  planifie: ['Programmé', 'prog'],
  en_cours: ['Envoi en cours', 'live'],
  pause: ['En pause', 'prog'],
  annule: ['Annulé', ''],
  termine: ['Terminé', 'presence-ok'],
};

export const restant = (s) => (!s ? '' : s < 60 ? `environ ${s} s restantes` : `environ ${Math.round(s / 60)} min restantes`);

// Barre segmentée : envoyés, en échec, en cours, en file
export function BarreEnvoi({ lot, fine = false }) {
  const t = lot.total || 1;
  const part = (n) => `${(100 * n) / t}%`;
  const echecs = lot.echecs + lot.reessais;
  return (
    <div className={`barre-envoi ${fine ? 'fine' : ''}`} role="progressbar" aria-valuemin={0} aria-valuemax={lot.total}
      aria-valuenow={lot.envoyes} aria-label={`${lot.envoyes} e-mails envoyés sur ${lot.total}`}>
      <i className="ok" style={{ width: part(lot.envoyes) }} />
      <i className="ko" style={{ width: part(echecs) }} />
      <i className="cours" style={{ width: part(lot.en_cours) }} />
    </div>
  );
}

// Suit un lot (ou une liste) tant qu'un envoi est actif : 1,5 s pendant l'envoi, 10 s au repos.
function useSondage(charger, actif, deps) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');
  const t = useRef(null);
  useEffect(() => {
    let fini = false;
    const tour = async () => {
      try {
        const d = await charger();
        if (fini) return;
        setData(d); setErr('');
        t.current = setTimeout(tour, actif(d) ? 1500 : 10000);
      } catch (e) {
        if (!fini) { setErr(e.message); t.current = setTimeout(tour, 10000); }
      }
    };
    tour();
    return () => { fini = true; clearTimeout(t.current); };
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return [data, setData, err];
}

const actifs = (lots) => (lots || []).some((l) => l.etat === 'en_cours');

// Bandeau des envois programmés, en cours (et du dernier terminé dans la minute) : classeId, roomId, ou mes envois.
// rafraichir : changer sa valeur recharge le bandeau tout de suite (après un envoi).
// onFin : appelé quand un envoi suivi se termine (pour recharger la page : « prévenu le … »).
export function BandeauEnvois({ classeId, roomId, rafraichir = 0, onFin }) {
  const q = classeId ? `classe_id=${classeId}` : roomId ? `room_id=${roomId}` : '';
  const [tour, setTour] = useState(0);  // relance le suivi rapproché après une action
  const [lots] = useSondage(() => api.get(`/api/envois?${q}`), actifs, [q, rafraichir, tour]);
  const [err, setErr] = useState('');
  const suivis = useRef(new Set());
  useEffect(() => {
    if (!lots) return;
    const encore = new Set(lots.filter((l) => ['planifie', 'en_cours', 'pause'].includes(l.etat)).map((l) => l.id));
    const finis = [...suivis.current].some((id) => !encore.has(id));
    suivis.current = encore;
    if (finis) onFin?.();
  }, [lots]); // eslint-disable-line react-hooks/exhaustive-deps
  const action = async (l, quoi) => {
    setErr('');
    try { await api.post(`/api/envois/${l.id}/${quoi}`); setTour((n) => n + 1); } catch (e) { setErr(e.message); }
  };
  const recents = (lots || []).filter((l) => l.etat === 'planifie' || l.etat === 'en_cours' || l.etat === 'pause'
    || (l.fini_le && Date.now() - new Date(l.fini_le).getTime() < 60000) || (l.etat === 'termine' && l.echecs > 0
      && Date.now() - new Date(l.fini_le).getTime() < 3600000));
  if (!recents.length) return err ? <div className="error" role="alert">{err}</div> : null;
  return (
    <div className="bandeau-envois">
      {err && <div className="error" role="alert">{err}</div>}
      {recents.filter((l) => l.etat === 'planifie').map((l) => (
        <div key={l.id} className="bandeau-envoi planifie">
          <div className="bandeau-envoi-texte">
            <b>{l.libelle}</b>
            <span className="muted small">{l.total} e-mail{l.total > 1 ? 's' : ''} programmé{l.total > 1 ? 's' : ''} pour {fmt.date(l.planifie_le)}</span>
          </div>
          <span className="acts">
            <button className="btn small" onClick={() => action(l, 'lancer')}>Envoyer maintenant</button>
            <button className="btn small" onClick={() => action(l, 'annuler')}>Annuler l’envoi</button>
            <Link className="btn small" to={`/envois/${l.id}`}>Détail</Link>
          </span>
        </div>
      ))}
      {recents.filter((l) => l.etat !== 'planifie').slice(0, 3).map((l) => (
        <div key={l.id} className="bandeau-envoi">
          <div className="bandeau-envoi-texte">
            <b>{l.libelle}</b>
            <span className="muted small">
              {l.envoyes} / {l.total} envoyé{l.envoyes > 1 ? 's' : ''}
              {l.reessais ? ` · ${l.reessais} nouvel essai prévu` : ''}{l.echecs ? ` · ${l.echecs} en échec` : ''}
              {l.etat === 'pause' ? ' · en pause' : ''}{l.etat === 'en_cours' && l.reste_s ? ` · ${restant(l.reste_s)}` : ''}
            </span>
          </div>
          <BarreEnvoi lot={l} fine />
          <Link className="btn small" to={`/envois/${l.id}`}>Suivre l’envoi</Link>
        </div>
      ))}
    </div>
  );
}

const STATUT_MSG = {
  planifie: () => 'Programmé',
  file: (m) => (m.essais ? `Échec · essai ${m.essais}${m.prochain_essai ? `, nouvel essai à ${fmt.time(m.prochain_essai)}` : ''}` : 'En file'),
  cours: () => 'En cours d’envoi',
  envoye: (m) => `Envoyé à ${fmt.time(m.envoye_le)}${m.essais > 1 ? ` (essai ${m.essais})` : ''}`,
  echec: (m) => `Non remis après ${m.essais} essai${m.essais > 1 ? 's' : ''}`,
  annule: () => 'Annulé',
};
const CLASSE_MSG = { file: '', cours: 'live', envoye: 'presence-ok', echec: 'presence-absent', annule: '' };

// Page de suivi d'un lot
export function SuiviEnvoi({ lotId }) {
  const [lot, setLot, err] = useSondage(() => api.get(`/api/envois/${lotId}`), (d) => d?.etat === 'en_cours', [lotId]);
  const [filtre, setFiltre] = useState('tous');
  const [tout, setTout] = useState(false);
  const [msg, setMsg] = useState('');
  if (err && !lot) return <div className="error">{err}</div>;
  if (!lot) return <div className="waiting"><div className="spinner" /></div>;
  const action = async (quoi) => {
    setMsg('');
    try { setLot(await api.post(`/api/envois/${lot.id}/${quoi}`)); } catch (e) { setMsg(e.message); }
  };
  const msgs = lot.messages.filter((m) => filtre === 'tous' || (filtre === 'echec' ? m.statut === 'echec' || (m.statut === 'file' && m.essais) : m.statut === filtre));
  const liste = tout ? msgs : msgs.slice(0, 12);
  const [libelle, badge] = ETAT[lot.etat] || [lot.etat, ''];
  const echecs = lot.echecs + lot.reessais;
  return (
    <div className="suivi-envoi">
      <Link to={lot.classe_id ? `/classes/${lot.classe_id}` : lot.room_id ? `/salons/${lot.room_id}/modifier` : '/'}
        className="small" style={{ fontWeight: 600, textDecoration: 'none' }}>
        ← {lot.classe_id ? 'Retour à la classe' : lot.room_id ? 'Retour à la salle de réunion' : 'Accueil'}
      </Link>
      <div className="page-head">
        <div>
          <h1>{lot.libelle}</h1>
          <p className="muted" style={{ margin: '4px 0 0' }}>
            Les e-mails partent par une file d’envoi, au rythme permis par le serveur de messagerie. Vous pouvez quitter cette page : l’envoi continue sur le serveur.
          </p>
        </div>
      </div>
      {msg && <div className="error" role="alert">{msg}</div>}
      <section className="card">
        <div className="card-head">
          <div>
            <span className={`badge ${badge}`}>{libelle}</span>
            <span className="muted small" style={{ marginLeft: 8 }}>
              {lot.etat === 'planifie' ? `Programmé pour ${fmt.date(lot.planifie_le)} · ` : ''}{lot.etat === 'planifie' ? 'Créé' : 'Démarré'} {fmt.short(lot.cree_le)}{lot.fini_le ? ` · terminé à ${fmt.time(lot.fini_le)}` : ''}{lot.etat === 'en_cours' && lot.reste_s ? ` · ${restant(lot.reste_s)}` : ''}
            </span>
          </div>
          <span className="acts">
            {lot.etat === 'planifie' && <button className="btn small primary" onClick={() => action('lancer')}>Envoyer maintenant</button>}
            {lot.etat === 'planifie' && <button className="btn small" onClick={() => action('annuler')}>Annuler l’envoi programmé</button>}
            {lot.etat === 'en_cours' && <button className="btn small" onClick={() => action('pause')}>Mettre en pause</button>}
            {lot.etat === 'pause' && <button className="btn small primary" onClick={() => action('reprendre')}>Reprendre</button>}
            {(lot.etat === 'en_cours' || lot.etat === 'pause') && <button className="btn small" onClick={() => action('annuler')}>Annuler les envois restants</button>}
            {lot.echecs > 0 && <button className="btn small primary" onClick={() => action('relancer')}>Relancer les {lot.echecs} échec{lot.echecs > 1 ? 's' : ''}</button>}
          </span>
        </div>
        <div className="envoi-chiffre"><b>{lot.envoyes}</b> <span>envoyé{lot.envoyes > 1 ? 's' : ''} sur {lot.total}</span><span className="envoi-pc">{lot.pourcentage} %</span></div>
        <BarreEnvoi lot={lot} />
        <div className="envoi-legende">
          <span><i className="ok" />{lot.envoyes} envoyé{lot.envoyes > 1 ? 's' : ''}</span>
          <span><i className="cours" />{lot.en_cours} en cours</span>
          <span><i className="file" />{lot.en_file - lot.reessais} en file</span>
          <span><i className="ko" />{echecs} en échec{lot.reessais ? ` (${lot.reessais} nouvel essai prévu)` : ''}</span>
          {lot.annules > 0 && <span>{lot.annules} annulé{lot.annules > 1 ? 's' : ''}</span>}
        </div>
      </section>
      <section className="card">
        <div className="card-head"><h2>Destinataires</h2>
          <div className="onglets-filtre" role="tablist">
            {[['tous', `Tous · ${lot.total}`], ['echec', `En échec · ${echecs}`], ['file', `En file · ${lot.en_file}`], ['envoye', `Envoyés · ${lot.envoyes}`]].map(([k, l]) => (
              <button key={k} role="tab" aria-selected={filtre === k} className={`onglet ${filtre === k ? 'actif' : ''}`} onClick={() => setFiltre(k)}>{l}</button>
            ))}
          </div>
        </div>
        <div className="table-wrap">
          <table className="t t-pile">
            <thead><tr><th scope="col">Destinataire</th><th scope="col">Objet</th><th scope="col">État</th></tr></thead>
            <tbody>
              {liste.map((m) => (
                <tr key={m.id}>
                  <td className="pile-plein"><b>{m.nom || m.destinataire}</b><div className="muted small">{m.destinataire}</div></td>
                  <td data-label="Objet" className="small">{m.sujet}</td>
                  <td data-label="État"><span className={`badge ${m.statut === 'file' && m.essais ? 'prog' : CLASSE_MSG[m.statut]}`}>{(lot.etat === 'planifie' && m.statut === 'file' ? STATUT_MSG.planifie : STATUT_MSG[m.statut])(m)}</span>
                    {m.erreur && m.statut !== 'envoye' && <div className="muted small">{m.erreur}</div>}</td>
                </tr>
              ))}
              {liste.length === 0 && <tr><td colSpan={3} className="muted small">Aucun destinataire dans cette catégorie.</td></tr>}
            </tbody>
          </table>
        </div>
        {msgs.length > liste.length && <button className="lien-btn" onClick={() => setTout(true)}>Voir les {msgs.length - liste.length} autres destinataires</button>}
      </section>
    </div>
  );
}

// Page /envois/:id
export default function PageEnvoi() {
  const { id } = useParams();
  return <main className="page" style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 1100 }}><SuiviEnvoi lotId={id} /></main>;
}
