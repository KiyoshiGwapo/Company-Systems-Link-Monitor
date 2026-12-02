# UI Design

Professional, dark, uncluttered IT-monitoring look. Styling lives in
`components/theme.py`; reusable widgets in `components/`.

## Status colours (`core/status_manager.py`)
| Status | Colour |
|---|---|
| ONLINE | green `#2ecc71` |
| OFFLINE | red `#e74c3c` |
| DEGRADED | yellow `#f1c40f` |
| UNREACHABLE | orange `#e67e22` (plan gave no colour; distinct from OFFLINE) |
| CHECKING | blue `#3498db` |
| UNKNOWN, DISABLED | gray `#7f8c8d` |

## Palette
Background `#0f1419`, sidebar `#121821`, card `#1e2631`, border `#2a3342`,
text `#e6edf3`, muted text `#8b98a9`, accent `#3b82f6`.

## Layout
- Fixed 220 px sidebar with the 9 pages; active page has an accent bar.
- Page = title, subtitle, content. Cards use 12 px rounded corners and
  consistent 12-16 px spacing.
- Tables are read-only, with alternating rows and a coloured status column.
- Window minimum 900x600, default 1280x780; content stretches.
- No decorative animation.

## Components
`Sidebar`, `StatusBadge`, `StatCard`, `DataTable`. `charts.py` is added in
Phase 6 with PyQtGraph.

## Honesty rule
Screens show real values only. Empty states say so ("No events recorded yet").
Pages not yet built say which phase will deliver them.
