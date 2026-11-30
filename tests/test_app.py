"""Smoke test do app Streamlit (renderiza todas as abas sem exceções)."""

import sys
import zipfile
from dataclasses import replace
from pathlib import Path

import pymupdf
import pytest
from streamlit.testing.v1 import AppTest

from marga.core import actions, builds, export, folders, latex, unrequested
from marga.core.anchors import anchor_from_offsets, lines_anchor
from marga.core.versions import latest_version, load_versions, version_text
from marga.core.workspace import Workspace
from marga.ui import review

APP = str(Path(__file__).resolve().parents[1] / "marga" / "app.py")


def test_app_renders_every_section(demo_ws, monkeypatch):
    actions.add_document(demo_ws, "artigo")
    actions.add_document(demo_ws, "suplemento")
    actions.add_document(demo_ws, "parecer.pdf")
    export.export_round(demo_ws, "teste")
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    assert not at.exception, at.exception
    for section in ("Links", "Comparar versões", "Rodadas", "Revisão"):
        at.session_state["nav"] = section
        at.run()
        assert not at.exception, (section, at.exception)



def test_right_column_turns_off_and_comes_back_as_it_was(demo_ws, monkeypatch):
    actions.add_document(demo_ws, "artigo")
    parecer = actions.add_document(demo_ws, "parecer.pdf")
    v = latest_version(demo_ws, parecer.id)
    text = version_text(demo_ws, parecer, v, parecer.root)
    actions.create_annotation(demo_ws, parecer.id, anchor_from_offsets(text, parecer.root, v.n, 0, 12, 1),
                              "corrigir", "teste")
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["R_doc"] = "A"  # a direita mostra o artigo (o padrão seria o parecer)
    at.session_state["L_doc"] = parecer.id
    at.session_state[f"L_mode_{parecer.id}"] = "PDF"
    at.run()

    def doc_pickers():
        return [box.key for box in at.selectbox if box.key in ("L_doc", "R_doc")]

    def notes_headers():
        return [m.value for m in at.markdown if m.value.startswith("**Anotações de")]

    assert doc_pickers() == ["L_doc", "R_doc"] and at.selectbox(key="L_zoom").value == "width"
    at.toggle(key="show_right").set_value(False).run()
    assert not at.exception, at.exception
    assert doc_pickers() == ["L_doc"]  # um documento só, com a seleção e as anotações ao lado
    assert notes_headers() == [f"**Anotações de {parecer.id}** · 1 aberta(s) de 1"]
    at.selectbox(key="L_zoom").select("page").run()  # página inteira na altura da tela
    assert not at.exception, at.exception
    at.toggle(key="show_right").set_value(True).run()
    assert doc_pickers() == ["L_doc", "R_doc"] and at.selectbox(key="R_doc").value == "A"
    assert at.selectbox(key="L_zoom").value == "page"


def test_without_the_side_annotations_the_document_takes_the_whole_width(demo_ws, monkeypatch):
    parecer = actions.add_document(demo_ws, "parecer.pdf")
    v = latest_version(demo_ws, parecer.id)
    text = version_text(demo_ws, parecer, v, parecer.root)
    actions.create_annotation(demo_ws, parecer.id, anchor_from_offsets(text, parecer.root, v.n, 0, 12, 1),
                              "corrigir", "teste")
    sharp = []  # resolução de cada página desenhada
    page_png = review._page_png
    monkeypatch.setattr(review, "_page_png", lambda *args: sharp.append(args[3]) or page_png(*args))
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["show_right"] = False
    at.session_state[f"L_mode_{parecer.id}"] = "PDF"
    at.run()
    assert not at.exception, at.exception

    def notes_headers():
        return [m.value for m in at.markdown if m.value.startswith("**Anotações de")]

    assert at.toggle(key="show_side").value and notes_headers() and sharp[-1] == review.ZOOM
    at.toggle(key="show_side").set_value(False).run()
    assert not at.exception, at.exception
    assert notes_headers() == [] and sharp[-1] == 3.0  # a página ocupa a tela toda, com mais pixels
    assert not any(c.value.startswith("💡 Selecione") for c in at.caption)  # sem seleção, nenhum cartão

    anchor = anchor_from_offsets(text, parecer.root, v.n, 13, 30, 1)
    at.session_state["selection"] = {"L": {"doc": parecer.id, "anchor": anchor.to_dict(), "nonce": "flut"}}
    at.run()  # com um trecho selecionado, o formulário aparece no cartão do canto
    at.text_area(key="bd_flut").input("Conferir a data.")
    at.button(key="save_flut").click().run()
    assert not at.exception, at.exception
    assert sorted(a.body for a in demo_ws.annotations(parecer.id)) == ["Conferir a data.", "teste"]
    assert at.session_state["selection"] == {} and notes_headers() == []

    at.toggle(key="show_side").set_value(True).run()
    assert notes_headers() == [f"**Anotações de {parecer.id}** · 2 aberta(s) de 2"]
    at.toggle(key="show_right").set_value(True).run()
    assert not at.exception, at.exception
    assert "show_side" not in [t.key for t in at.toggle]  # com as duas colunas, o interruptor não aparece


