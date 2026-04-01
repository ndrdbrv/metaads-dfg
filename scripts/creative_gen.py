#!/usr/bin/env python3
"""Instagram Creative Generator — AI-powered on-brand Instagram creatives.

Uses Claude Opus 4.6 to generate a single preview HTML with all slides,
then exports individual high-res PNGs via Playwright when ready.

Each brand gets its own evolving design system prompt that learns from
every refinement.

Workflow:
    1. Extract brand:   python creative_gen.py extract-brand --file website.html [--url https://yoursite.com]
    2. Generate:        python creative_gen.py create-creatives --prompt "carousel about X" [--slides 5] [--ratio 4:5]
    3. Review:          Open preview.html in your browser — all slides visible at once
    4. Refine:          python creative_gen.py refine --file preview.html --slide 3 --instruction "make heading bigger"
    5. Export:           python creative_gen.py export --file preview.html [--ratio 4:5]

Output structure:
    creatives/
      {Company Name}/
        assets/             → symlink to brand images
        Creatives/
          {date} {prompt}/
            preview.html    ← open this to review
            slide_1.png     ← exported after approval
            slide_2.png
            ...

Setup:
    pip install anthropic playwright Pillow
    playwright install chromium
    export ANTHROPIC_API_KEY='your-key'
"""

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright
from PIL import Image

# ── Config ───────────────────────────────────────────────────────────────────

DEFAULT_BRAND_DIR = os.path.expanduser("~/.clawdbot/workspace/brands")
OUTPUT_BASE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "creatives")
BASE_PROMPT_PATH = Path(__file__).parent / "creative_system_prompt.md"
MODEL = "claude-opus-4-6-20250219"

# Preview dimensions (design at this size — fonts look right in browser)
PREVIEW_MAP = {
    "4:5": (360, 450),
    "1:1": (360, 360),
    "9:16": (360, 640),
}

# Export dimensions (3x preview for high-res PNG)
SCALE_FACTOR = 3


# ── Helpers ──────────────────────────────────────────────────────────────────

def get_arg(flag, default=None):
    if flag in sys.argv:
        idx = sys.argv.index(flag)
        if idx + 1 < len(sys.argv):
            return sys.argv[idx + 1]
    return default


def brand_prompt_path_for(brand_path):
    return str(Path(brand_path).parent / "design_system.md")


def build_output_dir(brand_path, prompt):
    """Build the output folder structure: creatives/{Brand Name}/Creatives/{date} {prompt slug}/"""
    brand = load_brand(brand_path)
    company = brand.get("company_name", "Unknown Brand")

    # Clean company name for folder
    company_folder = re.sub(r'[^\w\s&\'-]', '', company).strip()

    # Build prompt slug — first 60 chars, cleaned
    prompt_slug = re.sub(r'[^\w\s-]', '', prompt).strip()
    if len(prompt_slug) > 60:
        prompt_slug = prompt_slug[:60].rsplit(' ', 1)[0]

    date_str = datetime.now().strftime("%Y-%m-%d")
    creatives_folder = f"{date_str} {prompt_slug}"

    output_dir = os.path.join(OUTPUT_BASE_DIR, company_folder, "Creatives", creatives_folder)
    os.makedirs(output_dir, exist_ok=True)

    # Symlink assets into the brand folder so relative paths work in preview HTML
    assets_dir = os.path.join(os.path.dirname(brand_path), "assets")
    brand_output_dir = os.path.join(OUTPUT_BASE_DIR, company_folder)
    assets_link = os.path.join(brand_output_dir, "assets")
    if os.path.exists(assets_dir) and not os.path.exists(assets_link):
        os.symlink(assets_dir, assets_link)

    return output_dir


def load_base_prompt():
    if BASE_PROMPT_PATH.exists():
        return BASE_PROMPT_PATH.read_text()
    return ""


def load_brand_prompt(brand_path):
    prompt_path = brand_prompt_path_for(brand_path)
    if os.path.exists(prompt_path):
        return Path(prompt_path).read_text()
    return ""


def build_full_system_prompt(brand_path):
    base = load_base_prompt()
    brand_specific = load_brand_prompt(brand_path)
    parts = [base]
    if brand_specific:
        parts.append(f"\n\n---\n\n# Brand-Specific Design System\n\n{brand_specific}")
    return "\n".join(parts)


