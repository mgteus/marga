"""LaTeX e PDF avulso no modo PDF: as palavras das linhas de um trecho ligadas às palavras do texto.

A marca de um trecho sai da busca pela frase (``pdf.search_rects``), limitada às linhas dele na página: as do
SyncTeX no LaTeX e as do texto extraído no PDF avulso. Quando a frase se repete nessas linhas ("Cada posição
amostrada ... um estado de posição"), a busca acha as duas, e o SyncTeX não diz a coluna. O alinhamento das palavras
das linhas com as do texto, o mesmo do PowerPoint (``slidepdf.align``), diz qual delas é a do trecho: a marca fica
só nela, e um retângulo desenhado sobre a segunda seleciona a segunda. Sem como decidir (palavras sem par, texto
gerado por uma macro), tudo fica como antes: todas as ocorrências marcadas, e a primeira selecionada.
"""

from __future__ import annotations

import re

from .slidepdf import SlideMap, align
from .textmap import Match, normalize, words

Rect = tuple[float, float, float, float]


def _bare(word: str) -> str:
    return re.sub(r"^\W+|\W+$", "", word) or word


def _comparable(word: str) -> str:
    """Palavra do PDF como a busca compara o texto: sem caixa, acentos, aspas e pontuação nas pontas."""
    return _bare(normalize(word).text)


def _center_in(word: tuple, rect: Rect, pad: float = 1.0) -> bool:
    x, y = (word[0] + word[2]) / 2, (word[1] + word[3]) / 2
    return rect[0] - pad <= x <= rect[2] + pad and rect[1] - pad <= y <= rect[3] + pad


def _overlap(a: Rect, b: Rect) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def link(page_words: list[tuple], lines: list[Rect], text: str, start: int, end: int, *, latex: bool,
         by_line: bool = False) -> SlideMap:
    """Liga as palavras da página que caem em ``lines`` (as linhas do trecho) às palavras de ``text[start:end]``.

    No LaTeX, as palavras vêm na ordem do arquivo, que é a da composição. No PDF avulso (``by_line``), na ordem das
    linhas do texto extraído e, em cada uma, da esquerda para a direita, que é a ordem do texto.
    """
    if by_line:
        picked: list[tuple] = []
        seen: set[int] = set()
        for rect in lines:
            row = [i for i, w in enumerate(page_words) if i not in seen and _center_in(w, rect)]
            seen.update(row)
            picked += sorted((page_words[i] for i in row), key=lambda w: w[0])
    else:
        picked = [w for w in page_words if any(_center_in(w, r) for r in lines)]
    tokens = [(s, e, _bare(w)) for s, e, w in words(text, latex=latex, start=start, end=end)]
    return SlideMap(picked, align(picked, tokens, norm=_comparable))


def only_occurrence(hits: list[Rect], boxes: list[Rect]) -> list[Rect]:
    """Das ocorrências que a busca achou nas linhas do trecho, as que caem nas palavras dele (``boxes``).

    Sem palavras ligadas, ou sem nenhuma ocorrência sobre elas, ficam todas: melhor marcar demais que nada.
    """
    keep = [h for h in hits if any(_overlap(h, b) > 0 for b in boxes)]
    return keep or hits


def closest(matches: list[Match], linked: SlideMap, rect: Rect) -> Match:
    """Das ocorrências da frase no texto, a que está sob o retângulo desenhado; sem como saber, a primeira."""
    return max(matches, key=lambda m: sum(_overlap(b, rect) for b in linked.boxes(m.start, m.end)))
