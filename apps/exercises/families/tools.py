"""Essential tools: files, text, links and archives.

The final state cannot show which command produced a file, so these grade the result only.
"""

import random

from .. import checks as c
from .base import Exercise, Prompt, complete_solution, early

KEY = "tools"
TITLE = "Essential tools"
SCENARIOS = {
    1: ("project-tree", "capture-output", "pick-lines", "pack", "link-pair"),
    2: ("find-collect", "top-words", "regex-pick", "relative-link", "selective-pack", "option-lookup"),
    3: ("recover-one", "clean-report", "big-files", "broken-links", "find-page", "keyword-search", "same-inode"),
}
WORDS = ["orion", "atlas", "vega", "lyra", "draco", "cetus", "hydra", "perseus"]
PEOPLE = ["amara", "bilal", "chen", "dana", "eero", "farah", "goran", "hana"]
SERVICES = ["sshd", "chronyd", "crond", "httpd", "nginx", "rsyslog"]

CONCEPT = """The shell splits a line into words, expands globs and variables, then sets up redirections before
the command starts. > replaces a file, >> appends, 2> redirects errors. A pipe connects one command's
output to the next one's input. Nothing is run twice: what reaches the file is exactly what the last
command wrote."""

EXAMPLE = """Task: save the names of the .conf files under /etc into /tmp/list.

1. Decide what produces the data: find /etc -name '*.conf'
2. Quote the pattern so the shell leaves it to find.
3. Send errors away and the result to the file: find /etc -name '*.conf' 2>/dev/null > /tmp/list
4. Check: wc -l /tmp/list; head /tmp/list"""

PROMPTS = (
    Prompt(
        "glob",
        "Why should the pattern given to find be quoted?",
        "Without quotes the shell expands it against the current directory before find runs, so find may "
        "receive file names instead of the pattern.",
        ("I said the shell expands it first", "I said find needs the pattern itself"),
    ),
    Prompt(
        "streams",
        "What is the difference between > and 2>?",
        "> redirects standard output, 2> redirects standard error. Each is a separate stream.",
        ("I named the two streams", "I said they can go to different places"),
    ),
    Prompt(
        "links",
        "What happens to a hard link and to a symbolic link when the original name is removed?",
        "The hard link still reaches the data, because it is another name of the same inode. The symbolic "
        "link dangles, because it only stores a path.",
        ("I mentioned the inode", "I said the symbolic link breaks"),
    ),
)

PREDICTIONS = {
    1: "Before you type: which command produces the data, and where should it go?",
    2: "Before you type: what does each stage of your pipeline receive?",
    3: "Before you type: what is wrong now, and how will you tell that it is fixed?",
}


def _dir(path, mode="0755"):
    return {"path": path, "owner": "student", "group": "student", "mode": mode}


def _file(path, content, mode="0644"):
    return {"path": path, "owner": "student", "group": "student", "mode": mode, "content": content}


def _has(path, lines):
    return (
        f"{path} has the expected lines",
        f"diff <(grep -v '^ *$' {path} | sed 's/ *$//') <(printf '%s\\n' {' '.join(repr(x) for x in lines)})",
    )


def generate(level: int, scenario: str, seed: int) -> Exercise:
    rng = random.Random(f"{KEY}/{level}/{scenario}/{seed}")
    project, other = rng.sample(WORDS, 2)
    base = f"/srv/{project}"
    parts = _BUILD[scenario](rng=rng, base=base, project=project, other=other)
    reference = parts.pop("reference")
    hints = (*parts.pop("hints"), complete_solution(reference))
    return Exercise(
        family=KEY,
        level=level,
        scenario_key=scenario,
        seed=seed,
        reference=tuple(reference),
        hints=hints,
        difficulty={1: "Foundation", 2: "Intermediate", 3: "Challenging"}[level],
        minutes={1: 8, 2: 12, 3: 15}[level],
        wrong=parts.pop("wrong", None) or early(reference),
        prediction=PREDICTIONS[level],
        concept=CONCEPT,
        prompts=PROMPTS,
        template="single",
        example=EXAMPLE,
        manuals=("bash(1)", "find(1)", "grep(1)", "regex(7)", "tar(1)", "ln(1)", "sort(1)"),
        requires=("tar", "gzip", "bzip2", "find", "grep"),
        packages=("coreutils", "findutils", "grep", "tar"),
        diagram={},
        **parts,
    )


