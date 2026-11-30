"""Estado da sessão: seleções por coluna, foco, mensagens e mudanças de widgets adiadas."""

from __future__ import annotations

import re
import uuid

import streamlit as st

from marga.core.models import Anchor

SIDES = ("L", "R")


def init() -> None:
    ss = st.session_state
    ss.setdefault("selection", {})  # coluna ("L"|"R") -> {"doc": doc_id, "anchor": dict, "nonce": str}
    ss.setdefault("focus", None)  # {"doc", "file", "line", "nonce"}
    ss.setdefault("focus_ann", None)
    ss.setdefault("flash", [])
    ss.setdefault("seen", set())
    ss.setdefault("_pending", {})


def new_nonce() -> str:
    return uuid.uuid4().hex[:10]


# ---------------------------------------------- widgets alterados por código
def request(key: str, value) -> None:
    """Agenda ``session_state[key] = value`` para o início da próxima execução (antes dos widgets)."""
    st.session_state["_pending"][key] = value


def apply_pending() -> None:
    pending = st.session_state.get("_pending", {})
    for key, value in pending.items():
        st.session_state[key] = value
    pending.clear()


# Widgets cujo valor deve sobreviver à troca de aba (o Streamlit apaga o estado de widgets não desenhados).
_KEEP = re.compile(
    r"^(?:[LR]_doc|[LR]_(?:mode|ver)_[^_]+|[LR]_(?:file|page|rng)_[^_]+_\d+|show_diff|show_threads|show_right|show_side|[LR]_(?:zoom|hide_anns)|(?:flt|ord)_[LR]_[^_]+"
    r"|cmp_doc|cmp_(?:from|to)_[^_]+|lk_(?:src|dst|rel|note)|instr|incl_src)$"
)


def keep_widget_state() -> None:
    ss = st.session_state
    for key in list(ss.keys()):
        if isinstance(key, str) and _KEEP.match(key):
            ss[key] = ss[key]


# -------------------------------------------------------------- mensagens
def flash(kind: str, message: str) -> None:
    st.session_state["flash"].append((kind, message))


def show_flash() -> None:
    for kind, message in st.session_state["flash"]:
        st.toast(message, icon={"ok": "✅", "warn": "⚠️", "err": "❌"}.get(kind, "ℹ️"))
    st.session_state["flash"] = []


def fresh(nonce: str | None) -> bool:
    """True só na primeira vez que um evento de componente (identificado pelo nonce) aparece."""
    seen = st.session_state["seen"]
    if not nonce or nonce in seen:
        return False
    seen.add(nonce)
    return True


# --------------------------------------------------------------- seleção
def set_selection(side: str, doc_id: str, anchor: Anchor) -> str:
    """Guarda a seleção da coluna. Cada coluna tem a sua, mesmo com o mesmo arquivo e a mesma versão nas duas: dá
    para comentar dois trechos ao mesmo tempo e ligar um ao outro. A da esquerda vira a origem do link; a da
    direita, o destino."""
    nonce = new_nonce()
    st.session_state["selection"][side] = {"doc": doc_id, "anchor": anchor.to_dict(), "nonce": nonce}
    request("lk_src" if side == "L" else "lk_dst", f"sel:{side}")
    return nonce


def get_selection(side: str, doc_id: str | None = None) -> tuple[Anchor, str] | None:
    """(âncora, nonce) da seleção da coluna; com ``doc_id``, só se ela for desse documento."""
    item = st.session_state["selection"].get(side)
    if not item or (doc_id is not None and item["doc"] != doc_id):
        return None
    return Anchor.from_dict(item["anchor"]), item["nonce"]


def selection_doc(side: str) -> str | None:
    """Documento da seleção da coluna, ou ``None``."""
    item = st.session_state["selection"].get(side)
    return item["doc"] if item else None


def clear_selection(side: str) -> None:
    st.session_state["selection"].pop(side, None)


# ------------------------------------------------------------------ foco
def set_focus(doc_id: str, file: str, line: int, ann_id: str | None = None,
              at: dict[int, tuple[str, int]] | None = None) -> None:
    """Leva as colunas do documento a um arquivo e linha. ``at`` dá o lugar em cada versão (📍 Ir com versões
    diferentes lado a lado); com ele, uma versão que não está em ``at`` não se move."""
    st.session_state["focus"] = {"doc": doc_id, "file": file, "line": int(line), "at": at or {},
                                 "nonce": new_nonce()}
    if ann_id is not None:
        st.session_state["focus_ann"] = ann_id


def focus_in(doc_id: str, version: int) -> tuple[str, int, str] | None:
    """(arquivo, linha, nonce) do foco numa versão do documento, ou ``None``."""
    focus = st.session_state.get("focus")
    if not focus or focus["doc"] != doc_id:
        return None
    at = focus.get("at")
    if at:
        if version not in at:
            return None
        file, line = at[version]
    else:
        file, line = focus["file"], focus["line"]
    return file, int(line), focus["nonce"]
