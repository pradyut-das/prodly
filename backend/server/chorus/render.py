"""Full-terminal Dark-mode TUI Renderer using Rich (Ratatui / Crossterm aesthetic)."""

import math
import random
from pathlib import Path
from rich.align import Align
from rich.box import DOUBLE_EDGE, HEAVY, SQUARE
from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.style import Style
from rich.table import Table
from rich.text import Text

from chorus.models import UXAgentTurn, UXPageSpec, UXRound, UXRunSummary

console = Console()

# Theme Palette (Matches CHORUS design spec)
VERMILLION = "#FF4D26"  # Alert / Frustrated / Abandoned
PERIWINKLE = "#5B6EE8"  # Data / Supportive / Satisfied
DIM_GREY = "#333333"    # Chrome / Borders
NEAR_WHITE = "#E0E0E0"  # Primary Text
GREEN = "#4ADE80"       # Confirmations / High Usability
YELLOW = "#FACC15"      # Undecided / Warnings
CYAN = "#38BDF8"        # Live indicators

def create_tui_layout() -> Layout:
    """Creates a full-terminal Ratatui-style 2-column layout."""
    layout = Layout()
    layout.split_column(
        Layout(name="header", size=3),
        Layout(name="body", ratio=1),
        Layout(name="footer", size=3),
    )
    layout["body"].split_row(
        Layout(name="left_feed", ratio=5),
        Layout(name="right_dash", ratio=6),
    )
    layout["right_dash"].split_column(
        Layout(name="gods_eye_panel", ratio=4),
        Layout(name="stance_panel", ratio=3),
        Layout(name="objection_panel", ratio=3),
    )
    return layout

def render_header(url: str, current_round: int, total_rounds: int, population_size: int, pulse_tick: int = 0) -> Panel:
    """Renders the top header bar with animated live indicator."""
    grid = Table.grid(expand=True)
    grid.add_column(justify="left", ratio=1)
    grid.add_column(justify="center", ratio=1)
    grid.add_column(justify="right", ratio=1)

    pulse_icon = "● LIVE" if pulse_tick % 2 == 0 else "○ LIVE"

    left_txt = Text.assemble(
        ("PRODLY ", f"bold {VERMILLION}"),
        ("SWARM UX ENGINE ", f"bold {NEAR_WHITE}"),
        (f" {pulse_icon}", f"bold {VERMILLION}"),
    )
    center_txt = Text(f"TARGET: {url[:38]}  │  MODEL: gpt-5.6-luna", style="bold white")
    right_txt = Text.assemble(
        (f"POPULATION: {population_size} AGENTS  │  ", f"bold {PERIWINKLE}"),
        (f"ROUND {current_round:02d}/{total_rounds:02d}", f"bold {VERMILLION}" if current_round == total_rounds else "bold green"),
    )

    grid.add_row(left_txt, center_txt, right_txt)
    return Panel(grid, box=SQUARE, border_style=PERIWINKLE)

def render_feed(turns: list[UXAgentTurn]) -> Panel:
    """Renders the scrolling live transcript feed of agent comments."""
    table = Table(expand=True, box=None, show_header=False, pad_edge=False)
    table.add_column("Badge", width=10)
    table.add_column("Stance", width=14)
    table.add_column("Comment", ratio=1)

    recent_turns = turns[-14:] if len(turns) > 14 else turns

    for turn in recent_turns:
        if turn.verdict == "problem":
            stance_style = f"bold {VERMILLION}"
            badge_style = f"bold {VERMILLION}"
        elif turn.verdict == "good":
            stance_style = f"bold {PERIWINKLE}"
            badge_style = f"bold {PERIWINKLE}"
        else:
            stance_style = f"bold {YELLOW}"
            badge_style = "dim white"

        badge_txt = Text(turn.agent_name.split()[0][:10], style=badge_style)
        stance_txt = Text(f"[{turn.verdict.replace('_', ' ').upper()}]", style=stance_style)
        comment_txt = Text.assemble(
            (f"\"{turn.comment[:220]}\" ", NEAR_WHITE),
            (f"({turn.archetype})", "dim white"),
        )

        table.add_row(badge_txt, stance_txt, comment_txt)

    return Panel(
        table,
        title="[bold white]LIVE TESTER GROUP CHAT[/bold white]",
        box=SQUARE,
        border_style=DIM_GREY,
    )

