import { createRoot } from 'react-dom/client';
import { RatesDashboard } from './features/dashboard/dashboard-page';
import './shared/styles/dashboard.css';
import './shared/styles/fonts.css';
import './features/research/report-reader.css';

const root = document.getElementById('root');
if (!root) throw new Error('Missing application root');
createRoot(root).render(<RatesDashboard />);