def test_minimizing_comments_hides_their_marks_on_the_pdf(demo_ws, monkeypatch):
    parecer = actions.add_document(demo_ws, "parecer.pdf")
    v = latest_version(demo_ws, parecer.id)
    text = version_text(demo_ws, parecer, v, parecer.root)
    c1, c2 = (actions.create_annotation(demo_ws, parecer.id, lines_anchor(text, parecer.root, v.n, line, line, 1),
                                        "corrigir", body) for line, body in ((2, "título"), (4, "inconsistências")))
    drawn = []  # os comentários (e a seleção, "") marcados em cada desenho da página
    pdf_view = review.pdf_view
    monkeypatch.setattr(review, "pdf_view",
                        lambda data, **kw: drawn.append({r["id"] for r in data["rects"]}) or pdf_view(data, **kw))
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["show_right"] = False
    at.session_state[f"L_mode_{parecer.id}"] = "PDF"
    at.run()
    assert not at.exception, at.exception
    assert drawn[-1] == {c1.id, c2.id}
    at.toggle(key="L_hide_anns").set_value(True).run()
    assert not at.exception, at.exception
    assert drawn[-1] == set()  # só o texto
    at.button(key=f"go_L_{c2.id}").click().run()  # 📍 Ir: o comentário em foco aparece, os outros não
    assert drawn[-1] == {c2.id}
    anchor = lines_anchor(text, parecer.root, v.n, 7, 7, 1)
    at.session_state["selection"] = {"L": {"doc": parecer.id, "anchor": anchor.to_dict(), "nonce": "min"}}
    at.run()  # a seleção também continua marcada
    assert drawn[-1] == {c2.id, ""}
    at.toggle(key="L_hide_anns").set_value(False).run()
    assert not at.exception, at.exception
    assert drawn[-1] == {c1.id, c2.id, ""}


def test_go_to_keeps_two_versions_side_by_side(demo_ws, monkeypatch):
    doc = actions.add_document(demo_ws, "notas.md")
    text = version_text(demo_ws, doc, latest_version(demo_ws, doc.id), "notas.md")
    c1 = actions.create_annotation(demo_ws, doc.id, lines_anchor(text, "notas.md", 1, 4, 4), "corrigir", "na v1")
    notas = demo_ws.root / "notas.md"
    notas.write_text("Linha nova.\n\n" + notas.read_text(encoding="utf-8"), encoding="utf-8")
    actions.register_version(demo_ws, doc.id)  # o trecho do c1 desce duas linhas na v2
    text = version_text(demo_ws, doc, latest_version(demo_ws, doc.id), "notas.md")
    c2 = actions.create_annotation(demo_ws, doc.id, lines_anchor(text, "notas.md", 2, 7, 7), "corrigir", "na v2")
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    for key, value in {"L_doc": doc.id, "R_doc": doc.id, f"L_ver_{doc.id}": 1, f"R_ver_{doc.id}": 2}.items():
        at.session_state[key] = value
    at.run()
    for ann, lines in ((c1, (4, 6)), (c2, (5, 7))):  # o c2 não existe na v1: a v1 vai ao mesmo trecho
        at.button(key=f"go_L_{ann.id}").click().run()
        assert not at.exception, at.exception
        assert (at.session_state[f"L_ver_{doc.id}"], at.session_state[f"R_ver_{doc.id}"]) == (1, 2)
        assert at.session_state["focus"]["at"] == {1: ("notas.md", lines[0]), 2: ("notas.md", lines[1])}


