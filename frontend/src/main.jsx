import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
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
          <Route path="/reunion/:id" element={<RequireAuth><MemberJoin /></RequireAuth>} />
          <Route element={<RequireAuth><UserLayout /></RequireAuth>}>
            <Route index element={<Rooms />} />
            <Route path="/salons/nouveau" element={<RequireAuth role="organisateur"><RoomForm /></RequireAuth>} />
            <Route path="/salons/:id/modifier" element={<RequireAuth role="organisateur"><RoomForm /></RequireAuth>} />
          </Route>
          <Route path="/admin" element={<RequireAuth role="admin"><AdminLayout /></RequireAuth>}>
            <Route index element={<Dashboard />} />
            <Route path="salons" element={<AdminRooms />} />
            <Route path="salons/nouveau" element={<RoomForm adminBack />} />
            <Route path="salons/:id/modifier" element={<RoomForm adminBack />} />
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
