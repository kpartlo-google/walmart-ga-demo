---
name: walmart-brand-design
description: Applies official Walmart Supercenter #2154 visual identity tokens, inline 6-ray Spark SVG branding, compact non-sticky executive layout architecture, mobile-responsive tables/cards, and strict XSS-safe vanilla DOM construction (`mandatory-secure-web-skills`) for self-contained interactive HTML operational reports and 16:9 `.pptx` briefings. Use whenever generating HTML dashboards, Start-of-Day/End-of-Day store workbenches, Automotive diagnostic views, or presentation slides for Walmart store operations. Don't use for plain-text/Markdown escalation email drafts or backend Python code.
---

# Walmart Supercenter #2154 — Brand Design & Secure HTML Architecture

Use this design system whenever rendering interactive HTML operational briefings or `16:9` `.pptx` executive slides for **Walmart Supercenter #2154**.

## 1. Official Walmart Brand & Semantic CSS Tokens

Declare these exact custom properties in `:root` inside an inline `<style>` block (zero external Google Fonts or CDN stylesheets; use system UI sans-serif stack):

```css
:root {
  /* Official Walmart Brand Palette */
  --wmt-blue: #0071CE;
  --wmt-blue-deep: #004F9A;
  --wmt-navy: #041E42;
  --wmt-spark: #FFC220;
  --wmt-spark-ink: #8A5A00;
  --wmt-tint: #E6F1FC;

  /* Neutral Executive Surfaces */
  --canvas: #F4F6F9;
  --surface: #FFFFFF;
  --surface-subtle: #F8FAFC;
  --border: #D9E2EC;
  --ink-primary: #0F172A;
  --ink-secondary: #334155;
  --ink-muted: #64748B;

  /* Semantic Governance Status Tokens (WCAG AA Accessible) */
  --healthy-bg: #ECFDF5;
  --healthy-fg: #065F46;
  --healthy-border: #A7F3D0;
  --watch-bg: #FFFBEB;
  --watch-fg: #92400E;
  --watch-border: #FDE68A;
  --action-bg: #FEF2F2;
  --action-fg: #991B1B;
  --action-border: #FECACA;

  --radius-card: 12px;
  --radius-pill: 999px;
  --shadow-card: 0 1px 3px rgba(4, 30, 66, 0.06), 0 1px 2px rgba(4, 30, 66, 0.04);
  --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
}
```

---

## 2. Inline Walmart 6-Ray Spark `<svg>` & Header Lockup

**Zero external image URLs or CDNs.** Render the header lockup with an inline `28px` 6-ray Spark `<svg>` (`#FFC220`) on a `--wmt-navy` or `--wmt-blue-deep` top bar alongside `WALMART SUPERCENTER #2154` and the BigQuery provenance badge:

```html
<header class="wmt-header">
  <div class="wmt-brand">
    <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
      <g fill="#FFC220">
        <rect x="14.2" y="1.5" width="3.6" height="8.5" rx="1.8" />
        <rect x="14.2" y="22.0" width="3.6" height="8.5" rx="1.8" />
        <rect x="14.2" y="1.5" width="3.6" height="8.5" rx="1.8" transform="rotate(60 16 16)" />
        <rect x="14.2" y="22.0" width="3.6" height="8.5" rx="1.8" transform="rotate(60 16 16)" />
        <rect x="14.2" y="1.5" width="3.6" height="8.5" rx="1.8" transform="rotate(120 16 16)" />
        <rect x="14.2" y="22.0" width="3.6" height="8.5" rx="1.8" transform="rotate(120 16 16)" />
      </g>
    </svg>
    <h1 class="wmt-title">WALMART SUPERCENTER #2154 — Store Manager Brief</h1>
  </div>
  <span class="wmt-provenance">BQ: walmart_store_ops_2154 • walmart-store-ops-mcp</span>
</header>
```

---

## 3. Compact Non-Sticky Chrome & Generous Executive Whitespace

Follow these exact spatial rules so the Store Manager sees the answer immediately without viewport clutter:

