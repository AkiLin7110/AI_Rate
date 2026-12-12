import { createRoot } from 'react-dom/client';
import { RatesDashboard } from './features/dashboard/dashboard-page';
import './shared/styles/dashboard.css';
import './features/desk/desk.css';
import './shared/styles/fonts.css';
import './features/research/report-reader.css';
import './features/fx-liquidity/strategy-backtest.css';

const root = document.getElementById('root');
if (!root) throw new Error('Missing application root');
createRoot(root).render(<RatesDashboard />);