def test_sections_navigate_pdf_and_filter_its_text(demo_ws, monkeypatch):
    path = demo_ws.root / "livro.pdf"
    pdf = pymupdf.open()
    for n in range(1, 6):
        pdf.new_page().insert_text((72, 90), f"Conteúdo da página {n}")
    pdf.set_toc([[1, "Parte I", 1], [2, "Capítulo 1", 2], [1, "Parte II", 4]])
    pdf.save(path)
    doc = actions.add_document(demo_ws, "livro.pdf")
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["L_doc"] = doc.id
    at.session_state[f"L_mode_{doc.id}"] = "PDF"
    at.run()
    assert not at.exception, at.exception

    picker = at.selectbox(key=f"L_sec_{doc.id}_1")
    assert picker.value == 0  # página 1 está na Parte I
    picker.select(2).run()  # Parte II
    assert at.session_state[f"L_page_{doc.id}_1"] == 4
    assert at.selectbox(key=f"L_sec_{doc.id}_1").value == 2

    at.session_state[f"L_mode_{doc.id}"] = "Fonte"
    at.run()
    trecho = at.selectbox(key=f"L_rng_{doc.id}_1")
    assert trecho.options[0].startswith("Documento inteiro")
    trecho.select("s1").run()  # Capítulo 1: páginas 2–4 (a Parte II começa no meio da página 4)
    assert not at.exception, at.exception


def _project_zip(path: Path, intro: str) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("main.tex", "\\documentclass{article}\n\\begin{document}\n\\input{intro}\n\\end{document}\n")
        zf.writestr("intro.tex", intro)
    return path


def test_sidebar_registers_a_zip_from_disk_as_the_next_version(demo_ws, monkeypatch, tmp_path):
    doc = actions.import_zip(demo_ws, _project_zip(tmp_path / "proj.zip", "Versão um.\n"), "proj.zip")
    newer = _project_zip(tmp_path / "proj (2).zip", "Versão dois.\n")
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["add_from"] = "disco"
    at.run()
    at.text_input(key="add_disk_path").input(str(newer)).run()
    at.selectbox(key="add_disk_as").select(doc.id).run()
    assert at.button(key="add_disk_ver").label == f"Registrar como v2 de {doc.id} · 1 KB"
    at.button(key="add_disk_ver").click().run()
    assert not at.exception, at.exception
    assert [v.n for v in load_versions(demo_ws, doc.id)] == [1, 2] and len(demo_ws.docs()) == 1
    assert (demo_ws.abspath(doc.root) / "intro.tex").read_text(encoding="utf-8") == "Versão dois.\n"


def test_sidebar_switches_to_a_recent_workspace(demo_ws, monkeypatch, tmp_path):
    other = tmp_path / "outro"
    other.mkdir()
    folders.remember_workspace(Workspace.open(other).root)
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    recent = at.selectbox(key="ws_recent")
    assert len(recent.options) == 1 and recent.options[0].startswith("outro · ")  # o workspace atual fica de fora
    recent.select(str(other.resolve())).run()
    assert not at.exception, at.exception
    assert at.session_state["ws_path"] == str(other.resolve())
    assert folders.recent_workspaces()[0] == other.resolve()


