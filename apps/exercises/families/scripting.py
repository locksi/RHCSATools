"""Shell scripts: arguments, tests, loops, substitution and exit statuses."""

import random

from .. import checks as c
from .base import Exercise, Prompt, complete_solution, early

KEY = "scripting"
TITLE = "Shell scripting"
SCENARIOS = {
    1: ("greet", "file-exists", "count-to", "count-files", "first-script"),
    2: ("two-args", "sum-args", "classify", "each-file", "disk-names"),
    3: ("repair", "from-list", "matching-lines", "largest", "quoting"),
}
DIR = "/srv/scripts"

CONCEPT = """A script is a file of commands with a first line naming its interpreter (#!/bin/bash) and the execute
permission. "$1" is the first argument, "$@" all of them, $# their number. `if [ ... ]` tests a condition, `for`
repeats, $(command) captures output, and `exit N` reports success (0) or failure."""

EXAMPLE = """Task: a script that prints the number of arguments and exits 1 when there are none.

#!/bin/bash
if [ "$#" -eq 0 ]; then
    echo "none"
    exit 1
fi
echo "$#" """

PROMPTS = (
    Prompt(
        "quote",
        'Why write "$1" with quotes?',
        "Without them the shell splits the value at spaces and expands patterns.",
        ("I mentioned word splitting or patterns",),
    ),
    Prompt(
        "status",
        "What is an exit status for?",
        "It tells the caller whether the command succeeded: 0 is success, anything else is a failure.",
        ("I said 0 is success",),
    ),
    Prompt(
        "exec",
        "What do the first line and the execute bit each do?",
        "#! names the interpreter; the execute bit allows running the file directly.",
        ("I covered both",),
    ),
)

PREDICTIONS = {
    1: "Before you type: what should it print for one example input?",
    2: "Before you type: which inputs must it refuse, and with what status?",
    3: "Before you type: think of the awkward inputs: none, one, and one with a space.",
}


def generate(level: int, scenario: str, seed: int) -> Exercise:
    rng = random.Random(f"{KEY}/{level}/{scenario}/{seed}")
    parts = _BUILD[scenario](rng)
    name = parts.pop("name")
    path = f"{DIR}/{name}"
    body = parts.pop("body")
    write = f"cat > {path} <<'EOF'\n#!/bin/bash\n{body}\nEOF"
    reference = [write, f"chmod +x {path}"]
    cases = parts.pop("cases")
    checks = tuple(
        c.script_does(path, args, lines, rc, area=area, skills=parts["skills"]) for args, lines, rc, area in cases
    )
    setup = parts.pop("setup", {})
    setup.setdefault("dirs", []).insert(0, {"path": DIR, "owner": "student", "group": "student", "mode": "0755"})
    hints = (*parts.pop("hints"), complete_solution(reference))
    wrong = parts.pop("wrong", None) or early(reference)
    return Exercise(
        family=KEY,
        level=level,
        scenario_key=scenario,
        seed=seed,
        reference=tuple(reference),
        hints=hints,
        difficulty={1: "Foundation", 2: "Intermediate", 3: "Challenging"}[level],
        minutes={1: 8, 2: 12, 3: 18}[level],
        wrong=wrong,
        prediction=PREDICTIONS[level],
        concept=CONCEPT,
        prompts=PROMPTS,
        template="single",
        example=EXAMPLE,
        manuals=("bash(1)", "test(1)", "find(1)", "wc(1)"),
        requires=("bash", "runuser", "timeout"),
        packages=("bash",),
        diagram={},
        setup=setup,
        checks=checks,
        constraints=parts.pop("constraints", ("Use bash.", "The script must be executable by everyone.")),
        verify=(("the script is executable", f"test -x {path}"),),
        learning=parts.pop("learning", (parts["title"],)),
        **parts,
    )


def _files(directory, names, content="x\n"):
    return {
        "dirs": [{"path": directory, "owner": "student", "group": "student", "mode": "0755"}],
        "files": [
            {
                "path": f"{directory}/{n}",
                "owner": "student",
                "group": "student",
                "mode": "0644",
                "content": content if isinstance(content, str) else content[n],
            }
            for n in names
        ],
    }


def _task(name, title, scenario, requirements, skills, body, cases, hints, **extra):
    return {
        "name": name,
        "title": title,
        "scenario": scenario,
        "requirements": tuple(requirements),
        "skills": tuple(skills),
        "body": body,
        "cases": cases,
        "hints": tuple(hints),
        **extra,
    }


