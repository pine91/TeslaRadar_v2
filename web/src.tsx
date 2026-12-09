import { useState } from 'react';
import { createRoot } from 'react-dom/client';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import './style.css';

const reports = Object.entries(
  import.meta.glob<string>('../reports/*.md', { eager: true, query: '?raw', import: 'default' }),
).flatMap(([path, content]) => {
  const date = path.match(/\/(\d{4}-\d{2}-\d{2})\.md$/)?.[1];
  return date ? [{ date, content: content.replace(/\r\n/g, '\n') }] : [];
}).sort((a, b) => b.date.localeCompare(a.date));

const groups = [
  { label: '시장과 실적', headings: ['미국 정규장', '테슬라 SEC 공식 재무공시'] },
  { label: '투자 관점', headings: ['투자 가설 업데이트', '펀드매니저 관점'] },
  { label: '정책과 뉴스', headings: ['정부 경제정책과 통화정책의 기존 기준', '최근 24시간 자료'] },
  { label: '출처 및 검증', headings: ['분석 상태', '자료 수집 및 검증 상태', '출처'] },
];

const instruments = [
  { symbol: 'TSLA', name: 'Tesla', prefix: '$' },
  { symbol: '^IXIC', name: 'Nasdaq Composite', prefix: '' },
  { symbol: '^GSPC', name: 'S&P 500', prefix: '' },
];

function App() {
  const [date, setDate] = useState(reports[0]?.date ?? '');
  const [tab, setTab] = useState('전체 보고서');
  const report = reports.find((item) => item.date === date);
  const sections = report?.content.split(/^## /m).slice(1).map((content) => ({
    heading: content.split('\n', 1)[0].trim(),
    markdown: '## ' + content,
  })) ?? [];
  const market = sections.find((section) => section.heading === '미국 정규장')?.markdown ?? '';
  const tradingDate = market.match(/거래일 (\d{4}-\d{2}-\d{2})/)?.[1];
  const headings = groups.find((group) => group.label === tab)?.headings;
  const visible = headings ? sections.filter((section) => headings.includes(section.heading)) : sections;

  return <>
    <header className="top"><div className="shell brand">
      <span className="mark" aria-hidden="true">T</span><span>Tesla<span className="accent">Radar</span></span>
      <span className="brand-detail">테슬라 리서치</span>
    </div></header>
    <main className="shell">
      <div className="hero">
        <div>
          <p className="eyebrow">TSLA <span>·</span> NASDAQ</p>
          <h1>테슬라 투자 리서치</h1>
          <p className="muted">정규장 시세와 실적, 경제정책을 담은 일일 보고서</p>
        </div>
        <label className="date">보고서 날짜
          <select value={date} onChange={(event) => setDate(event.target.value)} disabled={!reports.length}>
            {reports.map((item) => <option key={item.date}>{item.date}</option>)}
          </select>
        </label>
      </div>
      {report ? <>
        <section aria-label="미국 정규장 요약">
          <div className="market-label"><strong>미국 정규장</strong><span>{tradingDate ?? '거래일 미확인'} · 저장된 보고서 기준</span></div>
          <div className="cards">
            {instruments.map(({ symbol, name, prefix }) => {
              const row = market.split('\n').find((line) => line.startsWith('| [' + symbol + ']'));
              const cells = row?.split('|').map((cell) => cell.trim());
              const close = cells?.[3];
              const change = cells?.[4] ?? '—';
              return <article className="card" key={symbol}>
                <div className="instrument">{name}<span>{symbol}</span></div>
                <div className="quote"><strong>{close && /^\d/.test(close) ? prefix + close : '—'}</strong>
                  <span className={'change ' + (change.startsWith('-') ? 'loss' : change.startsWith('+') ? 'gain' : '')}>{change}</span></div>
              </article>;
            })}
          </div>
        </section>
        <nav className="tabs" aria-label="보고서 보기">
          {['전체 보고서', ...groups.map((group) => group.label)].map((label) =>
            <button key={label} aria-pressed={tab === label} onClick={() => setTab(label)}>{label}</button>)}
        </nav>
        <div className="report">
          {visible.length ? visible.map((section) => <section className="report-section" key={section.heading}>
            <Markdown remarkPlugins={[remarkGfm]} components={{
              table: ({ children }) => <div className="table-wrap" tabIndex={0}><table>{children}</table></div>,
            }}>{section.markdown}</Markdown>
          </section>) : <p className="report-section">선택한 날짜에 해당하는 분석 항목이 없습니다.</p>}
        </div>
      </> : <p role="status">저장된 한국어 보고서가 없습니다.</p>}
    </main>
  </>;
}

createRoot(document.getElementById('root')!).render(<App />);