def test_latex_source_jumps_to_a_section(demo_ws, monkeypatch):
    doc = actions.add_document(demo_ws, "artigo")
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["L_doc"] = doc.id
    at.run()
    jump = at.selectbox(key=f"L_jump_{doc.id}_1")
    assert jump.options[1:] == ["1 Introdução · introducao.tex:1", "2 Métodos · metodos.tex:1"]
    jump.select(1).run()  # 2 Métodos
    assert not at.exception, at.exception
    assert at.session_state[f"L_file_{doc.id}_1"] == "artigo/sections/metodos.tex"
    assert at.session_state["focus"]["file"] == "artigo/sections/metodos.tex"
    assert at.selectbox(key=f"L_jump_{doc.id}_1").value == -1


def test_word_powerpoint_and_html_render_linked_and_jump_to_a_slide(demo_ws, monkeypatch):
    slides = actions.add_document(demo_ws, "apresentacao.pptx")
    report = actions.add_document(demo_ws, "relatorio.docx")
    page = actions.add_document(demo_ws, "pagina.html")
    marks = []
    for doc, phrase in ((slides, "1.200 participantes"), (report, "1.250 participantes"), (page, "120 estações")):
        version = latest_version(demo_ws, doc.id)
        text = version_text(demo_ws, doc, version, doc.root)
        start = text.index(phrase)
        anchor = anchor_from_offsets(text, doc.root, version.n, start, start + len(phrase))
        marks.append(actions.create_annotation(demo_ws, doc.id, anchor, "marca", "").id)
    actions.create_link(demo_ws, marks[0], marks[1], "contradiz")
    actions.create_link(demo_ws, marks[2], marks[1], "consistente")
    export.export_round(demo_ws)
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["L_doc"] = slides.id
    at.session_state["R_doc"] = report.id
    at.run()
    assert not at.exception, at.exception

    jump = at.selectbox(key=f"L_jump_{slides.id}_1")
    assert jump.options[1:] == ["Slide 1 · Bicicletas compartilhadas em Curitiba", "Slide 2 · Metodologia",
                                "Slide 3 · Resultados"]
    assert at.selectbox(key=f"R_jump_{report.id}_1").options[2:4] == ["Resumo", "Amostra"]
    jump.select(2).run()
    assert not at.exception, at.exception
    assert at.session_state["focus"]["line"] == 13
    for section in ("Links", "Comparar versões", "Rodadas", "Revisão"):
        at.session_state["nav"] = section
        at.run()
        assert not at.exception, (section, at.exception)


def test_powerpoint_shows_slides_and_pdf(demo_ws, monkeypatch):
    doc = actions.add_document(demo_ws, "apresentacao.pptx")
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["L_doc"] = at.session_state["R_doc"] = doc.id
    at.session_state[f"L_mode_{doc.id}"], at.session_state[f"R_mode_{doc.id}"] = "Slides", "PDF"
    at.session_state[f"L_page_{doc.id}_1"] = 2
    at.run()
    assert not at.exception, at.exception
    assert at.selectbox(key=f"L_sec_{doc.id}_1").value == 1  # o seletor acompanha o slide 2


def test_compare_lists_unrequested_changes_and_decides_them(demo_ws, monkeypatch):
    doc = actions.add_document(demo_ws, "notas.md")
    text = version_text(demo_ws, doc, latest_version(demo_ws, doc.id), "notas.md")
    actions.create_annotation(demo_ws, doc.id, lines_anchor(text, "notas.md", 1, 4, 4), "corrigir", "o ano")
    export.export_round(demo_ws, "")
    notas = demo_ws.root / "notas.md"  # o agente muda a linha pedida (4) e, sem pedido, a 3 e a 5
    notas.write_text(text.replace("2021", "2022").replace("(120?)", "(150)").replace("pediu", "exigiu"),
                     encoding="utf-8")
    assert actions.register_version(demo_ws, doc.id).unrequested == 2
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["nav"] = "Comparar versões"
    at.run()
    assert not at.exception, at.exception
    assert [m.value for m in at.markdown if "· alerta" in m.value] == [
        "⚠️ **v2 · alerta 1** · `notas.md:3` · alteração sem pedido",
        "⚠️ **v2 · alerta 2** · `notas.md:5` · alteração sem pedido",
    ]
    at.button(key=f"unr_{doc.id}_2_1_ok").click().run()
    assert not at.exception, at.exception
    at.button(key=f"unr_{doc.id}_2_2_mk").click().run()  # Pedir para refazer, com o rascunho
    assert not at.exception, at.exception
    check = unrequested.get_check(demo_ws, doc.id, 2)
    assert [i.status for i in check.items] == ["aceita", "comentada"]
    ann = demo_ws.get_annotation(check.get(2).comment)
    assert (ann.anchor.quote, ann.suggestion, ann.anchor.version) == ("exigiu", "pediu", 2)
    assert at.metric[5].value == "0"


