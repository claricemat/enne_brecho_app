"""Mantém o login, as abas abertas e a conexão com o app.

Recarregar a página (ou voltar para ela pelo navegador, ou a internet cair por muito
tempo) cria uma sessão nova no Streamlit, sem nada da anterior. Para ela continuar de
onde estava:
- o navegador guarda um comprovante assinado (sessionStorage: vale só para aquela
  guia e some quando ela é fechada). Ele não contém a senha;
- o servidor guarda, na memória, quais abas estavam abertas. Se o app reiniciar,
  o login continua valendo, mas as abas voltam ao começo.
O comprovante vence depois de VALIDADE sem recarregar e deixa de valer se a senha
do usuário mudar nos Secrets.

Página parada por alguns minutos: a conexão com o servidor pode morrer sem o navegador
perceber, e aí os cliques não fazem nada (parece que o sistema travou). Por isso
vigiar_conexao() faz o navegador dar sinal de vida de tempos em tempos e refazer a
conexão quando não há resposta.
"""

import base64
import copy
import hashlib
import hmac
import json
import secrets
import time

import streamlit as st

VALIDADE = 12 * 60 * 60  # segundos

_JS = """
const CHAVE = "enne_sessao";
export default function ({ data, setStateValue }) {
    let guardado = "";
    try {
        if (data.acao === "gravar") sessionStorage.setItem(CHAVE, data.comprovante);
        if (data.acao === "limpar") sessionStorage.removeItem(CHAVE);
        guardado = sessionStorage.getItem(CHAVE) || "";
    } catch (e) { /* navegador sem armazenamento: segue pedindo o login */ }
    if (data.acao === "ler") setStateValue("resposta", { comprovante: guardado });
}
"""

# Roda no navegador. Sinal a cada 20 s com a página parada. Se ficar 10 s sem resposta,
# fecha a conexão morta; o Streamlit abre outra sozinho e continua a mesma sessão.
_JS_VIGIA = """
if (!window.__enneVigia) {
    const v = window.__enneVigia = { conexao: null, resposta: Date.now(), sinal: 0, enviar: null };
    const enviarOriginal = WebSocket.prototype.send;
    WebSocket.prototype.send = function (...args) {
        if (this !== v.conexao && this.url.includes("_stcore/stream")) {
            v.conexao = this;
            v.sinal = 0;
            v.resposta = Date.now();
            this.addEventListener("message", () => { v.resposta = Date.now(); v.sinal = 0; });
        }
        return enviarOriginal.apply(this, args);
    };
    const refazer = async (morta) => {
        const inicio = Date.now();
        if (!morta || morta.readyState !== WebSocket.OPEN) return;
        // as outras conexões do navegador com o servidor costumam ter morrido junto:
        // estas chamadas curtas as descartam, senão a reconexão tentaria uma por uma
        const saude = morta.url.replace(/^ws/, "http").replace("_stcore/stream", "_stcore/health");
        await Promise.allSettled(Array.from({ length: 6 }, (_, i) =>
            fetch(saude + "?v=" + Date.now() + i, { cache: "no-store", signal: AbortSignal.timeout(2000) })));
        if (morta.readyState !== WebSocket.OPEN || v.resposta > inicio) return;  // voltou sozinha
        // o navegador só avisaria o fechamento minutos depois (espera a resposta do
        // servidor): avisa já, e ignora o aviso atrasado
        morta.close();
        morta.dispatchEvent(new CloseEvent("close", { code: 1006 }));
        morta.addEventListener("close", (e) => e.stopImmediatePropagation(), { capture: true });
    };
    const conferir = () => {
        const app = document.querySelector('[data-testid="stApp"]');
        const ocupado = app && app.dataset.testScriptState === "running";
        if (!v.enviar || ocupado) return;
        const agora = Date.now();
        if (!v.sinal) {
            if (agora - v.resposta > 20000) { v.sinal = agora; v.enviar(); }
        } else if (agora - v.sinal > 10000) {
            v.sinal = 0;
            v.resposta = agora - 1;
            refazer(v.conexao);
        }
    };
    setInterval(conferir, 2000);
    document.addEventListener("visibilitychange", conferir);
    window.addEventListener("focus", conferir);
}
export default function ({ setTriggerValue }) {
    const enviar = () => setTriggerValue("sinal", Date.now());
    window.__enneVigia.enviar = enviar;
    return () => { if (window.__enneVigia.enviar === enviar) window.__enneVigia.enviar = null; };
}
"""

