"""Montagem da página: barra lateral, navegação e abas."""

from __future__ import annotations

import streamlit as st

from marga.core.workspace import MargaError
from marga.ui import pages, review, sidebar, state

NAV = ["Revisão", "Links", "Comparar versões", "Rodadas"]

_CSS = """<style>
[data-testid="stMainBlockContainer"], .block-container {padding-top: 4rem; padding-bottom: 3rem;}
/* Revisão com um documento só: a coluna da seleção e das anotações fica visível enquanto a página rola. */
[data-testid="stColumn"]:has(.st-key-mg_side) {
  position: sticky; top: 4rem; align-self: flex-start; max-height: calc(100vh - 5rem); overflow-y: auto;
}
/* Revisão só com o documento (Anotações ao lado desligado): a seleção vira um cartão no canto inferior direito,
   por cima do documento, sem tirar largura dele. */
.st-key-mg_float {
  position: fixed; right: 1.5rem; bottom: 1.5rem; z-index: 1000; width: min(30rem, calc(100vw - 3rem));
  max-height: calc(100vh - 6rem); overflow-y: auto; border-radius: 0.5rem; box-shadow: 0 0.5rem 2rem rgba(0, 0, 0, 0.35);
}
/* O cartão precisa do fundo do tema, que só o stApp tem (o Streamlit não o expõe em CSS): as camadas entre os dois
   herdam a cor, a mesma que já aparece atrás delas, e o cartão fica opaco no tema claro e no escuro. */
[data-testid="stApp"] *:has(.st-key-mg_float), .st-key-mg_float {background-color: inherit;}
/* A dica "⌘+Enter to apply" do Streamlit vai para uma faixa logo abaixo da caixa de texto, e não para cima do
   texto. A faixa fica sempre reservada: nada pula quando a dica aparece. */
[data-testid="stTextArea"] {padding-bottom: 1.25rem;}
[data-testid="stTextArea"] [data-testid="InputInstructions"] {bottom: 0;}
</style>"""


def run(default_workspace: str) -> None:
    state.init()
    state.keep_widget_state()
    state.apply_pending()
    st.markdown(_CSS, unsafe_allow_html=True)
    ws = sidebar.render(default_workspace)

    ss = st.session_state
    if ss.get("nav") not in NAV:
        ss["nav"] = NAV[0]
    head = st.columns([2, 8], vertical_alignment="center")
    head[0].markdown("#### 🖍️ marga")
    nav = head[1].segmented_control("Seção", NAV, key="nav", label_visibility="collapsed") or NAV[0]
    state.show_flash()
    if ws is None:
        st.info("Escolha a pasta do workspace na barra lateral.")
        return
    try:
        if nav == "Revisão":
            review.render(ws)
        elif nav == "Links":
            pages.render_links(ws)
        elif nav == "Comparar versões":
            pages.render_compare(ws)
        else:
            pages.render_rounds(ws)
    except MargaError as exc:
        st.error(str(exc))
