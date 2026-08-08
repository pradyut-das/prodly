"""CHORUS UX Swarm CLI Entrypoint with Full Interactive Setup and TUI Dashboard."""

import asyncio
import os
import readline
import sys
import shutil
import base64
from pathlib import Path
import uuid
import subprocess
import json
import termios
from contextlib import contextmanager
import typer
from rich.box import SQUARE
from rich.live import Live
from rich.panel import Panel

from chorus.models import UXAgentTurn, UXPageSpec, UXRound, UXRunSummary
from chorus.render import (
    console,
    create_tui_layout,
    render_feed,
    render_footer,
    render_gods_eye_panel,
    render_header,
    render_objections_panel,
    render_stance_panel,
    render_summary_report,
)
from chorus.settings import settings
from chorus.swarm import run_ux_swarm

app = typer.Typer(
    name="chorus",
    help="PRODLY: Emergent Swarm Intelligence for Software & Website UX Testing",
    add_completion=False,
    invoke_without_command=True,
)

@contextmanager
def silence_stdin_echo():
    """Suppresses terminal stdin echo during Live TUI rendering to prevent ^[[B key leaks."""
    if not sys.stdin.isatty():
        yield
        return
    try:
        fd = sys.stdin.fileno()
        old_attr = termios.tcgetattr(fd)
        new_attr = termios.tcgetattr(fd)
        new_attr[3] = new_attr[3] & ~termios.ECHO
        termios.tcsetattr(fd, termios.TCSADRAIN, new_attr)
        yield
    except Exception:
        yield
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_attr)
        except Exception:
            pass



def show_screenshot(path_str: str) -> None:
    """Prints the screen the tester is looking at, inline, so the question has context."""
    if not path_str:
        return
    path = Path(path_str)
    if not path.is_file():
        return

    term = os.environ.get("TERM_PROGRAM", "")
    # iTerm2 / Warp / WezTerm speak the iTerm inline-image protocol.
    if term in ("iTerm.app", "WarpTerminal", "WezTerm") or os.environ.get("ITERM_SESSION_ID"):
        try:
            payload = base64.b64encode(path.read_bytes()).decode("ascii")
            sys.stdout.write(
                f"\033]1337;File=inline=1;width=70;preserveAspectRatio=1:{payload}\a\n"
            )
            sys.stdout.flush()
            return
        except Exception:
            pass
    if term == "ghostty" or os.environ.get("KITTY_WINDOW_ID"):
        icat = shutil.which("kitten") or shutil.which("kitty")
        if icat:
            try:
                subprocess.run(
                    [icat, "icat", "--align", "left", str(path)], check=False, timeout=20
                )
                return
            except Exception:
                pass
    console.print(f"  [dim]screen they are looking at: {path}[/dim]")


def saved_session_dir(state_dir: Path) -> Path | None:
    """Returns the session you already set up by hand, if there is one worth replaying."""
    cookie_path = state_dir / "auth_cookies.json"
    storage_path = state_dir / "auth_storage.json"
    for path in (cookie_path, storage_path):
        try:
            if path.is_file() and json.loads(path.read_text()):
                return state_dir
        except (json.JSONDecodeError, OSError):
            continue
    return None


def describe_saved_session(state_dir: Path) -> str:
    """One line of proof about what is actually being replayed, so a stale session is visible."""
    counts = []
    try:
        jar = json.loads((state_dir / "auth_cookies.json").read_text())
        counts.append(f"{len(jar)} cookies")
    except (json.JSONDecodeError, OSError):
        pass
    try:
        stored = json.loads((state_dir / "auth_storage.json").read_text())
        for kind in ("local", "session"):
            if stored.get(kind):
                counts.append(f"{len(stored[kind])} {kind}Storage keys")
    except (json.JSONDecodeError, OSError):
        pass
    return ", ".join(counts) or "empty"