_vigia = st.components.v2.component("enne_vigia", html="<span></span>", js=_JS_VIGIA)
_navegador = st.components.v2.component("enne_sessao", html="<span></span>", js=_JS)


def _chave_assinatura(usuario):
    """Muda junto com a senha do usuário. None se o usuário não existe mais."""
    hash_senha = st.secrets.get("auth_users", {}).get(usuario)
    if not hash_senha:
        return None
    return hashlib.sha256(f"{st.secrets['DATABASE_URL']}|{hash_senha}".encode()).digest()


def _assinar(corpo, chave):
    return hmac.new(chave, corpo.encode(), hashlib.sha256).hexdigest()


def _criar_comprovante(usuario, sid):
    dados = json.dumps({"u": usuario, "s": sid, "v": int(time.time()) + VALIDADE})
    corpo = base64.urlsafe_b64encode(dados.encode()).decode()
    return f"{corpo}.{_assinar(corpo, _chave_assinatura(usuario))}"


def _ler_comprovante(comprovante):
    """(usuario, sid) de um comprovante válido; None para qualquer outra coisa."""
    try:
        corpo, assinatura = comprovante.split(".")
        dados = json.loads(base64.urlsafe_b64decode(corpo))
        usuario, sid, vence = dados["u"], dados["s"], dados["v"]
        chave = _chave_assinatura(usuario)
        if chave and hmac.compare_digest(assinatura, _assinar(corpo, chave)) and vence > time.time():
            return usuario, sid
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


@st.cache_resource
def _abas_guardadas():
    """{sid: (quando, estado da navegação)}, compartilhado entre as sessões."""
    return {}


def _falar_com_navegador(acao, comprovante=""):
    with st.container(key="sessao_navegador"):
        return _navegador(
            key="_sessao_navegador", data={"acao": acao, "comprovante": comprovante},
            on_resposta_change=lambda: None,
        )


def entrar(usuario):
    """Marca a sessão como autenticada (chame depois de conferir a senha)."""
    st.session_state.autenticado = True
    st.session_state.usuario = usuario
    st.session_state["_sid"] = secrets.token_urlsafe(16)
    st.session_state.pop("_saiu", None)


def sair():
    """Limpa tudo: as abas abertas e o que estava digitado são de quem saiu."""
    _abas_guardadas().pop(st.session_state.get("_sid"), None)
    st.session_state.clear()
    st.session_state["_saiu"] = True


def retomar():
    """Tenta continuar a sessão de antes de recarregar. Devolve True se conseguiu,
    False se é para pedir o login e None enquanto o navegador ainda não respondeu."""
    if st.session_state.get("_saiu"):
        _falar_com_navegador("limpar")
        return False
    resposta = _falar_com_navegador("ler").get("resposta")
    if resposta is None:
        return None
    lido = _ler_comprovante(resposta.get("comprovante"))
    if not lido:
        return False
    usuario, sid = lido
    st.session_state.autenticado = True
    st.session_state.usuario = usuario
    st.session_state["_sid"] = sid
    guardado = _abas_guardadas().get(sid)
    if guardado:
        # cópia: uma guia duplicada no navegador não mexe nas abas da outra
        st.session_state["_nav"] = copy.deepcopy(guardado[1])
    return True


def manter():
    """Com o login feito: renova o comprovante no navegador."""
    if "_comprovante" not in st.session_state:
        st.session_state["_comprovante"] = _criar_comprovante(st.session_state.usuario, st.session_state["_sid"])
    _falar_com_navegador("gravar", st.session_state["_comprovante"])


@st.fragment
def vigiar_conexao():
    """É um fragment: o sinal de vida refaz só esta peça vazia, nenhuma aba."""
    with st.container(key="sessao_vigia"):
        _vigia(key="_sessao_vigia", on_sinal_change=lambda: None)


def guardar_abas(nav):
    """Guarda o estado da navegação. É o próprio dicionário da sessão, então trocas
    de aba feitas depois já ficam guardadas também."""
    guardadas = _abas_guardadas()
    agora = time.time()
    guardadas[st.session_state["_sid"]] = (agora, nav)
    for sid, (quando, _) in list(guardadas.items()):
        if agora - quando > VALIDADE:
            guardadas.pop(sid, None)
