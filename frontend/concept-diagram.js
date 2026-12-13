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

function drawNode({ x, y, label, shape, color }) {
  const [fill, stroke] = colors[color];
  const geometry = {
    circle: svg`<circle r="32"/>`,
    box: svg`<rect x="-60" y="-25" width="120" height="50" rx="12"/>`,
    diamond: svg`<path d="M -60,0 0,-30 60,0 0,30 Z"/>`,
    ellipse: svg`<ellipse rx="60" ry="25"/>`,
  };
  const length = Array.from(label).length;
  const fontSize = shape === "circle" ? Math.min(24, 62 / Math.max(1, length) * 1.6) : Math.min(20, 100 / Math.max(1, length) * 1.45);
  return svg`<g transform="translate(${x} ${y})">
    <g fill=${fill} stroke=${stroke} stroke-width="2">${geometry[shape]}</g>
    <text font-size=${fontSize} dominant-baseline="central">${label}</text>
  </g>`;
}

function drawLink(link, source, target) {
  const dx = target.x - source.x;
  const dy = target.y - source.y;
  const length = Math.hypot(dx, dy);
  const ux = dx / length;
  const uy = dy / length;
  const edge = target.shape === "circle" ? 32
    : target.shape === "box" ? Math.min(60 / Math.abs(ux), 25 / Math.abs(uy))
    : target.shape === "diamond" ? 1 / (Math.abs(ux) / 60 + Math.abs(uy) / 30)
    : 1 / Math.hypot(ux / 60, uy / 25);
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
    :host { display: block; border: 1px solid #dce3eb; border-radius: .85rem; background: #fcfdff; }
    svg { display: block; width: 100%; max-height: 20rem; }
    text { fill: #17212d; text-anchor: middle; font-weight: 650; }
    line, path { stroke-linecap: round; stroke-linejoin: round; }
    line, path:not(g[fill] path) { stroke: #536477; stroke-width: 2.5; fill: none; }
    .link-label { font-size: 16px; paint-order: stroke; stroke: #fcfdff; stroke-width: 5; }
  `;

  render() {
    const { label, nodes, links } = this.controller.props;
    const positions = new Map(nodes.map((node) => [node.id, {
      ...node, x: 70 + node.x * 4.6, y: 44 + node.y * 2.12,
    }]));
    const description = [
      ...nodes.map((node) => node.label),
      ...links.map((link) => [positions.get(link.from).label, link.label || (link.style === "arrow" ? "→" : "–"),
        positions.get(link.to).label].join(" ")),
    ].join(". ");
    return html`<svg viewBox="0 0 600 300" role="img" aria-label=${label}>
      <desc>${description}</desc>
      ${links.map((link) => drawLink(link, positions.get(link.from), positions.get(link.to)))}
      ${[...positions.values()].map(drawNode)}
    </svg>`;
  }
}

export const conceptDiagram = { ...api, tagName: "chalk-concept-diagram", element: ConceptDiagram };
