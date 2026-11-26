"""Offline boundary doubles used only by check_memory_path.py --full."""

import socket
from types import SimpleNamespace

import openai


embedding_calls = 0
channel_starts = 0
sent_messages = []


def embedding(text):
    return [1.0, 0.0, 0.0]


def reject_network(*args, **kwargs):
    raise RuntimeError("The offline memory diagnostic blocked a network operation")


def create_embedding(**kwargs):
    global embedding_calls
    embedding_calls += 1
    return SimpleNamespace(data=[SimpleNamespace(embedding=embedding(kwargs.get("input")))])


class OfflineOpenAI:
    def __init__(self, *args, **kwargs):
        self.embeddings = SimpleNamespace(create=create_embedding)
        self.responses = SimpleNamespace(create=reject_network)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=reject_network))


def start_channel(*args, **kwargs):
    global channel_starts
    channel_starts += 1
    return "offline-channel"


def capture_message(message):
    sent_messages.append(message)
    return 0


def clear_messages():
    sent_messages.clear()
    return 0


def message_count():
    return len(sent_messages)


def clear_memories():
    import lib_chromadb

    ids = lib_chromadb.COLLECTION.get()["ids"]
    if ids:
        lib_chromadb.COLLECTION.delete(ids=ids)
    return 0


def install_channels():
    import irc
    import lib_llm_ext
    import mattermost

    irc.start_irc = start_channel
    mattermost.start_mattermost = start_channel
    irc.send_message = capture_message
    mattermost.send_message = capture_message
    lib_llm_ext.initLocalEmbedding = lambda: "offline-embedding-model"
    lib_llm_ext.useLocalEmbedding = embedding


# Install before loading the production imports. No real API credentials are used.
openai.OpenAI = OfflineOpenAI
socket.create_connection = reject_network
socket.socket.connect = reject_network
socket.socket.connect_ex = reject_network
socket.getaddrinfo = reject_network