def _project_tree(*, base, project, rng, **_):
    names = rng.sample(["docs", "src", "logs", "conf", "data"], 3)
    readme = f"Project {project}"
    return {
        "title": f"Lay out the {project} project",
        "scenario": f"{base} exists and is empty. Set up the standard layout.",
        "requirements": (
            f"Create the directories {', '.join(names)} inside {base}.",
            f"Create {base}/{names[0]}/readme.txt with the single line: {readme}",
        ),
        "constraints": ("Use the paths exactly as written.",),
        "learning": ("Create nested paths", "Write a file with redirection"),
        "skills": ("files.manage", "shell.paths", "shell.syntax"),
        "setup": {"dirs": [_dir(base)]},
        "reference": [
            f"mkdir {' '.join(f'{base}/{n}' for n in names)}",
            f"echo '{readme}' > {base}/{names[0]}/readme.txt",
        ],
        "verify": (_has(f"{base}/{names[0]}/readme.txt", [readme]),),
        "checks": (
            *(
                c.is_type(f"{base}/{n}", "dir", area="Directories", skills=("files.manage", "shell.paths"))
                for n in names
            ),
            c.text_is(
                f"{base}/{names[0]}/readme.txt", [readme], area="Redirection", skills=("files.manage", "shell.syntax")
            ),
        ),
        "hints": (
            "Make the directories first, then the file.",
            "mkdir accepts several paths at once.",
            "echo with > writes one line to a file.",
            f"mkdir {base}/{names[0]} ; then echo ... > FILE",
        ),
    }


def _capture_output(*, base, rng, **_):
    good, missing = rng.sample(["alpha", "bravo", "charlie", "delta"], 2)
    err = f"ls: cannot access '{base}/{missing}': No such file or directory"
    return {
        "title": "Keep output and errors apart",
        "scenario": f"{base}/{good} exists and {base}/{missing} does not.",
        "requirements": (
            f"Run one ls command naming both {base}/{good} and {base}/{missing}.",
            f"Its normal output goes to {base}/found.txt and its error message to {base}/errors.txt.",
        ),
        "constraints": ("Do not create the missing name.",),
        "learning": ("Redirect standard output and standard error separately",),
        "skills": ("io.redirect", "shell.syntax"),
        "setup": {"dirs": [_dir(base)], "files": [_file(f"{base}/{good}", "x\n")]},
        "reference": [f"ls {base}/{good} {base}/{missing} > {base}/found.txt 2> {base}/errors.txt || true"],
        "wrong": (
            ("both streams in one file", (f"ls {base}/{good} {base}/{missing} > {base}/found.txt 2>&1 || true",), ()),
        ),
        "verify": (_has(f"{base}/found.txt", [f"{base}/{good}"]), _has(f"{base}/errors.txt", [err])),
        "checks": (
            c.text_is(
                f"{base}/found.txt",
                [f"{base}/{good}"],
                area="Redirecting output",
                skills=("io.redirect", "shell.syntax"),
            ),
            c.text_is(f"{base}/errors.txt", [err], area="Redirecting errors", skills=("io.redirect",)),
            c.absent(f"{base}/{missing}", area="Constraints", skills=("shell.syntax",), weight=0),
        ),
        "hints": (
            "There are two separate output streams.",
            "Redirect stdout with > and stderr with 2>.",
            "ls reports the missing name on stderr.",
            "ls A B > out 2> err",
        ),
    }


def _pick_lines(*, base, rng, project, **_):
    service = rng.choice(SERVICES)
    lines = [
        f"{rng.choice(SERVICES)}[{rng.randrange(100, 999)}]: {rng.choice(['started', 'stopped', 'reload'])} #{n}"
        for n in range(12)
    ]
    lines[3] = f"{service}[201]: started #3"
    lines[8] = f"{service}[444]: stopped #8"
    wanted = [x for x in lines if x.startswith(f"{service}[")]
    return {
        "title": f"Pick the {service} lines",
        "scenario": f"{base}/app.log mixes messages from several services.",
        "requirements": (
            f"Write every line that starts with {service} to {base}/{service}.log, in the original order.",
        ),
        "constraints": ("Do not change app.log.",),
        "learning": ("Select lines with grep", "Anchor a pattern", "Redirect to a file"),
        "skills": ("text.grep", "text.regex", "io.redirect"),
        "setup": {"dirs": [_dir(base)], "files": [_file(f"{base}/app.log", "\n".join(lines) + "\n")]},
        "reference": [f"grep '^{service}\\[' {base}/app.log > {base}/{service}.log"],
        "wrong": (("unanchored match", (f"grep -v '^{service}\\[' {base}/app.log > {base}/{service}.log",), ()),),
        "verify": (_has(f"{base}/{service}.log", wanted),),
        "checks": (
            c.text_is(
                f"{base}/{service}.log",
                wanted,
                area="grep and anchors",
                skills=("text.grep", "text.regex", "io.redirect"),
            ),
            c.text_is(
                f"{base}/app.log", lines, area="Preserving input", skills=("text.grep",), weight=0, key="untouched"
            ),
        ),
        "hints": (
            "Which command prints matching lines?",
            "^ anchors a pattern to the start of a line.",
            "Quote the pattern; [ needs escaping.",
            f"grep '^{service}' FILE > NEW",
        ),
    }


