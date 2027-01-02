"""Versioned pedalboard graph schema and legacy preset adapter.

The runtime still uses the legacy preset fields while routing is migrated. This
module provides the bounded graph representation used by the migration layer.
"""

from __future__ import annotations

from copy import deepcopy

GRAPH_VERSION = 1
MAX_ELEMENTS = 6
MAX_BOARD_DEPTH = 2


def _node_id(value, where):
    if not isinstance(value, str) or not value or len(value) > 48:
        raise ValueError(f"Invalid graph node id: {where}")


def _check_nodes(nodes, depth, where, allow_empty=False):
    if depth > MAX_BOARD_DEPTH:
        raise ValueError("Pedalboard nesting is too deep")
    if not isinstance(nodes, list) or (not nodes and not allow_empty):
        raise ValueError(f"{where} must contain at least one element")
    ids = set()
    counted = len(nodes)
    for index, node in enumerate(nodes):
        path = f"{where}[{index}]"
        if not isinstance(node, dict) or not isinstance(node.get("type"), str):
            raise ValueError(f"Invalid graph element: {path}")
        _node_id(node.get("id"), path)
        if node["id"] in ids:
            raise ValueError(f"Duplicate graph node id: {node['id']}")
        ids.add(node["id"])
        kind = node["type"]
        if kind == "plugin":
            if (set(node) != {"id", "type", "plugin", "enabled", "settings"} or
                not isinstance(node["plugin"], str) or not node["plugin"] or
                type(node["enabled"]) is not bool or not isinstance(node["settings"], dict)):
                raise ValueError(f"Invalid plugin element: {path}")
        elif kind == "external_loop":
            if (set(node) != {"id", "type", "pair", "enabled", "mix", "return_invert"} or
                node["pair"] not in ("loop1", "loop2") or type(node["enabled"]) is not bool or
                type(node["mix"]) not in (int, float) or not 0 <= node["mix"] <= 1 or
                type(node["return_invert"]) is not bool):
                raise ValueError(f"Invalid external Loop element: {path}")
        elif kind == "splitter":
            required = {"id", "type", "enabled", "mix", "law", "branches", "normalize_muted"}
            if (set(node) != required or type(node["enabled"]) is not bool or
                type(node["mix"]) not in (int, float) or not 0 <= node["mix"] <= 1 or
                node["law"] not in ("linear", "equal_power") or
                type(node["normalize_muted"]) is not bool or
                not isinstance(node["branches"], list) or len(node["branches"]) != 2):
                raise ValueError(f"Invalid Splitter element: {path}")
            for branch_index, branch in enumerate(node["branches"]):
                if (not isinstance(branch, dict) or set(branch) != {"id", "enabled", "nodes"} or
                    type(branch["enabled"]) is not bool):
                    raise ValueError(f"Invalid Splitter branch: {path}")
                _node_id(branch["id"], path + ".branches")
                if branch["id"] in ids:
                    raise ValueError(f"Duplicate graph node id: {branch['id']}")
                ids.add(branch["id"])
                branch_ids, branch_count = _check_nodes(
                    branch["nodes"], depth, path + f".branches[{branch_index}].nodes", allow_empty=True)
                if ids.intersection(branch_ids):
                    raise ValueError("Duplicate graph node id in Splitter branches")
                ids.update(branch_ids)
                counted += branch_count
        elif kind == "pedalboard":
            if (set(node) != {"id", "type", "name", "enabled", "nodes"} or
                not isinstance(node["name"], str) or not node["name"].strip() or
                type(node["enabled"]) is not bool):
                raise ValueError(f"Invalid nested pedalboard element: {path}")
            _check_nodes(node["nodes"], depth + 1, path + ".nodes")
        else:
            raise ValueError(f"Unsupported graph element type: {kind}")
    if counted > MAX_ELEMENTS:
        raise ValueError(f"Each pedalboard is limited to {MAX_ELEMENTS} elements")
    return ids, counted


def validate_graph(graph):
    if (not isinstance(graph, dict) or set(graph) != {"version", "nodes"} or
        graph["version"] != GRAPH_VERSION):
        raise ValueError("Unsupported pedalboard graph version")
    _check_nodes(graph["nodes"], 1, "nodes", allow_empty=True)
    return graph


def from_legacy(preset):
    """Build the graph projection for a fixed-slot preset without changing it."""
    fx = {"wah": "ZynAlienWah", "reverb": "TooB Convolution Reverb (Stereo)"}
    fx.update(preset.get("fx", {}))
    enabled = preset.get("enabled", {})
    loops = preset.get("loops", {})
    knobs = preset.get("knobs", {})
    nodes = []
    for key in preset.get("order", ()):
        on = bool(enabled.get(key, False))
        if key in ("loop1", "loop2"):
            config = loops.get(key, {"mix": 1.0, "return_invert": False})
            nodes.append({"id": key, "type": "external_loop", "pair": key,
                          "enabled": on, "mix": config.get("mix", 1.0),
                          "return_invert": config.get("return_invert", False)})
            continue
        if key == "nam":
            plugin, asset_key = "TooB Neural Amp Modeler", "model"
        elif key == "cab":
            plugin, asset_key = fx.get("cab", "TooB Cab IR"), "ir"
        elif key == "reverb":
            plugin, asset_key = fx.get("reverb", "TooB Convolution Reverb (Stereo)"), "revIR"
        elif key == "wah":
            plugin, asset_key = fx.get("wah", "ZynAlienWah"), None
        else:
            continue
        settings = deepcopy(knobs.get(plugin, {}))
        if asset_key:
            settings["asset"] = {"kind": asset_key, "path": preset.get(asset_key, "")}
        nodes.append({"id": key, "type": "plugin", "plugin": plugin,
                      "enabled": on, "settings": settings})
    graph = {"version": GRAPH_VERSION, "nodes": nodes}
    validate_graph(graph)
    return graph
