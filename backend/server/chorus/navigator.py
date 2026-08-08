"""Rendered browser journey for live UX exploration."""

import asyncio
import re
import json
import logging
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlunparse

from chorus.models import UXPageSpec
from chorus.settings import settings
from chorus.parser import parse_html_page

log = logging.getLogger("chorus.navigator")


LINK_LINE = re.compile(
    r'^\s*- link "(?P<label>.*?)" \[.*?ref=(?P<ref>e\d+).*?url=(?P<url>[^\]]+)\]$'
)
BLOCKED_LABELS = (
    "delete",
    "remove",
    "logout",
    "log out",
    "sign out",
    "unsubscribe",
    "purchase",
    "checkout",
    "buy now",
    "download",
)
# Accessible names that are internal codes, tracking slots, or ad slots rather than destinations.
JUNK_LABEL_PATTERNS = (
    "banner",
    "mweb",
    "cbf",
    "carousel",
    "slider",
    "promo",
    "advert",
    "sponsored",
    "widget",
    "container",
    "wrapper",
    "placeholder",
    "img_",
    "_img",
    "click here",
    "untitled",
    "unnamed link",
)
JUNK_LABEL_RE = re.compile(r"^[a-z0-9_\-\s]*(?:v\d+|[a-f0-9]{8,})[a-z0-9_\-\s]*$", re.IGNORECASE)

PREFERRED_LABELS = (
    "get started",
    "continue",
    "explore",
    "dashboard",
    "features",
    "pricing",
    "projects",
    "learn",
    "about",
    "next",
)



def _cap_page_height(path: Path, max_px: int) -> None:
    """Trims a very tall full-page capture so it stays legible once the model rescales it.

    A 30,000px retail page squeezed into the model's image budget turns every price and label
    into mush. Keeping the top slice preserves what a person would actually work through.
    """
    try:
        from PIL import Image
    except ImportError:
        return
    try:
        with Image.open(path) as img:
            if img.height <= max_px:
                return
            img.crop((0, 0, img.width, max_px)).save(path)
    except Exception:
        pass  # a readable-but-tall screenshot beats no screenshot


class BrowserNavigationError(RuntimeError):
    """Raised when the rendered browser journey cannot continue."""


@dataclass(frozen=True)
class NavigationCandidate:
    """A safe, same-origin link exposed by the accessibility tree."""

    ref: str
    label: str
    url: str


@dataclass(frozen=True)
class JourneyObservation:
    """One rendered screen and the action that revealed it."""

    page: UXPageSpec
    action: str
    accessibility_snapshot: str
    screenshot_path: str  # annotated, for the human-facing report
    clean_screenshot_path: str = ""  # unannotated, what the personas actually look at


