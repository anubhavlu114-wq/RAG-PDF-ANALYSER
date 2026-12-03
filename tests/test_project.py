"""What the terminal version does, so that code shared with the web version can be changed safely."""
import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.vectorstores import InMemoryVectorStore

import project
from fakes import ScriptedLLM, WordEmbeddings

PASSAGES = [
    "The library closes at nine in the evening.",
    "The roses are watered every Tuesday.",
    "Membership costs two hundred rupees a year.",
    "The annual picnic is held at the river.",
    "Books may be borrowed for three weeks.",
    "The gate key is kept in the office.",
    "Bicycles are parked behind the hall.",
]


@pytest.fixture
def store():
    return InMemoryVectorStore.from_texts(PASSAGES, WordEmbeddings())


def passages_in(request):
    """The passages in a request to the AI, in the order they were given."""
    _, system_prompt = request[0]
    return sorted((p for p in PASSAGES if p in system_prompt), key=system_prompt.index)


def test_first_question_is_searched_as_typed(store):
    llm = ScriptedLLM(replies=[["Every Tuesday."]])

    answer = project.ask_question("When are the roses watered?", store, llm, [])

    assert answer == "Every Tuesday."
    [request] = llm.requests
    assert [kind for kind, _ in request] == ["system", "human"]
    assert "Use the following pieces of retrieved context" in request[0][1]
    assert request[-1] == ("human", "When are the roses watered?")
    assert len(passages_in(request)) == 5
    assert passages_in(request)[0] == "The roses are watered every Tuesday."


def test_follow_up_is_rephrased_before_searching(store):
    llm = ScriptedLLM(replies=[["When does the library close?"], ["At nine."]])
    history = [HumanMessage("When are the roses watered?"), AIMessage("Every Tuesday.")]

    answer = project.ask_question("And when does it close?", store, llm, history)

    assert answer == "At nine."
    rephrase, final = llm.requests
    chat = [("human", "When are the roses watered?"), ("ai", "Every Tuesday."), ("human", "And when does it close?")]
    assert "formulate a standalone question" in rephrase[0][1]
    assert rephrase[1:] == chat
    assert final[1:] == chat
    assert passages_in(final)[0] == "The library closes at nine in the evening."


def test_errors_come_back_as_text(store):
    llm = ScriptedLLM(replies=[[TimeoutError("Request timed out.")]])

    answer = project.ask_question("When are the roses watered?", store, llm, [])

    assert answer == "⚠️ Error aaya: Request timed out."


def test_passages_can_be_fetched_without_answering(store):
    llm = ScriptedLLM()

    docs = project.find_passages("When are the roses watered?", store, llm, [])

    assert len(docs) == 5
    assert docs[0].page_content == "The roses are watered every Tuesday."
    assert llm.requests == []


def test_final_prompt_can_be_built_without_answering(store):
    llm = ScriptedLLM()
    docs = project.find_passages("When are the roses watered?", store, llm, [])
    history = [HumanMessage("Hello"), AIMessage("Hi")]

    messages = project.build_qa_prompt("When are the roses watered?", docs, history).to_messages()

    sent = [(message.type, message.content) for message in messages]
    assert sent[1:] == [("human", "Hello"), ("ai", "Hi"), ("human", "When are the roses watered?")]
    assert passages_in(sent) == [doc.page_content for doc in docs]


def test_ai_settings(monkeypatch):
    monkeypatch.setenv("YANTRA_API_KEY", "test-key")
    monkeypatch.setenv("YANTRA_BASE_URL", "http://127.0.0.1:9/v1")

    llm = project.get_llm()

    assert llm.model_name == "gpt-4o-mini"
    assert llm.temperature == 0
    assert llm.max_retries == 0
    assert llm.request_timeout == 20
    assert llm.openai_api_key.get_secret_value() == "test-key"
    assert llm.openai_api_base == "http://127.0.0.1:9/v1"
