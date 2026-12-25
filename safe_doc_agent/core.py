"""Repository mapping, guarded access, deterministic evidence, and AST checks."""
from __future__ import annotations
import ast
import hashlib
import io
import os
import re
import stat
import tokenize
from dataclasses import asdict, dataclass
from pathlib import Path

SKIP_DIRS = {".git", ".hg", ".svn", ".venv", "venv", "env", "__pycache__",
             "node_modules", "build", "dist", ".tox", ".pytest_cache", ".mypy_cache"}
MAX_FILE = 512_000
MAX_FILES = 2000
METADATA = {"README.md", "requirements.txt", "pyproject.toml", "setup.py", "setup.cfg"}

class SafetyError(RuntimeError):
    """An unsafe, unsupported, or stale operation."""

def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

class Guard:
    """Restrict all repository operations to regular, non-linked files."""
    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve(strict=True)
        if not self.root.is_dir():
            raise SafetyError("Repository must be a directory.")

    def path(self, rel: str, *, missing: bool = False) -> Path:
        # Reject Windows separators too, regardless of host platform.
        if not isinstance(rel, str) or not rel or "\\" in rel or ":" in rel:
            raise SafetyError(f"Invalid relative path: {rel!r}")
        parts = rel.split("/")
        if any(p in {"", ".", ".."} for p in parts):
            raise SafetyError(f"Invalid relative path: {rel!r}")
        p = self.root
        for i, part in enumerate(parts):
            p = p / part
            try:
                mode = p.lstat()
            except FileNotFoundError:
                if missing and i == len(parts) - 1:
                    return p
                raise SafetyError(f"Missing path: {rel}")
            if stat.S_ISLNK(mode.st_mode):
                raise SafetyError(f"Symbolic link rejected: {rel}")
            if i < len(parts) - 1 and not stat.S_ISDIR(mode.st_mode):
                raise SafetyError(f"Non-directory component: {rel}")
            if i == len(parts) - 1 and (not stat.S_ISREG(mode.st_mode) or mode.st_nlink != 1):
                raise SafetyError(f"Non-regular or hard-linked file rejected: {rel}")
        return p

    def read(self, rel: str) -> bytes:
        path = self.path(rel)
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise SafetyError(f"Unsafe read: {rel}")
            if info.st_size > MAX_FILE:
                raise SafetyError(f"File exceeds {MAX_FILE} bytes: {rel}")
            data = f.read(MAX_FILE + 1)
            if len(data) > MAX_FILE:
                raise SafetyError(f"File too large: {rel}")
            return data

def text_of(data: bytes, rel: str) -> str:
    # Preserve bytes/newlines exactly for UTF-8 files; skip other encodings.
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SafetyError(f"Non-UTF-8 file is unsupported: {rel}") from exc