def render_gods_eye_panel(turns: list[UXAgentTurn], population_size: int, pulse_tick: int = 0) -> Panel:
    """Renders a God's Eye View swarm node constellation graph with active sentiment pulses."""
    grid = Table.grid(expand=True)
    grid.add_column(ratio=1)

    rows_str = []
    rows_str.append("     ┌─── AGT_01 ───(clutter)─── AGT_03 ───┐")
    rows_str.append("     │      │                      │      │")
    rows_str.append("  AGT_02 ───┼─── [SWARM ROOM] ─────┼─── AGT_04")
    rows_str.append("     │      │                      │      │")
    rows_str.append("     └─── AGT_05 ───(dark terms)── AGT_06 ──┘")

    constellation_text = Text()
    for line in rows_str:
        t = Text(line)
        t.highlight_words(["AGT_01", "AGT_03", "AGT_05"], style=f"bold {VERMILLION}")
        t.highlight_words(["AGT_02", "AGT_04", "AGT_06"], style=f"bold {PERIWINKLE}")
        t.highlight_words(["[SWARM ROOM]"], style=f"bold {CYAN}")
        constellation_text.append(t)
        constellation_text.append("\n")

    latest_murmur = turns[-1].comment if turns else "Swarm agents inspecting page layout..."
    latest_agent = turns[-1].agent_id if turns else "SWARM"

    constellation_text.append(Text.assemble(
        (f"\n● LATEST MURMUR ({latest_agent}): ", f"bold {CYAN}"),
        (f"\"{latest_murmur[:50]}...\"", "italic white"),
    ))

    return Panel(
        Align.center(constellation_text),
        title="[bold white]GOD'S EYE VIEW // AGENT CONSTELLATION & NETWORK[/bold white]",
        box=SQUARE,
        border_style=DIM_GREY,
    )

def render_stance_panel(round_data: UXRound | None, total_agents: int) -> Panel:
    """Renders stance distribution bars and room state."""
    if not round_data:
        return Panel(Text("Initializing swarm network...", style="dim white"), title="POPULATION STANCE", box=SQUARE, border_style=DIM_GREY)

    counts = round_data.stance_counts
    total = sum(counts.values()) or 1

    sup = counts.get("supportive", 0) + counts.get("satisfied", 0)
    und = counts.get("undecided", 0)
    opp = counts.get("frustrated", 0) + counts.get("abandoned", 0)

    sup_pct = int((sup / total) * 100)
    und_pct = int((und / total) * 100)
    opp_pct = int((opp / total) * 100)

    bar_width = 25
    sup_bar = "█" * int((sup / total) * bar_width)
    und_bar = "█" * int((und / total) * bar_width)
    opp_bar = "█" * int((opp / total) * bar_width)

    tbl = Table(expand=True, box=None, show_header=False)
    tbl.add_column("Label", width=14)
    tbl.add_column("Bar", ratio=1)
    tbl.add_column("Pct", width=8, justify="right")

    tbl.add_row(Text("SATISFIED", style=f"bold {PERIWINKLE}"), Text(sup_bar, style=PERIWINKLE), Text(f"{sup_pct}%", style="bold white"))
    tbl.add_row(Text("UNDECIDED", style=f"bold {YELLOW}"), Text(und_bar, style=YELLOW), Text(f"{und_pct}%", style="bold white"))
    tbl.add_row(Text("FRUSTRATED", style=f"bold {VERMILLION}"), Text(opp_bar, style=VERMILLION), Text(f"{opp_pct}%", style="bold white"))

    info_txt = Text(f"STANCE FLIPS: {round_data.flips}  │  COMPLETION RATE: {int(round_data.completion_rate*100)}%", style="dim white")

    return Panel(
        Align.center(tbl),
        title="[bold white]POPULATION STANCE DISTRIBUTION[/bold white]",
        subtitle=info_txt,
        box=SQUARE,
        border_style=DIM_GREY,
    )

def render_objections_panel(page_spec: UXPageSpec | None, turns: list[UXAgentTurn]) -> Panel:
    """Renders live detected UX friction points dynamically from page_spec and active agent turns."""
    tbl = Table(expand=True, box=None, show_header=False)
    tbl.add_column("Rank", width=6)
    tbl.add_column("Objection / Feedback", ratio=1)
    tbl.add_column("Severity", width=10, justify="right")

    if page_spec and page_spec.detected_dark_patterns:
        for idx, pattern in enumerate(page_spec.detected_dark_patterns[:3]):
            tbl.add_row(
                Text(f"#{idx+1}", style="bold white"),
                Text(pattern, style=NEAR_WHITE),
                Text("[HIGH]", style=f"bold {VERMILLION}"),
            )
    else:
        # Dynamic feedback from active turns
        unique_comments = list(
            dict.fromkeys(
                t.comment for t in turns if t.stance in ["frustrated", "undecided"]
            )
        )
        if unique_comments:
            for idx, c in enumerate(unique_comments[:3]):
                sev = "[HIGH]" if idx == 0 else "[MEDIUM]"
                color = VERMILLION if idx == 0 else YELLOW
                tbl.add_row(
                    Text(f"#{idx+1}", style="bold white"),
                    Text(c[:55], style=NEAR_WHITE),
                    Text(sev, style=f"bold {color}"),
                )
        else:
            tbl.add_row(Text("#1", style="bold white"), Text("Typography density and font hierarchy", style=NEAR_WHITE), Text("[MEDIUM]", style=f"bold {YELLOW}"))
            tbl.add_row(Text("#2", style="bold white"), Text("Navigation header link contrast", style=NEAR_WHITE), Text("[LOW]", style=f"bold {PERIWINKLE}"))
            tbl.add_row(Text("#3", style="bold white"), Text("Showcase project section layout", style=NEAR_WHITE), Text("[LOW]", style=f"bold {PERIWINKLE}"))

    return Panel(
        tbl,
        title="[bold white]DETECTED UX FRICTION & FEEDBACK[/bold white]",
        box=SQUARE,
        border_style=DIM_GREY,
    )