def _pack(*, base, rng, project, **_):
    names = [f"report{n}.txt" for n in (1, 2, 3)]
    algo, suffix, flag = rng.choice((("gzip", "tar.gz", "z"), ("bzip2", "tar.bz2", "j")))
    target = f"{base}/backup.{suffix}"
    return {
        "title": "Pack the reports",
        "scenario": f"{base}/reports holds three files to be sent to another team.",
        "requirements": (f"Create the {algo}-compressed tar archive {target} containing the files in {base}/reports.",),
        "constraints": ("Leave the original files in place.",),
        "learning": ("Create an archive", "Choose a compressor"),
        "skills": ("archive.tar", "archive.compress"),
        "setup": {
            "dirs": [_dir(base), _dir(f"{base}/reports")],
            "files": [_file(f"{base}/reports/{n}", f"{project} {n}\n") for n in names],
        },
        "reference": [f"tar -c{flag}f {target} -C {base} reports"],
        "wrong": (("uncompressed", (f"tar -cf {target} -C {base} reports",), ()),),
        "alternatives": (
            ("files named individually", (f"cd {base}/reports && tar -c{flag}f {target} {' '.join(names)}",)),
        ),
        "verify": (
            (f"the archive is {algo}", f"{'gzip' if algo == 'gzip' else 'bzip2'} -t {target}"),
            ("it holds the three reports", f"test $(tar -tf {target} | grep -c report) -ge 3"),
        ),
        "checks": (
            c.archive_holds(
                target, names, algo, area="tar and compression", skills=("archive.tar", "archive.compress")
            ),
            *(
                c.is_type(f"{base}/reports/{n}", "file", area="Preserving files", skills=("archive.tar",), weight=0)
                for n in names
            ),
        ),
        "hints": (
            "One command creates the archive and compresses it.",
            "man tar: -c creates, -f names the archive.",
            "-z is gzip, -j is bzip2.",
            f"tar -c{flag}f ARCHIVE -C DIRECTORY NAME",
        ),
    }


def _link_pair(*, base, project, **_):
    source, hard, soft = f"{base}/master.cfg", f"{base}/copy.cfg", f"{base}/current"
    return {
        "title": "Two kinds of link",
        "scenario": f"{source} is a configuration file that two programs look for under other names.",
        "requirements": (f"Make {hard} a hard link to {source}.", f"Make {soft} a symbolic link to {source}."),
        "constraints": ("Do not copy the file.",),
        "learning": ("Create hard and symbolic links", "Tell them apart with ls -li"),
        "skills": ("links.create", "links.inodes"),
        "setup": {"dirs": [_dir(base)], "files": [_file(source, f"name={project}\n")]},
        "reference": [f"ln {source} {hard}", f"ln -s {source} {soft}"],
        "wrong": (("a copy instead of a link", (f"cp {source} {hard}", f"ln -s {source} {soft}"), ("hard:",)),),
        "verify": (
            (f"{hard} is the same inode", f"test {hard} -ef {source} && test ! -L {hard}"),
            (f"{soft} points to the file", f'test "$(readlink {soft})" = {source}'),
        ),
        "checks": (
            c.same_file(source, hard, area="Hard links", skills=("links.create", "links.inodes")),
            c.symlink(
                soft, (source, "master.cfg"), source, area="Symbolic links", skills=("links.create", "links.inodes")
            ),
        ),
        "hints": (
            "One kind shares the inode, the other stores a path.",
            "man ln.",
            "ln makes hard links, ln -s symbolic.",
            "ln TARGET NAME; ln -s TARGET NAME",
        ),
    }


