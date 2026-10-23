// Synthetic reports are supplied by the isolated browser test's API routes.
import { createRoot } from 'react-dom/client';
import { useEffect, useState } from 'react';
import { ReportsView } from '../../src/features/research/report-library';
import { API } from '../../src/shared/api-client';
import '../../src/shared/styles/dashboard.css';
import '../../src/shared/styles/fonts.css';
import '../../src/features/research/report-reader.css';

function ReaderFixture() {
  const [reports, setReports] = useState<Record<string, unknown>[]>([]);
  const [message, setMessage] = useState('');
  const reload = async (notice: string) => {
    const response = await fetch(`${API}/reports`);
    const data = await response.json();
    setReports(data.items);
    setMessage(notice);
  };
  useEffect(() => {
    void reload('');
  }, []);
  return (
    <main className="p-4 md:p-6 min-w-0">
      <header className="flex items-center justify-between gap-3 mb-5">
        <h1 className="text-xl font-bold text-slate-900">研報工作台</h1>
        <span className="text-xs text-slate-500">介面驗證資料</span>
      </header>
      {message && <output className="sr-only">{message}</output>}
      <ReportsView
        reports={reports}
        reloadAfter={reload}
        onImportThemes={() => setMessage('已匯入主題')}
      />
    </main>
  );
}

createRoot(document.getElementById('root')!).render(<ReaderFixture />);