def _greet(rng):
    word = rng.choice(("Hello", "Welcome", "Greetings", "Good day"))
    return _task(
        "greet.sh",
        f"A script that says {word.lower()}",
        "Your first script with an argument.",
        (f"{DIR}/greet.sh NAME prints '{word}, NAME'.",),
        ("script.basic", "script.args"),
        f'echo "{word}, $1"',
        [(("Ada",), [f"{word}, Ada"], 0, "Arguments"), (("Lin Wu",), [f"{word}, Lin Wu"], 0, "Quoting")],
        ("$1 is the first argument.", "Quote it.", "Do not forget the #! line and chmod +x.", 'echo "..., $1"'),
    )


def _file_exists(rng):
    yes, no = rng.choice(
        (("found", "missing"), ("present", "absent"), ("yes", "no"), ("ok", "gone"), ("exists", "nothing"))
    )
    body = f'if [ -e "$1" ]; then\n    echo {yes}\nelse\n    echo {no}\n    exit 1\nfi'
    return _task(
        "exists.sh",
        "Does the file exist?",
        "A check that other scripts can rely on.",
        (
            f"{DIR}/exists.sh PATH prints '{yes}' and exits 0 if PATH exists.",
            f"Otherwise it prints '{no}' and exits 1.",
        ),
        ("script.conditionals", "script.args"),
        body,
        [
            (("/etc/hosts",), [yes], 0, "Existing file"),
            (("/srv/nothing-here",), [no], 1, "Missing file"),
            (("/etc",), [yes], 0, "Directory"),
        ],
        ("if [ -e FILE ] tests existence.", "Use else.", "exit sets the status.", 'if [ -e "$1" ]; then ... fi'),
    )


def _count_to(rng):
    step = rng.choice((1, 2, 5, 10))
    body = f'for n in $(seq {step} {step} $(({step} * $1))); do\n    echo "$n"\ndone'
    return _task(
        "count.sh",
        f"Counting in steps of {step}",
        "Practise a loop.",
        (f"{DIR}/count.sh N prints the first N multiples of {step}, one per line.",),
        ("script.loops", "script.args", "script.substitution"),
        body,
        [
            (("3",), [str(step * i) for i in (1, 2, 3)], 0, "Loop"),
            (("5",), [str(step * i) for i in range(1, 6)], 0, "Loop"),
            (("1",), [str(step)], 0, "Edge case"),
        ],
        (
            "A for loop repeats.",
            "seq FIRST STEP LAST.",
            "$((a * b)) does arithmetic.",
            "for n in $(seq ...); do ... done",
        ),
    )


def _count_files(rng):
    label = rng.choice(("files", "entries", "items", "objects", "names"))
    names = [f"r{i}.log" for i in range(rng.randrange(3, 7))]
    body = f'echo "{label}: $(ls "$1" | wc -l)"'
    return _task(
        "howmany.sh",
        "Count what is in a directory",
        "A report needs the number of entries.",
        (f"{DIR}/howmany.sh DIR prints '{label}: N' where N counts the entries in DIR.",),
        ("script.substitution", "script.args"),
        body,
        [(("/srv/inbox",), [f"{label}: {len(names)}"], 0, "Substitution")],
        (
            "$(...) captures output.",
            "wc -l counts lines.",
            "ls prints one name per line in a pipe.",
            'echo "... $(ls "$1" | wc -l)"',
        ),
        setup=_files("/srv/inbox", names),
    )


def _first_script(rng):
    text = rng.choice(("backup finished", "service checked", "report ready", "sync complete"))
    return _task(
        "status.sh",
        f"Report '{text}'",
        "A script used by a scheduled job.",
        (f"{DIR}/status.sh prints exactly '{text}' and exits 0.",),
        ("script.basic",),
        f'echo "{text}"',
        [((), [text], 0, "Output")],
        ("A script is a text file.", "First line #!/bin/bash.", "chmod +x makes it runnable.", "echo then chmod +x."),
    )


def _two_args(rng):
    sep = rng.choice((":", "-", "/", ".", "_"))
    body = f'if [ "$#" -ne 2 ]; then\n    echo "usage: join.sh A B"\n    exit 2\nfi\necho "$1{sep}$2"'
    return _task(
        "join.sh",
        "Exactly two arguments",
        "Wrong use must be reported, not guessed at.",
        (
            f"{DIR}/join.sh A B prints 'A{sep}B'.",
            "With any other number of arguments it prints 'usage: join.sh A B' and exits 2.",
        ),
        ("script.args", "script.conditionals"),
        body,
        [
            (("one", "two"), [f"one{sep}two"], 0, "Two arguments"),
            (("one",), ["usage: join.sh A B"], 2, "Too few"),
            (("a", "b", "c"), ["usage: join.sh A B"], 2, "Too many"),
        ],
        (
            "$# is the number of arguments.",
            "-ne means not equal.",
            "exit 2 sets the status.",
            'if [ "$#" -ne 2 ]; then',
        ),
    )