def _find_collect(*, base, rng, **_):
    ext = rng.choice(["log", "dat", "tmp"])
    wanted = [f"{base}/src/a.{ext}", f"{base}/src/sub/b.{ext}", f"{base}/src/sub/deeper/c.{ext}"]
    others = [f"{base}/src/keep.cfg", f"{base}/src/sub/notes.txt"]
    return {
        "title": f"Collect the .{ext} files",
        "scenario": f"Files ending in .{ext} are scattered below {base}/src.",
        "requirements": (f"Move every .{ext} file below {base}/src into {base}/collected, which you create.",),
        "constraints": ("Leave all other files where they are.",),
        "learning": ("Find files by name", "Act on what find finds"),
        "skills": ("files.find", "files.manage"),
        "setup": {
            "dirs": [_dir(base), _dir(f"{base}/src"), _dir(f"{base}/src/sub"), _dir(f"{base}/src/sub/deeper")],
            "files": [_file(x, x + "\n") for x in wanted + others],
        },
        "reference": [
            f"mkdir {base}/collected",
            f"find {base}/src -name '*.{ext}' -type f -exec mv {{}} {base}/collected/ \\;",
        ],
        "wrong": (("only the top level", (f"mkdir {base}/collected", f"mv {base}/src/*.{ext} {base}/collected/"), ()),),
        "verify": (
            ("three files collected", f"test $(find {base}/collected -name '*.{ext}' | wc -l) = 3"),
            ("none left behind", f"test -z \"$(find {base}/src -name '*.{ext}')\""),
        ),
        "checks": (
            *(
                c.is_type(
                    f"{base}/collected/{x.rsplit('/', 1)[1]}",
                    "file",
                    area="find and -exec",
                    skills=("files.find", "files.manage"),
                )
                for x in wanted
            ),
            *(c.absent(x, area="Moving", skills=("files.manage",)) for x in wanted),
            *(c.is_type(x, "file", area="Selecting", skills=("files.find",), weight=0) for x in others),
        ),
        "hints": (
            "Let find locate them at any depth.",
            "man find: -name, -type, -exec.",
            "Quote the pattern.",
            "find DIR -name '*.X' -exec mv {} DEST/ \\;",
        ),
    }


def _top_words(*, base, rng, **_):
    users = rng.sample(PEOPLE, 4)
    counts = dict(zip(users, (9, 6, 4, 2), strict=True))
    lines = [f"login {u}" for u, n in counts.items() for _ in range(n)]
    rng.shuffle(lines)
    top = users[:3]
    return {
        "title": "Who logs in most",
        "scenario": f"{base}/auth.log has one 'login NAME' line per login.",
        "requirements": (
            f"Write the three most frequent names, most frequent first, one per line, to {base}/top.txt.",
        ),
        "constraints": ("Write names only, without counts.",),
        "learning": ("Count with sort and uniq", "Cut a field", "Take the first lines"),
        "skills": ("io.pipes", "text.process", "io.redirect"),
        "setup": {"dirs": [_dir(base)], "files": [_file(f"{base}/auth.log", "\n".join(lines) + "\n")]},
        "reference": [
            f"cut -d' ' -f2 {base}/auth.log | sort | uniq -c | sort -rn | head -3 | awk '{{print $2}}' > {base}/top.txt"
        ],
        "wrong": (("unsorted counting", (f"cut -d' ' -f2 {base}/auth.log | uniq | head -3 > {base}/top.txt",), ()),),
        "verify": (_has(f"{base}/top.txt", top),),
        "checks": (
            c.text_is(f"{base}/top.txt", top, area="Pipelines", skills=("io.pipes", "text.process", "io.redirect")),
        ),
        "hints": (
            "Work in stages and look at each.",
            "uniq counts only adjacent lines, so sort first.",
            "sort -rn orders by count; head takes three.",
            "cut | sort | uniq -c | sort -rn | head | awk",
        ),
    }


