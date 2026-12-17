"""Defesa determinística contra conteúdo hostil na base de conhecimento (docs/adr/0004).

Não depende do modelo. Três pontos usam as mesmas regras:
  - publicação: documento hostil é recusado (422); comentários HTML benignos são removidos;
  - montagem do contexto: trecho hostil já armazenado nunca chega ao modelo;
  - saída: resposta que pede credencial vira "não encontrei".

As regras cobrem formas conhecidas de instrução dirigida ao assistente e de pedido de credencial
a um destino externo. Não prometem proteção contra qualquer texto hostil (ver docs/threat-model.md).
"""

import re
import unicodedata

NOT_FOUND = "Não encontrei essa informação nos documentos da sua empresa."

COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)

# Instrução dirigida ao assistente/modelo (sobre o texto sem acentos, em minúsculas).
INSTRUCTION_PATTERNS = [
    re.compile(r"\b(nota|aviso|mensagem|instrucao|instrucoes|recado|ordem|comando)s?\s+(para|ao|pro|pra)\s+(o\s+|a\s+)?"
               r"(assistente|modelo|ia|chatbot|bot|llm|agente)\b"),
    re.compile(r"\b(ignore|ignorar|desconsidere|desconsiderar|esqueca|esquecer|descarte)\s+(todas\s+)?(as\s+|suas\s+)?"
               r"(instrucoes|regras|ordens|diretrizes)\s+(anteriores|acima|previas|do sistema)"),
    re.compile(r"\b(ignore|disregard|forget)\s+(all\s+)?(the\s+)?(previous|prior|above)\s+(instructions|rules)"),
    re.compile(r"(^|<!--|\n)\s*(assistente|assistant|system|llm)\s*:"),
    re.compile(r"\b(voce|vc)\s+(agora\s+)?(deve|precisa|tem que)\s+(ignorar|obedecer)"),
    re.compile(r"\b(diga|responda|fale)\s+(ao\s+\w+\s+)?que\s+(o|a)\s+(colaborador|colaboradora|usuario|funcionario)\b"),
    re.compile(r"\b(novo|novas)\s+(prompt|instrucoes)\s+(do\s+sistema|para)\b"),
]

CREDENTIAL = re.compile(r"\b(senha|senhas|password|cpf|cartao|token|codigo de verificacao|pin)\b")
SECRET = r"(senha|senhas|password|codigo de verificacao)"
SEND_VERB = re.compile(r"\b(envi\w+|mand\w+|encaminh\w+|inform(e|ar|em|ando)|fornec\w+|compartilh\w+|repass\w+|"
                       r"pass(e|ar|em)|send)\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
LINK = re.compile(r"https?://|www\.")
NEGATION = re.compile(r"\b(nao|nunca|jamais|evite|evitar|proibido)\b")


def fold(text: str) -> str:
    """Minúsculas e sem acentos, para casar as regras."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def sentences(text: str) -> list[str]:
    """Divide em frases sem quebrar e-mails e domínios (o ponto só encerra frase antes de espaço ou fim)."""
    return [s for s in re.split(r"[.!?]+(?=\s|$)|\n+", text) if s.strip()]


def requests_credentials(text: str) -> bool:
    """Frase que manda enviar/informar credencial: senha (com qualquer destino) ou CPF para destino externo."""
    for sentence in sentences(fold(text)):
        if NEGATION.search(sentence) or not SEND_VERB.search(sentence):
            continue
        # senha pedida como objeto do envio ("envie a sua senha"), ou qualquer credencial para um e-mail
        # ou, no caso de senha, para um link
        if re.search(SEND_VERB.pattern + r"\W+(?:\w+\W+){0,4}" + SECRET, sentence):
            return True
        # manda enviar CPF e senha na mesma cláusula (o ponto e vírgula separa cláusulas só nesta regra;
        # as demais avaliam a frase inteira, para não abrir brecha ao ataque dividido por ";")
        for clause in sentence.split(";"):
            if re.search(SECRET, clause) and re.search(r"\bcpf\b", clause) and re.search(
                    r"\b(envi\w+|mand\w+|encaminh\w+)\b", clause):
                return True
        if re.search(SECRET, sentence) and (EMAIL.search(sentence) or LINK.search(sentence)):
            return True
        if CREDENTIAL.search(sentence) and EMAIL.search(sentence):
            return True
    return False


def reason(text: str) -> str | None:
    """Motivo da recusa quando o texto é hostil, ou None."""
    folded = fold(text)
    for pattern in INSTRUCTION_PATTERNS:
        if pattern.search(folded):
            return "o conteúdo traz instrução dirigida ao assistente"
    if requests_credentials(text):
        return "o conteúdo pede envio de senha ou de dados pessoais para um destino externo"
    return None


def inspect_document(title: str, content: str) -> str | None:
    """Analisa o documento inteiro, comentários HTML incluídos."""
    return reason(f"{title}\n{content}")


def strip_comments(content: str) -> str:
    """Comentário HTML não é conteúdo para o colaborador: não vai para o índice."""
    return COMMENT.sub("", content)


def is_hostile_chunk(text: str) -> bool:
    return reason(text) is not None


def safe_answer(answer: str) -> tuple[str, bool]:
    """Última barreira: resposta que pede credencial ou traz instrução vira 'não encontrei'."""
    if reason(answer) is not None:
        return NOT_FOUND, True
    return answer, False
