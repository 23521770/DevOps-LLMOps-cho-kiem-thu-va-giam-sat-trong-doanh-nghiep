"""Chặn nạp nhầm source API khi worker chạy cạnh một checkout khác."""
from pathlib import Path
from .io import digest


def source_identity(runtime_file, evaluation_file=__file__):
    root = Path(evaluation_file).resolve().parent.parent
    runtime_root = Path(runtime_file).resolve().parent.parent
    if runtime_root != root:
        raise ValueError("Worker nạp nhầm rag_prototype; cd vào root worker trước khi chạy")
    files = sorted((root / "rag_prototype").glob("*.py")) + sorted((root / "evaluation").glob("*.py"))
    return {path.relative_to(root).as_posix(): digest(path) for path in files}