def capture_shared_session(target_url: str, state_dir: Path) -> Path | None:
    """Hands you a real browser, then keeps whatever state you set up in it.

    Sign in, clear a captcha, pick a location, seed some data - anything the agents cannot do
    themselves. Cookies, localStorage and sessionStorage are all carried over, because most apps
    keep their auth token in storage rather than a cookie.
    """
    session = f"chorus_setup_{uuid.uuid4().hex[:8]}"
    state_dir.mkdir(parents=True, exist_ok=True)
    cookie_path = state_dir / "auth_cookies.json"
    storage_path = state_dir / "auth_storage.json"

    def run(*args: str) -> str:
        result = subprocess.run(
            ["agent-browser", "--session", session, *args],
            capture_output=True,
            text=True,
            timeout=600,
        )
        return result.stdout

    console.print()
    console.rule("[bold cyan]SET UP THE SESSION[/bold cyan]")
    try:
        subprocess.run(
            ["agent-browser", "--session", session, "--headed", "open", target_url],
            capture_output=True,
            text=True,
            timeout=180,
        )
    except Exception as exc:
        console.print(f"[red]Could not open a browser window:[/red] {exc}")
        return None

    console.print(
        "A real browser is open. Do whatever the testers cannot do themselves:\n"
        "  · sign in (including 2FA / captcha)\n"
        "  · pick a location, language or currency\n"
        "  · dismiss cookie banners and popups\n"
        "  · put the account into the state you want tested\n"
        "[dim]Take as long as you need, then come back here and press Enter.[/dim]"
    )
    try:
        console.input("  [bold green]press Enter when the session is ready>[/bold green] ")
    except (EOFError, KeyboardInterrupt):
        console.print("[dim]skipped - agents will start signed out[/dim]")
        return None

    captured = {"cookies": 0, "local": 0, "session": 0}
    try:
        raw = json.loads(run("cookies", "get", "--json") or "{}")
        jar = raw.get("data", {}).get("cookies", raw if isinstance(raw, list) else [])
        if jar:
            cookie_path.write_text(json.dumps(jar))
            captured["cookies"] = len(jar)

        storage: dict[str, dict] = {}
        for kind in ("local", "session"):
            raw_store = json.loads(run("storage", kind, "get", "--json") or "{}")
            # shape is {"data": {"data": {...keys...}, "lifecycle": {...}}}
            outer = raw_store.get("data", {}) if isinstance(raw_store, dict) else {}
            data = outer.get("data", {}) if isinstance(outer, dict) else {}
            data = {
                k: v for k, v in data.items() if isinstance(v, (str, int, float, bool))
            } if isinstance(data, dict) else {}
            if data:
                storage[kind] = data
                captured[kind] = len(data)
        if storage:
            storage_path.write_text(json.dumps(storage))
    except Exception as exc:
        console.print(f"[yellow]Could not capture everything:[/yellow] {exc}")
    finally:
        subprocess.run(
            ["agent-browser", "--session", session, "close"], capture_output=True, text=True
        )

    if not any(captured.values()):
        console.print("[yellow]Nothing was captured - agents will start signed out.[/yellow]")
        return None

    console.print(
        f"[green]Session captured[/green] [dim]"
        f"{captured['cookies']} cookies, {captured['local']} localStorage keys, "
        f"{captured['session']} sessionStorage keys[/dim]"
    )
    console.rule()
    return state_dir


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    target: str = typer.Argument(None, help="Target URL or local HTML file to test"),
    population: int = typer.Option(10, "--population", "-n", help="Number of agents in swarm population"),
    rounds: int = typer.Option(10, "--rounds", "-r", help="Number of swarm rounds/episodes"),
    fixture: bool = typer.Option(False, "--fixture", help="Run a deterministic offline browser journey"),
    login: bool = typer.Option(
        False,
        "--login",
        help="Skip the prompt and go straight to setting up a signed-in session",
    ),
):
    """Main command entrypoint: chorus <url>"""
    if ctx.invoked_subcommand is not None:
        return

    if fixture:
        settings.chorus_fixture_mode = True

    population_size = population
    total_rounds = rounds

    # Clean launcher input screen if no URL passed
    if not target:
        console.clear()
        console.print(
            Panel(
                "[bold #FF4D26]PRODLY UX SWARM[/bold #FF4D26] // [bold white]EMERGENT SOFTWARE TESTING ENGINE[/bold white]\n"
                "[dim white]Simulate how a real population reacts to your website or app before you ship it.[/dim white]\n\n"
                "[bold #5B6EE8]INTERACTIVE SETUP CONFIGURATION:[/bold #5B6EE8]",
                box=SQUARE,
                border_style="#5B6EE8",
            )
        )
        try:
            target_inp = input("➔ Enter Target URL [default: https://news.ycombinator.com]: ").strip()
            target = target_inp if target_inp else "https://news.ycombinator.com"

            pop_inp = input("➔ Enter Population Size (Agents) [default: 10]: ").strip()
            if pop_inp.isdigit():
                population_size = int(pop_inp)

            rounds_inp = input("➔ Enter Swarm Rounds [default: 10]: ").strip()
            if rounds_inp.isdigit():
                total_rounds = int(rounds_inp)

        except (KeyboardInterrupt, EOFError):
            console.print("\n[bold yellow]Simulation cancelled.[/bold yellow]")
            return

    layout = create_tui_layout()

    current_turns: list[UXAgentTurn] = []
    latest_round_data: UXRound | None = None
    parsed_page_spec: UXPageSpec | None = None
    navigation_action = "LAUNCHING RENDERED BROWSER"

    def on_round_update(
        round_data: UXRound,
        page_spec: UXPageSpec,
        all_turns: list[UXAgentTurn],
        action: str,
    ):
        nonlocal latest_round_data, parsed_page_spec, current_turns, navigation_action
        latest_round_data = round_data
        parsed_page_spec = page_spec
        current_turns = all_turns
        navigation_action = action

    auth_state_dir: Path | None = None
    if not settings.chorus_fixture_mode:
        saved_state = saved_session_dir(Path.cwd() / ".chorus" / "session")
        if saved_state and not login:
            auth_state_dir = saved_state
            console.print(
                f"[green]Reusing the session you set up[/green] [dim]{describe_saved_session(saved_state)}[/dim]"
            )
        wants_setup = login
        if not wants_setup and auth_state_dir is None and sys.stdin.isatty():
            console.print()
            console.print(
                "[bold]Do you want to set the session up first?[/bold] "
                "[dim](sign in, dismiss popups, pick a location - anything the testers "
                "cannot do themselves)[/dim]"
            )
            try:
                answer = console.input("  [bold green]open a browser for me? [y/N]>[/bold green] ")
            except (EOFError, KeyboardInterrupt):
                answer = ""
            wants_setup = answer.strip().lower() in ("y", "yes")
        if wants_setup:
            auth_state_dir = capture_shared_session(
                target, Path.cwd() / ".chorus" / "session"
            )

    async def run_dashboard():
        nonlocal layout
        pulse_tick = 0
        original_stdin_attr = None
        if sys.stdin.isatty():
            try:
                original_stdin_attr = termios.tcgetattr(sys.stdin.fileno())
            except Exception:
                original_stdin_attr = None
        with silence_stdin_echo():
            with Live(layout, console=console, screen=True, refresh_per_second=4) as live:
                def ask_owner(questions: list[tuple[str, str, str, str]]) -> list[str]:
                    """Takes questions from the floor one at a time, like a live Q&A."""
                    answers: list[str] = []
                    live.stop()
                    restored = False
                    if sys.stdin.isatty() and original_stdin_attr is not None:
                        try:
                            termios.tcsetattr(
                                sys.stdin.fileno(), termios.TCSADRAIN, original_stdin_attr
                            )
                            restored = True
                        except Exception:
                            restored = False
                    try:
                        total = len(questions)
                        console.print()
                        console.rule(
                            f"[bold cyan]Q&A — {total} "
                            f"{'HAND' if total == 1 else 'HANDS'} UP[/bold cyan]"
                        )
                        console.print(
                            "[dim]Answer in your own words. Enter alone skips. "
                            "Type [/dim][bold]/skip[/bold][dim] to dismiss the rest of the "
                            "queue.[/dim]\n"
                        )
                        skipping = False
                        for idx, (asker, archetype, question, shot) in enumerate(questions, 1):
                            if skipping:
                                answers.append("")
                                continue
                            waiting = total - idx
                            console.print(
                                f"[dim]Question {idx}/{total}"
                                + (f"  ·  {waiting} still waiting" if waiting else "")
                                + "[/dim]"
                            )
                            show_screenshot(shot)
                            console.print(
                                f"[bold yellow]{asker}[/bold yellow] "
                                f"[dim]({archetype})[/dim] asks:"
                            )
                            console.print(f"  [italic]{question}[/italic]")
                            try:
                                reply = console.input("  [bold green]you>[/bold green] ")
                            except (EOFError, KeyboardInterrupt):
                                reply = ""
                            if reply.strip().lower() in ("/skip", "/skipall", "/next"):
                                skipping = True
                                reply = ""
                                console.print("  [dim]taking no more questions this round[/dim]")
                            answers.append(reply)
                            console.print()
                        console.rule("[dim]back to the swarm[/dim]")
                    finally:
                        if restored:
                            try:
                                fd = sys.stdin.fileno()
                                muted = termios.tcgetattr(fd)
                                muted[3] = muted[3] & ~termios.ECHO
                                termios.tcsetattr(fd, termios.TCSADRAIN, muted)
                            except Exception:
                                pass
                        live.start()
                    return answers

                swarm_task = asyncio.create_task(
                    run_ux_swarm(
                        url_or_path=target,
                        population_size=population_size,
                        total_rounds=total_rounds,
                        round_callback=on_round_update,
                        question_callback=ask_owner,
                        auth_state_dir=auth_state_dir,
                    )
                )

                while not swarm_task.done():
                    pulse_tick += 1
                    curr_round_num = latest_round_data.index if latest_round_data else 0
                    
                    current_url = parsed_page_spec.url if parsed_page_spec else target
                    layout["header"].update(render_header(current_url, curr_round_num, total_rounds, population_size, pulse_tick))
                    layout["left_feed"].update(render_feed(current_turns))
                    layout["gods_eye_panel"].update(render_gods_eye_panel(current_turns, population_size, pulse_tick))
                    layout["stance_panel"].update(render_stance_panel(latest_round_data, population_size))
                    layout["objection_panel"].update(render_objections_panel(parsed_page_spec, current_turns))
                    layout["footer"].update(render_footer(navigation_action))

                    await asyncio.sleep(0.15)

                summary = await swarm_task
                return summary

    try:
        summary_result = asyncio.run(run_dashboard())
        render_summary_report(summary_result)
        if summary_result.run_dir:
            logs = Path(summary_result.run_dir) / "logs"
            console.print()
            console.rule("[dim]RUN ARTEFACTS[/dim]")
            console.print(f"  every move + screenshot : {logs / 'journey.log'}")
            console.print(f"  what they said to each other : {logs / 'chatter.log'}")
            console.print(f"  questions + your answers : {logs / 'questions.log'}")
            console.print(f"  who left and why : {logs / 'departures.log'}")
            console.print(f"  screenshots : {Path(summary_result.run_dir) / 'screenshots'}")
    except KeyboardInterrupt:
        console.print("\n[bold yellow]Simulation stopped by user.[/bold yellow]")
    except Exception as exc:
        console.print(
            Panel(
                str(exc),
                title="[bold #FF4D26]PRODLY ENGINE ERROR[/bold #FF4D26]",
                box=SQUARE,
                border_style="#FF4D26",
            )
        )
        raise typer.Exit(code=2) from exc

if __name__ == "__main__":
    app()
