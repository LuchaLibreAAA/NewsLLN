# News Summary — UI Design Direction

## Product character

Design this app as a compact digital newspaper for people who want the essential facts quickly and want to see where those facts came from. The interface should feel lively through strong type, generous whitespace, clear story hierarchy, and a confident vermilion accent—not through gradients, glow, or decorative color overload.

The current product has two core screens: a latest-stories index and an individual story briefing. The index displays a headline, short summary, category, source count, and last-updated time. The detail page adds key bullets with numbered citations, reporting disagreements, and a numbered source list. The redesign keeps these flows and their data intact.

## Visual system

### Color and surfaces

- Page background: newsprint `#F9F8F6`.
- Primary text: ink `#121212`.
- Secondary text: warm charcoal `#625F5A`.
- Hairline rules: ink at 10% opacity; use these to divide stories and sections.
- Accent: vermilion `#D9381E`, reserved for active navigation, live/update markers, citation focus, and primary actions.
- Quiet surface: paper white `#FFFFFF` for occasional inset briefing or source sections; avoid a stack of rounded cards.

Make the page feel colorful and energetic through contrast, varied headline scale, category labels, and occasional large vermilion markers. Keep the accent disciplined so that urgent states remain easy to spot. Avoid purple/blue gradients, neon, heavy shadows, and dark-mode styling.

### Typography

Use Newsreader (or a comparable high-contrast editorial serif) for the publication name, story headlines, and briefing title. Use a neutral sans-serif such as Inter or system UI for summaries, controls, and long-form text. Use a compact monospace with tabular numerals for category labels, update times, source counts, and reading metadata.

Keep article and summary paragraphs at a maximum measure of about 65 characters. Headlines may span wider areas in the lead story. Use a clear scale: publication masthead, lead headline, story headline, section heading, body, and metadata. Prefer readable line-height and restrained weight over all-caps display text.

### Rules, spacing, and shape

Use a consistent spacing scale based on 4px. Favor open layouts and 1px dividers over bordered cards. Story rows should have visible breathing room, with a subtle 150ms color or underline transition on hover. Keep corner rounding minimal and reserve it for small interactive controls or source pills. Use crisp 1.5px stroke icons with a shared size and alignment; do not add decorative icons where a label is clearer.

## Screen 1: Latest briefing feed (`/`)

### Header

Create a slim, full-width paper masthead with a hairline rule beneath it. Place the publication name at left in the editorial serif. A small monospace edition label or current date can sit opposite it when available. The masthead links home and stays visually quiet so the news leads.

### Feed structure

Replace the narrow centered stack of identical cards with an asymmetric newspaper layout:

- A wide lead-story column for the first story, with the largest serif headline and a short, readable summary.
- A narrower adjacent rail for supporting stories, divided by a vertical hairline on wide screens.
- Subsequent stories arranged in a flowing two-column feed, with horizontal rules defining story boundaries rather than individual card containers.
- On small screens, collapse to one column in reading order and remove the vertical divider.

Each story entry contains a category label, linked headline, summary, and a compact metadata row with source count and update time. Make the entire headline area easy to target while keeping visible keyboard focus. The headline shifts to vermilion or gains a fine underline on hover, with a 150ms transition.

If there are no stories, show a calm empty state with a direct explanation and a small publication-style rule. Do not imply that a refresh or search control exists unless the product adds that behavior.

## Screen 2: Story briefing (`/story/<id>`)

### Story heading

Start with a simple “Back to stories” link, then a narrow article column. Show the category and update/source metadata in monospace above a large serif headline. Follow with the existing TL;DR as a clearly labeled “Briefing” paragraph, not a generic AI banner. A one-line provenance note may explain that the briefing synthesizes reporting and link to the sources section.

### Key takeaways

Present the existing bullets as a “Key takeaways” section. Each item gets comfortable vertical spacing and a fine divider where needed. Keep its citation numbers inline as small superscripts. Citation links use vermilion on hover/focus and move readers to the corresponding source entry.

### Reporting differences

When disagreements exist, show a “Where reports differ” section with a restrained vermilion left rule and neutral paper background. Keep it distinct from the main briefing without using warning-yellow boxes; disagreement is useful context, not an error state.

### Sources

Retain the numbered source list at the end. Show the publisher name as the strongest label and the article title as the link. Style each source as a compact row separated by hairlines. If favicon assets are available, use small publisher marks inside tidy pills; otherwise render publisher names cleanly and avoid broken-image placeholders. Open external sources in a new tab with the current safe link behavior.

## Interactions and accessibility

- Use 150ms transitions for headline hover/focus and other color changes; topic controls, if introduced later, can use a subtle active scale. The current app has no topic filtering, so this document does not add a filter requirement.
- Keep all links and controls keyboard accessible with a visible focus ring in the accent color.
- Preserve semantic headings, article landmarks, source anchors, readable contrast, and responsive reflow.
- Use direct labels: “Briefing,” “Key takeaways,” “Where reports differ,” “Sources,” and “Updated …”. Avoid chatbot language, sparkle marks, robot avatars, and promotional AI copy.
- If a future loading state is needed, use text-shaped skeleton lines and a serif headline placeholder rather than a spinner. The current server-rendered pages do not expose a summary-generation loading state.

## Content and data behavior to preserve

- The home page continues to list up to the current set of summarized stories and links each headline to its detail page.
- Preserve headline fallback, summary text, category, source count, and last-updated metadata.
- The detail page continues to show the TL;DR, cited bullets, optional disagreements, and numbered source links.
- Keep citation numbering and anchor targets aligned with the existing source list.
- Keep the existing empty-feed message and missing-story 404 behavior.

## Implementation notes for a later redesign

The app is a small Flask/Jinja server-rendered site. The shared visual tokens and responsive layout belong in `news_app/templates/base.html`; feed structure belongs in `news_app/templates/index.html`; briefing hierarchy belongs in `news_app/templates/story.html`. This document describes the intended UI only and does not change those templates or add behavior.