def test_annotation_list_sorts_by_position_or_by_id(demo_ws, monkeypatch):
    doc = actions.add_document(demo_ws, "notas.md")
    text = version_text(demo_ws, doc, latest_version(demo_ws, doc.id), "notas.md")
    for line in (5, 3, 4):  # c1 na linha 5, c2 na 3, c3 na 4
        actions.create_annotation(demo_ws, doc.id, lines_anchor(text, "notas.md", 1, line, line), "corrigir", "x")
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    assert not at.exception, at.exception

    def listed() -> list[str]:
        return [e.label.split(" · ")[0].split()[-1] for e in at.expander if " · Corrigir · " in e.label]

    assert listed() == ["c2", "c3", "c1"]  # na ordem do texto (o padrão)
    at.session_state[f"ord_L_{doc.id}"] = "id"
    at.run()
    assert not at.exception, at.exception
    assert listed() == ["c1", "c2", "c3"]


def test_annotation_card_shows_the_passage_as_it_was_when_commented(demo_ws, monkeypatch):
    doc = actions.add_document(demo_ws, "notas.md")
    v1 = latest_version(demo_ws, doc.id)
    text = version_text(demo_ws, doc, v1, "notas.md")
    s = text.index("(120?)")
    c1 = actions.create_annotation(demo_ws, doc.id, anchor_from_offsets(text, "notas.md", v1.n, s, s + 6),
                                   "corrigir", "Confirmar o número.")
    (demo_ws.root / "notas.md").write_text(text.replace("estações (120?).", "estações: são 120, diz a prefeitura."),
                                           encoding="utf-8")
    actions.register_version(demo_ws, doc.id)  # o "agente" reescreveu a linha comentada
    assert demo_ws.get_annotation(c1.id).anchor.quote != "(120?)"  # na v2, o lugar do trecho tem outro texto
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["show_right"] = False
    at.run()
    assert not at.exception, at.exception
    [card] = [h.proto.body for h in at.get("html") if 'class="mgq"' in h.proto.body]
    assert "<mark>(120?)</mark>" in card and "o número de estações " in card  # o trecho da v1, no meio da linha
    captions = [c.value for c in at.caption]
    assert any("feito na v1" in c for c in captions)
    assert any(c.startswith("Na v2: `notas.md:3`") and "trecho alterado" in c for c in captions)


def _fake_submit(calls: list):
    def submit(ws, doc, version, force=False):
        calls.append((doc.id, version.n, force))
        return builds.BuildStatus(str(ws.root), doc.id, version.n, "fila")
    return submit


@pytest.mark.skipif(not latex.can_compile(), reason="latexmk ausente")
def test_pdf_panel_waits_then_shows_the_preview_then_the_full_pdf(demo_ws, monkeypatch):
    doc = actions.add_document(demo_ws, "artigo")
    version = latest_version(demo_ws, doc.id)
    latex.compile_version(demo_ws, doc, version)  # deixa a prévia e o PDF completo no disco
    job = {"now": builds.BuildStatus(str(demo_ws.root), doc.id, version.n, "compilando")}
    monkeypatch.setattr(builds, "status", lambda ws, d, n: replace(job["now"]) if d == doc.id else None)
    monkeypatch.setattr(builds, "submit", _fake_submit([]))
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["L_doc"], at.session_state[f"L_mode_{doc.id}"] = doc.id, "PDF"
    at.session_state["show_right"] = False
    at.run()
    assert not at.exception, at.exception
    assert any("Compilando a v1" in i.value for i in at.main.info)

    job["now"] = replace(job["now"], state="previa")
    at.run()
    assert not at.exception, at.exception
    assert any("Prévia sem figuras da v1" in c.value for c in at.main.caption)
    assert not any("Compilando" in i.value for i in at.main.info)

    job["now"] = replace(job["now"], state="pronto", result=latex.load_result(demo_ws, doc.id, version.n))
    at.run()
    assert not at.exception, at.exception
    assert any(c.value.startswith("✅ PDF da v1") and "prévia em" in c.value for c in at.main.caption)
    assert not any("Prévia sem figuras" in c.value for c in at.main.caption)