def resolve_brand_path(brand_arg):
    if brand_arg and os.path.exists(brand_arg):
        return brand_arg
    if brand_arg:
        candidate = os.path.join(DEFAULT_BRAND_DIR, brand_arg, "brand_profile.json")
        if os.path.exists(candidate):
            return candidate
    if os.path.exists(DEFAULT_BRAND_DIR):
        brands = []
        for name in os.listdir(DEFAULT_BRAND_DIR):
            p = os.path.join(DEFAULT_BRAND_DIR, name, "brand_profile.json")
            if os.path.exists(p):
                brands.append((os.path.getmtime(p), p))
        if brands:
            brands.sort(reverse=True)
            return brands[0][1]
    print("No brand profile found. Run 'extract-brand' first.")
    sys.exit(1)


def load_brand(path):
    with open(path) as f:
        return json.load(f)


def save_brand(profile, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(profile, f, indent=2)
    print(f"Brand profile saved: {path}")


def save_brand_prompt(content, brand_path):
    prompt_path = brand_prompt_path_for(brand_path)
    with open(prompt_path, "w") as f:
        f.write(content)
    print(f"Design system saved: {prompt_path}")


def append_to_brand_prompt(new_rules, brand_path):
    prompt_path = brand_prompt_path_for(brand_path)
    existing = ""
    if os.path.exists(prompt_path):
        existing = Path(prompt_path).read_text()
    updated = existing.rstrip() + f"\n\n## Learned Rules ({datetime.now().strftime('%Y-%m-%d')})\n\n{new_rules}\n"
    with open(prompt_path, "w") as f:
        f.write(updated)
    print(f"  Design system updated with new rules")


def call_claude(system_prompt, user_message, max_tokens=16000):
    import anthropic

    azure_key = os.environ.get("AZURE_ANTHROPIC_API_KEY")
    azure_endpoint = os.environ.get("AZURE_ANTHROPIC_ENDPOINT")

    if azure_key and azure_endpoint:
        client = anthropic.AnthropicFoundry(
            api_key=azure_key,
            base_url=azure_endpoint,
        )
    else:
        client = anthropic.Anthropic()

    response = client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    )
    return response.content[0].text


def extract_html_blocks(text):
    blocks = re.findall(r"```html\s*\n(.*?)```", text, re.DOTALL)
    if blocks:
        return blocks
    blocks = re.findall(r"(<!DOCTYPE html>.*?</html>)", text, re.DOTALL | re.IGNORECASE)
    if blocks:
        return blocks
    if text.strip().startswith("<") and text.strip().endswith(">"):
        return [text.strip()]
    return []


def extract_slides_from_preview(preview_path):
    """Extract individual slide HTML from a preview file by finding .slide elements."""
    html = Path(preview_path).read_text()

    # Extract the shared styles from the preview
    style_match = re.search(r"<style>(.*?)</style>", html, re.DOTALL)
    styles = style_match.group(1) if style_match else ""

    # Extract font imports
    font_imports = re.findall(r"@import url\([^)]+\);", styles)
    font_links = re.findall(r'<link[^>]+fonts[^>]+>', html)

    # Find each slide's inner HTML
    slide_pattern = re.compile(
        r'<div class="slide-container">\s*<div class="slide-label">[^<]*</div>\s*<div class="slide ([^"]*)">(.*?)</div>\s*</div>\s*</div>',
        re.DOTALL
    )

    # More robust: split by slide-container
    containers = re.findall(
        r'<div class="slide-container">.*?</div>\s*</div>\s*</div>',
        html, re.DOTALL
    )

    if not containers:
        # Fallback: try to find slide divs directly
        containers = re.findall(
            r'(<div class="slide\b[^"]*".*?</div>\s*</div>)',
            html, re.DOTALL
        )

    return html, styles, font_imports, font_links, containers


