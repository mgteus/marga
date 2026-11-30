"""Trecho que se repete nas mesmas linhas do PDF: a marca e a seleção ficam só na ocorrência certa.

A marca de um trecho sai da busca pela frase nas linhas dele (as do SyncTeX no LaTeX, as do texto extraído no PDF
avulso). "Cada posição amostrada ... um estado de posição" tem duas ocorrências na mesma linha: só a do trecho
pode ser marcada, e um retângulo desenhado sobre a segunda tem de selecionar a segunda.
"""

from pathlib import Path

import pymupdf
import pytest

from marga.core import actions, latex, pdf, pdfwords, synctex
from marga.core.anchors import anchor_from_offsets, anchor_offsets
from marga.core.textmap import find_phrase
from marga.core.versions import blob_path, latest_version, version_text
from marga.core.workspace import Workspace
from marga.ui import review

needs_synctex = pytest.mark.skipif(not (latex.can_compile() and synctex.available()), reason="synctex ausente")

WORD = "posição"
TEX = (
    "\\documentclass{article}\n\\usepackage[T1]{fontenc}\n\\usepackage{lmodern}\n\\begin{document}\n"
    "Cada posição amostrada foi associada a um estado de posição (PS, do inglês \\textit{position state}), "
    "definido pela lista das cinco pistas fixas mais próximas, em ordem crescente de distância.\n"
    "\\end{document}\n"
)


def _line_words(text: str, y0: float = 100.0) -> list[tuple]:
    """Palavras de uma linha do PDF como o PyMuPDF as dá: 5 pt por letra, 3 pt de espaço."""
    out, x = [], 72.0
    for n, word in enumerate(text.split()):
        out.append((x, y0, x + 5 * len(word), y0 + 10, word, 0, 0, n))
        x += 5 * len(word) + 3
    return out


def _occurrences(text: str) -> list[int]:
    first = text.index(WORD)
    return [first, text.index(WORD, first + 1)]


def _rounded(box) -> tuple:
    return tuple(round(x, 1) for x in box)


def _around(box, pad: float = 2.0) -> tuple:
    """O retângulo que o mouse desenha em volta de uma palavra."""
    return (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad)


def _view(ws: Workspace, doc) -> review.View:
    v = latest_version(ws, doc.id)
    return review.View("L", doc, "PDF", [v], v)


def test_linked_words_tell_which_occurrence_is_the_passage():
    src = "Cada posição amostrada foi associada a um estado de posição (PS, do inglês \\textit{position state}).\n"
    printed = "Cada posição amostrada foi associada a um estado de posição (PS, do inglês position state)."
    words = _line_words(printed)
    first, second = words[1][:4], words[9][:4]
    assert words[1][4] == words[9][4] == WORD
    linked = pdfwords.link(words, [(70, 98, 600, 112)], src, 0, len(src), latex=True)
    s1, s2 = _occurrences(src)
    hits = [first, second]  # o que a busca por "posição" acha nas linhas do trecho
    assert pdfwords.only_occurrence(hits, linked.boxes(s1, s1 + len(WORD))) == [first]
    assert pdfwords.only_occurrence(hits, linked.boxes(s2, s2 + len(WORD))) == [second]
    assert pdfwords.only_occurrence(hits, []) == hits  # sem as palavras ligadas, fica como antes: as duas
    # Um retângulo sobre a segunda seleciona a segunda; longe das duas, vale a primeira, como antes.
    found = find_phrase(src, WORD, latex=True, max_results=20)
    assert [m.start for m in found] == [s1, s2]
    assert pdfwords.closest(found, linked, _around(second)).start == s2
    assert pdfwords.closest(found, linked, _around(first)).start == s1
    assert pdfwords.closest(found, linked, (0, 300, 10, 310)).start == s1
    # A hifenização de fim de linha ("de-" + "sempenho") continua ligada à palavra inteira do texto.
    two = _line_words("o de-") + _line_words("sempenho dos modelos", y0=112)
    two = [(*w[:5], 0, 0 if w[1] == 100 else 1, i) for i, w in enumerate(two)]
    text = "o desempenho dos modelos"
    linked = pdfwords.link(two, [(70, 98, 600, 124)], text, 0, len(text), latex=False)
    s = text.index("desempenho")
    assert len(linked.boxes(s, s + len("desempenho"))) == 2  # um pedaço em cada linha


@needs_synctex
def test_latex_marks_and_selects_only_the_occurrence_under_the_mouse(tmp_path):
    proj = tmp_path / "ws" / "tese"
    proj.mkdir(parents=True)
    (proj / "main.tex").write_text(TEX, encoding="utf-8")
    ws = Workspace.open(tmp_path / "ws")
    doc = actions.add_document(ws, "tese")
    v = _view(ws, doc)
    result = latex.compile_version(ws, doc, v.version)
    assert result.ok, result.errors
    pdf_path = Path(result.pdf)
    hits = sorted(pdf.search_rects(pdf_path, 1, WORD))
    assert len(hits) == 2 and abs(hits[0][3] - hits[1][3]) < 1  # as duas na mesma linha do PDF
    text = version_text(ws, doc, v.version, "tese/main.tex")
    for start, hit in zip(_occurrences(text), hits):
        anchor = anchor_from_offsets(text, "tese/main.tex", v.n, start, start + len(WORD))
        assert review._anchor_boxes(ws, v, pdf_path, result, anchor, 1) == [_rounded(hit)]
        picked = review._pdf_anchor(ws, v, pdf_path, result, 1, None, _around(hit))
        assert picked.quote == WORD and anchor_offsets(text, picked) == (start, start + len(WORD))


def test_standalone_pdf_marks_and_selects_only_the_occurrence_under_the_mouse(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    with pymupdf.open() as out:
        page = out.new_page()
        line = "Cada posição amostrada foi associada a um estado de posição (PS)."
        page.insert_text((72, 100), line, fontsize=11)
        page.insert_text((72, 130), "Outra linha, sem a palavra.", fontsize=11)
        out.save(root / "parecer.pdf")
    ws = Workspace.open(root)
    doc = actions.add_document(ws, "parecer.pdf")
    v = _view(ws, doc)
    pdf_path = blob_path(ws, v.version.files[doc.root])
    text = review._pdf_text(ws, v).text
    hits = sorted(pdf.search_rects(pdf_path, 1, WORD))
    assert len(hits) == 2
    for start, hit in zip(_occurrences(text), hits):
        anchor = anchor_from_offsets(text, doc.root, v.n, start, start + len(WORD), 1)
        assert review._anchor_boxes(ws, v, pdf_path, None, anchor, 1) == [_rounded(hit)]
        picked = review._pdf_anchor(ws, v, pdf_path, None, 1, None, _around(hit))
        assert picked.quote == WORD and anchor_offsets(text, picked) == (start, start + len(WORD))
