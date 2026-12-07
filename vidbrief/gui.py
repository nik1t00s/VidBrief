"""Совместимый запуск готового приложения React + TypeScript."""
from pathlib import Path
import subprocess


def main():
    root = Path(__file__).resolve().parents[1]
    executable = root / "dist" / "win-unpacked" / "VidBrief.exe"
    if not executable.is_file():
        raise SystemExit("Сборка VidBrief.exe не найдена. Соберите приложение по README.")
    subprocess.Popen([str(executable)], cwd=executable.parent)