def render_footer(navigation_action: str = "LAUNCHING RENDERED BROWSER") -> Panel:
    """Renders the bottom status bar."""
    txt = Text.assemble(
        ("STATUS: ", "dim white"),
        ("BROWSER JOURNEY  ", f"bold {GREEN}"),
        ("│  ", "dim white"),
        (navigation_action[:88], NEAR_WHITE),
    )
    return Panel(Align.center(txt), box=SQUARE, border_style=DIM_GREY)

def render_summary_report(summary: UXRunSummary):
    """Prints the final synthesized summary report to terminal when simulation finishes."""
    console.print("\n")
    console.rule(f"[bold {VERMILLION}]PRODLY UX SWARM // SIMULATION REPORT[/bold {VERMILLION}]")
    
    table = Table(box=SQUARE, expand=True)
    table.add_column("Metric", style=PERIWINKLE, width=25)
    table.add_column("Value", style=NEAR_WHITE)

    table.add_row("Run ID", summary.run_id)
    table.add_row("Target URL", summary.url)
    table.add_row("Population Size", f"{summary.population_size} agents")
    table.add_row("Total Rounds Completed", f"{summary.total_rounds} rounds")
    table.add_row("Overall Usability Score", f"{summary.overall_usability_score} / 10.0")
    table.add_row("Evidence Directory", summary.run_dir)

    console.print(table)
    console.print("\n")

    console.print(Panel(
        Text(summary.key_takeaway, style=f"bold {GREEN}"),
        title="[bold white]EXECUTIVE SUMMARY TAKEAWAY[/bold white]",
        box=SQUARE,
        border_style=PERIWINKLE,
    ))

    console.print("\n[bold white]RANKED UX OBJECTIONS & FRICTION POINTS:[/bold white]")
    obj_table = Table(box=SQUARE, expand=True)
    obj_table.add_column("ID", width=8, style=VERMILLION)
    obj_table.add_column("Title & Friction Description", ratio=1)
    obj_table.add_column("Share", width=10, justify="right")
    obj_table.add_column("Severity", width=12, justify="center")

    for obj in summary.top_objections:
        obj_table.add_row(
            obj.id,
            f"{obj.title}\n[dim]Quotes: {', '.join(obj.quotes[:1])}[/dim]",
            f"{int(obj.share * 100)}%",
            f"[{obj.severity}]",
        )

    console.print(obj_table)
    console.print("\n")

    source_label = (
        "RAW LIVE MODEL FEEDBACK — NO FIXTURE SUBSTITUTION"
        if summary.feedback_source == "live_model"
        else "FIXTURE-GENERATED FEEDBACK — OFFLINE DEMO ONLY"
    )
    source_color = GREEN if summary.feedback_source == "live_model" else YELLOW
    console.rule(f"[bold {source_color}]{source_label}[/bold {source_color}]")

    console.print(
        "[dim]Messages appear in journey order. Screenshot markers match the e-number "
        "references in problem messages.[/dim]\n"
    )

    ordered_feedback = sorted(
        summary.raw_feedback,
        key=lambda turn: (turn.round, turn.agent_id),
    )
    for turn in ordered_feedback:
        verdict_label = turn.verdict.replace("_", " ").upper()
        if turn.verdict == "good":
            verdict_color = GREEN
        elif turn.verdict == "problem":
            verdict_color = VERMILLION
        else:
            verdict_color = YELLOW

        message = Text()
        message.append(f"{turn.navigation_action}\n", style=f"dim {CYAN}")
        message.append(f"“{turn.comment}”\n", style=NEAR_WHITE)

        if turn.problem_element_ref:
            message.append(
                f"Problem marker: {turn.problem_element_ref}\n",
                style=f"bold {VERMILLION}",
            )

        if turn.screenshot_path:
            screenshot = Path(turn.screenshot_path)
            message.append("📎 ", style="dim white")
            if screenshot.is_absolute():
                screenshot_uri = screenshot.as_uri()
                message.append(
                    f"OPEN SCREENSHOT · {screenshot.name}",
                    style=Style(color=CYAN, underline=True, link=screenshot_uri),
                )
            else:
                message.append(str(screenshot), style=CYAN)

        console.print(
            Panel(
                message,
                title=(
                    f"[bold white]{turn.agent_name}[/bold white] "
                    f"[dim]· {turn.archetype} · STEP {turn.round:02d}[/dim]"
                ),
                subtitle=(
                    f"[bold {verdict_color}]{verdict_label}[/bold {verdict_color}] "
                    f"[dim]· {turn.usability_score:.1f}/10[/dim]"
                ),
                box=SQUARE,
                border_style=verdict_color,
                padding=(0, 2),
            )
        )

    console.print("\n")
