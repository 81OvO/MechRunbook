"""Build a local inspect request. No CAD, IPC or approval side effects."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assembly", type=Path)
    parser.add_argument("future_copy", type=Path)
    parser.add_argument("new_request", type=Path)
    parser.add_argument("parts", nargs="+", help="Sibling part filenames, including any proposed replacements")
    args = parser.parse_args()
    source, dest = args.assembly, args.future_copy
    if (not source.is_absolute() or not dest.is_absolute() or source.suffix.lower() != ".sldasm"
            or not source.is_file() or not dest.parent.is_dir() or dest.exists()
            or source.parent.resolve() in dest.resolve().parents or args.new_request.suffix.lower() != ".json"):
        parser.error("Expected absolute existing assembly and separate fresh destination with existing parent")
    names = [source.name, *args.parts]
    if (len({Path(n).stem.casefold() for n in names}) != len(names) or len(names) > 257
            or any(Path(n).name != n or ":" in n or Path(n).suffix.lower() != ".sldprt" for n in args.parts)):
        parser.error("Expected unique sibling part filenames")
    files = {}
    for name in names:
        path = source.parent / name
        if (not path.is_file() or path.is_symlink() or path.resolve() != path.absolute()):
            parser.error("Expected regular local files")
        with path.open("rb") as stream:
            files[name] = file_digest(stream, "sha256").hexdigest()
    request = {"op": "inspect", "body": {"source": str(source), "files": files, "out": str(dest)}}
    with args.new_request.open("x", encoding="utf-8") as stream:
        json.dump(request, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
