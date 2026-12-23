"""Check declared, nested SOLIDWORKS file sets without parsing or opening CAD."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import PureWindowsPath
import re

from .files import MAX_BYTES, _stream
from .validation import fields, local, require

MAX_FILES = 1024
MAX_OCCURRENCES = 100000
INDEX_LIMIT = 4 << 20
CAD = (".sldasm", ".sldprt", ".slddrw")


def _valid_name(name):
    return (type(name) is str and 0 < len(name) <= 180 and name == name.strip()
            and not name.endswith(".") and not PureWindowsPath(name).is_reserved()
            and not re.search(r'[\x00-\x1f<>:"/\\|?*\ud800-\udfff]', name))


def _graph(graph):
    fields(graph, "schema", "roots", "assemblies", "drawings")
    roots, definitions, drawings = (graph[k] for k in ("roots", "assemblies", "drawings"))
    require(type(graph["schema"]) is int and graph["schema"] == 1, "expected graph schema 1")
    require(type(roots) is list and 1 <= len(roots) <= MAX_FILES and
            type(definitions) is dict and type(drawings) is dict, "expected roots, assemblies and drawings")
    files, basenames, visited = set(), {}, set()
    edges, order = {}, []

    def name(path, extensions):
        require(type(path) is str and len(path) <= 512 and path.lower().endswith(extensions)
                and all(_valid_name(p) for p in path.split("/")), "unsafe or invalid CAD path")
        key = path.rsplit("/", 1)[-1].casefold()
        require(basenames.setdefault(key, path) == path, f"ambiguous CAD filename: {path}")
        files.add(path)
        require(len(files) <= MAX_FILES, "too many CAD files")
        return path

    for root in roots:
        name(root, CAD[0])
    require(len(roots) == len(set(roots)), "duplicate entry assembly")
    for path, instances in definitions.items():
        name(path, CAD[0])
        require(type(instances) is dict and 1 <= len(instances) <= 4096, "expected named instances")
        labels = set()
        for label, model in instances.items():
            require(_valid_name(label) and label.casefold() not in labels, "invalid or duplicate instance")
            labels.add(label.casefold())
            name(model, CAD[:2])
            require(model not in roots, "root cannot also be a child")
        edges[path] = Counter(instances.values())

    def visit(path, active):
        require(path not in active, f"assembly cycle at {path}")
        require(len(active) <= 32, "assembly nesting exceeds 32")
        if path in visited:
            return
        if path.lower().endswith(CAD[0]):
            require(path in edges, f"no component list for {path}")
            for child in edges[path]:
                visit(child, active | {path})
        visited.add(path)
        order.append(path)

    for root in roots:
        visit(root, set())
    require(visited == files, "unreachable assembly or component")
    for path, refs in drawings.items():
        name(path, CAD[2])
        require(type(refs) is list and refs and all(type(r) is str and r in visited for r in refs)
                and len(set(refs)) == len(refs), f"expected distinct in-package drawing references for {path}")

    # Propagate multiplicities through shared definitions only once per edge.
    counts, depth = Counter(roots), Counter()
    for path in reversed(order):
        require(depth[path] <= 32, "assembly nesting exceeds 32")
        for child, n in edges.get(path, {}).items():
            counts[child] += n * counts[path]
            depth[child] = max(depth[child], depth[path]+1)
            require(counts[child] <= MAX_OCCURRENCES, "too many expanded occurrences")
    require(sum(counts.values()) <= MAX_OCCURRENCES, "too many expanded occurrences")
    return sorted(files), dict(
        roots=roots, drawing_count=len(drawings), depth=max(depth.values(), default=0),
        assemblies={p: counts[p] for p in sorted(edges)},
        parts={p: counts[p] for p in sorted(visited-edges.keys())})


def _scan(folder, paths):
    base = local(folder)
    require(base.is_dir(), "missing CAD folder")
    found, pending, scanned = set(), [base], 0
    while pending:
        directory = pending.pop()
        for entry in directory.iterdir():
            scanned += 1
            require(scanned <= 10000, "too many directory entries")
            path = local(entry)
            require(path.is_relative_to(base), "entry outside package")
            if path.is_dir():
                pending.append(path)
            elif entry.name.lower().endswith(CAD):
                require(path.is_file(), "expected a regular CAD file")
                found.add(entry.relative_to(base).as_posix())
    problems = [dict(path=p, issue="unexpected") for p in sorted(found-set(paths))]
    hashes, total = {}, 0
    for path in paths:
        if path not in found:
            problems.append(dict(path=path, issue="missing"))
            continue
        file = local(base/path)
        require(file.is_relative_to(base) and file.is_file(), "file changed during scan")
        digest, size = _stream(file, MAX_BYTES-total)
        hashes[path] = dict(sha256=digest, bytes=size)
        total += size
    return hashes, total, problems


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def package_index(graph, folder, out):
    """Write a relocatable, exclusive-create index after checking the declared CAD set."""
    from . import _result
    paths, summary = _graph(graph)
    target = local(out)
    require(target.suffix.lower() == ".json", "expected a new JSON index")
    hashes, total, issues = _scan(folder, paths)
    if issues:
        return _result("package-index", "FAIL", issues=issues)
    data = dict(graph=graph, files=hashes)
    data["index_sha256"] = sha256(_encode(data)).hexdigest()
    payload = _encode(data) + b"\n"
    require(len(payload) <= INDEX_LIMIT, "index too large")
    with target.open("xb") as output:
        output.write(payload)
    return _result("package-index", summary=summary, file_count=len(paths), bytes=total,
                   index_sha256=data["index_sha256"], artifact=str(target))


def package_check(index, folder):
    """Verify a trusted index after delivery. CAD reference resolution still needs the host."""
    from . import _result
    fields(index, "graph", "files", "index_sha256")
    paths, summary = _graph(index["graph"])
    expected = index["files"]
    require(type(expected) is dict and set(expected) == set(paths), "index file list differs from graph")
    for item in expected.values():
        fields(item, "sha256", "bytes")
        require(type(item["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", item["sha256"])
                and type(item["bytes"]) is int and 0 < item["bytes"] <= MAX_BYTES, "invalid file metadata")
    digest = sha256(_encode(dict(graph=index["graph"], files=expected))).hexdigest()
    require(digest == index["index_sha256"], "index checksum mismatch")
    hashes, total, issues = _scan(folder, paths)
    issues.extend(dict(path=p, issue="changed") for p in hashes if hashes[p] != expected[p])
    return _result("package-check", "FAIL" if issues else "OK", issues=issues, summary=summary,
                   file_count=len(hashes), bytes=total, index_sha256=digest)
