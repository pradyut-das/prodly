"""DOM and Web Parser for Spatial Viewport Layout Extraction."""

import re
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from chorus.models import UXElement, UXPageSpec, UXViewportSection

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

def parse_web_page(url_or_path: str) -> UXPageSpec:
    """Parses a web URL or local HTML file into a Spatial Viewport Layout Model (UXPageSpec)."""
    html_content = ""
    url = url_or_path

    if url_or_path.startswith("http://") or url_or_path.startswith("https://"):
        try:
            with httpx.Client(timeout=10.0, follow_redirects=True, headers=HEADERS) as client:
                response = client.get(url_or_path)
                response.raise_for_status()
                html_content = response.text
        except Exception:
            html_content = _get_generic_fallback_html(url_or_path)
    else:
        try:
            with open(url_or_path, encoding="utf-8") as f:
                html_content = f.read()
        except Exception:
            html_content = _get_generic_fallback_html(url_or_path)

    return parse_html_page(html_content=html_content, url=url)


def parse_html_page(
    html_content: str,
    url: str,
    title_override: str = "",
) -> UXPageSpec:
    """Convert rendered HTML into the compact page model consumed by the swarm."""
    domain = urlparse(url).netloc or "local"
    soup = BeautifulSoup(html_content, "html.parser")
    document_title = soup.title.string.strip() if soup.title and soup.title.string else ""
    title = title_override or document_title or domain

    sections: list[UXViewportSection] = []
    dark_patterns: list[str] = []
    elem_idx = 1

    # 1. Navigation & Hero Header Section (Above Fold)
    hero_elements: list[UXElement] = []
    header = soup.find(["header", "nav"])
    if header:
        for a in header.find_all("a", limit=6):
            text = a.get_text(strip=True)
            if text and len(text) < 50:
                hero_elements.append(
                    UXElement(
                        id=f"NAV-{elem_idx}",
                        tag="a",
                        text=text,
                        is_interactive=True,
                        prominence="MEDIUM",
                        position="above_fold",
                    )
                )
                elem_idx += 1

    # Headings & Hero text
    h1 = soup.find("h1")
    hero_heading_text = h1.get_text(strip=True) if h1 else title
    
    # Action buttons or prominent links
    for btn in soup.find_all(["button", "a"], limit=6):
        btn_text = btn.get_text(strip=True)
        if btn_text and len(btn_text) < 40 and not any(e.text == btn_text for e in hero_elements):
            hero_elements.append(
                UXElement(
                    id=f"BTN-{elem_idx}",
                    tag=btn.name,
                    text=btn_text,
                    is_interactive=True,
                    prominence="HIGH",
                    position="above_fold",
                )
            )
            elem_idx += 1

    sections.append(
        UXViewportSection(
            name="Hero & Header Navigation",
            position="above_fold",
            prominence="HIGH",
            elements=hero_elements or [
                UXElement(id=f"HDR-{elem_idx}", tag="h1", text=hero_heading_text, prominence="HIGH", position="above_fold")
            ],
        )
    )

    # 2. Main Content & Inputs Section (ONLY if inputs/forms exist)
    form_elements: list[UXElement] = []
    inputs = soup.find_all(["input", "textarea", "select"])
    for inp in inputs[:6]:
        inp_type = inp.get("type", "text")
        inp_placeholder = inp.get("placeholder", inp.get("name", inp.get("id", inp_type)))
        flags = []
        if inp.get("checked") is not None:
            flags.append("dark_pattern")
            dark_patterns.append("Pre-checked marketing subscription box")
        if inp_type in ["tel", "phone"]:
            flags.append("high_friction")
            dark_patterns.append("Mandatory phone number field")

        form_elements.append(
            UXElement(
                id=f"INP-{elem_idx}",
                tag=inp.name,
                text=f"Field: {inp_placeholder} ({inp_type})",
                is_interactive=True,
                prominence="HIGH",
                position="above_fold",
                flags=flags,
            )
        )
        elem_idx += 1

    # Text content summary paragraphs
    paragraphs = [p.get_text(strip=True) for p in soup.find_all("p") if p.get_text(strip=True)]
    content_samples = " | ".join(paragraphs[:3]) if paragraphs else "General text content."

    if form_elements:
        sections.append(
            UXViewportSection(
                name="Interactive Inputs & Forms",
                position="above_fold",
                prominence="HIGH",
                elements=form_elements,
            )
        )
    else:
        # Portfolio / Content site section
        sections.append(
            UXViewportSection(
                name="Main Content & Showcase",
                position="above_fold",
                prominence="MEDIUM",
                elements=[
                    UXElement(id=f"TXT-{elem_idx}", tag="p", text=content_samples[:80], prominence="MEDIUM", position="above_fold")
                ],
            )
        )

    # 3. Footer / External Links Section
    footer_elements: list[UXElement] = []
    footer = soup.find("footer") or soup.find("div", class_=re.compile(r"footer", re.I))
    if footer:
        for a in footer.find_all("a", limit=6):
            txt = a.get_text(strip=True)
            flags = []
            if "cancel" in txt.lower() or "unsubscribe" in txt.lower():
                flags.append("hidden_cancel")
                dark_patterns.append("Hidden cancellation link in footer")
            if txt:
                footer_elements.append(
                    UXElement(
                        id=f"LNK-{elem_idx}",
                        tag="a",
                        text=txt,
                        is_interactive=True,
                        prominence="LOW",
                        position="below_fold",
                        flags=flags,
                    )
                )
                elem_idx += 1

    if footer_elements:
        sections.append(
            UXViewportSection(
                name="Footer & External Links",
                position="below_fold",
                prominence="LOW",
                elements=footer_elements,
            )
        )

    # Calculate overall visual noise score based on density of tags and text length
    all_text = soup.get_text()
    words = re.findall(r"\w+", all_text)
    total_elements = len(soup.find_all())
    visual_noise = min(1.0, max(0.1, (total_elements * 0.001) + (len(words) * 0.0001)))

    text_summary = f"Page Title: '{title}'. Heading: '{hero_heading_text}'. Words: {len(words)}. Total Interactive Nodes: {elem_idx-1}."

    return UXPageSpec(
        url=url,
        title=title,
        domain=domain,
        sections=sections,
        text_content_summary=text_summary,
        visual_noise_score=round(visual_noise, 2),
        detected_dark_patterns=list(dict.fromkeys(dark_patterns)),
    )

def _get_generic_fallback_html(url: str) -> str:
    return f"""
    <html>
    <head><title>{url}</title></head>
    <body>
        <header>
            <nav><a href="/">Home</a> <a href="/about">About</a></nav>
        </header>
        <main>
            <h1>Web Application</h1>
            <p>Welcome to {url}. Overview of project features and details.</p>
        </main>
        <footer>
            <a href="/contact">Contact</a>
        </footer>
    </body>
    </html>
    """
