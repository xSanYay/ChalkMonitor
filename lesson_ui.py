"""Compile bounded Gemini lesson descriptions into A2UI v1 messages."""

import re
from uuid import uuid4

VERSION = "1.0"
CATALOG = "https://chalk.monitor/catalogs/classroom/v1"
KINDS = ["text", "step", "slider", "parts", "diagram"]
KEY = re.compile(r"[a-z][a-z0-9_]{0,23}")
INTEGER = {"type": "INTEGER"}
STRING = {"type": "STRING"}

TOOLS = [
    {
        "name": "show_learning_surface",
        "description": (
            "Show a new classroom surface. Compose text, ordered steps, integer sliders, equal-parts diagrams, and freely composed labeled-node diagrams. "
            "For an interactive fraction include a parts block with selected_key set to the numerator slider's "
            "key and total_key set to the denominator slider's key. It supports improper fractions. Use short "
            "Kannada labels, including reset_label and check_label for interactive fractions. All visible text "
            "speaks directly to children viewing the board. Keep teacher directions in the conversation."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "title": STRING,
                "reset_label": STRING,
                "check_label": STRING,
                "blocks": {
                    "type": "ARRAY",
                    "description": "Blocks in display order, 1 to 12 items.",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "kind": {"type": "STRING", "enum": KINDS},
                            "text": {"type": "STRING", "description": "Required for text and step blocks."},
                            "key": {"type": "STRING", "description": "Unique slider key. Lowercase letters, digits, underscores."},
                            "label": {"type": "STRING", "description": "Required for sliders; optional for parts."},
                            "min": {**INTEGER, "description": "Required slider minimum. Use 1 or higher for a parts denominator."},
                            "max": {**INTEGER, "description": "Required slider maximum. Use at most 24 for a parts denominator and 48 for a numerator."},
                            "value": {**INTEGER, "description": "Required initial slider value within min and max."},
                            "shape": {"type": "STRING", "enum": ["bar", "circle"], "description": "For parts. Use circle for round props like dosas, rotis, and pizzas."},
                            "selected": {**INTEGER, "description": "Fixed number of highlighted parts. Use with total instead of slider keys."},
                            "total": {**INTEGER, "description": "Fixed number of equal parts per whole, 1–24."},
                            "nodes": {
                                "type": "ARRAY", "description": "For diagram blocks. Place nodes anywhere on a 0–100 canvas, spaced apart.",
                                "items": {"type": "OBJECT", "properties": {
                                    "id": STRING, "label": STRING, "x": INTEGER, "y": INTEGER,
                                    "shape": {"type": "STRING", "enum": ["circle", "box", "diamond", "ellipse"]},
                                    "color": {"type": "STRING", "enum": ["blue", "red", "green", "amber", "purple", "neutral"]},
                                }, "required": ["id", "label", "x", "y"]},
                            },
                            "links": {
                                "type": "ARRAY", "description": "Connect node IDs. Use lines for bonds and arrows for directions or transitions.",
                                "items": {"type": "OBJECT", "properties": {
                                    "from": STRING, "to": STRING,
                                    "style": {"type": "STRING", "enum": ["line", "arrow", "dashed"]},
                                    "label": STRING,
                                }, "required": ["from", "to"]},
                            },
                            "selected_key": {"type": "STRING", "description": "Slider key for the number of selected parts."},
                            "total_key": {"type": "STRING", "description": "Slider key for the number of parts per whole; its minimum must be at least 1."},
                        },
                        "required": ["kind"],
                    },
                },
            },
            "required": ["title", "blocks"],
        },
    },
    {
        "name": "get_learning_surface_state",
        "description": "Read the active lesson title and current slider values before answering questions about what is shown.",
    },
]


def message(name, surface_id, **fields):
    return {"version": VERSION, name: {"surfaceId": surface_id, **fields}}


def _text(value, field, limit=400):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{field} must contain 1 to {limit} characters.")
    return value.strip()


