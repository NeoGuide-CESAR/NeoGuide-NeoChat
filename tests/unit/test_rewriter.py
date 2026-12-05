"""Testes unitários para o módulo de reescrita contextual de queries multi-turn (FEAT-08)."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from lumi.core.config import Settings
from lumi.rag.rewriter import QueryRewriter


@pytest.fixture
def mock_llm() -> MagicMock:
    """Fixture com mock de BaseChatModel suportando ainvoke."""
    llm = MagicMock()
    llm.ainvoke = AsyncMock()
    return llm


@pytest.fixture
def sample_chat_history() -> list[HumanMessage | AIMessage]:
    """Fixture com histórico prévio de diálogo técnico."""
    return [
        HumanMessage(content="Qual o critério para ramais de entrada segundo a DIS-NOR-030?"),
        AIMessage(
            content="Segundo a DIS-NOR-030, item 5.2, os ramais devem suportar a demanda calculada com condutores de cobre."
        ),
    ]


class TestQueryRewriterBypass:
    """Testes de bypass do QueryRewriter sem chamada à LLM."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("empty_history", [None, []])
    async def test_bypass_on_first_turn(
        self,
        mock_llm: MagicMock,
        empty_history: list | None,
    ) -> None:
        """Garante bypass imediato no 1º turno (sem histórico prévio), sem acionar a LLM."""
        rewriter = QueryRewriter(llm=mock_llm)
        query = "Como calcular a demanda de um edifício?"

        result = await rewriter.rewrite(query=query, chat_history=empty_history)

        assert result == query
        mock_llm.ainvoke.assert_not_called()

    @pytest.mark.asyncio
    async def test_bypass_when_rewriter_disabled(
        self,
        mock_llm: MagicMock,
        sample_chat_history: list,
    ) -> None:
        """Garante bypass quando a flag query_rewriter_enabled=False nas configurações."""
        settings = Settings(query_rewriter_enabled=False)
        rewriter = QueryRewriter(llm=mock_llm, settings=settings)
        query = "E se o ramal for aéreo?"

        result = await rewriter.rewrite(query=query, chat_history=sample_chat_history)

        assert result == query
        mock_llm.ainvoke.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("empty_query", ["", "   ", "\t \n "])
    async def test_bypass_empty_or_whitespace_query(
        self,
        mock_llm: MagicMock,
        sample_chat_history: list,
        empty_query: str,
    ) -> None:
        """Garante bypass defensivo para query vazia ou whitespace sem invocar a LLM."""
        rewriter = QueryRewriter(llm=mock_llm)

        result = await rewriter.rewrite(query=empty_query, chat_history=sample_chat_history)

        assert result == empty_query.strip()
        mock_llm.ainvoke.assert_not_called()