@pytest.mark.skipif(not latex.can_compile(), reason="latexmk ausente")
def test_pdf_panel_shows_the_full_pdf_in_the_finder(demo_ws, monkeypatch):
    doc = actions.add_document(demo_ws, "artigo")
    version = latest_version(demo_ws, doc.id)
    latex.compile_version(demo_ws, doc, version)  # a prévia e o PDF completo no disco
    job = {"now": builds.BuildStatus(str(demo_ws.root), doc.id, version.n, "previa")}
    monkeypatch.setattr(builds, "status", lambda ws, d, n: replace(job["now"]) if d == doc.id else None)
    monkeypatch.setattr(builds, "submit", _fake_submit([]))
    shown: list[str] = []
    reveal = folders.reveal  # o de verdade, com o comando que não abre nada (fixture no_file_manager)
    monkeypatch.setattr(folders, "reveal", lambda path: shown.append(path) or reveal(path))
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["L_doc"], at.session_state[f"L_mode_{doc.id}"] = doc.id, "PDF"
    at.session_state["show_right"] = False
    at.run()
    assert not at.exception, at.exception
    key = f"reveal_L_{doc.id}_1"
    assert at.button(key=key).disabled and "ainda está compilando" in at.button(key=key).help  # só a prévia

    job["now"] = replace(job["now"], state="pronto", result=latex.load_result(demo_ws, doc.id, version.n))
    at.run()
    button = at.button(key=key)
    assert not button.disabled
    assert ".marga/build/A/v1/out/main.pdf" in button.help and "**copie**" in button.help  # e não arraste
    button.click().run()
    assert not at.exception, at.exception
    assert shown == [str(demo_ws.dir / "build" / doc.id / "v1" / "out" / "main.pdf")] and not at.toast

    monkeypatch.setattr(folders, "reveal_command", lambda path: [sys.executable, "-c", "import sys; sys.exit(1)"])
    at.button(key=key).click().run()
    assert any("Não consegui mostrar main.pdf" in t.value for t in at.toast)
    monkeypatch.setattr(folders, "reveal_command", lambda path: None)  # sem gerenciador de arquivos: sem botão
    at.run()
    assert not at.exception, at.exception
    assert key not in [b.key for b in at.button]


@pytest.mark.skipif(not latex.can_compile(), reason="latexmk ausente")
def test_a_pdf_moved_out_of_the_build_folder_compiles_again(demo_ws, monkeypatch):
    doc = actions.add_document(demo_ws, "artigo")
    version = latest_version(demo_ws, doc.id)
    pdf = Path(latex.compile_version(demo_ws, doc, version).pdf)
    pdf.unlink()  # arrastado no Finder para outra pasta do mesmo disco
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["L_doc"], at.session_state[f"L_mode_{doc.id}"] = doc.id, "PDF"
    at.session_state["show_right"] = False
    at.run()
    assert not at.exception, at.exception
    assert any("saiu de .marga/build" in t.value for t in at.toast)  # o painel avisa e põe a v1 na fila de novo
    assert builds.wait(demo_ws, doc.id, version.n).result.has_pdf and pdf.exists()
    at.run()
    assert not at.exception, at.exception
    assert not at.button(key=f"reveal_L_{doc.id}_1").disabled
    assert not any("saiu de .marga/build" in t.value for t in at.toast)  # o aviso não se repete