def _diagram(block):
    nodes, links = block.get("nodes"), block.get("links", [])
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 24:
        raise ValueError("A diagram needs 1 to 24 nodes.")
    if not isinstance(links, list) or len(links) > 36:
        raise ValueError("A diagram supports up to 36 links.")

    positions = {}
    clean_nodes = []
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("Each diagram node must be an object.")
        key = _text(node.get("id"), "node ID", 24)
        x, y = node.get("x"), node.get("y")
        shape, color = node.get("shape", "box"), node.get("color", "neutral")
        if key in positions or not all(type(v) is int and 0 <= v <= 100 for v in (x, y)):
            raise ValueError("Use unique node IDs and integer coordinates from 0 to 100.")
        if shape not in ("circle", "box", "diamond", "ellipse") or color not in ("blue", "red", "green", "amber", "purple", "neutral"):
            raise ValueError("Choose a supported node shape and color.")
        positions[key] = (x, y)
        clean_nodes.append(dict(id=key, x=x, y=y, shape=shape, color=color,
                                label=_text(node.get("label"), "node label", 30)))

    clean_links = []
    for link in links:
        if not isinstance(link, dict):
            raise ValueError("Each diagram link must be an object.")
        source = _text(link.get("from"), "link source", 24)
        target = _text(link.get("to"), "link target", 24)
        style = link.get("style", "line")
        if source not in positions or target not in positions or positions[source] == positions[target]:
            raise ValueError("A link must connect two diagram nodes at different positions.")
        if style not in ("line", "arrow", "dashed"):
            raise ValueError("Use line, arrow, or dashed for a link.")
        clean_link = {"from": source, "to": target, "style": style}
        if "label" in link:
            clean_link["label"] = _text(link["label"], "link label", 30)
        clean_links.append(clean_link)

    return {
        "component": "ConceptDiagram", "nodes": clean_nodes, "links": clean_links,
        "label": _text(block.get("label", "ಚಿತ್ರ"), "diagram label", 120),
    }


def compile_surface(args, previous_id=None):
    title = _text(args.get("title"), "title", 120)
    blocks = args.get("blocks")
    if not isinstance(blocks, list) or not 1 <= len(blocks) <= 12:
        raise ValueError("Provide 1 to 12 blocks.")

    ranges = {}
    values = {}
    for block in blocks:
        if not isinstance(block, dict) or block.get("kind") not in KINDS:
            raise ValueError("Each block needs a supported kind.")
        if block["kind"] != "slider":
            continue
        key = _text(block.get("key"), "slider key", 24)
        if not KEY.fullmatch(key) or key in ranges or key in {"constructor", "prototype"}:
            raise ValueError("Slider keys must be unique lowercase identifiers.")
        low, high, value = (block.get(field) for field in ("min", "max", "value"))
        if any(type(number) is not int for number in (low, high, value)) or not (0 <= low <= value <= high <= 100 and low < high):
            raise ValueError("Sliders require integer min < max in 0–100 and a value within that range.")
        ranges[key] = (low, high)
        values[key] = value

    components = []
    children = []
    step = 0
    for index, block in enumerate(blocks):
        component_id = f"block_{index}"
        children.append(component_id)
        kind = block["kind"]
        if kind in {"text", "step"}:
            label = _text(block.get("text"), "block text")
            if kind == "step":
                step += 1
                label = f"{step}. {label}"
            component = {"component": "Text", "text": label}
        elif kind == "diagram":
            component = _diagram(block)
        elif kind == "slider":
            component = {
                "component": "Slider",
                "label": _text(block.get("label"), "slider label", 120),
                "min": block["min"],
                "max": block["max"],
                "steps": block["max"] - block["min"],
                "value": {"@path": f"/{block['key']}"},
            }
        else:
            shape = block.get("shape", "bar")
            if shape not in ("bar", "circle"):
                raise ValueError("Parts shape must be bar or circle.")
            if "selected" in block or "total" in block:
                selected, total = block.get("selected"), block.get("total")
                if type(selected) is not int or type(total) is not int or not (0 <= selected <= 48 and 1 <= total <= 24):
                    raise ValueError("Fixed parts diagrams need 0–48 selected parts and 1–24 parts per whole.")
            else:
                selected_key, total_key = (_text(block.get(field), field, 24) for field in ("selected_key", "total_key"))
                if selected_key not in ranges or total_key not in ranges or selected_key == total_key:
                    raise ValueError("Parts diagrams need two distinct slider keys.")
                if ranges[total_key][0] < 1 or ranges[total_key][1] > 24 or ranges[selected_key][1] > 48:
                    raise ValueError("Parts diagrams support 1–24 parts per whole and up to 48 selected parts.")
                selected = {"@path": f"/{selected_key}"}
                total = {"@path": f"/{total_key}"}
            component = {"component": "PartsDiagram", "selected": selected, "total": total, "shape": shape}
            if "label" in block:
                component["label"] = _text(block["label"], "diagram label", 120)
        components.append({"id": component_id, **component})

    for field, action, variant in (("reset_label", "reset", "default"), ("check_label", "check", "primary")):
        if ranges and field in args:
            children.append(action)
            components.extend([
                {"id": f"{action}_label", "component": "Text", "text": _text(args[field], field, 80)},
                {"id": action, "component": "Button", "child": f"{action}_label", "variant": variant,
                 "action": {"event": {"name": action}}},
            ])

    surface_id = f"lesson_{uuid4().hex}"
    messages = [message("deleteSurface", previous_id)] if previous_id else []
    messages.extend([
        message("createSurface", surface_id, catalogId=CATALOG, dataModel=values),
        message("updateComponents", surface_id, components=[
            {"id": "root", "component": "Column", "children": children}, *components,
        ]),
    ])
    return title, surface_id, ranges, values, messages