- **NEVER Sticky or Fixed:** **NEVER** apply `position: sticky` or `position: fixed` to `.wmt-header`, `.wmt-filter-bar`, or any toolbar/banner. Both scroll naturally with the document.
- **Slim 1-Row Header & Filter Chrome:**
  - `.wmt-header`: Single horizontal row, `padding: 10px 24px`, `background: var(--wmt-navy)`, `#FFFFFF` text, `28px` Spark `<svg>`, concise 1-line `h1` (`font-size: 16px; font-weight: 700; margin: 0`).
  - `.wmt-filter-bar`: Single horizontal row, `padding: 8px 14px`, `background: var(--surface)`, `1px solid var(--border)`, slim pill buttons (`padding: 5px 12px; font-size: 13px`) + compact `<select>`.
- **Generous Body Breathing Room & Curation:**
  - Main container: `max-width: 1240px; margin: 0 auto; padding: 24px;` on `background: var(--canvas)`.
  - Section vertical rhythm: `gap: 24px` (or `margin-bottom: 24px`) between every major section.
  - Cards: `padding: 20px 24px`, `background: var(--surface)`, `border: 1px solid var(--border)`, `border-radius: var(--radius-card)`, `box-shadow: var(--shadow-card)`.
  - Typography & Metrics: `14px` (`line-height: 1.55`) body copy; enforce `font-variant-numeric: tabular-nums` on **every** KPI value, currency figure, percentage, wait time, and table number.
  - **Curated Tables Only:** `12px 14px` cell padding, maximum **`5–6` spacious columns** and **`6–8` focal/flagged rows**. Pair tables with inline horizontal bar comparisons instead of dumping wide multi-column spreadsheets.
  - **Mobile Responsive (`@media (max-width: 767px)`):** Stack KPI grids to 1–2 columns, wrap filter pills cleanly, and convert data table rows into stacked summary cards or expandable `<details>` accordions with `data-label` headers so horizontal scrolling is never required on a Store Manager's handheld device.

---

## 4. Strict Security & XSS-Safe Vanilla DOM Hygiene

Enforce `mandatory-secure-web-skills` across every generated HTML artifact:

1. **Zero External Dependencies & Strict CSP:** Never emit external `<script src>`, `<link href>`, `@import`, `fetch()`, or `XMLHttpRequest`. Include `<meta charset="utf-8">`, `<meta name="viewport" content="width=device-width, initial-scale=1">`, and `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none';">` (note: when served via a backend HTTP server rather than a standalone local artifact, pair nonces with `X-Content-Type-Options: nosniff` and `frame-ancestors 'none'`).
2. **Forbidden Unsafe Sinks & Blocking Dialogs:**
   - **NEVER** use `innerHTML`, `outerHTML`, `document.write`, `insertAdjacentHTML`, `eval()`, or `new Function()`.
   - **NEVER** use `alert()`, `confirm()`, or `prompt()`, and **NEVER** store tokens/PII in `localStorage`/`sessionStorage` or dump objects to `console.log`. Mask any personal contact identifiers if ever present.
3. **Safe DOM Construction Pattern:** Build and filter dynamic views exclusively via `document.createElement()`, `document.createElementNS()`, `setAttribute()`, `textContent`, `appendChild()`, and `replaceChildren()`:

```javascript
function createEl(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function renderRows(tbodyEl, items, buildRowFn) {
  const fragment = document.createDocumentFragment();
  for (const item of items) {
    fragment.appendChild(buildRowFn(item));
  }
  tbodyEl.replaceChildren(fragment);
}
```

## 5. `16:9` PowerPoint (`.pptx`) Adaptation
When the user explicitly requests presentation slides instead of HTML, apply `--wmt-navy` (`#041E42`) title headers, `--wmt-blue` (`#0071CE`) primary data accents, `--wmt-spark` (`#FFC220`) callout highlights, `#FFFFFF` card surfaces on `#F4F6F9` slide backgrounds, and max 4–5 bullets or one curated table per `16:9` slide.
