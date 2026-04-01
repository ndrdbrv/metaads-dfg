# Base Creative Rules — HTML Output

These are universal rules for generating Instagram creatives as HTML.
Brand-specific design rules are loaded separately per brand.

## Output Format

- Generate a SINGLE preview HTML file containing ALL slides in a visual grid
- All CSS in one shared `<style>` block — use shared classes plus per-slide overrides
- Load fonts via `@import` in the style block
- No JavaScript, no comments in output
- Semantic HTML where possible (h1, h2, p, section)
- All colours as hex values (#RRGGBB), not named colours
- Clean, readable HTML — proper indentation

## Preview Dimensions

- Slides are designed at preview scale (e.g. 360x450 for 4:5 ratio)
- Text, spacing, and fonts must be sized for this viewport — readable at 360px width
- Export to PNG happens separately at 3x scale (1080x1350)
- This means: use font sizes like 10-36px, padding like 20-28px, gaps like 8-20px

## Layout Fundamentals

- Use `display: flex` and `align-items: center` / `justify-content: center` for all centering
- Every text element must have explicit `line-height`, `letter-spacing`, and `font-weight`
- Use CSS Grid or Flexbox — never absolute positioning for main content
- Minimum padding: 20px on all sides (safe zone at preview scale)
- Stats and their labels on the same visual line — `flex-direction: row` with `align-items: baseline`

## Slide Structure

- Every slide must have a consistent header (logo/brand + slide counter) and footer (handle + swipe CTA)
- Header and footer styling shared across all slides via common classes
- Use `.light` and `.dark` classes for slide background variants
- Alternate light/dark slides for visual rhythm in carousels

## Font Loading

- Load fonts via `@import url(...)` at the top of the `<style>` block
- Use `font-display: swap` for reliability
- Stats/numbers: use `font-feature-settings: 'tnum'` for aligned digits

## Carousel Structure

- Slide 1: Hook — bold headline, minimal text, attention-grabbing
- Middle slides: Value — one key point per slide, easy to scan
- Final slide: CTA — clear call to action, contact info or next step
- Visual continuity: same background, same margins, same font sizes across all slides

## Image Usage in Slides

When brand images are available:
- Use `background-image` with `background-size: cover` and `background-position: center`
- **Full-bleed backgrounds:** Always add a gradient overlay for text readability: `background: linear-gradient(rgba(0,0,0,0.35), rgba(0,0,0,0.55)), url('...');`
- **Split layouts:** Image fills one half (top or left), text fills the other. Use `display: flex` or grid.
- **Not every slide needs an image** — mix 2-3 image slides with solid-colour slides for variety and pacing
- Text on image slides: use white text, optionally add `text-shadow: 0 1px 3px rgba(0,0,0,0.3)` for crispness
- Reference images using absolute `file://` paths provided in the prompt
- Choose images that match the slide content (e.g. beach photos for location slides, building renders for investment slides)
