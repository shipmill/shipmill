"""A path a plan or a verdict gives in `Files:`, which an allowed file is matched against (D-177)"""


def path_problem(path: str) -> str | None:
    """Why a --files path can't be an allowed file, or None"""
    if not path.strip():
        return "an empty path"
    if path.startswith("/"):
        return f"{path!r} is absolute"
    if ".." in path.split("/"):
        return f"{path!r} holds `..`"
    if "`" in path:
        return f"{path!r} holds a backtick"
    return None