def _sum_args(rng):
    label = rng.choice(("total", "sum", "result", "answer", "value"))
    body = f'total=0\nfor n in "$@"; do\n    total=$((total + n))\ndone\necho "{label}=$total"'
    return _task(
        "sum.sh",
        "Add up the arguments",
        "The number of values is not known in advance.",
        (f"{DIR}/sum.sh N... prints '{label}=S', the sum of all arguments.", "With no arguments S is 0."),
        ("script.loops", "script.args", "script.substitution"),
        body,
        [
            (("2", "3", "4"), [f"{label}=9"], 0, "Several"),
            (("10",), [f"{label}=10"], 0, "One"),
            ((), [f"{label}=0"], 0, "None"),
        ],
        ('Loop over "$@".', "$((a + b)) adds.", "Start from 0.", 'for n in "$@"; do total=$((total + n)); done'),
    )


def _classify(rng):
    limit = rng.choice((10, 20, 50, 100, 500, 1000))
    body = (
        f'if [ "$1" -gt {limit} ]; then\n    echo high\nelif [ "$1" -eq {limit} ]; then\n    echo limit\n'
        "else\n    echo low\nfi"
    )
    return _task(
        "level.sh",
        "Classify a number",
        "Monitoring needs one of three words.",
        (f"{DIR}/level.sh N prints 'high' if N is above {limit}, 'limit' if equal, 'low' if below.",),
        ("script.conditionals", "script.args"),
        body,
        [
            ((str(limit + 1),), ["high"], 0, "Above"),
            ((str(limit),), ["limit"], 0, "Equal"),
            (("0",), ["low"], 0, "Below"),
        ],
        (
            "-gt, -eq and -lt compare numbers.",
            "elif adds a second test.",
            "Check the boundary.",
            "if ... elif ... else ... fi",
        ),
    )


def _each_file(rng):
    ext = rng.choice(("conf", "list", "rules", "repo", "cfg"))
    stem = rng.sample(("alpha", "bravo", "delta", "kilo", "omega", "sierra"), 3)
    stem.sort()
    names = [f"{s}.{ext}" for s in stem] + ["notes.txt"]
    body = f'for f in "$1"/*.{ext}; do\n    basename "$f" .{ext}\ndone'
    return _task(
        "names.sh",
        "List configuration names",
        "Only the names, without directory or extension.",
        (f"{DIR}/names.sh DIR prints the name of every .{ext} file in DIR, without '.{ext}', sorted.",),
        ("script.loops", "script.substitution"),
        body,
        [(("/srv/conf.d",), stem, 0, "Loop over files")],
        (
            "A glob matches the files.",
            "basename can remove a suffix.",
            "Globs are already sorted.",
            f'for f in "$1"/*.{ext}; do',
        ),
        setup=_files("/srv/conf.d", names),
    )


def _disk_names(rng):
    shell = rng.choice(("/bin/bash", "/sbin/nologin", "/bin/sh", "/bin/zsh", "/usr/bin/fish"))
    content = "\n".join((f"ana:{shell}", "ben:/bin/other", f"cal:{shell}", "dee:/bin/other")) + "\n"
    body = f'grep ":{shell}$" "$1" | cut -d: -f1'
    return _task(
        "byshell.sh",
        "Names that use a shell",
        "Extract a column from matching lines.",
        (f"{DIR}/byshell.sh FILE prints the first field of every line of FILE whose second field is {shell}.",),
        ("script.substitution", "script.args"),
        body,
        [(("/srv/lists/users.txt",), ["ana", "cal"], 0, "Filtering")],
        (
            "grep can anchor to the end.",
            "cut -d: -f1 takes a field.",
            "$1 names the file.",
            'grep ":SHELL$" "$1" | cut -d: -f1',
        ),
        setup=_files("/srv/lists", ["users.txt"], content),
    )


def _repair(rng):
    threshold = rng.choice((1, 2, 3))
    many, few = rng.choice((("many", "few"), ("crowded", "quiet"), ("over", "under"), ("big", "small")))
    broken = f'#!/bin/bash\ncount=$#\nif [ $count > {threshold} ]; then\necho "{many}"\nelse\necho "{few}"\n'
    body = f'if [ "$#" -gt {threshold} ]; then\n    echo "{many}"\nelse\n    echo "{few}"\nfi'
    return _task(
        "many.sh",
        "Repair a broken script",
        f"{DIR}/many.sh exists but does not work.",
        (f"{DIR}/many.sh prints '{many}' if it gets more than {threshold} arguments, otherwise '{few}'.",),
        ("script.basic", "script.conditionals", "script.args"),
        body,
        [
            (tuple("abcd"), [many], 0, "Above"),
            (("a",), [few], 0, "Below"),
            ((), [few], 0, "None"),
        ],
        ("Run it with bash -x.", "Every if needs fi.", "> redirects; -gt compares.", "Fix the test and close the if."),
        setup={
            "files": [
                {"path": f"{DIR}/many.sh", "owner": "student", "group": "student", "mode": "0644", "content": broken}
            ]
        },
    )


