"""gh's arguments for a milestone's two writes (spec 068): the writer runs them, and a failed write's message
names them for a person to run. gh fills in {owner}/{repo} from the checkout's repository"""


def close_milestone_args(number: int) -> tuple[str, ...]:
    """Close the milestone with GitHub's number for it"""
    return ("api", "-X", "PATCH", f"repos/{{owner}}/{{repo}}/milestones/{number}", "-f", "state=closed")


def set_milestone_args(issue: int, milestone: int) -> tuple[str, ...]:
    """Put the issue in the milestone with GitHub's number for it"""
    return ("api", "-X", "PATCH", f"repos/{{owner}}/{{repo}}/issues/{issue}", "-F", f"milestone={milestone}")