def render_slide_to_png(html_content, png_path, width, height):
    """Render a standalone slide HTML string to PNG at 3x scale."""
    # Write to temp file
    tmp_path = png_path.rsplit(".", 1)[0] + "_tmp.html"
    with open(tmp_path, "w") as f:
        f.write(html_content)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(
            viewport={"width": width, "height": height},
            device_scale_factor=SCALE_FACTOR,
        )
        page.goto(f"file://{os.path.abspath(tmp_path)}")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)
        page.screenshot(path=png_path, full_page=False)
        browser.close()

    os.remove(tmp_path)
    export_w = width * SCALE_FACTOR
    export_h = height * SCALE_FACTOR
    print(f"  Exported: {png_path} ({export_w}x{export_h}px)")


def download_assets(html_content, base_url, assets_dir):
    """Download all images, icons, and SVGs from HTML into categorised folders."""
    import requests
    from urllib.parse import urljoin, urlparse

    os.makedirs(os.path.join(assets_dir, "hero"), exist_ok=True)
    os.makedirs(os.path.join(assets_dir, "icons"), exist_ok=True)
    os.makedirs(os.path.join(assets_dir, "general"), exist_ok=True)

    # Collect all image URLs from multiple sources
    image_urls = set()

    # <img> tags — src, data-src, data-lazy-src
    for attr in ["src", "data-src", "data-lazy-src", "data-original"]:
        for match in re.findall(rf'<img[^>]+{attr}=["\']([^"\']+)["\']', html_content):
            image_urls.add(match)

    # srcset attributes
    for srcset in re.findall(r'srcset=["\']([^"\']+)["\']', html_content):
        for entry in srcset.split(","):
            url = entry.strip().split()[0]
            if url:
                image_urls.add(url)

    # CSS background-image: url(...)
    for match in re.findall(r'background(?:-image)?\s*:[^;]*url\(["\']?([^"\')\s]+)["\']?\)', html_content):
        image_urls.add(match)

    # <source> tags
    for match in re.findall(r'<source[^>]+srcset=["\']([^"\']+)["\']', html_content):
        for entry in match.split(","):
            url = entry.strip().split()[0]
            if url:
                image_urls.add(url)

    # <link rel="icon"> and OG images
    for match in re.findall(r'<link[^>]+href=["\']([^"\']+)["\'][^>]*rel=["\'](?:icon|apple-touch-icon|shortcut icon)["\']', html_content):
        image_urls.add(match)
    for match in re.findall(r'<link[^>]+rel=["\'](?:icon|apple-touch-icon|shortcut icon)["\'][^>]*href=["\']([^"\']+)["\']', html_content):
        image_urls.add(match)
    for match in re.findall(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*property=["\']og:image["\']', html_content):
        image_urls.add(match)
    for match in re.findall(r'<meta[^>]+property=["\']og:image["\'][^>]*content=["\']([^"\']+)["\']', html_content):
        image_urls.add(match)

    # Resolve relative URLs
    resolved = set()
    for url in image_urls:
        if url.startswith("data:"):
            continue
        full_url = urljoin(base_url, url)
        resolved.add(full_url)

    # Filter out tracking pixels and non-image URLs
    image_extensions = {".jpg", ".jpeg", ".png", ".webp", ".svg", ".gif", ".avif", ".ico"}
    filtered = set()
    for url in resolved:
        parsed = urlparse(url)
        path_lower = parsed.path.lower()
        if any(path_lower.endswith(ext) for ext in image_extensions):
            filtered.add(url)
        elif "/wp-content/" in url or "/uploads/" in url or "/images/" in url or "/assets/" in url or "/media/" in url:
            filtered.add(url)

    print(f"  Found {len(filtered)} image URLs to download...")

    manifest = []
    seen_filenames = set()
    downloaded = 0

    for url in sorted(filtered):
        try:
            resp = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"}, stream=True)
            if not resp.ok:
                continue

            content_type = resp.headers.get("content-type", "")
            if not any(t in content_type for t in ["image", "svg", "octet-stream"]):
                continue

            # Generate filename
            parsed = urlparse(url)
            filename = os.path.basename(parsed.path) or "image"
            if not any(filename.lower().endswith(ext) for ext in image_extensions):
                if "svg" in content_type:
                    filename += ".svg"
                elif "png" in content_type:
                    filename += ".png"
                elif "webp" in content_type:
                    filename += ".webp"
                else:
                    filename += ".jpg"

            # Deduplicate filenames
            base_name = filename
            counter = 1
            while filename in seen_filenames:
                name, ext = os.path.splitext(base_name)
                filename = f"{name}_{counter}{ext}"
                counter += 1
            seen_filenames.add(filename)

            # Save to temp first, then categorise
            data = resp.content
            if len(data) < 100:  # Skip tiny tracking pixels
                continue

            tmp_path = os.path.join(assets_dir, filename)
            with open(tmp_path, "wb") as f:
                f.write(data)

            # Categorise by dimensions
            category = "general"
            width, height = 0, 0
            is_svg = filename.lower().endswith(".svg")

            if not is_svg:
                try:
                    with Image.open(tmp_path) as img:
                        width, height = img.size
                    if width < 10 and height < 10:  # Tracking pixel
                        os.remove(tmp_path)
                        continue
                    elif width > 800 or height > 800:
                        category = "hero"
                    elif width < 200 and height < 200:
                        category = "icons"
                except Exception:
                    pass
            else:
                category = "icons"

            # Move to category folder
            final_path = os.path.join(assets_dir, category, filename)
            os.rename(tmp_path, final_path)

            manifest.append({
                "filename": filename,
                "category": category,
                "path": final_path,
                "source_url": url,
                "width": width,
                "height": height,
                "is_svg": is_svg,
            })
            downloaded += 1

        except Exception:
            continue

    # Save manifest
    manifest_path = os.path.join(assets_dir, "manifest.json")
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)

    hero_count = sum(1 for m in manifest if m["category"] == "hero")
    icon_count = sum(1 for m in manifest if m["category"] == "icons")
    general_count = sum(1 for m in manifest if m["category"] == "general")

    print(f"  Downloaded {downloaded} assets: {hero_count} hero, {icon_count} icons, {general_count} general")

    return {
        "dir": assets_dir,
        "manifest": manifest_path,
        "hero_count": hero_count,
        "icon_count": icon_count,
        "total": downloaded,
    }