class TestQueryRewriterExecution:
    """Testes de execução contextual e fallback do QueryRewriter."""

    @pytest.mark.asyncio
    async def test_rewrite_multi_turn_success(
        self,
        mock_llm: MagicMock,
        sample_chat_history: list,
    ) -> None:
        """Testa reescrita contextual bem-sucedida resolvendo anáforas e normas."""
        rewritten_expected = (
            "Qual o critério para ramal aéreo segundo a norma DIS-NOR-030 da Neoenergia?"
        )
        mock_response = MagicMock()
        mock_response.content = rewritten_expected
        mock_llm.ainvoke.return_value = mock_response

        settings = Settings(query_rewriter_enabled=True)
        rewriter = QueryRewriter(llm=mock_llm, settings=settings)
        query = "E se o ramal for aéreo?"

        result = await rewriter.rewrite(query=query, chat_history=sample_chat_history)

        assert result == rewritten_expected
        mock_llm.ainvoke.assert_called_once()

    @pytest.mark.asyncio
    async def test_rewrite_fallback_on_llm_exception(
        self,
        mock_llm: MagicMock,
        sample_chat_history: list,
    ) -> None:
        """Testa fallback gracioso para a query original quando a LLM levanta exceção."""
        mock_llm.ainvoke.side_effect = RuntimeError("Conexão com Gemini/Claude falhou")

        settings = Settings(query_rewriter_enabled=True)
        rewriter = QueryRewriter(llm=mock_llm, settings=settings)
        query = "Qual tabela utilizar para esse caso?"

        result = await rewriter.rewrite(query=query, chat_history=sample_chat_history)

        # Deve retornar a query original limpa sem propagar a exceção
        assert result == query.strip()
        mock_llm.ainvoke.assert_called_once()

    @pytest.mark.asyncio
    async def test_rewrite_strips_enclosing_quotes_and_whitespace(
        self,
        mock_llm: MagicMock,
        sample_chat_history: list,
    ) -> None:
        """Garante que aspas extras geradas pelo modelo sejam sanitizadas."""
        mock_response = MagicMock()
        mock_response.content = '  "Qual a proteção para ramal subterrâneo na DIS-NOR-030?" \n'
        mock_llm.ainvoke.return_value = mock_response

        rewriter = QueryRewriter(llm=mock_llm)
        query = "E se for subterrâneo?"

        result = await rewriter.rewrite(query=query, chat_history=sample_chat_history)

        assert result == "Qual a proteção para ramal subterrâneo na DIS-NOR-030?"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("empty_response", ["", "   ", '""', "''"])
    async def test_rewrite_empty_llm_response_fallback(
        self,
        mock_llm: MagicMock,
        sample_chat_history: list,
        empty_response: str,
    ) -> None:
        """Garante fallback para query original quando a resposta da LLM é vazia ou apenas aspas."""
        mock_response = MagicMock()
        mock_response.content = empty_response
        mock_llm.ainvoke.return_value = mock_response

        rewriter = QueryRewriter(llm=mock_llm)
        query = "Qual a seção mínima?"

        result = await rewriter.rewrite(query=query, chat_history=sample_chat_history)

        assert result == query

    @pytest.mark.asyncio
    async def test_rewrite_parses_gemini3_block_list_ignoring_thinking(
        self,
        mock_llm: MagicMock,
        sample_chat_history: list,
    ) -> None:
        """Extrai texto útil de resposta em blocos Gemini 3+ ignorando blocos thinking."""
        mock_response = MagicMock()
        mock_response.content = [
            {"type": "thinking", "thinking": "Desambiguando pergunta sobre ramal aéreo..."},
            {
                "type": "text",
                "text": '"Qual o dimensionamento de ramal aéreo na DIS-NOR-030?"',
                "extras": {"signature": "sig-rewriter"},
            },
        ]
        mock_llm.ainvoke.return_value = mock_response

        rewriter = QueryRewriter(llm=mock_llm)
        result = await rewriter.rewrite(query="E se for aéreo?", chat_history=sample_chat_history)

        assert result == "Qual o dimensionamento de ramal aéreo na DIS-NOR-030?"

    def test_rewriter_uses_fast_llm_chain_by_default(self) -> None:
        """Sem LLM injetada, QueryRewriter resolve cadeia iniciando em gemini-3.5-flash-lite."""
        settings = Settings(
            _env_file=None,
            default_llm_provider="gemini",
            gemini_api_key="mock-gemini-key",
        )
        rewriter = QueryRewriter(settings=settings)
        assert isinstance(rewriter.llm, ChatGoogleGenerativeAI)
        assert rewriter.llm.model == "gemini-3.5-flash-lite"

    @pytest.mark.asyncio
    async def test_rewrite_limits_history_to_last_4_messages_and_truncates_long_ai_message(
        self,
        mock_llm: MagicMock,
    ) -> None:
        """Limita histórico aos últimos 4 itens e trunca AIMessage > 300 chars sem mutar originais."""
        mock_response = MagicMock()
        mock_response.content = "Consulta contextualizada sobre DIS-NOR-030"
        mock_llm.ainvoke.return_value = mock_response

        long_ai_text = "A" * 298 + "   " + "B" * 100
        short_ai_text = "Resposta curta dentro do limite."
        chat_history = [
            HumanMessage(content="Turno 1 humano (deve ficar fora)"),
            AIMessage(content="Turno 1 IA (deve ficar fora)"),
            HumanMessage(content="Turno 2 humano"),
            AIMessage(content=long_ai_text),
            HumanMessage(content="Turno 3 humano"),
            AIMessage(content=short_ai_text),
        ]

        rewriter = QueryRewriter(llm=mock_llm, settings=Settings(query_rewriter_enabled=True))
        result = await rewriter.rewrite(query="E no caso de 40 unidades?", chat_history=chat_history)

        assert result == "Consulta contextualizada sobre DIS-NOR-030"
        sent_messages = mock_llm.ainvoke.call_args.args[0]
        # SystemMessage + 4 últimos itens do histórico + HumanMessage da pergunta atual
        assert len(sent_messages) == 6
        history_sent = sent_messages[1:5]
        assert history_sent[0].content == "Turno 2 humano"
        assert isinstance(history_sent[1], AIMessage)
        assert history_sent[1].content == ("A" * 298) + "..."
        assert history_sent[2].content == "Turno 3 humano"
        assert history_sent[3].content == short_ai_text

        # Garante que os objetos originais de chat_history não foram mutados
        assert len(chat_history) == 6
        assert chat_history[3].content == long_ai_text
