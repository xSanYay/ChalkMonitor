import "@a2ui/lit";
import {
  A2uiLitElement, basicCatalog, Catalog, DynamicNumberSchema, DynamicStringSchema,
  injectBasicCatalogStyles, MessageProcessor,
} from "@a2ui/web_core/v1_0";
import { css, html, nothing, render } from "lit";
import { z } from "zod";
import { conceptDiagram } from "./concept-diagram.js";

const catalogId = "https://chalk.monitor/catalogs/classroom/v1";
const partsApi = {
  name: "PartsDiagram",
  schema: z.object({
    label: DynamicStringSchema.optional(),
    shape: z.enum(["bar", "circle"]).optional(),
    selected: DynamicNumberSchema,
    total: DynamicNumberSchema,
  }).strict(),
};

class PartsDiagram extends A2uiLitElement {
  api = partsApi;

  static styles = css`
    :host { display: grid; min-width: 0; gap: .6rem; padding: .85rem; background: #fff; color: #252018; border: 1px solid #e6dccd; border-radius: .85rem; }
    .diagram-label { font-size: .9rem; font-weight: 650; }
    :host(:has(.circles)) { justify-items: center; align-content: center; background: #fffaf1; text-align: center; }
    :host(:has(.circles)) .equation { font-size: 1.6rem; }

    .equation { font-size: 1.25rem; font-weight: 650; font-variant-numeric: tabular-nums; }
    .whole { display: flex; gap: 2px; }
    .part { flex: 1; height: 1.5rem; border: 1px solid #64748b; border-radius: 2px; background: #f1f5f9; }
    .circles { display: flex; flex-wrap: wrap; justify-content: center; gap: .65rem; max-width: 100%; }
    .circle { display: block; width: clamp(4rem, 19vw, 8rem); max-width: 100%; aspect-ratio: 1; border-radius: 50%; border: 2px solid #874719; }
    .circle line { stroke: #874719; stroke-width: 1.2; }
    .selected { background: #2257be; border-color: #2257be; }
  `;

  render() {
    const { label, selected, total, shape } = this.controller.props;
    if (!Number.isInteger(selected) || selected < 0 || selected > 48 ||
        !Number.isInteger(total) || total < 1 || total > 24) return nothing;

    const decimal = new Intl.NumberFormat(undefined, { maximumFractionDigits: 5 }).format(selected / total);
    const operator = (selected * 100000) % total === 0 ? "=" : "≈";
    const wholeCount = Math.max(1, Math.ceil(selected / total));
    return html`
      ${label ? html`<div class="diagram-label">${label}</div>` : nothing}
      <div class="equation" aria-live="polite">${selected}/${total}${shape === "circle" ? nothing : ` ${operator} ${decimal}`}</div>
      ${shape === "circle" ? html`<div class="circles" aria-hidden="true">
        ${Array.from({ length: wholeCount }, (_, whole) => {
          const angle = Math.min(total, selected - whole * total) * 360 / total;
          return html`<svg class="circle" viewBox="0 0 100 100"
            style="background: conic-gradient(#b65d22 ${angle}deg, #ffe0a5 0)">
            ${total === 1 ? nothing : Array.from({ length: total }, (_, part) => {
              const radians = part * 2 * Math.PI / total;
              return html`<line x1="50" y1="50" x2="${50 + 50 * Math.sin(radians)}"
                y2="${50 - 50 * Math.cos(radians)}"></line>`;
            })}
          </svg>`;
        })}
      </div>` : Array.from({ length: wholeCount }, (_, whole) => html`
        <div class="whole" aria-hidden="true">
          ${Array.from({ length: total }, (_, part) => html`
            <span class="part ${whole * total + part < selected ? "selected" : ""}"></span>
          `)}
        </div>
      `)}
    `;
  }
}

const classroomCatalog = new Catalog(catalogId, "1.0", [
  ...[...basicCatalog.components.values()].filter(({ name }) => ["Column", "Text", "Slider", "Button"].includes(name)),
  conceptDiagram,
  { ...partsApi, tagName: "chalk-parts-diagram", element: PartsDiagram },
], []);

export function createLessonView(root, sendState, submitAction) {
  injectBasicCatalogStyles();
  let currentSurface;
  let initialValues;
  const processor = new MessageProcessor([classroomCatalog], async (action) => {
    if (action.surfaceId !== currentSurface?.id) return;
    if (action.name === "reset") {
      currentSurface.dataModel.set("/", { ...initialValues });
      syncState();
    } else if (action.name === "check") {
      submitAction(action, currentSurface.dataModel.get("/"));
    }
  });

  function syncState() {
    if (currentSurface) sendState(currentSurface.id, currentSurface.dataModel.get("/"));
  }

  root.addEventListener("change", syncState);

  return {
    show(messages) {
      processor.processMessages(messages);
      const id = messages.find(({ createSurface }) => createSurface)?.createSurface.surfaceId;
      currentSurface = processor.getSurface(id);
      if (!currentSurface) throw new Error("The lesson surface could not be loaded.");
      initialValues = { ...currentSurface.dataModel.get("/") };
      render(html`<a2ui-surface .surface=${currentSurface}></a2ui-surface>`, root);
    },
    clear() {
      if (currentSurface) {
        processor.processMessages([{ version: "1.0", deleteSurface: { surfaceId: currentSurface.id } }]);
      }
      currentSurface = undefined;
      render(nothing, root);
    },
  };
}
