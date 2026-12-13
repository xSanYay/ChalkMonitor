import { A2uiLitElement } from "@a2ui/web_core/v1_0";
import { css, html, svg } from "lit";
import { z } from "zod";

const colors = {
  blue: ["#dbeafe", "#1d4ed8"],
  red: ["#fee2e2", "#b91c1c"],
  green: ["#dcfce7", "#15803d"],
  amber: ["#fef3c7", "#a16207"],
  purple: ["#f3e8ff", "#7e22ce"],
  neutral: ["#f1f5f9", "#475569"],
};
const shapes = ["circle", "box", "diamond", "ellipse"];
const api = {
  name: "ConceptDiagram",
  schema: z.object({
    label: z.string(),
    nodes: z.array(z.object({
      id: z.string(), label: z.string(), x: z.number(), y: z.number(),
      shape: z.enum(shapes), color: z.enum(Object.keys(colors)),
    })),
    links: z.array(z.object({
      from: z.string(), to: z.string(), style: z.enum(["line", "arrow", "dashed"]), label: z.string().optional(),
    })),
  }),
};

const graphemes = new Intl.Segmenter(undefined, { granularity: "grapheme" });

function labelLines(label, width) {
  const lines = [];
  let line = "";
  let size = 0;
  for (const word of label.split(/\s+/u)) {
    const letters = [...graphemes.segment(word)].map(({ segment }) => segment);
    if (line && size + 1 + letters.length > width) {
      lines.push(line);
      line = "";
      size = 0;
    }
    if (line) {
      line += " ";
      size++;
    }
    for (const letter of letters) {
      if (size === width) {
        lines.push(line);
        line = "";
        size = 0;
      }
      line += letter;
      size++;
    }
  }
  if (line) lines.push(line);
  return lines;
}

function drawNode({ x, y, label, shape, color }) {
  const [fill, stroke] = colors[color];
  const geometry = {
    circle: svg`<circle r="36"/>`,
    box: svg`<rect x="-70" y="-37" width="140" height="74" rx="14"/>`,
    diamond: svg`<path d="M -70,0 0,-40 70,0 0,40 Z"/>`,
    ellipse: svg`<ellipse rx="70" ry="36"/>`,
  };
  const lines = labelLines(label, shape === "circle" ? 6 : shape === "diamond" ? 9 : 12);
  const outside = lines.length > (shape === "box" ? 3 : 2);
  const fontSize = [...graphemes.segment(label)].length <= 2 ? 24 : 16;
  return svg`<g transform="translate(${x} ${y})">
    <g fill=${fill} stroke=${stroke} stroke-width="2">${geometry[shape]}</g>
    <text font-size=${fontSize} dominant-baseline="central">
      ${lines.map((line, index) => svg`<tspan x="0" y=${outside ? 56 + index * 18 : (index - (lines.length - 1) / 2) * 18}>${line}</tspan>`)}
    </text>
  </g>`;
}

function drawLink(link, source, target) {
  const dx = target.x - source.x;
  const dy = target.y - source.y;
  const length = Math.hypot(dx, dy);
  const ux = dx / length;
  const uy = dy / length;
  const edge = target.shape === "circle" ? 36
    : target.shape === "box" ? Math.min(70 / Math.abs(ux), 37 / Math.abs(uy))
    : target.shape === "diamond" ? 1 / (Math.abs(ux) / 70 + Math.abs(uy) / 40)
    : 1 / Math.hypot(ux / 70, uy / 36);
  const tx = target.x - ux * Math.min(edge, length / 2);
  const ty = target.y - uy * Math.min(edge, length / 2);
  return svg`<g>
    <line x1=${source.x} y1=${source.y} x2=${tx} y2=${ty}
      stroke-dasharray=${link.style === "dashed" ? "6 5" : "none"}/>
    ${link.style === "arrow" ? svg`<path d="M ${tx - ux * 11 - uy * 5} ${ty - uy * 11 + ux * 5} L ${tx} ${ty} L ${tx - ux * 11 + uy * 5} ${ty - uy * 11 - ux * 5}"/>` : null}
    ${link.label ? svg`<text class="link-label" x=${(source.x + target.x) / 2} y=${(source.y + target.y) / 2 - 9}>${link.label}</text>` : null}
  </g>`;
}

class ConceptDiagram extends A2uiLitElement {
  api = api;
  static styles = css`
    :host { display: block; overflow-x: auto; border: 1px solid #dce3eb; border-radius: .85rem; background: #fcfdff; }
    svg { display: block; width: 100%; min-width: var(--diagram-min-width); }
    text { fill: #17212d; text-anchor: middle; font-weight: 650; }
    line, path { stroke-linecap: round; stroke-linejoin: round; }
    line, path:not(g[fill] path) { stroke: #536477; stroke-width: 2.5; fill: none; }
    .link-label { font-size: 16px; paint-order: stroke; stroke: #fcfdff; stroke-width: 5; }
  `;

  render() {
    const { label, nodes, links } = this.controller.props;
    const rows = nodes.map(({ y }) => y);
    const horizontal = nodes.length > 1 && Math.max(...rows) - Math.min(...rows) <= 8;
    const positioned = horizontal
      ? [...nodes].sort((a, b) => a.x - b.x).map((node, index) => ({ ...node, x: index * 195, y: 0 }))
      : nodes.map((node) => ({ ...node, x: node.x * 6, y: node.y * 3.6 }));
    const positions = new Map(positioned.map((node) => [node.id, node]));
    const xs = positioned.map(({ x }) => x);
    const ys = positioned.map(({ y }) => y);
    const left = Math.min(...xs) - 92;
    const top = Math.min(...ys) - 56;
    const width = Math.max(...xs) - left + 92;
    const height = Math.max(...positioned.map(({ y, label, shape }) => {
      const lines = labelLines(label, shape === "circle" ? 6 : shape === "diamond" ? 9 : 12);
      const below = lines.length > (shape === "box" ? 3 : 2) ? 74 + (lines.length - 1) * 18 : 56;
      return y + below;
    })) - top;
    const description = [
      ...nodes.map((node) => node.label),
      ...links.map((link) => [positions.get(link.from).label, link.label || (link.style === "arrow" ? "→" : "–"),
        positions.get(link.to).label].join(" ")),
    ].join(". ");
    return html`<svg viewBox="${left} ${top} ${width} ${height}"
      style="--diagram-min-width: ${Math.round(width * .78)}px" role="img" aria-label=${label}>
      <desc>${description}</desc>
      ${links.map((link) => drawLink(link, positions.get(link.from), positions.get(link.to)))}
      ${[...positions.values()].map(drawNode)}
    </svg>`;
  }
}

export const conceptDiagram = { ...api, tagName: "chalk-concept-diagram", element: ConceptDiagram };