def params(n: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    a = n.args
    return ([x.arg for x in a.posonlyargs + a.args]
            + ([a.vararg.arg] if a.vararg else [])
            + [x.arg for x in a.kwonlyargs]
            + ([a.kwarg.arg] if a.kwarg else []))

class OwnBody(ast.NodeVisitor):
    """Collect evidence without attributing inner function/class bodies to parents."""
    def __init__(self):
        self.returns = []
        self.yields = []
        self.raises = []
    def visit_FunctionDef(self, node): pass
    visit_AsyncFunctionDef = visit_FunctionDef
    def visit_ClassDef(self, node): pass
    def visit_Lambda(self, node): pass
    def visit_Return(self, node):
        self.returns.append(node)
        self.generic_visit(node)
    def visit_Yield(self, node):
        self.yields.append(node)
        self.generic_visit(node)
    visit_YieldFrom = visit_Yield
    def visit_Raise(self, node):
        if node.exc:
            exc = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
            if isinstance(exc, ast.Name):
                self.raises.append(exc.id)
        self.generic_visit(node)

def first_statement_line(n):
    first = n.body[0]
    decorators = getattr(first, "decorator_list", [])
    return min([first.lineno] + [x.lineno for x in decorators])

@dataclass
class Function:
    id: str
    path: str
    name: str
    line: int
    parameters: list[str]
    return_kind: str
    summaries: list[str]
    raises: list[str]
    documented: bool
    supported: bool
    async_function: bool

def evidence(n, path, qualname):
    collector = OwnBody()
    for stmt in n.body:
        collector.visit(stmt)
    if collector.yields:
        kind = "yield"
    elif any(r.value is not None and not (isinstance(r.value, ast.Constant) and r.value.value is None)
             for r in collector.returns):
        kind = "value"
    else:
        kind = "none"
    name = qualname
    summaries = [f"Execute {name}." if not isinstance(n, ast.AsyncFunctionDef)
                 else f"Asynchronously execute {name}."]
    # Carefully bounded evidence; do not infer intent from arbitrary identifiers.
    statements = n.body[1:] if ast.get_docstring(n) is not None else n.body
    if len(statements) == 1 and isinstance(statements[0], ast.Return):
        r = statements[0].value
        if isinstance(r, ast.Name) and r.id in params(n):
            summaries.insert(0, f"Return the {r.id} argument.")
        elif isinstance(r, ast.Constant):
            summaries.insert(0, f"Return a constant value.")
        elif isinstance(r, ast.BinOp):
            op = {ast.Add: "addition", ast.Sub: "subtraction", ast.Mult: "multiplication",
                  ast.Div: "division", ast.FloorDiv: "floor division", ast.Mod: "modulo",
                  ast.Pow: "exponentiation"}.get(type(r.op))
            if op:
                summaries.insert(0, f"Return the result of {op}.")
        elif isinstance(r, ast.Call):
            summaries.insert(0, "Return the result of a function or method call.")
    if kind == "yield":
        summaries.insert(0, "Yield values from this generator.")
    if len(statements) == 1 and isinstance(statements[0], ast.Pass):
        summaries.insert(0, "Perform no operation.")
    return Function(f"{path}:{n.lineno}:{name}", path, name, n.lineno, params(n), kind,
                    summaries, sorted(set(collector.raises)), ast.get_docstring(n) is not None,
                    first_statement_line(n) > n.lineno, isinstance(n, ast.AsyncFunctionDef))

def parse_functions(source: str, path: str):
    tree = ast.parse(source, filename=path)
    found = []
    def walk(node, prefix=""):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + child.name
                found.append((evidence(child, path, name), child))
                walk(child, name + ".")
            elif isinstance(child, ast.ClassDef):
                walk(child, prefix + child.name + ".")
            else:
                walk(child, prefix)
    walk(tree)
    source_lines = source.splitlines()
    for f, n in found:
        first = n.body[0]
        decorators = getattr(first, "decorator_list", [])
        # AST columns are UTF-8 byte offsets. The earliest body token must begin
        # on its own indented line, not follow a colon on the same line.
        target = min(decorators, key=lambda d: d.lineno) if decorators else first
        col = target.col_offset - (1 if decorators else 0)
        prefix = source_lines[target.lineno - 1].encode("utf-8")[:col]
        f.supported = f.supported and bool(prefix) and not prefix.strip()
    return tree, sorted(found, key=lambda x: (x[0].line, x[0].id))

def scan(root: str | Path):
    guard = Guard(root)
    sources, hashes, functions, warnings = {}, {}, [], []
    count = 0
    for directory, dirs, files in os.walk(guard.root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")
                         and not (Path(directory) / d).is_symlink())
        for filename in sorted(files):
            rel = (Path(directory) / filename).relative_to(guard.root).as_posix()
            if not (filename.endswith(".py") or (directory == str(guard.root) and filename in METADATA)):
                continue
            count += 1
            if count > MAX_FILES:
                raise SafetyError(f"Repository exceeds {MAX_FILES} candidate files.")
            try:
                data = guard.read(rel)
                hashes[rel] = digest(data)
                source = text_of(data, rel)
                sources[rel] = source
                if filename.endswith(".py"):
                    _, entries = parse_functions(source, rel)
                    functions.extend(f for f, _ in entries)
            except (SafetyError, OSError, SyntaxError, ValueError) as exc:
                warnings.append(f"{rel}: {exc}")
    return guard, sources, hashes, sorted(functions, key=lambda f: f.id), warnings

def coverage(functions):
    documented = sum(f.documented for f in functions)
    total = len(functions)
    return {"documented": documented, "total": total,
            "percent": round(documented * 100 / total, 2) if total else 100.0}

def function_candidate(f: Function):
    return {"summary": f.summaries[0], "parameters": f.parameters,
            "return_kind": f.return_kind, "raises": f.raises}

def verify_function(f: Function, candidate):
    if not isinstance(candidate, dict):
        return ["Candidate must be a JSON object."]
    if set(candidate) != {"summary", "parameters", "return_kind", "raises"}:
        return ["Unexpected or missing fields."]
    errors = []
    if candidate["summary"] not in f.summaries:
        errors.append("Summary is not a supported code-derived claim.")
    if candidate["parameters"] != f.parameters:
        errors.append("Parameter names/order do not match the AST signature.")
    if candidate["return_kind"] != f.return_kind:
        errors.append("Return/yield claim disagrees with the function body.")
    if candidate["raises"] != f.raises:
        errors.append("Explicit raise names do not match code evidence.")
    return errors

def render_doc(candidate):
    lines = [candidate["summary"]]
    if candidate["parameters"]:
        lines += ["", "Args:"] + [f"    {p}: Argument supplied to this function." for p in candidate["parameters"]]
    kind = candidate["return_kind"]
    if kind == "yield":
        lines += ["", "Yields:", "    Values produced by the generator."]
    elif kind == "value":
        lines += ["", "Returns:", "    A value on at least one explicit return path."]
    elif kind == "none":
        lines += ["", "Returns:", "    No explicit non-None return value."]
    if candidate["raises"]:
        lines += ["", "Raises:"] + [f"    {x}: Explicitly raised in the function body." for x in candidate["raises"]]
    return "\n".join(lines)

def add_docs(source, path, candidates):
    old_tree, entries = parse_functions(source, path)
    lines = source.splitlines(keepends=True)
    modifications = []
    for f, n in entries:
        if f.id not in candidates:
            continue
        if f.documented or not f.supported:
            raise SafetyError(f"Cannot safely insert documentation: {f.id}")
        candidate = candidates[f.id]
        errors = verify_function(f, candidate)
        if errors:
            raise SafetyError(f"{f.id}: {'; '.join(errors)}")
        index = first_statement_line(n) - 1
        raw = lines[index]
        indent = re.match(r"[ \t]*", raw).group()
        if not indent:
            raise SafetyError(f"Unsupported indentation: {f.id}")
        newline = "\r\n" if raw.endswith("\r\n") else "\n"
        doc = render_doc(candidate).replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
        chunks = doc.split("\n")
        literal = indent + '"""' + chunks[0] + newline
        literal += "".join((indent + chunk if chunk else "") + newline for chunk in chunks[1:])
        literal += indent + '"""' + newline
        modifications.append((index, literal))
    if len(modifications) != len(candidates):
        raise SafetyError("Plan contains an unknown function identifier.")
    for index, literal in sorted(modifications, reverse=True):
        lines.insert(index, literal)
    result = "".join(lines)
    new_tree, new_entries = parse_functions(result, path)
    # Compare original executable AST with new AST after removing changed docstrings.
    old_nodes = [(f, n) for f, n in entries]
    if len(old_nodes) != len(new_entries):
        raise SafetyError("Function inventory changed.")
    for (old, old_n), (new, new_n) in zip(old_nodes, new_entries):
        if old.name != new.name:
            raise SafetyError("Function identity changed.")
        if old.id in candidates:
            if ast.get_docstring(new_n) != render_doc(candidates[old.id]):
                raise SafetyError("Inserted docstring does not match verified documentation.")
            new_n.body.pop(0)
    if ast.dump(old_tree, include_attributes=False) != ast.dump(new_tree, include_attributes=False):
        raise SafetyError("Executable AST changed.")
    # Optional concrete syntax check (no import/execution of target repository).
    try:
        import libcst
    except ImportError:
        pass
    else:
        if libcst.parse_module(result).code != result:
            raise SafetyError("LibCST round-trip mismatch.")
    return result

def readme_candidate(sources, functions):
    modules = []
    for path, source in sorted(sources.items()):
        if path.endswith(".py"):
            try:
                ast.parse(source)
            except (SyntaxError, ValueError):
                continue
            modules.append(path)
    setup = []
    if "requirements.txt" in sources:
        setup.append("python -m pip install -r requirements.txt")
    if "pyproject.toml" in sources:
        try:
            import tomllib
            config = tomllib.loads(sources["pyproject.toml"])
            if isinstance(config.get("project"), dict) and config["project"].get("name") and config.get("build-system"):
                setup.append("python -m pip install .")
        except (ValueError, TypeError):
            pass
    return {"modules": modules, "setup_commands": setup,
            "function_count": len(functions)}

def verify_readme(expected, candidate):
    if not isinstance(candidate, dict) or candidate != expected:
        return ["README module inventory, setup commands, or function count disagree with repository evidence."]
    return []

START = "<!-- SAFE_DOC_AGENT:BEGIN -->"
END = "<!-- SAFE_DOC_AGENT:END -->"
def render_readme(original, candidate, repo_name):
    # Escape potentially Markdown-active filename text rather than issuing commands.
    def label(s):
        return "".join(c if c.isalnum() or c in "._/- " else f"&#{ord(c)};" for c in s)
    lines = [START, "## Repository overview (generated from source)", "",
             f"Static analysis identified {candidate['function_count']} Python functions/methods.",
             "", "### Python modules", ""]
    lines += [f"- {label(x)}" for x in candidate["modules"]] or ["No parseable Python modules found."]
    lines += ["", "### Setup", ""]
    if candidate["setup_commands"]:
        lines += ["Run from the repository root:", "", "```sh",
                  *candidate["setup_commands"], "```"]
    else:
        lines += ["No supported dependency installation command was confirmed from repository metadata."]
    lines += ["", "This section reports static evidence; runtime behavior was not inferred.", END]
    block = "\n".join(lines)
    original = original or ""
    if START in original or END in original:
        if original.count(START) != 1 or original.count(END) != 1 or original.index(START) > original.index(END):
            raise SafetyError("Malformed generated README markers; review manually.")
        return original[:original.index(START)] + block + original[original.index(END) + len(END):]
    if not original:
        return f"# {label(repo_name)}\n\n{block}\n"
    separator = "\n" if original.endswith("\n") else "\n\n"
    return original + separator + block + "\n"

def function_map(functions):
    return [asdict(f) for f in functions]
