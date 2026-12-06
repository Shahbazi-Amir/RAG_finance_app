import type {ReactNode} from 'react';

const headingPattern = /^ {0,3}([#]{1,6})[ \t]+(.+)$/;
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
          separator.every(cell => /^:?-{3,}:?$/.test(cell))) {
        flushParagraph();
        const rows = [];
        index += 2;
        while (index < lines.length && !headingPattern.test(lines[index]) && !listPattern.test(lines[index])) {
          const cells = tableCells(lines[index]);
          if (cells.length !== header.length) break;
          rows.push(<tr key={index}>{cells.map((cell, column) => <td key={column}>{inline(cell)}</td>)}</tr>);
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