# ── Commands ─────────────────────────────────────────────────────────────────

def extract_brand(file_path, url=None, save_path=None):
    """Extract brand identity, download assets, and generate a brand-specific design system prompt."""
    if not os.path.exists(file_path):
        print(f"File not found: {file_path}")
        sys.exit(1)

    html_content = Path(file_path).read_text(errors="ignore")
    full_html = html_content  # Keep full copy for asset extraction
    if len(html_content) > 100000:
        html_content = html_content[:100000] + "\n\n[... truncated ...]"

    url_context = ""
    live_html = ""
    if url:
        try:
            import requests
            resp = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            if resp.ok:
                live_html = resp.text
                url_context = f"\n\nLive site HTML from {url}:\n\n{live_html[:50000]}"
            else:
                print(f"Warning: Could not fetch {url} (status {resp.status_code})")
        except Exception as e:
            print(f"Warning: Could not fetch {url}: {e}")

    profile_system = """You are a brand analyst. Analyse the provided website HTML and extract a structured brand profile.

Return ONLY valid JSON (no markdown, no explanation) with this exact structure:
{
  "company_name": "string",
  "tagline": "string or null",
  "description": "one paragraph about what the company does",
  "colors": {
    "primary": "#hex",
    "secondary": "#hex",
    "accent": "#hex",
    "background": "#hex",
    "text": "#hex",
    "additional": ["#hex", ...]
  },
  "fonts": {
    "heading": "Font Family Name",
    "body": "Font Family Name"
  },
  "tone": "description of brand voice/tone in 1-2 sentences",
  "key_messages": ["list", "of", "key", "value", "propositions"],
  "visual_style": "description of overall visual aesthetic in 1-2 sentences",
  "logo_description": "description of logo if found, or null",
  "cta_style": "how CTAs are styled — button shape, colours, text patterns"
}

Be precise with hex colours — extract from CSS, inline styles, and style tags.
For fonts, look at @font-face, Google Fonts links, and font-family declarations.
For tone, analyse the actual copy on the page."""

    user_msg = f"Here is the website HTML file:\n\n{html_content}{url_context}"

    print("Step 1/2: Extracting brand identity...")
    response = call_claude(profile_system, user_msg, max_tokens=4000)

    try:
        profile = json.loads(response)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", response, re.DOTALL)
        if match:
            profile = json.loads(match.group())
        else:
            print("Error: Could not parse brand profile.")
            print(response)
            sys.exit(1)

    profile["extracted_at"] = datetime.now().isoformat()
    profile["source_file"] = os.path.abspath(file_path)
    if url:
        profile["source_url"] = url

    if save_path:
        brand_path = save_path
    else:
        slug = re.sub(r"[^a-z0-9]+", "-", profile.get("company_name", "unknown").lower()).strip("-")
        brand_path = os.path.join(DEFAULT_BRAND_DIR, slug, "brand_profile.json")

    save_brand(profile, brand_path)

    # ── Step 2: Download assets ──

    assets_html = live_html or full_html
    base_url = url or f"file://{os.path.abspath(file_path)}"
    assets_dir = os.path.join(os.path.dirname(brand_path), "assets")

    print("Step 2/3: Downloading brand assets...")
    assets_info = download_assets(assets_html, base_url, assets_dir)
    profile["assets"] = assets_info
    save_brand(profile, brand_path)

    # ── Step 3: Generate brand-specific design system prompt ──

    assets_context = ""
    if assets_info["total"] > 0:
        manifest = json.load(open(assets_info["manifest"]))
        hero_list = [m["filename"] for m in manifest if m["category"] == "hero"]
        assets_context = f"""

## Available Brand Assets
The brand has {assets_info['total']} downloaded assets:
- {assets_info['hero_count']} hero/large images (suitable for backgrounds): {', '.join(hero_list[:10])}
- {assets_info['icon_count']} icons/small images (logos, icons)

Include guidance on how to use these images in creatives:
- How to overlay text on hero images (gradient direction, opacity, colour)
- When to use full-bleed image backgrounds vs split layouts
- Text shadow or backdrop rules for readability on photos"""

    design_system_prompt = """You are a design system architect. Given a brand profile and the raw HTML of a website, write a comprehensive design system prompt for generating Instagram creatives for this brand.

Include:
1. **Colour Usage Rules** — which colour goes where (backgrounds, headings, body text, accents, CTAs). Exact hex values.
2. **Typography Rules** — exact font families, weights, letter-spacing, line-height. Include the font import URL.
3. **Visual Style** — overall aesthetic description.
4. **Tone & Copy Style** — how copy should sound. Example phrasings.
5. **Layout Patterns** — preferred approaches (centred, left-aligned, card-based, etc).
6. **CTA Style** — exact button styling (border-radius, background, text colour, padding).
7. **Photography & Image Usage** — how brand photography should be used in creatives (overlays, gradients, split layouts, text readability on images).
8. **Do's and Don'ts** — specific rules for this brand.

Be extremely specific — exact hex codes, font names, pixel values. This is the single source of truth for all creatives.

Return ONLY markdown content, no wrapping code blocks."""

    design_user_msg = f"## Brand Profile\n{json.dumps(profile, indent=2)}\n\n## Source HTML\n{html_content[:60000]}{assets_context}"

    print("Step 3/3: Building brand design system...")
    design_system = call_claude(design_system_prompt, design_user_msg, max_tokens=8000)
    save_brand_prompt(design_system, brand_path)

    print(f"\n  Company:    {profile.get('company_name', '?')}")
    print(f"  Tagline:    {profile.get('tagline', '—')}")
    print(f"  Primary:    {profile['colors'].get('primary', '?')}")
    print(f"  Secondary:  {profile['colors'].get('secondary', '?')}")
    print(f"  Heading:    {profile['fonts'].get('heading', '?')}")
    print(f"  Body:       {profile['fonts'].get('body', '?')}")
    print(f"  Tone:       {profile.get('tone', '?')}")
    print(f"  Assets:     {assets_info['total']} ({assets_info['hero_count']} hero, {assets_info['icon_count']} icons)")
    print(f"\n  Brand dir:  {os.path.dirname(brand_path)}")
    return profile