def _regex_pick(*, base, rng, **_):
    codes = [f"{a}{b}-{n:04d}" for a, b, n in zip("ABCDEFG", "QRSTUVW", rng.sample(range(1000, 9999), 7), strict=True)]
    bad = ["AB-12", "ab-1234", "ABC-1234", "AB_1234", "AB-12345", " AB-1234x"]
    mixed = codes + bad
    rng.shuffle(mixed)
    wanted = sorted(codes)
    return {
        "title": "Valid part numbers only",
        "scenario": f"{base}/parts.txt mixes valid part numbers with typing mistakes.",
        "requirements": (
            "A valid number is exactly two capital letters, a hyphen and four digits.",
            f"Write the valid lines, sorted, to {base}/valid.txt.",
        ),
        "constraints": ("Whole lines must match.",),
        "learning": ("Write anchors, classes and repetition", "Sort the result"),
        "skills": ("text.regex", "text.grep", "text.process"),
        "setup": {"dirs": [_dir(base)], "files": [_file(f"{base}/parts.txt", "\n".join(mixed) + "\n")]},
        "reference": [f"grep -E '^[A-Z]{{2}}-[0-9]{{4}}$' {base}/parts.txt | sort > {base}/valid.txt"],
        "wrong": (
            ("no anchors", (f"grep -E '[A-Z]{{2}}-[0-9]{{4}}' {base}/parts.txt | sort > {base}/valid.txt",), ()),
        ),
        "alternatives": (
            (
                "-x instead of anchors",
                (f"grep -Ex '[A-Z]{{2}}-[0-9]{{4}}' {base}/parts.txt | sort > {base}/valid.txt",),
            ),
        ),
        "verify": (_has(f"{base}/valid.txt", wanted),),
        "checks": (
            c.text_is(
                f"{base}/valid.txt",
                wanted,
                area="Regular expressions",
                skills=("text.regex", "text.grep", "text.process"),
            ),
        ),
        "hints": (
            "Describe a whole line, not a piece of it.",
            "man 7 regex: ^ $ [ ] { }.",
            "grep -E uses extended expressions.",
            "grep -E '^[A-Z]{2}-[0-9]{4}$' FILE | sort",
        ),
    }


def _relative_link(*, base, rng, **_):
    version = f"v{rng.randrange(2, 9)}"
    target = f"{base}/releases/{version}/app.sh"
    link = f"{base}/bin/app"
    rel = f"../releases/{version}/app.sh"
    return {
        "title": "A link that survives a move",
        "scenario": f"The program lives at {target}. Users run {link}.",
        "requirements": (f"Create {link} as a symbolic link to the program, using a relative path.",),
        "constraints": ("The link must still work if the whole project directory is moved.",),
        "learning": ("Relative paths from a link's directory",),
        "skills": ("links.create", "shell.paths", "links.inodes"),
        "setup": {
            "dirs": [_dir(base), _dir(f"{base}/releases"), _dir(f"{base}/releases/{version}"), _dir(f"{base}/bin")],
            "files": [_file(target, "#!/bin/sh\necho ok\n", "0755")],
        },
        "reference": [f"ln -s {rel} {link}"],
        "wrong": (("absolute path", (f"ln -s {target} {link}",), ("link:",)),),
        "verify": (("relative link", f'test "$(readlink {link})" = {rel} && test -e {link}'),),
        "checks": (
            c.symlink(
                link,
                (rel, f"./{rel}"),
                target,
                area="Relative links",
                skills=("links.create", "shell.paths", "links.inodes"),
            ),
        ),
        "hints": (
            "A relative link is read from the directory the link is in.",
            "From bin, go up one level first.",
            "ln -s TEXT NAME stores TEXT as it is.",
            f"ln -s ../releases/... {link}",
        ),
    }


def _selective_pack(*, base, rng, **_):
    wanted = ["a.conf", "b.conf", "c.conf"]
    others = ["a.log", "b.bak", "notes.md"]
    target = f"{base}/configs.tar.gz"
    return {
        "title": "Archive only the configuration",
        "scenario": f"{base}/etc holds configuration files and clutter.",
        "requirements": (
            f"Create {target}, gzip compressed, containing every .conf file in {base}/etc and nothing else.",
        ),
        "constraints": ("Do not move or delete anything.",),
        "learning": ("Select files by pattern", "Archive a selection"),
        "skills": ("archive.tar", "archive.compress", "files.find"),
        "setup": {
            "dirs": [_dir(base), _dir(f"{base}/etc")],
            "files": [_file(f"{base}/etc/{n}", n + "\n") for n in wanted + others],
        },
        "reference": [f"cd {base}/etc && find . -name '*.conf' | tar -czf {target} -T -"],
        "alternatives": (("a glob", (f"cd {base}/etc && tar -czf {target} *.conf",)),),
        "wrong": (("the whole directory", (f"tar -czf {target} -C {base} etc",), ()),),
        "verify": (
            (
                "only conf files",
                f"test $(tar -tzf {target} | grep -c '\\.conf$') = 3 && ! tar -tzf {target} | grep -q log",
            ),
        ),
        "checks": (
            c.archive_holds(
                target,
                wanted,
                "gzip",
                area="Selecting and archiving",
                skills=("archive.tar", "archive.compress", "files.find"),
            ),
        ),
        "hints": (
            "Choose the files first.",
            "A shell pattern or find can choose them.",
            "tar accepts a list of names with -T -.",
            "find . -name '*.conf' | tar -czf OUT -T -",
        ),
    }


