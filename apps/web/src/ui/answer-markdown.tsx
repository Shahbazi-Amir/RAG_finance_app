import type {ReactNode} from 'react';

export function BidiText({text}:{text:string}){
  return text.split(/([−-]?[0-9۰-۹٠-٩]+(?:[.,٫٬][0-9۰-۹٠-٩]+)*[%٪]|[−-]?[0-9۰-۹٠-٩]+(?:[.,٫٬][0-9۰-۹٠-٩]+)*(?:[ \u00a0]+(?:هزار|میلیون|میلیارد))?[ \u00a0]+(?:تومان|ریال)|[−-][0-9۰-۹٠-٩]+(?:[.,٫٬][0-9۰-۹٠-٩]+)*|[A-Za-z0-9۰-۹٠-٩]+(?:[._,٫٬%٪:+/-][A-Za-z0-9۰-۹٠-٩]+)*)/u)
    .map((part,i)=>{
      if(i%2===0)return part;
      if(/^[−-]|(?:[%٪]|تومان|ریال)$/u.test(part)){
        const localized=part.replace(/^-/, '−').replace(/%$/, '٪')
          .replace(/[0-9٠-٩]/gu,digit=>'۰۱۲۳۴۵۶۷۸۹'[digit.charCodeAt(0)%16])
          .replace(/[.,](?=[۰-۹])/gu,separator=>separator==='.'?'٫':'٬');
        const currency=/^([−۰-۹٫٬]+)(\s+.*(?:تومان|ریال))$/u.exec(localized);
        if(currency)return <bdi dir="rtl" key={i}><bdi dir="ltr">{currency[1]}</bdi>{currency[2]}</bdi>;
        return <bdi dir="ltr" key={i}>{localized}</bdi>;
      }
      return <bdi key={i}>{part}</bdi>;
    });
}

