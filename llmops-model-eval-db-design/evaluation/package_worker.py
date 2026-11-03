"""Đóng gói source worker theo allowlist, không copy .env/venv/cache/artifacts."""
import argparse
from pathlib import Path
import zipfile


def package(source, output):
    source, output = Path(source).resolve(), Path(output)
    if output.exists():
        raise ValueError("Archive đã tồn tại")
    files = []
    for domain in ("rag_prototype", "evaluation"):
        files += list((source / domain).glob("*.py"))
        files += list((source / domain / "tests").glob("*.py"))
    files += list((source / "evaluation/config").glob("*.json"))
    files += list((source / "rag_prototype/fixtures").glob("*.json"))
    files += [source/name for name in ("rag_prototype/Dockerfile", "rag_prototype/requirements.cpu.lock",
              "rag_prototype/compose.ci.yaml", "rag_prototype/compose.runtime.yaml", ".dockerignore") if (source/name).is_file()]
    if not files:
        raise ValueError("Không có source worker")
    output.parent.mkdir(parents=True, exist_ok=True)
    names = []
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            if path.is_symlink() or not path.resolve().is_relative_to(source):
                raise ValueError("Source symlink/ngoài domain không được đóng gói")
            name = path.relative_to(source).as_posix()
            archive.write(path, name)
            names.append(name)
    return names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        names = package(Path(__file__).resolve().parents[1], args.output)
        print(f"Packaged {len(names)} source/config files; private env/venv/data excluded.")
        return 0
    except (OSError, ValueError) as error:
        print(type(error).__name__)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