class BrowserJourney:
    """Drive Chrome through a safe sequence of rendered application screens."""

    def __init__(
        self,
        target: str,
        fixture: bool = False,
        persona_id: str = "agent",
        preference_terms: tuple[str, ...] = (),
        screenshot_dir: Path | None = None,
        auth_state_dir: Path | None = None,
    ) -> None:
        self.target = target
        self.fixture = fixture
        safe_persona_id = re.sub(r"[^a-zA-Z0-9_-]", "-", persona_id).lower()
        self.session = f"chorus-{safe_persona_id}-{uuid.uuid4().hex[:8]}"
        self.preference_terms = tuple(term.lower() for term in preference_terms)
        self.screenshot_dir = screenshot_dir
        self.auth_state_dir = auth_state_dir
        self.visited_urls: set[str] = set()
        self.dead_refs: set[str] = set()  # clicked, went nowhere
        self.last_observed_url: str = ""
        self.current_candidates: list[NavigationCandidate] = []
        self.fixture_index = 0
        self.capture_index = 0
        self.started = False
        self.persona_id = safe_persona_id  # kept for logging

    async def start(self) -> JourneyObservation:
        """Open the initial screen and return its rendered observation."""
        self.started = True
        if self.fixture:
            return self._fixture_observation(0, "OPEN APPLICATION")
        await self._apply_shared_auth()

        if shutil.which("agent-browser") is None:
            raise BrowserNavigationError(
                "Live navigation requires agent-browser. Install it with "
                "`npm install -g agent-browser && agent-browser install`."
            )

        await self._run("open", self.target, "--json", timeout=40)
        await self._set_viewport()
        await self._settle()
        observation = await self._capture("OPEN APPLICATION")
        self.visited_urls.add(self._normalise_url(observation.page.url))
        return observation

    async def advance(self) -> JourneyObservation:
        """Follow the next safe link, then observe the resulting rendered screen."""
        if not self.started:
            return await self.start()
        if self.fixture:
            if self.fixture_index == 0:
                pricing_persona = any(
                    term in {"pricing", "price", "plans", "cost"}
                    for term in self.preference_terms
                )
                self.fixture_index = 2 if pricing_persona else 1
                action = 'CLICK "PRICING"' if pricing_persona else 'CLICK "GET STARTED"'
            elif self.fixture_index == 1:
                self.fixture_index = 2
                action = 'CLICK "PRICING"'
            else:
                action = "INSPECT SCREEN — NO SAFE UNVISITED LINKS"
            return self._fixture_observation(self.fixture_index, action)

        candidates = [
            c for c in self.current_candidates if c.ref not in self.dead_refs
        ]
        candidates = sorted(candidates, key=self._candidate_priority)
        before_url = self._normalise_url(self.last_observed_url)
        for candidate in candidates:
            try:
                await self._run("click", f"@{candidate.ref}", "--json", timeout=30)
                await self._settle()
                observation = await self._capture(f'CLICK "{candidate.label.upper()}"')
                landed = self._normalise_url(observation.page.url)
                if landed == before_url:
                    # The click did nothing navigational (ad slot, dead anchor, JS no-op).
                    # Re-judging the same screen makes personas look like broken records.
                    self.dead_refs.add(candidate.ref)
                    continue
                self.visited_urls.add(landed)
                self.last_observed_url = observation.page.url
                return observation
            except BrowserNavigationError:
                self.visited_urls.add(self._normalise_url(candidate.url))

        current = await self._capture("INSPECT SCREEN — NO SAFE UNVISITED LINKS")
        return current

    async def _settle(self) -> None:
        """Waits for the page to finish rendering before anyone looks at it.

        domcontentloaded fires while images, lazy tiles and client-rendered content are still
        blank, which made personas complain about 'empty grey boxes' that were just mid-load.
        """
        for state in ("load", "networkidle"):
            try:
                await self._run("wait", "--load", state, "--json", timeout=45)
            except BrowserNavigationError:
                pass  # networkidle never settles on sites with polling/analytics
        try:
            # Let lazy-loaded imagery paint after the network goes quiet.
            await self._run("wait", str(settings.chorus_settle_ms), "--json", timeout=30)
        except BrowserNavigationError:
            pass
        await self._prime_lazy_content()

    async def _prime_lazy_content(self) -> None:
        """Scrolls the page once so lazy-loaded content renders, then returns to the top.

        A full-page capture taken without this is mostly grey skeleton boxes - the page never
        loaded the parts nobody looked at.
        """
        if not settings.chorus_full_page:
            return
        try:
            for _ in range(settings.chorus_lazy_scroll_passes):
                await self._run("scroll", "down", "1400", "--json", timeout=20)
                await self._run("wait", "350", "--json", timeout=15)
            await self._run("scroll", "up", "99999", "--json", timeout=20)
            await self._run("wait", "500", "--json", timeout=15)
        except BrowserNavigationError:
            pass

    async def _set_viewport(self) -> None:
        """Sizes the window like a laptop so personas see the layout a person would."""
        try:
            await self._run(
                "set",
                "viewport",
                str(settings.chorus_viewport_width),
                str(settings.chorus_viewport_height),
                "--json",
                timeout=20,
            )
        except BrowserNavigationError:
            pass  # a wrong-sized window still beats no journey

    async def _apply_shared_auth(self) -> None:
        """Replays the session you set up by hand so this persona starts from the same place."""
        if not self.auth_state_dir:
            return
        cookie_path = self.auth_state_dir / "auth_cookies.json"
        storage_path = self.auth_state_dir / "auth_storage.json"
        if not cookie_path.is_file() and not storage_path.is_file():
            return
        try:
            # A page must be loaded before cookies or storage can be written to that origin.
            await self._run("open", self.target, "--json", timeout=45)
            await self._set_viewport()
            if cookie_path.is_file():
                await self._run(
                    "cookies", "set", "--curl", str(cookie_path), "--json", timeout=30
                )
            if storage_path.is_file():
                stored = json.loads(storage_path.read_text())
                for kind in ("local", "session"):
                    for key, value in (stored.get(kind) or {}).items():
                        await self._run(
                            "storage", kind, "set", str(key), str(value), "--json", timeout=20
                        )
            # Most SPAs read their auth token once at boot, so the injected state only
            # takes effect on the next load.
            await self._run("reload", "--json", timeout=45)
        except (BrowserNavigationError, json.JSONDecodeError, OSError) as exc:
            # Unauthenticated exploration is still worth something, but a silent failure
            # here looks exactly like a working session until you read the screenshots.
            log.warning("%s could not replay the shared session: %s", self.persona_id, exc)

    async def perform(
        self, action: str, ref: str | None = None, text: str | None = None
    ) -> JourneyObservation:
        """Carry out the move the persona actually chose, rather than a heuristic guess."""
        if not self.started:
            return await self.start()
        if self.fixture:
            return await self.advance()

        label = ""
        if ref:
            label = next(
                (c.label for c in self.current_candidates if c.ref == ref), ref
            )
        try:
            if action == "type_and_search" and ref and text:
                await self._run("fill", f"@{ref}", text, "--json", timeout=30)
                await self._run("press", "Enter", "--json", timeout=30)
                await self._settle()
                return await self._capture(f'SEARCH "{text.upper()}"')
            if action == "go_back":
                await self._run("back", "--json", timeout=30)
                await self._settle()
                return await self._capture("GO BACK")
            if action == "scroll_down":
                await self._run("scroll", "down", "--json", timeout=30)
                await self._run("wait", "600", "--json", timeout=15)
                return await self._capture("SCROLL DOWN")
            if action == "click" and ref:
                before = self._normalise_url(self.last_observed_url)
                await self._run("click", f"@{ref}", "--json", timeout=30)
                await self._settle()
                observation = await self._capture(f'CLICK "{label.upper()}"')
                if self._normalise_url(observation.page.url) == before:
                    self.dead_refs.add(ref)
                return observation
        except BrowserNavigationError:
            pass
        # Chosen move was impossible - fall back to the old heuristic walk.
        return await self.advance()

    async def close(self) -> None:
        """Close the isolated browser session."""
        if self.fixture or not self.started:
            return
        try:
            await self._run("close", "--json", timeout=10)
        except BrowserNavigationError:
            pass

    async def _capture(self, action: str) -> JourneyObservation:
        snapshot_payload = await self._run(
            "snapshot", "-i", "-u", "--json", timeout=30
        )
        snapshot_data = snapshot_payload.get("data", {})
        snapshot = str(snapshot_data.get("snapshot", ""))

        page_payload = await self._run(
            "eval",
            "JSON.stringify({title:document.title,url:location.href,html:document.documentElement.outerHTML.slice(0,200000)})",
            "--json",
            timeout=30,
        )
        raw_result = page_payload.get("data", {}).get("result", "{}")
        rendered = json.loads(raw_result) if isinstance(raw_result, str) else raw_result
        current_url = str(rendered.get("url") or snapshot_data.get("origin") or self.target)
        self.visited_urls.add(self._normalise_url(current_url))
        page = parse_html_page(
            html_content=str(rendered.get("html", "")),
            url=current_url,
            title_override=str(rendered.get("title", "")),
        )
        self.current_candidates = self._safe_candidates(snapshot, current_url)
        self.last_observed_url = current_url
        self.capture_index += 1
        if self.screenshot_dir is None:
            raise BrowserNavigationError("Screenshot output directory was not configured")
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        screenshot_path = (
            self.screenshot_dir / f"step_{self.capture_index:02d}.png"
        ).resolve()
        full_page_args = ["--full"] if settings.chorus_full_page else []
        await self._run(
            "screenshot",
            "--annotate",
            *full_page_args,
            str(screenshot_path),
            "--json",
            timeout=60,
        )
        # The annotated capture stamps a numbered box over every interactive element, which on a
        # dense page covers the content itself. Personas judge the clean render instead.
        clean_screenshot_path = (
            self.screenshot_dir / f"step_{self.capture_index:02d}_clean.png"
        ).resolve()
        await self._run(
            "screenshot",
            *full_page_args,
            str(clean_screenshot_path),
            "--json",
            timeout=60,
        )
        _cap_page_height(clean_screenshot_path, settings.chorus_max_page_px)
        return JourneyObservation(
            page=page,
            action=f"{action} → {page.title}",
            accessibility_snapshot=snapshot,
            screenshot_path=str(screenshot_path),
            clean_screenshot_path=str(clean_screenshot_path),
        )

    def _safe_candidates(self, snapshot: str, current_url: str) -> list[NavigationCandidate]:
        current_origin = urlparse(current_url)
        candidates: list[NavigationCandidate] = []
        for line in snapshot.splitlines():
            match = LINK_LINE.match(line)
            if not match:
                continue
            label = match.group("label").strip() or "unnamed link"
            raw_url = match.group("url").strip()
            resolved = urljoin(current_url, raw_url)
            parsed = urlparse(resolved)
            normalised = self._normalise_url(resolved)
            if parsed.scheme not in {"http", "https"}:
                continue
            if parsed.netloc != current_origin.netloc:
                continue
            if normalised in self.visited_urls:
                continue
            if any(term in label.lower() or term in resolved.lower() for term in BLOCKED_LABELS):
                continue
            lowered = label.lower()
            if any(term in lowered for term in JUNK_LABEL_PATTERNS) or JUNK_LABEL_RE.match(label):
                continue  # internal element name, not somewhere a person would decide to go
            candidates.append(
                NavigationCandidate(
                    ref=match.group("ref"),
                    label=label[:60],
                    url=resolved,
                )
            )
        return candidates

    @staticmethod
    def _normalise_url(url: str) -> str:
        parsed = urlparse(url)
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", parsed.query, ""))

    def _candidate_priority(self, candidate: NavigationCandidate) -> tuple[int, int, int, str]:
        searchable = f"{candidate.label} {candidate.url}".lower()
        persona_index = next(
            (index for index, term in enumerate(self.preference_terms) if term in searchable),
            len(self.preference_terms),
        )
        general_index = next(
            (index for index, term in enumerate(PREFERRED_LABELS) if term in searchable),
            len(PREFERRED_LABELS),
        )
        return persona_index, general_index, len(candidate.url), candidate.label.lower()

    async def _run(self, *args: str, timeout: int) -> dict[str, object]:
        started = time.monotonic()
        log.info("%s browser: %s", self.persona_id, " ".join(args[:3]))
        process = await asyncio.create_subprocess_exec(
            "agent-browser",
            "--session",
            self.session,
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
        except TimeoutError as exc:
            process.kill()
            await process.communicate()
            log.warning("%s browser TIMEOUT after %ss: %s", self.persona_id, timeout, " ".join(args[:2]))
            raise BrowserNavigationError(f"Browser action timed out: {' '.join(args[:2])}") from exc

        output = stdout.decode("utf-8", errors="replace").strip()
        error = stderr.decode("utf-8", errors="replace").strip()
        log.info(
            "%s browser: %s done in %.1fs (rc=%s)",
            self.persona_id, " ".join(args[:2]), time.monotonic() - started, process.returncode,
        )
        if process.returncode != 0:
            log.warning("%s browser FAILED: %s", self.persona_id, (error or output)[:200])
            raise BrowserNavigationError(error or output or "Browser action failed")
        try:
            payload = json.loads(output)
        except json.JSONDecodeError as exc:
            raise BrowserNavigationError(f"Invalid browser response: {output[:200]}") from exc
        if not payload.get("success", False):
            raise BrowserNavigationError(str(payload.get("error") or "Browser action failed"))
        return payload

    def _fixture_observation(self, index: int, action: str) -> JourneyObservation:
        fixture_pages = (
            (
                f"{self.target}#home",
                "Welcome",
                "<nav><a href='#start'>Get Started</a><a href='#pricing'>Pricing</a></nav>"
                "<main><h1>Build better products</h1><p>A clear overview of the product.</p>"
                "<button>Start free</button></main>",
            ),
            (
                f"{self.target}#start",
                "Get Started",
                "<nav><a href='#home'>Home</a><a href='#pricing'>Pricing</a></nav>"
                "<main><h1>Create your workspace</h1><p>Set up the first project.</p>"
                "<input name='workspace' placeholder='Workspace name'><button>Continue</button></main>",
            ),
            (
                f"{self.target}#pricing",
                "Pricing",
                "<nav><a href='#home'>Home</a></nav><main><h1>Choose a plan</h1>"
                "<p>Free, Pro, and Team plans.</p><button>Choose Pro</button></main>",
            ),
        )
        url, title, body = fixture_pages[index]
        html = f"<html><head><title>{title}</title></head><body>{body}</body></html>"
        page = parse_html_page(html, url=url, title_override=title)
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "screenshots"
        screenshot_names = ("welcome.svg", "get-started.svg", "pricing.svg")
        snapshots = (
            '- link "Get Started" [ref=e1]\n- link "Pricing" [ref=e2]\n- button "Start free" [ref=e3]',
            '- link "Home" [ref=e1]\n- link "Pricing" [ref=e2]\n- textbox "Workspace name" [ref=e3]\n- button "Continue" [ref=e4]',
            '- link "Home" [ref=e1]\n- button "Choose Pro" [ref=e2]',
        )
        return JourneyObservation(
            page=page,
            action=f"{action} → {title}",
            accessibility_snapshot=snapshots[index],
            screenshot_path=str((fixture_root / screenshot_names[index]).resolve()),
            clean_screenshot_path=str((fixture_root / screenshot_names[index]).resolve()),
        )
