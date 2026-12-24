"""`script retro findings`' view: each pull request with its F-n items, then the rule proposals"""

from shipmill.commands.script_retro_findings import Findings
from shipmill.views.base import View


def lines(found: Findings, _asked: tuple[str, ...]) -> list[str]:
    window = found.window
    text = [f"{found.repo}: review findings on the pull requests closed in the {window.days} days to"]
    text[0] += f" {window.end:%Y-%m-%d %H:%M} UTC"
    if not found.findings:
        text.append("  none")
    for pull in found.findings:
        how = "merged" if pull.merged else "closed without a merge"
        text.append(f"#{pull.number} {pull.title} ({how} {pull.closed_at}) {pull.url}")
        for item in pull.items:
            where = f" {item.path}" if item.path else ""
            where += f":{item.line}" if item.path and item.line is not None else ""
            ids = f"; cites {', '.join(item.cites)}" if item.cites else ""
            head = item.head or "a commit GitHub no longer holds"
            text.append(f"  {item.id} {item.kind} by {item.author} at {head}{where}{ids}")
            text += [f"      {line}" if line else "" for line in item.text.splitlines()]
    text.append(f"Proposed: {len(found.proposed) or 'none'}")
    for p in found.proposed:
        pulls = ", ".join(f"#{n}" for n in p.pulls)
        text.append(f"  #{p.number} {p.state}: {p.title} (place {p.place}; pulls {pulls}) {p.url}")
    return text


VIEWS = (View(Findings, text=("repo", "window", "findings", "proposed"), exception=lines),)
