"""Pasta do workspace: seletor de pastas do sistema (Finder), mostrar um arquivo no Finder e workspaces recentes."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from marga.core import folders
from marga.core.workspace import MargaError, Workspace

REVEAL_COMMAND = folders.reveal_command  # o de verdade: a fixture no_file_manager troca o do módulo em cada teste


def _ws(path: Path) -> Path:
    path.mkdir(parents=True)
    Workspace.open(path)
    return path.resolve()


def test_recent_workspaces_put_the_last_one_first(tmp_path):
    a, b, c = (_ws(tmp_path / name) for name in ("a", "b", "c"))
    for path in (a, b, c, a):
        folders.remember_workspace(path)
    assert folders.recent_workspaces() == [a, c, b]
    shutil.rmtree(c)  # pasta apagada sai da lista
    assert folders.recent_workspaces() == [a, b]
    for i in range(12):
        folders.remember_workspace(_ws(tmp_path / f"w{i}"))
    assert len(folders.recent_workspaces()) == folders.RECENT_MAX


def test_corrupted_recent_list_is_not_overwritten(tmp_path):
    path = folders.config_dir() / "recentes.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{ quebrado", encoding="utf-8")
    folders.remember_workspace(_ws(tmp_path / "a"))
    assert folders.recent_workspaces() == [] and path.read_text(encoding="utf-8") == "{ quebrado"


def test_picker_command_for_each_system(monkeypatch, tmp_path):
    def only(name):
        return lambda tool: f"/usr/bin/{tool}" if tool == name else None

    monkeypatch.setattr(folders.sys, "platform", "darwin")
    monkeypatch.setattr(folders.shutil, "which", only("osascript"))
    cmd = folders.picker_command(tmp_path)
    assert cmd[0] == "osascript" and "choose folder" in cmd[-1] and f'default location (POSIX file "{tmp_path}")' in cmd[-1]
    monkeypatch.setattr(folders.sys, "platform", "linux")
    monkeypatch.setattr(folders.shutil, "which", only("zenity"))
    assert folders.picker_command()[:3] == ["zenity", "--file-selection", "--directory"]
    monkeypatch.setattr(folders.shutil, "which", only("kdialog"))
    assert folders.picker_command()[:2] == ["kdialog", "--getexistingdirectory"]
    monkeypatch.setattr(folders.shutil, "which", lambda tool: None)
    assert folders.picker_command() is None and not folders.can_pick()
    with pytest.raises(MargaError, match="digite o caminho"):
        folders.pick_folder()


def test_pick_folder_returns_the_choice_and_none_on_cancel(monkeypatch, tmp_path):
    def use(*cmd):
        monkeypatch.setattr(folders, "picker_command", lambda start=None: list(cmd))

    use(sys.executable, "-c", "print('/Users/ana/tese/')")
    assert folders.pick_folder() == Path("/Users/ana/tese")
    use(sys.executable, "-c", "import sys; sys.exit(1)")  # zenity/kdialog: cancelar
    assert folders.pick_folder() is None
    fake = tmp_path / "osascript"  # o osascript sai com 1 tanto ao cancelar (-128) quanto em erro
    fake.write_text("#!/bin/sh\necho 'execution error: User canceled. (-128)' >&2\nexit 1\n", encoding="utf-8")
    fake.chmod(0o755)
    use(str(fake))
    assert folders.pick_folder() is None
    fake.write_text("#!/bin/sh\necho 'execution error: sem permissão (-1743)' >&2\nexit 1\n", encoding="utf-8")
    with pytest.raises(MargaError, match="-1743"):
        folders.pick_folder()


def test_reveal_command_for_each_system(monkeypatch, tmp_path):
    pdf = tmp_path / "out" / "main.pdf"
    monkeypatch.setattr(folders, "reveal_command", REVEAL_COMMAND)
    monkeypatch.setattr(folders.sys, "platform", "darwin")
    monkeypatch.setattr(folders.shutil, "which", lambda tool: "/usr/bin/open" if tool == "open" else None)
    assert folders.reveal_command(pdf) == ["open", "-R", str(pdf)] and folders.can_reveal()  # o Finder seleciona
    monkeypatch.setattr(folders.sys, "platform", "linux")
    monkeypatch.setattr(folders.shutil, "which", lambda tool: "/usr/bin/xdg-open" if tool == "xdg-open" else None)
    assert folders.reveal_command(pdf) == ["xdg-open", str(pdf.parent)]  # no Linux, só a pasta
    monkeypatch.setattr(folders.shutil, "which", lambda tool: None)
    assert folders.reveal_command(pdf) is None and not folders.can_reveal()
    pdf.parent.mkdir()
    pdf.write_bytes(b"%PDF-1.4\n")
    with pytest.raises(MargaError, match="Não há gerenciador de arquivos"):
        folders.reveal(pdf)


def _tree(root: Path) -> list:
    return sorted((str(p.relative_to(root)), p.stat().st_mtime_ns) for p in root.rglob("*"))


def test_reveal_runs_the_command_on_the_file_and_writes_nothing(monkeypatch, tmp_path):
    ws = Workspace.open(_ws(tmp_path / "tese"))
    pdf = ws.dir / "build" / "A" / "v11" / "out" / "main.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"%PDF-1.4\n")
    seen: list = []
    monkeypatch.setattr(folders, "reveal_command", lambda path: seen.append(path) or [sys.executable, "-c", "pass"])
    before = _tree(tmp_path)  # inclui a pasta de configuração dos testes (MARGA_CONFIG_DIR)
    folders.reveal(pdf)
    assert seen == [pdf] and _tree(tmp_path) == before

    monkeypatch.setattr(folders, "reveal_command", lambda path: [sys.executable, "-c", "import sys; sys.exit(3)"])
    with pytest.raises(MargaError, match="main.pdf.*código 3"):
        folders.reveal(pdf)
    monkeypatch.setattr(folders, "reveal_command", lambda path: ["/nao/existe/open", str(path)])
    with pytest.raises(MargaError, match="Não consegui abrir o gerenciador de arquivos"):
        folders.reveal(pdf)
    with pytest.raises(MargaError, match="não existe mais"):  # arrastado para fora de .marga/build
        folders.reveal(pdf.with_name("outro.pdf"))


def test_reveal_does_not_wait_for_a_file_manager_that_stays_open(monkeypatch, tmp_path):
    pdf = tmp_path / "main.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    started: list[subprocess.Popen] = []
    popen = subprocess.Popen

    def track(*args, **kwargs):
        started.append(popen(*args, **kwargs))
        return started[-1]

    monkeypatch.setattr(folders.subprocess, "Popen", track)
    monkeypatch.setattr(folders, "REVEAL_WAIT", 0.2)
    monkeypatch.setattr(folders, "reveal_command", lambda path: [sys.executable, "-c", "import time; time.sleep(30)"])
    folders.reveal(pdf)  # um xdg-open que só volta quando a janela fecha: o Marga não fica preso nem o encerra
    try:
        assert started[0].poll() is None
    finally:
        started[0].kill()
        started[0].wait()
