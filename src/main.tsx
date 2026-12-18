import { StrictMode, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Navigate, Link, Route, Routes, useLocation } from 'react-router-dom';
import './style.css';
import { StudioProvider } from './state';
import { AuthProvider } from './auth';
import { CommandPaletteProvider } from './components/CommandPalette';
import { Footer, Header, PageTransition } from './components/Layout';
import Home from './pages/Home';
import Workspace from './pages/Workspace';
import Devices from './pages/Devices';
import DeviceWorkspace from './pages/DeviceWorkspace';
import Experiments from './pages/Experiments';
import Team from './pages/Team';
import Lab from './pages/Lab';
import Join from './pages/Join';
import FiziPage from './pages/FiziPage';
import { FiziProvider } from './fizi/store';
import { FiziMascot, MascotProvider } from './fizi/FiziMascot';

function NotFound() {
  return (
    <section className="wrap py-32">
      <p className="eyebrow">404</p>
      <h1 className="display mt-5 text-[clamp(44px,6.5vw,96px)]">Page not found.</h1>
      <Link to="/" className="btn-ink mt-8">
        Back home
      </Link>
    </section>
  );
}

function Providers({ children }: { children: ReactNode }) {
  return (
    <AuthProvider>
      <StudioProvider>
        <FiziProvider>
          <MascotProvider>
            <CommandPaletteProvider>{children}</CommandPaletteProvider>
          </MascotProvider>
        </FiziProvider>
      </StudioProvider>
    </AuthProvider>
  );
}

function App() {
  const location = useLocation();
  return (
    <Providers>
      <div className="flex min-h-svh flex-col">
        <Header />
        <div className="flex-1">
          <PageTransition>
            <Routes location={location}>
              <Route path="/" element={<Home />} />
              <Route path="/workspace" element={<Workspace />} />
              <Route path="/fizi" element={<FiziPage />} />
              <Route path="/devices" element={<Devices />} />
              <Route path="/devices/:id" element={<DeviceWorkspace />} />
              <Route path="/experiments" element={<Experiments />} />
              <Route path="/benchmarks" element={<Navigate replace to={'/experiments' + location.search} />} />
              <Route
                path="/exports"
                element={<Navigate replace to={'/experiments' + location.search + '#exports'} />}
              />
              <Route path="/team" element={<Team />} />
              <Route path="/lab" element={<Lab />} />
              <Route path="/lab/game" element={<Navigate replace to="/lab" />} />
              <Route path="/join" element={<Join />} />
              <Route path="*" element={<NotFound />} />
            </Routes>
          </PageTransition>
        </div>
        <Footer />
      </div>
      <FiziMascot />
    </Providers>
  );
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter basename={import.meta.env.BASE_URL.replace(/\/$/, '') || '/'}>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
