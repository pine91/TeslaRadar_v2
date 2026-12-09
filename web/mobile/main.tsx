import { useState } from 'react';
import { createRoot } from 'react-dom/client';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import './mobile.css';

const library = import.meta.glob<string>('../../reports/*.md', {
  eager: true,
  query: '?raw',
  import: 'default',
});
const reports = Object.entries(library).flatMap(([path, text]) => {
  const date = path.match(/\/(\d{4}-\d{2}-\d{2})\.md$/)?.[1];
  return date ? [{ date, text: text.replace(/\r\n/g, '\n') }] : [];
}).sort((a, b) => b.date.localeCompare(a.date));

const benchmarks = [
  { symbol: 'TSLA', name: 'Tesla', currency: '$' },
  { symbol: '^IXIC', name: 'Nasdaq Composite', currency: '' },
  { symbol: '^GSPC', name: 'S&P 500', currency: '' },
];

function Report({ text }: { text: string }) {
  const [intro, ...body] = text.split(/^## /m);
  const sections = body.map((section) => {
    const end = section.indexOf('\n');
    return { title: section.slice(0, end).trim(), content: section.slice(end + 1) };
  });
  const market = sections.find(({ title }) => title === '미국 정규장')?.content ?? '';
  const sessionDate = market.match(/거래일 (\d{4}-\d{2}-\d{2})/)?.[1];
  const observation = intro.split('\n').find((line) => line.startsWith('뉴스 관측 구간'));

  return <>
    <section className="market" aria-labelledby="market-heading">
      <div className="market-head">
        <h2 id="market-heading">미국 정규장</h2>
        <p>{sessionDate ?? '거래일 미확인'}</p>
      </div>
      <ul className="quotes">
        {benchmarks.map(({ symbol, name, currency }) => {
          const row = market.split('\n').find((line) => line.startsWith('| [' + symbol + ']'));
          const [, , , close, change] = row?.split('|').map((cell) => cell.trim()) ?? [];
          const tone = change?.startsWith('-') ? 'down' : change?.startsWith('+') ? 'up' : '';
          return <li key={symbol}>
            <div className="symbol"><strong>{name}</strong><small>{symbol}</small></div>
            <strong className="close">{close && /^\d/.test(close) ? currency + close : '—'}</strong>
            <span className={'change ' + tone}>{change || '—'}</span>
          </li>;
        })}
      </ul>
    </section>
    <section className="analysis" aria-labelledby="analysis-heading">
      <h2 id="analysis-heading">보고서 본문</h2>
      {observation && <p className="observation">{observation}</p>}
      {sections.map(({ title, content }) =>
        <details key={title} open={title === '투자 가설 업데이트' || undefined}>
          <summary>{title}</summary>
          <div className="body">
            <Markdown remarkPlugins={[remarkGfm]} components={{
              table: ({ children }) => <div className="table-scroll" role="region" aria-label={title + ' 표'} tabIndex={0}><table>{children}</table></div>,
            }}>{content}</Markdown>
          </div>
        </details>,
      )}
    </section>
  </>;
}

function App() {
  const [date, setDate] = useState(reports[0]?.date ?? '');
  const report = reports.find((item) => item.date === date);

  return <>
    <header className="top"><div className="frame masthead">
      <span className="wordmark">Tesla<span>Radar</span></span>
      <a href="../">데스크톱 화면 <span aria-hidden="true">↗</span></a>
    </div></header>
    <main className="frame">
      <div className="intro">
        <p className="ticker">NASDAQ / TSLA</p>
        <h1>테슬라 투자 리서치</h1>
        <label className="archive">보고서 날짜
          <select value={date} onChange={(event) => setDate(event.target.value)} disabled={!reports.length}>
            {reports.map((item) => <option key={item.date}>{item.date}</option>)}
          </select>
        </label>
      </div>
      {report ? <Report key={report.date} text={report.text} /> : <p role="status">저장된 한국어 보고서가 없습니다.</p>}
    </main>
  </>;
}

createRoot(document.getElementById('root')!).render(<App />);