def test_registering_a_version_starts_compiling_it(demo_ws, monkeypatch):
    doc = actions.add_document(demo_ws, "artigo")
    intro = demo_ws.root / "artigo" / "sections" / "introducao.tex"
    intro.write_text(intro.read_text(encoding="utf-8") + "\nMais uma frase.\n", encoding="utf-8")
    calls: list = []
    monkeypatch.setattr(builds, "submit", _fake_submit(calls))
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    at.button(key=f"reg_{doc.id}").click().run()
    assert not at.exception, at.exception
    assert (doc.id, 2, False) in calls
    assert any("compilando em segundo plano" in t.value for t in at.toast)


def test_compile_button_queues_the_visible_versions_without_waiting(demo_ws, monkeypatch):
    doc = actions.add_document(demo_ws, "artigo")
    calls: list = []
    monkeypatch.setattr(latex, "can_compile", lambda: True)
    monkeypatch.setattr(builds, "submit", _fake_submit(calls))
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    next(b for b in at.button if b.label == "▶ Compilar visíveis").click().run()
    assert not at.exception, at.exception
    assert (doc.id, 1, True) in calls
    assert any("em segundo plano" in t.value for t in at.toast)


def test_opening_a_latex_version_in_pdf_mode_queues_its_compile(demo_ws, monkeypatch):
    doc = actions.add_document(demo_ws, "artigo")  # um documento só: A-Fonte à esquerda, A-PDF à direita
    calls: list = []
    monkeypatch.setattr(builds, "submit", _fake_submit(calls))
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    assert not at.exception, at.exception
    assert at.session_state[f"R_mode_{doc.id}"] == "PDF" and calls == [(doc.id, 1, False)]


def _same_file_in_both_columns(demo_ws, monkeypatch):
    """notas.md nas duas colunas, na mesma versão: a linha 3 selecionada à esquerda e a linha 5, à direita."""
    doc = actions.add_document(demo_ws, "notas.md")
    version = latest_version(demo_ws, doc.id)
    text = version_text(demo_ws, doc, version, "notas.md")
    monkeypatch.setenv("MARGA_WORKSPACE", str(demo_ws.root))
    at = AppTest.from_file(APP, default_timeout=180)
    at.session_state["L_doc"], at.session_state["R_doc"] = doc.id, doc.id
    at.session_state["selection"] = {
        side: {"doc": doc.id, "anchor": lines_anchor(text, "notas.md", version.n, line, line).to_dict(), "nonce": nonce}
        for side, line, nonce in (("L", 3, "esq"), ("R", 5, "dir"))}
    at.run()
    assert not at.exception, at.exception
    return doc, at


def test_same_file_in_both_columns_comments_each_selection_on_its_own(demo_ws, monkeypatch):
    doc, at = _same_file_in_both_columns(demo_ws, monkeypatch)
    at.text_area(key="bd_esq").input("Confirmar o número de estações.")
    at.button(key="save_esq").click().run()
    assert not at.exception, at.exception
    assert set(at.session_state["selection"]) == {"R"}  # salvar à esquerda não apaga a seleção da direita
    at.text_area(key="bd_dir").input("Conferir o resultado prometido.")
    at.button(key="save_dir").click().run()
    assert not at.exception, at.exception
    comments = sorted((a.anchor.start_line, a.body) for a in demo_ws.annotations(doc.id))
    assert comments == [(3, "Confirmar o número de estações."), (5, "Conferir o resultado prometido.")]


def test_same_file_in_both_columns_links_one_passage_to_the_other(demo_ws, monkeypatch):
    doc, at = _same_file_in_both_columns(demo_ws, monkeypatch)
    src, dst = at.selectbox(key="lk_src"), at.selectbox(key="lk_dst")
    assert (src.value, dst.value) == ("sel:L", "sel:R")
    assert any("(à esquerda)" in o for o in src.options) and any("(à direita)" in o for o in src.options)
    at.button(key="lk_go").click().run()
    assert not at.exception, at.exception
    [link] = demo_ws.links()
    marks = {a.id: a for a in demo_ws.annotations(doc.id)}
    assert (marks[link.source].anchor.start_line, marks[link.target].anchor.start_line) == (3, 5)
    assert at.session_state["selection"] == {}