def _recover_one(*, base, rng, project, **_):
    names = ["config.ini", "users.csv", "notes.txt"]
    wanted = rng.choice(names)
    content = f"{project} {wanted} original\n"
    archive = f"{base}/old.tar.gz"
    return {
        "title": f"Recover {wanted} from a backup",
        "scenario": f"{wanted} was deleted. An old backup, {archive}, still has it.",
        "requirements": (f"Restore only {wanted} to {base}/restore/{wanted}.",),
        "constraints": ("Do not extract the other files.",),
        "learning": ("List an archive", "Extract one member to a chosen place"),
        "skills": ("archive.tar", "archive.compress", "files.manage"),
        "setup": {
            "dirs": [_dir(base), _dir(f"{base}/restore")],
            "archives": [
                {
                    "path": archive,
                    "owner": "student",
                    "members": [{"name": f"data/{n}", "content": f"{project} {n} original\n"} for n in names],
                }
            ],
        },
        "reference": [f"tar -xzf {archive} -C {base}/restore --strip-components=2 ./data/{wanted}"],
        "verify": (("restored", f"grep -qx '{content.strip()}' {base}/restore/{wanted}"),),
        "checks": (
            c.text_is(
                f"{base}/restore/{wanted}",
                [content.strip()],
                area="Extracting one file",
                skills=("archive.tar", "archive.compress", "files.manage"),
            ),
            *(
                c.absent(f"{base}/restore/{n}", area="Only what was asked", skills=("archive.tar",), weight=0)
                for n in names
                if n != wanted
            ),
        ),
        "hints": (
            "List the archive first.",
            "tar -t lists, -x extracts.",
            "--strip-components removes leading folders.",
            "tar -xzf A -C DIR --strip-components=N MEMBER (as tar -t names it)",
        ),
    }


def _clean_report(*, base, rng, **_):
    names = rng.sample(PEOPLE, 5)
    rows = [f"  {n.title()} , {rng.randrange(10, 99)} " for n in names]
    rows += ["", "# generated by export", rows[1]]
    wanted = sorted({" ".join(r.split()).split(" , ")[0].lower() for r in rows if r.strip() and not r.startswith("#")})
    return {
        "title": "Tidy an exported list",
        "scenario": f"{base}/export.csv has stray spaces, a comment, a blank line and a repeated row.",
        "requirements": (f"Write the names, lower case, sorted, without repeats, one per line, to {base}/names.txt.",),
        "constraints": ("Do not edit export.csv.",),
        "learning": ("Chain filters", "Change case and remove repeats"),
        "skills": ("text.process", "io.pipes", "text.regex", "text.grep"),
        "setup": {"dirs": [_dir(base)], "files": [_file(f"{base}/export.csv", "\n".join(rows) + "\n")]},
        "reference": [
            f"grep -Ev '^[[:space:]]*(#|$)' {base}/export.csv | cut -d, -f1 | tr -d ' ' | tr 'A-Z' 'a-z' | sort -u > {base}/names.txt"  # noqa: E501
        ],
        "wrong": (
            ("repeats and comments left", (f"cut -d, -f1 {base}/export.csv | tr 'A-Z' 'a-z' > {base}/names.txt",), ()),
        ),
        "verify": (_has(f"{base}/names.txt", wanted),),
        "checks": (
            c.text_is(
                f"{base}/names.txt",
                wanted,
                area="Filtering text",
                skills=("text.process", "io.pipes", "text.regex", "text.grep"),
            ),
        ),
        "hints": (
            "Deal with one problem per stage.",
            "grep -v drops lines; tr changes characters.",
            "sort -u removes repeats.",
            "grep -Ev | cut | tr | tr | sort -u",
        ),
    }


