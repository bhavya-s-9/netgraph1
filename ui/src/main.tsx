import React from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import './styles.css';

import { Shell } from './components/shell/Shell';
import { applyTheme, readTheme } from './lib/theme';

import { ChatPage } from './routes/ChatPage';
import { DashboardPage } from './routes/DashboardPage';
import { FaultQueuePage } from './routes/FaultQueuePage';
import { TopologyPage } from './routes/Topology';
import { EntityProvider } from './components/entity/EntityContext';
import { EntityDrawer } from './components/entity/EntityDrawer';

applyTheme(readTheme());

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 5_000, retry: 1 } },
});

function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<DashboardPage />} />
      <Route path="/faults" element={<FaultQueuePage />} />
      <Route path="/chat" element={<ChatPage />} />
      <Route path="/chat/:discussionId" element={<ChatPage />} />
      <Route path="/topology" element={<TopologyPage />} />
      {/* Back-compat: old routes redirect into the unified chat */}
      <Route path="/presales" element={<Navigate to="/chat?agent=feasibility" replace />} />
      <Route path="/whatif" element={<Navigate to="/chat" replace />} />
      <Route path="/postsales" element={<Navigate to="/chat?agent=postsales" replace />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

function App() {
  return (
    <EntityProvider>
      <Shell>
        <AppRoutes />
      </Shell>
      <EntityDrawer />
    </EntityProvider>
  );
}

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>
);