const headingPattern = /^ {0,3}([#]{1,6})[ \t]+(.+)$/;
const tableDivider = /^:?-+:?$/;
const blockBoundary = /^ {0,3}(?:>|```)/;
const listPattern = /^ {0,3}(?:(\d{1,9})[.)]|[-+*])[ \t]+(.+)$/;

function inline(text: string) {
  return text.split(/(\*\*[^*\n]+\*\*|__[^_\n]+__)/).map((part, index) =>
    index % 2 ? <strong key={index}><BidiText text={part.slice(2,-2)}/></strong> :
      <BidiText key={index} text={part}/>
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
  return <details className="answer-markdown-chart" open>
    <summary><BidiText text={chart.title}/></summary>
    <ul>{chart.items.map(({label, value}, index) => <li key={index}>
      <span><BidiText text={label}/></span>
      <bdi dir="ltr" className="answer-chart-value">{persianNumber.format(value)}٪</bdi>
      <span className="answer-chart-track" aria-hidden="true">
        <span style={{inlineSize: `${value}%`}} />
      </span>
    </li>)}</ul>
  </details>;
}

const calloutLabels = /^(?:\*\*|__)?(نکتهٔ? کلیدی|تلنگر|هشدار ریسک|هشدار|تلهٔ? مالی|توجه|مثال واقعی|مثال)(?:\*\*|__)?\s*[:：]/u;
const formulaLine = /^[^=<>|\n]{2,100}=[^=<>|\n]{1,140}(?:[+−×÷]|\s-\s)[^=<>|\n]+$/u;

function flowParts(line: string) {
  if (line.length > 180) return null;
  const parts = line.split(/\s*([←→])\s*/);
  return parts.length >= 5 && parts.length <= 11 &&
    parts.every(part => part.trim() && !/[<>|]/.test(part)) ? parts : null;
}

function FormulaCard({text}: {text: string}) {
  return <div className="answer-markdown-formula" dir="rtl">{inline(text)}</div>;
}

// All source text is passed to React as text children. Markdown never supplies
// element names, HTML, attributes, or URLs.
export function AnswerMarkdown({text,renderCard}: {text:string;renderCard?:(payload:string)=>ReactNode}) {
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
    const formula = formulaLine.test(line.trim()) && !line.includes("←") && !line.includes("→");
    const flow = flowParts(line.trim());
    if (!line.trim()) {
      flushParagraph();
      index++;
    } else if (/^\s*```(?:chart|formula|coach-card)\s*$/i.test(line)) {
      flushParagraph();
      const fence = line.trim().toLowerCase();
      const start = ++index;
      let end = start;
      while (end < lines.length && !/^\s*```/.test(lines[end])) end++;
      if (end < lines.length && /^\s*```\s*$/.test(lines[end])) {
        const payload = lines.slice(start, end).join('\n').trim();
        if (fence === '```chart') {
          const chart = readChart(payload);
          if (chart) blocks.push(<AnswerChart key={blocks.length} chart={chart} />);
        } else if (fence === '```coach-card') {
          if(renderCard&&payload.length<=1000){
            const card=renderCard(payload);
            if(card)blocks.push(<div key={blocks.length}>{card}</div>);
          }
        } else if (payload && payload.length <= 280 && !payload.includes('\n')) {
          blocks.push(<FormulaCard key={blocks.length} text={payload} />);
        }
        index = end + 1;
      } else {
        // An unfinished metadata fence can arrive while a reply is being assembled.
        // Leave subsequent prose available to the ordinary text channel.
        if (fence !== '```formula') {
          while (index < lines.length && /^\s*[{}[\]",]|^\s*"(?:[^"\\]|\\.)*"\s*:/u.test(lines[index])) index++;
        }
      }
    } else if (/^\s{0,3}>/.test(line)) {
      flushParagraph();
      const quoted: string[] = [];
      while (index < lines.length && /^\s{0,3}>/.test(lines[index])) {
        quoted.push(lines[index].replace(/^\s{0,3}>[ \t]?/, ''));
        index++;
      }
      const label = calloutLabels.exec(quoted[0])?.[1];
      let tone = 'tip';
      if (label === 'تلنگر') tone = 'nudge';
      else if (label?.startsWith('مثال')) tone = 'example';
      else if (label && !label.startsWith('نکته')) tone = 'warning';
      blocks.push(<blockquote key={blocks.length} className={`answer-markdown-note answer-markdown-note--${tone}`}>
        {tone === 'nudge' && <span className="answer-markdown-nudge-icon" aria-hidden="true">✧</span>}
        {tone === 'warning' && <span className="answer-markdown-alert" aria-hidden="true">⚠</span>}
        <span>{inline(quoted.join('\n'))}</span>
      </blockquote>);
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
      let step = Number(list[1]);
      while (item && (item[1] !== undefined) === ordered) {
        items.push(<li key={index}>{ordered && <bdi className="answer-markdown-step-number" aria-hidden="true">
          {persianNumber.format(step++)}
        </bdi>}<span>{inline(item[2])}</span></li>);
        index++;
        item = listPattern.exec(lines[index] ?? '');
      }
      blocks.push(<List key={blocks.length} start={ordered ? Number(list[1]) : undefined}
        className={ordered ? 'answer-markdown-stepper' : undefined}>{items}</List>);
    } else if (formula || flow) {
      flushParagraph();
      if (formula) {
        blocks.push(<FormulaCard key={blocks.length} text={line.trim()} />);
      } else if (flow) {
        blocks.push(<div key={blocks.length} className="answer-markdown-flow">
          {flow.filter((_, n) => n % 2 === 0).map((part, n) =>
            <span className="answer-markdown-flow-unit" key={n}>
              {n > 0 && <span className="answer-markdown-flow-arrow">{flow[n * 2 - 1]}</span>}
              <span className="answer-markdown-flow-chip">{inline(part)}</span>
            </span>
          )}
        </div>);
      }
      index++;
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
