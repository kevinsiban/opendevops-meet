import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import AdminClasses from './admin/AdminClasses.jsx';
import AdminRooms from './admin/AdminRooms.jsx';
import Dashboard from './admin/Dashboard.jsx';
import History from './admin/History.jsx';
import Settings from './admin/Settings.jsx';
import Users from './admin/Users.jsx';
import { AuthProvider, RequireAuth } from './auth.jsx';
import { ConfirmProvider } from './components/Dialog.jsx';
import { AdminLayout, UserLayout } from './components/Layout.jsx';
import { GuestJoin, MemberJoin } from './pages/Join.jsx';
import { Activate, Login } from './pages/Login.jsx';
import PageEnvoi from './components/Envois.jsx';
import Affectation from './pages/Affectation.jsx';
import Classe, { FeuilleEmargement } from './pages/Classe.jsx';
import ClasseAcces from './pages/ClasseAcces.jsx';
import ClasseForm from './pages/ClasseForm.jsx';
import Classes from './pages/Classes.jsx';
import ImportApprenants from './pages/ImportApprenants.jsx';
import RapportEnvois from './pages/RapportEnvois.jsx';
import RoomForm from './pages/RoomForm.jsx';
import Rooms from './pages/Rooms.jsx';
import '@fontsource/inter/400.css';
import '@fontsource/inter/500.css';
import '@fontsource/inter/600.css';
import '@fontsource/space-grotesk/600.css';
import '@fontsource/space-grotesk/700.css';
import './styles.css';

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <ConfirmProvider>
        <Routes>
          <Route path="/connexion" element={<Login />} />
          <Route path="/activer/:token" element={<Activate />} />
          <Route path="/i/:token" element={<GuestJoin />} />
          <Route path="/c/:token" element={<ClasseAcces />} />
          <Route path="/classes/:id/emargement/:seance" element={<RequireAuth><FeuilleEmargement /></RequireAuth>} />
          <Route path="/reunion/:id" element={<RequireAuth><MemberJoin /></RequireAuth>} />
          <Route element={<RequireAuth><UserLayout /></RequireAuth>}>
            <Route index element={<Rooms />} />
            <Route path="/salons/nouveau" element={<RequireAuth role="organisateur"><RoomForm /></RequireAuth>} />
            <Route path="/salons/:id/modifier" element={<RequireAuth role="organisateur"><RoomForm /></RequireAuth>} />
            <Route path="/classes" element={<Classes />} />
            <Route path="/classes/nouvelle" element={<RequireAuth role="formateur"><ClasseForm /></RequireAuth>} />
            <Route path="/classes/:id" element={<Classe />} />
            <Route path="/classes/:id/modifier" element={<RequireAuth role="formateur"><ClasseForm /></RequireAuth>} />
            <Route path="/classes/:id/affectation" element={<Affectation />} />
            <Route path="/classes/:id/import" element={<ImportApprenants />} />
            <Route path="/classes/:id/envois" element={<RapportEnvois />} />
            <Route path="/envois/:id" element={<PageEnvoi />} />
          </Route>
          <Route path="/admin" element={<RequireAuth role="admin"><AdminLayout /></RequireAuth>}>
            <Route index element={<Dashboard />} />
            <Route path="salons" element={<AdminRooms />} />
            <Route path="salons/nouveau" element={<RoomForm adminBack />} />
            <Route path="salons/:id/modifier" element={<RoomForm adminBack />} />
            <Route path="classes" element={<AdminClasses />} />
            <Route path="comptes" element={<Users />} />
            <Route path="historique" element={<History />} />
            <Route path="parametres" element={<Settings />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </ConfirmProvider>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
);
