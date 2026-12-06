import type {ReactNode} from 'react';

const headingPattern = /^ {0,3}([#]{1,6})[ \t]+(.+)$/;
const tableDivider = /^:?-+:?$/;
const blockBoundary = /^ {0,3}(?:>|```)/;
const listPattern = /^ {0,3}(?:(\d{1,9})[.)]|[-+*])[ \t]+(.+)$/;

function inline(text: string) {
  return text.split(/(\*\*[^*\n]+\*\*|__[^_\n]+__)/).map((part, index) =>
    index % 2 ? <strong key={index}>{part.slice(2, -2)}</strong> : part
  );
}

function tableCells(line: string) {
  return line.trim().replace(/^\||(?<!\\)\|$/g, '').split(/(?<!\\)\|/)
    .map(cell => cell.trim().replace(/\\\|/g, '|'));
}

type ChartItem = {label: string; value: number};
type Chart = {title: string; unit: '%'; items: ChartItem[]};

function readChart(payload: string): Chart | null {
  if (payload.length > 2000) return null;
  try {
    const value: unknown = JSON.parse(payload);
    if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
    const chart = value as Record<string, unknown>;
    const label = (text: unknown, limit: number): text is string =>
      typeof text === 'string' && text.trim().length > 0 && text.length <= limit;
    if (Object.keys(chart).length !== 3 || !label(chart.title, 120) || chart.unit !== '%' ||
        !Array.isArray(chart.items) || chart.items.length < 1 || chart.items.length > 8) return null;
    const items: ChartItem[] = [];
    for (const item of chart.items) {
      if (!item || typeof item !== 'object' || Array.isArray(item) || Object.keys(item).length !== 2 ||
          !label(item.label, 80) || typeof item.value !== 'number' || !Number.isFinite(item.value) ||
          item.value < 0 || item.value > 100) return null;
      items.push({label: item.label, value: item.value});
    }
    return {title: chart.title, unit: chart.unit, items};
  } catch {
    return null;
  }
}

const persianNumber = new Intl.NumberFormat('fa-IR', {maximumFractionDigits: 8});

function AnswerChart({chart}: {chart: Chart}) {
  return <figure className="answer-markdown-chart">
    <figcaption>{chart.title}</figcaption>
    <ul>{chart.items.map(({label, value}, index) => <li key={index}>
      <span>{label}</span>
      <span className="answer-chart-value">{persianNumber.format(value)}٪</span>
      <span className="answer-chart-track" aria-hidden="true">
        <span style={{inlineSize: `${value}%`}} />
      </span>
    </li>)}</ul>
  </figure>;
}

// All source text is passed to React as text children. Markdown never supplies
// element names, HTML, attributes, or URLs.
export function AnswerMarkdown({text}: {text: string}) {
  const lines = text.trim().split(/\r\n?|\n/);
  const blocks: ReactNode[] = [];
  let paragraph: string[] = [];

  function flushParagraph() {
    if (!paragraph.length) return;
    blocks.push(<p key={blocks.length} className="history-message-text answer-markdown-paragraph">{inline(paragraph.join('\n'))}</p>);
    paragraph = [];
  }

  for (let index = 0; index < lines.length;) {
    const line = lines[index];
    const heading = headingPattern.exec(line);
    const list = listPattern.exec(line);
    if (!line.trim()) {
      flushParagraph();
      index++;
    } else if (/^\s*```chart(?:\s|$)/i.test(line)) {
      flushParagraph();
      const start = ++index;
      while (index < lines.length && !/^\s*```\s*$/.test(lines[index])) index++;
      if (index < lines.length) {
        const chart = readChart(lines.slice(start, index).join('\n'));
        if (chart) blocks.push(<AnswerChart key={blocks.length} chart={chart} />);
        index++;
      }
    } else if (/^\s{0,3}>/.test(line)) {
      flushParagraph();
      const quoted: string[] = [];
      while (index < lines.length && /^\s{0,3}>/.test(lines[index])) {
        quoted.push(lines[index].replace(/^\s{0,3}>[ \t]?/, ''));
        index++;
      }
      blocks.push(<blockquote key={blocks.length} className="answer-markdown-note">{inline(quoted.join('\n'))}</blockquote>);
    } else if (heading) {
      flushParagraph();
      const Heading = (['h1', 'h2', 'h3', 'h4', 'h5', 'h6'] as const)[heading[1].length - 1];
      blocks.push(<Heading key={blocks.length}>{inline(heading[2])}</Heading>);
      index++;
    } else if (list) {
      flushParagraph();
      const ordered = list[1] !== undefined;
      const List = ordered ? 'ol' : 'ul';
      const items = [];
      let item: RegExpExecArray | null = list;
      while (item && (item[1] !== undefined) === ordered) {
        items.push(<li key={index}>{inline(item[2])}</li>);
        index++;
        item = listPattern.exec(lines[index] ?? '');
      }
      blocks.push(<List key={blocks.length} start={ordered ? Number(list[1]) : undefined}>{items}</List>);
    } else {
      const header = tableCells(line);
      const separator = tableCells(lines[index + 1] ?? '');
      if (header.length > 1 && separator.length === header.length &&
          separator.every(cell => tableDivider.test(cell))) {
        flushParagraph();
        const rows = [];
        index += 2;
        while (index < lines.length && !headingPattern.test(lines[index]) &&
               !listPattern.test(lines[index]) && !blockBoundary.test(lines[index])) {
          const cells = tableCells(lines[index]);
          if (cells.length < 2 || cells.length > header.length) break;
          rows.push(<tr key={index}>{header.map((_, column) => <td key={column}>{inline(cells[column] ?? '')}</td>)}</tr>);
          index++;
        }
        blocks.push(<div key={blocks.length} className="answer-markdown-table"><table>
          <thead><tr>{header.map((cell, column) => <th scope="col" key={column}>{inline(cell)}</th>)}</tr></thead>
          <tbody>{rows}</tbody>
        </table></div>);
      } else {
        paragraph.push(line);
        index++;
      }
    }
  }
  flushParagraph();
  return <div dir="rtl" className="answer-markdown">{blocks}</div>;
}