def _from_list(rng):
    prefix = rng.choice(("user", "host", "share", "node", "job"))
    verb = rng.choice(("check", "ping", "sync", "scan", "report"))
    names = [f"{prefix}{i}" for i in rng.sample(range(1, 30), 3)]
    body = f'while read -r name; do\n    [ -n "$name" ] && echo "{verb} $name"\ndone < "$1"\nexit 0'
    return _task(
        "fromlist.sh",
        "Act on each line of a file",
        "A list of names drives the work.",
        (f"{DIR}/fromlist.sh FILE prints '{verb} NAME' for every non-empty line of FILE, and exits 0.",),
        ("script.loops", "script.args", "script.conditionals"),
        body,
        [(("/srv/lists/names.txt",), [f"{verb} {n}" for n in names], 0, "Reading lines")],
        (
            "while read -r reads line by line.",
            "Redirect the file into the loop.",
            "Skip empty lines.",
            'while read -r n; do ... done < "$1"',
        ),
        setup=_files("/srv/lists", ["names.txt"], f"{names[0]}\n\n{names[1]}\n{names[2]}\n"),
    )


def _matching_lines(rng):
    word = rng.choice(("ERROR", "DENIED", "TIMEOUT", "FAILED", "REFUSED"))
    count = rng.randrange(2, 5)
    content = "".join(f"{word} item {i}\n" for i in range(count)) + "INFO fine\nINFO fine\n"
    body = f'n=$(grep -c "{word}" "$1")\nif [ "$n" -gt 0 ]; then\n    echo "$n problems"\n    exit 1\nfi\necho clean'
    return _task(
        "audit.sh",
        f"Fail when a log has {word} lines",
        "A nightly check must report and fail.",
        (
            f"{DIR}/audit.sh FILE prints 'N problems' and exits 1 if N lines contain {word} (N > 0).",
            "Otherwise it prints 'clean' and exits 0.",
        ),
        ("script.substitution", "script.conditionals", "script.args"),
        body,
        [
            (("/srv/logs/app.log",), [f"{count} problems"], 1, "Problems"),
            (("/etc/hostname",), ["clean"], 0, "Clean file"),
        ],
        (
            "grep -c counts matching lines.",
            "Capture the count with $(...).",
            "exit 1 reports failure.",
            'n=$(grep -c WORD "$1")',
        ),
        setup=_files("/srv/logs", ["app.log"], content),
    )


def _largest(rng):
    where = rng.choice(("spool", "queue", "dumps", "uploads", "scratch"))
    sizes = rng.sample((20, 200, 600, 1200, 2000, 3000), 3)
    names = rng.sample(("core", "dump", "trace", "cache", "index"), 3)
    big = names[sizes.index(max(sizes))]
    body = 'ls -S "$1" | head -n 1'
    return _task(
        "largest.sh",
        "Which file is largest?",
        f"Find what is using the space in /srv/{where}.",
        (f"{DIR}/largest.sh DIR prints the name of the largest file directly in DIR, for example /srv/{where}.",),
        ("script.substitution", "script.args", "script.basic"),
        body,
        [((f"/srv/{where}",), [big], 0, "Sorting by size")],
        ("ls can sort by size.", "man ls: -S.", "head takes the first.", 'ls -S "$1" | head -n 1'),
        setup=_files(f"/srv/{where}", names, {n: "y" * s for n, s in zip(names, sizes, strict=True)}),
    )


def _quoting(rng):
    label = rng.choice(("got", "arg", "item", "value", "word"))
    body = f'for a in "$@"; do\n    echo "{label}: $a"\ndone'
    return _task(
        "each.sh",
        "Keep arguments whole",
        "Names with spaces are being split apart.",
        (f"{DIR}/each.sh ARG... prints '{label}: ARG' for every argument, keeping spaces inside an argument.",),
        ("script.loops", "script.args"),
        body,
        [
            (("red wine", "bread"), [f"{label}: red wine", f"{label}: bread"], 0, "Spaces"),
            (("one",), [f"{label}: one"], 0, "One"),
            ((), [], 0, "None"),
        ],
        ('"$@" and $* differ.', "Quote the expansion.", "Loop over the arguments.", 'for a in "$@"; do'),
    )


_BUILD = {
    "greet": _greet,
    "file-exists": _file_exists,
    "count-to": _count_to,
    "count-files": _count_files,
    "first-script": _first_script,
    "two-args": _two_args,
    "sum-args": _sum_args,
    "classify": _classify,
    "each-file": _each_file,
    "disk-names": _disk_names,
    "repair": _repair,
    "from-list": _from_list,
    "matching-lines": _matching_lines,
    "largest": _largest,
    "quoting": _quoting,
}