def _big_files(*, base, rng, **_):
    big = [f"{base}/data/{n}.bin" for n in ("north", "south")]
    small = [f"{base}/data/{n}.bin" for n in ("east", "west", "centre")]
    sizes = {**dict.fromkeys(big, 3500), **dict.fromkeys(small, 120)}
    return {
        "title": "Find what takes the space",
        "scenario": f"{base}/data has five files. Some are much larger than the others.",
        "requirements": (
            f"Write the full path of every file in {base}/data larger than 2 kilobytes, sorted, to {base}/large.txt.",
        ),
        "constraints": ("Do not delete anything.",),
        "learning": ("Find by size", "Sort the list"),
        "skills": ("files.find", "io.pipes", "shell.syntax"),
        "setup": {"dirs": [_dir(base), _dir(f"{base}/data")], "files": [_file(p, "x" * sizes[p]) for p in big + small]},
        "reference": [f"find {base}/data -type f -size +2k | sort > {base}/large.txt"],
        "wrong": (("size units wrong", (f"find {base}/data -type f -size +2M | sort > {base}/large.txt",), ()),),
        "verify": (_has(f"{base}/large.txt", sorted(big)),),
        "checks": (
            c.text_is(
                f"{base}/large.txt",
                sorted(big),
                area="Finding by size",
                skills=("files.find", "io.pipes", "shell.syntax"),
            ),
        ),
        "hints": (
            "find can test sizes.",
            "man find: -size and its units.",
            "+2k means more than 2 KiB.",
            "find DIR -type f -size +2k | sort > FILE",
        ),
    }


def _broken_links(*, base, rng, **_):
    new = f"{base}/v2/app.conf"
    links = [f"{base}/etc/{n}" for n in ("primary", "backup")]
    return {
        "title": "Repair dangling links",
        "scenario": f"The application moved from {base}/v1 to {base}/v2, and the links in {base}/etc now point nowhere.",  # noqa: E501
        "requirements": (f"Make {' and '.join(links)} symbolic links to {new}.",),
        "constraints": ("They must be links, not copies.",),
        "learning": ("Find a dangling link", "Replace a link"),
        "skills": ("links.create", "shell.paths", "files.manage"),
        "setup": {
            "dirs": [_dir(base), _dir(f"{base}/v2"), _dir(f"{base}/etc")],
            "files": [_file(new, "port=8080\n"), _file(f"{base}/etc/readme.txt", "links to the app config\n")],
        },
        "reference": [f"ln -sfn {new} {links[0]}", f"ln -sfn {new} {links[1]}"],
        "wrong": (("one link only", (f"ln -sfn {new} {links[0]}",), ("link:backup",)),),
        "verify": tuple((f"{x} resolves", f'test "$(readlink -f {x})" = {new}') for x in links),
        "checks": tuple(
            c.symlink(
                x,
                (new, "../v2/app.conf"),
                new,
                area="Repairing links",
                skills=("links.create", "shell.paths", "files.manage"),
            )
            for x in links
        ),
        "hints": (
            "ls -l shows where a link points.",
            "A link is only a stored path.",
            "ln -sfn replaces a link.",
            "ln -sfn NEW LINK",
        ),
    }


def _find_page(*, base, rng, **_):
    command, page, section = rng.choice(
        (("fstab", "fstab", "5"), ("crontab", "crontab", "5"), ("passwd", "passwd", "5"), ("regex", "regex", "7"))
    )
    return {
        "title": "Find the right manual page",
        "scenario": f"A colleague asks which manual section describes the {command} format or concept.",
        "requirements": (
            f"Write the section number of the page about the {command} file format or overview into "
            f"{base}/section.txt.",
        ),
        "constraints": ("Use the documentation on the machine.",),
        "learning": ("Search the manual by keyword", "Read section numbers"),
        "skills": ("docs.man", "docs.share"),
        "setup": {"dirs": [_dir(base)]},
        "reference": [f"echo {section} > {base}/section.txt"],
        "wrong": (("the command's section", (f"echo 1 > {base}/section.txt",), ()),),
        "verify": (_has(f"{base}/section.txt", [section]),),
        "checks": (c.text_is(f"{base}/section.txt", [section], area="Manual sections", skills=("docs.man",)),),
        "hints": (
            "man has numbered sections.",
            "man -k WORD or apropos lists pages.",
            "Section 5 is file formats.",
            f"man -k {page}",
        ),
    }


