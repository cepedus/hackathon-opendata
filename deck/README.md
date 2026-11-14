# Build the slide deck

The 12 slides use the Target > Problem > Solution framework for NGOs and anti-corruption agencies.
The product vision is a dashboard and alert platform for procurement review at scale.
Connectors and analysis rules explain the method, not the product itself.
The slides distinguish current prototype functions, a proposed dashboard pilot, and later features to test.
They contain no buyer findings, run statistics, or credit totals.

The roadmap proposes external alerts, automatic editable investigation drafts, investigation progress records, and a later reviewer feedback loop.
All four features follow a working first release.
Drafts and findings need human review and source evidence.

## Build and view

Use Bun and the installed deckx package:

```bash
cd deck
bun install --frozen-lockfile
bun run build
```

Open `dist/index.html` in a browser.
The HTML contains its scripts and styles, so it works without a network connection.
Use the arrow keys or the slide controls to navigate.

For a local development server, use `bun run dev`.

## Verify the deck

```bash
bun run build
bun run check
bun run typecheck
```

The check renders the MDX with React and verifies 12 slides, story order, unique identifiers, tabs, tables, and a consistent palette.
It verifies the four later features, their release gate, and human review conditions.
It also checks the HTML for external script and stylesheet files.
It compares watch selectors and rule identifiers with the README, and rejects old run-specific results.
It needs no local database, report, or API key.

These checks do not measure browser layout or verify slide fit.
Browser checks failed because the current environment blocks Firefox subprocesses and its local control server.
Review all slides in a browser before a public presentation.

## Export PDF

Install Chrome or Chromium, then run:

```bash
bun run pdf
```

The output is `dist/deck.pdf`.
The current environment has no Chrome installation, so PDF export did not complete.
The deckx skill in `.agents/skills/deckx/SKILL.md` gives the manual Chrome command.

## Update the content

Edit `deck.mdx` for content, `styles.css` for the theme, and `deckx.toml` for navigation and footer text.
The deck uses HTML and CSS layouts, without custom components or new dependencies.

Source documents:

- [Project README](../README.md): platform vision, principles, rules, and roadmap.
- [Procurement reference](../docs/reference/procurement.md): current rule conditions and evidence limits.
- [Influence reference](../docs/reference/phase4.md): exact company links and reviewed evidence conditions.
- [Nightly alerts guide](../docs/how-to/nightly-alerts.md): saved watches, scheduling, and RSS delivery.

The product roadmap also reflects the proposed features in the deck, not current implementation claims.
Update the deck when the README, current functions, or proposed roadmap change.
Keep proposed features separate from current capabilities.
The deck build makes no paid API requests.
