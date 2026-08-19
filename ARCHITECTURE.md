# DayBlock Architecture

## Reading order

1. `ontology.py` — pure status, dependency, conflict, and daily-metric rules.
2. `app.py` data classes — the persisted `Task` and `Objective` schema.
3. `graph_view.py` — ontology projection and interactive NetworkX rendering.
4. `markdown_notes.py` — Task front matter serialization, local mirror, and export.
5. `workflow_model.py` — Workflow schema, JSON storage, and draw.io XML serialization.
6. `workflow_editor.py` — Workflow browser and draw.io-inspired canvas editor.
7. `sync_backend.py` — deterministic record merge and SSH/SFTP file mirrors.
8. `ui_helpers.py` — reusable timed/pinned help popovers.
9. `app.py` `DayBlockApp` — UI composition and event orchestration.

## Runtime structure

```mermaid
flowchart LR
    UI["DayBlockApp / Tk UI"] --> STATE["Task + Objective objects"]
    STATE --> RULES["ontology.py rules"]
    STATE --> GRAPH["OntologyGraph"]
    STATE --> WORKFLOW["Workflow editor"]
    STATE --> LOCAL["JSON + Markdown + draw.io"]
    STATE --> SYNC["sync_backend.py"]
    SYNC <--> REMOTE["SSH / JSON + Markdown + draw.io"]
```

`DayBlockApp` is the state owner. A user action changes one or more objects, records an action event, saves the full payload atomically, refreshes the three views, and queues remote synchronization.

## Persisted schema (v5)

- `Task`: title, status, priority, duration, start, planned date, color, notes, URL, Objective link, dependency links, revision timestamp, deletion tombstone.
- `Objective`: title, revision timestamp, deletion tombstone.
- `Workflow`: title, optional Task link, positioned nodes, directed edges, revision timestamp, deletion tombstone.
- `action_log`: append-only action records used for audit history.
- `device_id`: identifies the device that wrote the local payload.

Deleted objects remain as tombstones so another device cannot restore an older copy during merge. Task and Objective records use last-write-wins comparison by `updated_at`; action records are deduplicated by ID.

## Timeline layout

`assign_timeline_lanes()` sorts scheduled Tasks by start/end time and assigns each interval to the first available horizontal lane. The canvas width is the greater of the viewport width and `lane_count × TIMELINE_LANE_WIDTH`, so additional simultaneous Tasks produce horizontal scrolling instead of visual overlap. Drag placement snaps to five-minute steps and exposes the candidate time through a guide line and ghost label.

## Ontology projection

- Object types: `DayPlan`, `Task`, `Objective`.
- Link types: `scheduled_on`, `depends_on`, `contributes_to`.
- Node size: degree centrality.
- Optional node color: selected Task palette or a chosen centrality metric.

The graph uses a small pure-Python force-directed layout to keep the packaged application independent of NumPy/SciPy.

## Packaging and licensing

- Windows: `build.ps1` produces `dist/DayBlock.exe`.
- macOS: `build_macos.sh` produces an ad-hoc-signed `dist/DayBlock.app` and ZIP.
- CI: `.github/workflows/package.yml` builds Windows, Apple Silicon, and Intel artifacts.
- Icon source: `assets/dayblock-icon.svg`; `scripts/build_icons.py` derives Windows ICO and the macOS iconset.
- Third-party versions and license expectations are checked by `scripts/verify_licenses.py`; complete texts are stored in `licenses/` and embedded in the macOS app bundle.