def create_creatives(prompt, slides=5, ratio="4:5", brand_path=None, output_dir=None):
    """Generate a single preview HTML with all carousel slides."""
    brand_path = resolve_brand_path(brand_path)
    brand = load_brand(brand_path)
    system_prompt = build_full_system_prompt(brand_path)

    # Build folder structure: creatives/{Brand}/Creatives/{date} {prompt}/
    if output_dir is None:
        output_dir = build_output_dir(brand_path, prompt)

    preview_w, preview_h = PREVIEW_MAP.get(ratio, PREVIEW_MAP["4:5"])
    export_w = preview_w * SCALE_FACTOR
    export_h = preview_h * SCALE_FACTOR

    # Remove assets paths from the brand block sent to Claude (they're local paths)
    brand_for_prompt = {k: v for k, v in brand.items() if k != "assets"}
    brand_block = json.dumps(brand_for_prompt, indent=2)
    company = brand.get("company_name", "Brand")

    # Build assets section if images are available
    assets_section = ""
    assets_info = brand.get("assets", {})
    if assets_info.get("total", 0) > 0 and os.path.exists(assets_info.get("manifest", "")):
        manifest = json.load(open(assets_info["manifest"]))
        hero_images = [m for m in manifest if m["category"] == "hero"]
        icon_images = [m for m in manifest if m["category"] == "icons"]

        if hero_images:
            hero_list = "\n".join(
                f"  - `{m['filename']}` ({m['width']}x{m['height']}px) — use as: `background-image: url('../../assets/hero/{m['filename']}')`"
                for m in hero_images[:15]
            )
            assets_section = f"""

## Available Brand Images
You have {len(hero_images)} hero images available for use as slide backgrounds:
{hero_list}

### How to use images:
- Reference images using RELATIVE paths: `../../assets/hero/filename.avif`
- For full-bleed backgrounds: `background: linear-gradient(rgba(0,0,0,0.4), rgba(0,0,0,0.5)), url('../../assets/hero/filename.avif'); background-size: cover; background-position: center;`
- For split layouts: use the image in a div with `background-image` on one half and text on the other
- Always add a dark gradient overlay when placing text on photos for readability
- Choose images that match the slide's topic (beach shots for location, buildings for investment, etc.)
- Not every slide needs an image — mix image slides with solid-colour slides for variety"""

        if icon_images:
            icon_list = ", ".join(m["filename"] for m in icon_images[:10])
            assets_section += f"""

You also have {len(icon_images)} icons/logos available: {icon_list}
- Use via: `<img src="../../assets/icons/filename.svg" style="height: 20px;">`"""

    user_msg = f"""## Brand Profile
{brand_block}

## Task
Create a single HTML preview file containing an Instagram carousel with exactly {slides} slides.

**Topic/prompt:** {prompt}

**Slide dimensions:** {preview_w}x{preview_h}px (aspect ratio {ratio})
**Export size:** {export_w}x{export_h}px (rendered at {SCALE_FACTOR}x)
{assets_section}

## Preview HTML Structure
Return a SINGLE complete HTML file (not multiple files) structured like this:

```
<body>
  <h1 class="page-title">{company} — Instagram Carousel</h1>
  <div class="slides-wrapper">
    <div class="slide-container">
      <div class="slide-label">Slide 1 — Hook</div>
      <div class="slide slide-1 light/dark">
        <!-- slide content -->
      </div>
    </div>
    <!-- more slides... -->
  </div>
</body>
```

## Layout Rules for the Preview Wrapper
- body: background #2a2a2a, padding 40px 20px, display flex, flex-direction column, align-items center, gap 16px
- .page-title: font-size 13px, font-weight 500, letter-spacing 2px, uppercase, color rgba(255,255,255,0.5), margin-bottom 24px
- .slides-wrapper: display flex, flex-wrap wrap, gap 20px, justify-content center, max-width 1800px
- .slide-container: position relative
- .slide-label: font-size 10px, letter-spacing 2px, uppercase, color rgba(255,255,255,0.4), margin-bottom 6px, text-align center, font-weight 500
- .slide: width {preview_w}px, height {preview_h}px, overflow hidden, border-radius 4px
- body background: #2a2a2a (neutral grey — distinct from slide colours)

## Slide Content Rules
- Each .slide div is exactly {preview_w}x{preview_h}px — this IS the creative
- Design fonts, spacing, and layout for this viewport size — text must be readable at {preview_w}px width
- All slides share one <style> block — use shared classes plus per-slide overrides
- Consistent header pattern (logo/brand + slide counter) and footer pattern (handle + swipe indicator) across all slides
- Slide 1: Hook — bold, attention-grabbing
- Middle slides: Value — one key point per slide
- Final slide: CTA — clear call to action
- Load fonts via @import in the <style> block
- Use .light and .dark classes to alternate slide backgrounds for visual rhythm

Return ONLY the complete HTML file in a single ```html code block."""

    full_system = f"{system_prompt}\n\n---\n\nGenerate the preview HTML now. Return ONLY the complete HTML in a single code block."

    print(f"Generating {slides} slides ({preview_w}x{preview_h} preview, {export_w}x{export_h} export)...")
    print(f"Prompt: {prompt}")
    print(f"Brand: {brand.get('company_name', '?')}\n")

    response = call_claude(full_system, user_msg, max_tokens=32000)

    html_blocks = extract_html_blocks(response)
    if not html_blocks:
        print("Error: No HTML found in Claude's response.")
        print(response[:500])
        sys.exit(1)

    preview_html = html_blocks[0]

    os.makedirs(output_dir, exist_ok=True)
    preview_path = os.path.join(output_dir, "preview.html")
    with open(preview_path, "w") as f:
        f.write(preview_html)

    print(f"\nPreview saved: {preview_path}")
    print(f"Open in your browser to review all slides.")
    print(f"When happy, run: python creative_gen.py export --file {preview_path}")


