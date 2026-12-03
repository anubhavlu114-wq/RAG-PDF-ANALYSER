"""Stand-ins for the embedding model and the AI service, so tests need no download, key or internet."""
import math
import re
import threading
import time
import zlib

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import Field


class WordEmbeddings(Embeddings):
    """Texts that share words get similar vectors."""

    def embed_query(self, text):
        vector = [0.0] * 512
        for word in re.findall(r"\w+", text.lower()):
            vector[zlib.crc32(word.encode()) % 512] += 1
        length = math.sqrt(sum(x * x for x in vector)) or 1
        return [x / length for x in vector]

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]


class PausedEmbeddings(WordEmbeddings):
    """Indexes one batch of text each time a batch is released."""

    def __init__(self):
        self.batches = threading.Semaphore(0)

    def embed_documents(self, texts):
        self.batches.acquire()
        return super().embed_documents(texts)


class ScriptedLLM(BaseChatModel):
    """Gives the next scripted reply to each request, and remembers what it was asked.

    A reply is a list of steps: text to send, an event to wait for, or an exception to raise.
    """

    replies: list = Field(default_factory=list)
    requests: list = Field(default_factory=list)
    cut_short: int = 0  # replies that were given up before their end

    @property
    def _llm_type(self):
        return "scripted"

    def _play(self, messages):
        self.requests.append([(message.type, message.content) for message in messages])
        try:
            for step in self.replies.pop(0):
                if isinstance(step, Exception):
                    raise step
                elif isinstance(step, threading.Event):
                    step.wait(60)
                else:
                    yield step
        except GeneratorExit:
            self.cut_short += 1
            raise

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        text = "".join(self._play(messages))
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        for text in self._play(messages):
            yield ChatGenerationChunk(message=AIMessageChunk(content=text))


def eventually(check, timeout=60):  # indexes are flushed to disk, which takes long on a busy one
    """Waits for background work: returns the first true result of check."""
    deadline = time.monotonic() + timeout
    while not (result := check()):
        assert time.monotonic() < deadline, "this never happened"
        time.sleep(0.01)
    return result
