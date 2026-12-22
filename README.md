# AI-Powered Traffic Violation Detection (Addis Ababa)

Senior project. Finds possible traffic violations in fixed-camera video, reads the plates of flagged
vehicles, and queues each case with evidence for a person to confirm or reject.

Covers red-light running, illegal turns, wrong-way driving, illegal stopping and speeding (screening only).

## Layout
- `system/` detection pipeline, API, web dashboard, tests and tools. Start with [`system/README.md`](system/README.md) for setup and usage.
- `system/STREAMS.md` candidate video sources and datasets, with their terms.
- `diagrams/` Mermaid sources (`*.mmd`) and rendered PNGs. Re-render with `npx -p @mermaid-js/mermaid-cli mmdc -i x.mmd -o png/x.png -s 3 -b white`.

Footage, model weights, run output and the project reports are not included.