def refine(preview_path, slide_num, instruction, brand_path=None):
    """Refine a specific slide in the preview HTML."""
    if not os.path.exists(preview_path):
        print(f"File not found: {preview_path}")
        sys.exit(1)

    brand_path = resolve_brand_path(brand_path)
    html_content = Path(preview_path).read_text()
    system_prompt = build_full_system_prompt(brand_path)

    brand = load_brand(brand_path)
    brand_context = json.dumps(brand, indent=2)

    user_msg = f"""## Current Preview HTML
```html
{html_content}
```

## Brand Profile
{brand_context}

## Instruction
Modify SLIDE {slide_num} with this change: {instruction}

## Requirements
- Return the COMPLETE updated preview HTML (all slides, not just the changed one)
- Only modify slide {slide_num} — leave all other slides exactly as they are
- Keep the same preview wrapper structure, styles, and layout
- Apply the requested change precisely to slide {slide_num}
- Do not change anything that wasn't mentioned in the instruction

Return ONLY the complete HTML in a single ```html code block."""

    full_system = f"{system_prompt}\n\n---\n\nRefine the specified slide in the preview. Return the complete updated HTML."

    print(f"Refining slide {slide_num} in {preview_path}...")
    print(f"Instruction: {instruction}\n")

    response = call_claude(full_system, user_msg, max_tokens=32000)

    html_blocks = extract_html_blocks(response)
    if not html_blocks:
        print("Error: No HTML found in Claude's response.")
        print(response[:500])
        sys.exit(1)

    with open(preview_path, "w") as f:
        f.write(html_blocks[0])
    print(f"  Updated: {preview_path}")

    # Learn from refinement
    learn_system = """You are a design system curator. Given a refinement instruction applied to an Instagram creative, determine if it reveals a reusable design rule for future creatives.

If YES — return concise, actionable bullet points. Write as instructions to a designer.
If NO (too specific to this one case) — return exactly: NO_RULE

Return ONLY bullet points or NO_RULE."""

    learn_msg = f'Instruction: "{instruction}"\nBrand: {brand.get("company_name", "?")}\nCurrent rules:\n{load_brand_prompt(brand_path)[:3000]}'
    learn_response = call_claude(learn_system, learn_msg, max_tokens=1000)

    if learn_response.strip() != "NO_RULE":
        append_to_brand_prompt(learn_response.strip(), brand_path)
    else:
        print("  (No reusable design rule detected)")

    print(f"\nDone. Refresh your browser to see the changes.")


