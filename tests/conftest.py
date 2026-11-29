import shutil
from pathlib import Path

import pytest

from marga.core.workspace import Workspace

DEMO = Path(__file__).resolve().parents[1] / "examples" / "demo"


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Os workspaces recentes dos testes não vão para a configuração real do usuário."""
    monkeypatch.setenv("MARGA_CONFIG_DIR", str(tmp_path / "config"))


@pytest.fixture
def demo_ws(tmp_path) -> Workspace:
    dest = tmp_path / "demo"
    shutil.copytree(DEMO, dest, ignore=shutil.ignore_patterns(".marga", "uploads"))
    return Workspace.open(dest)


@pytest.fixture
def text_ws(tmp_path) -> Workspace:
    root = tmp_path / "ws"
    (root / "doc").mkdir(parents=True)
    (root / "doc" / "a.txt").write_text("linha um\nlinha dois com erro\nlinha três\n", encoding="utf-8")
    (root / "outro.md").write_text("# Outro\n\nTexto do outro documento.\n", encoding="utf-8")
    return Workspace.open(root)


@pytest.fixture(autouse=True)
def no_file_manager(monkeypatch):
    """Nenhum teste abre o Finder (ou o gerenciador de arquivos do Linux) de verdade: o comando vira um Python que não
    faz nada, em qualquer sistema. O botão de mostrar no Finder aparece, e clicar nele não abre janela nenhuma."""
    import sys

    from marga.core import folders

    monkeypatch.setattr(folders, "reveal_command", lambda path: [sys.executable, "-c", "pass"])


@pytest.fixture(autouse=True)
def no_powerpoint(monkeypatch):
    """Nenhum teste abre o PowerPoint de verdade (no Mac, ele seria o conversor padrão dos slides)."""
    from marga.core import office

    monkeypatch.setattr(office, "POWERPOINT_APP", Path("/nao/existe/PowerPoint.app"))
