"""Local source index. Pin scoped transcriptions separately from raw file bytes."""
import hashlib
from pathlib import Path, PureWindowsPath
import re

from ..api import digest
from ..catalog.spec import day, identifier, text
from ..solid.spec import require
from .spec import keys


META = ("basis", "maker", "title", "version", "page", "conditions", "origin", "accessed",
        "valid_from", "valid_until", "scope")
DOCUMENT = ("filename", "sha256", "excerpt", "review_sha256")
AUXILIARY = ("extract", "extract_sha256")


def claims(spec, commercial=False):
    """Hash only claims belonging to this index. Prices never enter technical pins."""
    by_source = {}

    def add(key, entry):
        if key is not None:
            by_source.setdefault(identifier(key), []).append(entry)

    if commercial:
        for q in spec["prices"].get("quotes", []):
            add(q.get("source"), dict(quote=q))
    else:
        targets = {k: spec[k] for k in ("scope", "lines", "trains", "links", "builds")}
        add(spec.get("source"), dict(duty=targets))
        assembly = digest(dict(targets=targets, candidates=spec["candidates"]))
        for name, gate in sorted(spec["gates"].items()):
            if gate:
                add(gate.get("source"), dict(name=name, gate=gate, assembly_sha256=assembly))
        for card in spec["candidates"]:
            add(card.get("source"), dict(candidate=card))
            for name, entry in sorted(card["ratings"].items()):
                if entry and entry.get("source") != card.get("source"):
                    add(entry.get("source"), dict(id=card["id"], maker=card.get("maker"),
                        model=card.get("model"), name=name, rating=entry))
    return by_source


def review_pins(spec, *, commercial=False):
    """Compute pins for a human reviewer to retain after checking sources and claims."""
    if commercial and (spec["mode"] == "course" or not spec.get("prices")):
        return {}
    owner = spec["prices"] if commercial else spec
    references = claims(spec, commercial)
    return {key: digest(dict(scope=spec["scope"], index=key,
                             source={k: v for k, v in row.items() if k != "review_sha256"},
                             claims=references.get(key, [])))
            for key, row in owner.get("sources", {}).items()}


def _filename(name):
    text(name, "local filename")
    win = PureWindowsPath(name)
    require(len(name) <= 200 and name == win.name and not win.is_reserved() and
            name == name.strip() and not name.endswith(".") and not any(c in name for c in ':<>|?*"'),
            "expected a single local filename")
    return name


def _validate(records):
    require(type(records) is dict and len(records) <= 512, "expected a source index")
    names = set()
    for key, row in records.items():
        key = identifier(key).casefold()
        require(key not in names, "duplicate source ID")
        names.add(key)
        keys(row, "source record", (), META+DOCUMENT+AUXILIARY)
        for name, value in row.items():
            if value is None:
                continue
            if name in ("valid_from", "valid_until", "accessed"):
                day(value)
            elif name in ("filename", "extract"):
                _filename(value)
            elif name.endswith("sha256"):
                require(type(value) is str and re.fullmatch("[0-9a-f]{64}", value),
                        "expected lowercase SHA-256")
            elif name == "basis":
                require(value in ("documented", "assumed"), "unknown source basis")
            else:
                text(value, name)
        if row.get("valid_from") and row.get("valid_until"):
            require(row["valid_from"] <= row["valid_until"], "reversed source validity")


class Package:
    """Bounded regular-file reads only. No web retrieval or recursive traversal."""

    def __init__(self, directory):
        self.root = Path(directory).resolve() if directory is not None else None
        self.cache = {}
        self.remaining = 128*1024*1024

    def read(self, name):
        if name in self.cache:
            return self.cache[name]
        if self.root is None:
            return None
        path = self.root / _filename(name)
        try:
            if path.is_symlink() or not path.is_file() or path.resolve().parent != self.root:
                return None
            size = path.stat().st_size
            if not 0 < size <= self.remaining:
                return None
            with path.open("rb") as stream:
                raw = stream.read(size+1)
            if len(raw) != size:
                return None
        except (OSError, RuntimeError):
            return None
        self.remaining -= size
        self.cache[name] = raw, hashlib.sha256(raw).hexdigest()
        return self.cache[name]


def _document(row, package, result):
    errors = result["missing"]
    errors.extend(k for k in DOCUMENT if not row.get(k))
    if row.get("review_sha256") and row["review_sha256"] != result["computed_review_sha256"]:
        errors.append("review_mismatch")
    if not row.get("filename"):
        return
    source = package.read(row["filename"])
    if source is None:
        errors.append("file_unavailable")
        return
    data, actual = source
    result["actual_sha256"] = actual
    if actual != row.get("sha256"):
        errors.append("file_mismatch")
    if row.get("extract") or row.get("extract_sha256"):
        extracted = package.read(row["extract"]) if row.get("extract") else None
        if extracted is None or extracted[1] != row.get("extract_sha256"):
            errors.append("extract_unverified")
            return
        data = extracted[0]
        result["actual_extract_sha256"] = extracted[1]
    try:
        content = data.decode("utf-8-sig")
    except UnicodeError:
        errors.append("utf8_extract_required")
        return
    if row.get("excerpt") and row["excerpt"] not in content:
        errors.append("excerpt_mismatch")


class Index:
    def __init__(self, spec, package, *, commercial=False):
        owner = spec["prices"] if commercial else spec
        self.audit = {}
        self.prefix = "prices.sources." if commercial else "sources."
        records = owner.get("sources", {})
        _validate(records)
        pins = review_pins(spec, commercial=commercial)
        now = spec["as_of"]
        for key, row in records.items():
            missing = [k for k in META if not row.get(k)]
            if row.get("accessed", now) and row.get("accessed", now) > now:
                missing.append("accessed_in_future")
            if (row.get("valid_from") or now) > now or (row.get("valid_until") or now) < now:
                missing.append("outside_validity")
            if row.get("scope") != spec["scope"]:
                missing.append("scope_mismatch")
            result = dict(source=dict(row), missing=missing, computed_review_sha256=pins[key])
            if row.get("basis") == "documented":
                _document(row, package, result)
            result["status"] = "UNVERIFIED" if missing or row.get("basis") != "documented" else "PASS"
            self.audit[key] = result

    def cite(self, key, maker=None):
        path = self.prefix + str(key)
        row = self.audit.get(key)
        if row is None:
            return [path+".missing"], []
        issues = [path+"."+item for item in row["missing"]]
        if maker is not None and row["source"].get("maker") != maker:
            issues.append(path+".maker_mismatch")
        assumptions = [path] if row["source"].get("basis") == "assumed" else []
        return issues, assumptions