def _option_lookup(*, base, rng, **_):
    command, what, option = rng.choice(
        (
            ("ls", "sort the listing by file size, largest first", "-S"),
            ("tar", "compress the archive with xz", "-J"),
            ("grep", "print only the names of files that contain a match", "-l"),
            ("df", "show the file system type of each mount", "-T"),
        )
    )
    return {
        "title": f"Find an option of {command}",
        "scenario": f"You need {command} to {what}, and you do not remember the option.",
        "requirements": (f"Write the single short option of {command} that does this into {base}/option.txt.",),
        "constraints": ("Use the documentation on the machine.",),
        "learning": ("Read a manual page", "Search inside a page with /"),
        "skills": ("docs.man",),
        "setup": {"dirs": [_dir(base)]},
        "reference": [f"echo '{option}' > {base}/option.txt"],
        "wrong": (("a guess", (f"echo -- '--help' > {base}/option.txt",), ()),),
        "verify": (_has(f"{base}/option.txt", [option]),),
        "checks": (c.text_is(f"{base}/option.txt", [option], area="Reading manual pages", skills=("docs.man",)),),
        "hints": (
            "The answer is in the manual page.",
            f"man {command}",
            "Inside man, /word searches.",
            f"man {command}, then search for a word from the task.",
        ),
    }


def _keyword_search(*, base, rng, **_):
    question, command = rng.choice(
        (
            ("renames a logical volume", "lvrename"),
            ("reports a file system's disk space usage", "df"),
            ("changes a user's password", "passwd"),
            ("shows who is currently logged on", "who"),
        )
    )
    return {
        "title": "Find a command you have not met",
        "scenario": f"You know the job, not the name: you need the command that {question}.",
        "requirements": (f"Write the name of that command into {base}/command.txt.",),
        "constraints": ("Search the manual by keyword.",),
        "learning": ("Search the manual database with apropos",),
        "skills": ("docs.man",),
        "setup": {"dirs": [_dir(base)]},
        "reference": [f"echo {command} > {base}/command.txt"],
        "wrong": (("the word instead of the command", (f"echo manual > {base}/command.txt",), ()),),
        "verify": (_has(f"{base}/command.txt", [command]),),
        "checks": (c.text_is(f"{base}/command.txt", [command], area="Searching the manual", skills=("docs.man",)),),
        "hints": (
            "man can search the page descriptions.",
            "Try man -k with a word from the job.",
            "apropos is the same.",
            "man -k WORD | less",
        ),
    }


def _same_inode(*, base, rng, **_):
    first, second = f"{base}/store/report.dat", f"{base}/archive/2019.dat"
    return {
        "title": "Find the other name",
        "scenario": f"{first} has a second hard link somewhere under {base}.",
        "requirements": (f"Write the full path of the other name of {first} into {base}/other.txt.",),
        "constraints": ("Do not delete or copy anything.",),
        "learning": ("Inode numbers", "find -samefile"),
        "skills": ("links.inodes", "files.find", "io.redirect"),
        "setup": {
            "dirs": [_dir(base), _dir(f"{base}/store"), _dir(f"{base}/archive")],
            "files": [_file(first, "data\n")],
            "hardlinks": [{"source": first, "name": second}],
        },
        "reference": [f"find {base} -samefile {first} ! -path {first} > {base}/other.txt"],
        "wrong": (("the original name", (f"echo {first} > {base}/other.txt",), ()),),
        "verify": (_has(f"{base}/other.txt", [second]),),
        "checks": (
            c.text_is(
                f"{base}/other.txt",
                [second],
                area="Hard links and inodes",
                skills=("links.inodes", "files.find", "io.redirect"),
            ),
        ),
        "hints": (
            "Both names share one number.",
            "ls -i shows inode numbers.",
            "find can search by -samefile or -inum.",
            "find DIR -samefile FILE",
        ),
    }


_BUILD = {
    "project-tree": _project_tree,
    "capture-output": _capture_output,
    "pick-lines": _pick_lines,
    "pack": _pack,
    "link-pair": _link_pair,
    "find-collect": _find_collect,
    "top-words": _top_words,
    "regex-pick": _regex_pick,
    "relative-link": _relative_link,
    "selective-pack": _selective_pack,
    "recover-one": _recover_one,
    "clean-report": _clean_report,
    "big-files": _big_files,
    "broken-links": _broken_links,
    "find-page": _find_page,
    "option-lookup": _option_lookup,
    "keyword-search": _keyword_search,
    "same-inode": _same_inode,
}
