"""Compares a command typed by the learner with the accepted ones. It is never executed."""
import re
import shlex


def _options(command) -> tuple[dict, set]:
    """From the reference's own flag list: what is the same option, and which options take a value."""
    same, valued = {}, set()
    for text, _ in command["flags"]:
        names = re.findall(r"(?<![\w-])(--?[A-Za-z0-9][\w-]*)", text)
        takes = bool(re.search(r"(--?[\w-]+)[ =]\[?[A-Z]", text))
        for name in names:
            same[name] = names[-1]
        if takes and names:
            valued.add(names[-1])
    return same, valued


def parse(text: str, command) -> tuple | None:
    """(program, options as a sorted list, arguments in order), or None if the quoting is unfinished."""
    try:
        tokens = shlex.split(text.strip().removeprefix("$ ").removeprefix("# "))
    except ValueError:
        return None
    if tokens[:1] == ["sudo"]:
        tokens = tokens[1:]
    if not tokens:
        return None
    same, valued = _options(command)
    options, arguments, rest = [], [], tokens[1:]
    while rest:
        token = rest.pop(0)
        if not token.startswith("-") or token in ("-", "--"):
            arguments.append(token)
            continue
        name, _, value = token.partition("=") if token.startswith("--") else (token, "", "")
        if name not in same and re.fullmatch(r"-[A-Za-z]{2,}", name):
            first, later = name[:2], name[2:]
            if same.get(first) in valued:  # -L2G
                name, value = first, later
            else:  # -rf is -r -f
                rest = [f"-{letter}" for letter in later] + rest
                name = first
        elif name not in same and re.fullmatch(r"-[A-Za-z][^A-Za-z-].*", name) and same.get(name[:2]) in valued:
            name, value = name[:2], name[2:]
        name = same.get(name, name)
        if name in valued and not value and rest:
            value = rest.pop(0)
        options.append((name, value))
    return tokens[0], sorted(options), arguments


def matches(text: str, accepted, command) -> bool:
    typed = parse(text, command)
    return typed is not None and any(typed == parse(one, command) for one in accepted)
