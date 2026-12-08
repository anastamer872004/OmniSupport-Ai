"""Automated schema, graph integrity, and secret-hygiene validator for n8n workflows."""

import json
import re
from pathlib import Path

WORKFLOWS_DIR = Path(__file__).resolve().parents[3] / "n8n" / "workflows"
SECRET_LEAK_RE = re.compile(
    r"(?i)(AIza[0-9A-Za-z\-_]{20,}|sk-[A-Za-z0-9]{20,}|Bearer\s+[A-Za-z0-9\-_.]{15,})"
)


def test_n8n_workflows_are_valid_connected_and_secret_free() -> None:
    """Validate structure, sticky notes, connections, retry config, and absence of secrets."""
    workflow_files = sorted(WORKFLOWS_DIR.glob("*.json"))
    assert len(workflow_files) == 16

    for wf_path in workflow_files:
        raw = wf_path.read_text(encoding="utf-8")
        assert SECRET_LEAK_RE.search(raw) is None, f"Potential secret found in {wf_path.name}"

        data = json.loads(raw)
        assert isinstance(data.get("name"), str) and data["name"]
        assert data.get("active") is False, "Exported workflows must default to active=false"
        assert isinstance(data.get("settings"), dict)

        nodes = data.get("nodes")
        assert isinstance(nodes, list) and len(nodes) >= 4
        assert any(n["type"] == "n8n-nodes-base.stickyNote" for n in nodes), (
            f"Workflow {wf_path.name} must include architectural sticky note documentation"
        )

        node_ids: set[str] = set()
        node_names: set[str] = set()
        for node in nodes:
            assert node["id"] not in node_ids, f"Duplicate node id in {wf_path.name}"
            node_ids.add(node["id"])
            node_names.add(node["name"])
            if node["type"] == "n8n-nodes-base.httpRequest":
                assert node.get("retryOnFail") is True, (
                    f"HTTP node '{node['name']}' in {wf_path.name} must configure retryOnFail"
                )

        connections = data.get("connections")
        assert isinstance(connections, dict) and len(connections) >= 1
        for source_name, outputs in connections.items():
            assert source_name in node_names, f"Unknown source '{source_name}' in {wf_path.name}"
            for branch in outputs.get("main", []):
                for target in branch:
                    assert target["node"] in node_names, (
                        f"Unknown target '{target['node']}' in {wf_path.name}"
                    )