def export(preview_path, ratio="4:5", output_dir=None):
    """Export individual slides from preview HTML to high-res PNGs via Playwright."""
    if not os.path.exists(preview_path):
        print(f"File not found: {preview_path}")
        sys.exit(1)

    # Default: export PNGs into the same folder as preview.html
    if output_dir is None:
        output_dir = os.path.dirname(os.path.abspath(preview_path))

    preview_w, preview_h = PREVIEW_MAP.get(ratio, PREVIEW_MAP["4:5"])
    export_w = preview_w * SCALE_FACTOR
    export_h = preview_h * SCALE_FACTOR

    html = Path(preview_path).read_text()

    # Extract shared styles
    style_match = re.search(r"<style>(.*?)</style>", html, re.DOTALL)
    full_styles = style_match.group(1) if style_match else ""

    os.makedirs(output_dir, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()

        # Load preview to extract slide HTML from the DOM
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.goto(f"file://{os.path.abspath(preview_path)}")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)

        slides = page.query_selector_all(".slide")
        if not slides:
            print("Error: No .slide elements found in preview.")
            browser.close()
            sys.exit(1)

        print(f"Found {len(slides)} slides. Exporting at {export_w}x{export_h}px...\n")

        for i, slide in enumerate(slides, 1):
            png_path = os.path.join(output_dir, f"slide_{i}.png")
            slide_html = slide.evaluate("el => el.outerHTML")

            standalone = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
{full_styles}
.slide {{ width: {preview_w}px !important; height: {preview_h}px !important; border-radius: 0 !important; }}
</style></head><body style="margin:0;padding:0;overflow:hidden;width:{preview_w}px;height:{preview_h}px;">
{slide_html}
</body></html>"""

            # Write temp file next to the preview so relative image paths resolve
            preview_dir = os.path.dirname(os.path.abspath(preview_path))
            tmp_path = os.path.join(preview_dir, f"_tmp_slide_{i}.html")
            with open(tmp_path, "w") as f:
                f.write(standalone)

            export_page = browser.new_page(
                viewport={"width": preview_w, "height": preview_h},
                device_scale_factor=SCALE_FACTOR,
            )
            export_page.goto(f"file://{os.path.abspath(tmp_path)}")
            export_page.wait_for_load_state("networkidle")
            export_page.wait_for_timeout(1500)
            export_page.screenshot(path=png_path, full_page=False)
            export_page.close()
            os.remove(tmp_path)
            print(f"  slide_{i}.png ({export_w}x{export_h}px)")

        browser.close()

    print(f"\nDone. {len(slides)} slides exported to {output_dir}/")


# ── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    command = sys.argv[1]

    # Export doesn't need API key
    if command != "export":
        has_key = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("AZURE_ANTHROPIC_API_KEY")
        if not has_key:
            print("Error: No API key set. Run one of:")
            print("  export ANTHROPIC_API_KEY='your-key'")
            print("  export AZURE_ANTHROPIC_API_KEY='your-key' AZURE_ANTHROPIC_ENDPOINT='your-endpoint'")
            sys.exit(1)

    if command == "extract-brand":
        file_path = get_arg("--file")
        if not file_path:
            print("Usage: extract-brand --file website.html [--url https://yoursite.com] [--save path/brand.json]")
            sys.exit(1)
        extract_brand(
            file_path=file_path,
            url=get_arg("--url"),
            save_path=get_arg("--save"),
        )

    elif command == "create-creatives":
        prompt = get_arg("--prompt")
        if not prompt:
            print("Usage: create-creatives --prompt 'carousel about X' [--slides 5] [--ratio 4:5] [--brand name-or-path]")
            sys.exit(1)
        create_creatives(
            prompt=prompt,
            slides=int(get_arg("--slides", 5)),
            ratio=get_arg("--ratio", "4:5"),
            brand_path=get_arg("--brand"),
            output_dir=get_arg("--output"),
        )

    elif command == "refine":
        preview = get_arg("--file")
        slide_num = get_arg("--slide")
        instruction = get_arg("--instruction")
        if not preview or not slide_num or not instruction:
            print("Usage: refine --file preview.html --slide 3 --instruction 'make heading bigger' [--brand name-or-path]")
            sys.exit(1)
        refine(
            preview_path=preview,
            slide_num=int(slide_num),
            instruction=instruction,
            brand_path=get_arg("--brand"),
        )

    elif command == "export":
        preview = get_arg("--file")
        if not preview:
            print("Usage: export --file preview.html [--ratio 4:5]")
            sys.exit(1)
        export(
            preview_path=preview,
            ratio=get_arg("--ratio", "4:5"),
            output_dir=get_arg("--output"),
        )

    else:
        print(f"Unknown command: {command}")
        print(__doc__)
        sys.exit(1)
