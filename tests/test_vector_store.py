"""Real embedded Chroma persistence, index reuse and encoder isolation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_harness.rag.vector_store import ChromaKnowledge
from test_rag_retrieval import corpus


class Encoder:
    dimension = 2
    identity = "deterministic-test-v1"

    def __init__(self):
        self.documents = 0

    def encode(self, texts, *, batch_size):
        if len(texts) > 1:
            self.documents += 1
        return [[1.0, 0.0] if "aTrust" in text else [0.0, 1.0] for text in texts]


class VectorStoreTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.data, self.encoder = corpus(), Encoder()

    def test_reopens_without_reencoding_documents_or_duplicate_import(self):
        first = ChromaKnowledge(self.data, self.encoder, self.root)
        second = ChromaKnowledge(self.data, self.encoder, self.root)
        self.assertEqual(self.encoder.documents, 1)
        self.assertEqual(second.collection.count(), len(self.data.evidence))
        self.assertEqual(second.search("aTrust", top_k=1)[0].evidence.id, self.data.evidence[2].id)
        self.assertEqual(first.collection.name, second.collection.name)

    def test_changed_encoder_uses_an_independent_collection(self):
        first = ChromaKnowledge(self.data, self.encoder, self.root)
        self.encoder.identity = "test-v2"
        second = ChromaKnowledge(self.data, self.encoder, self.root)
        self.assertNotEqual(first.collection.name, second.collection.name)
        self.assertEqual(self.encoder.documents, 2)

    def test_failed_import_can_be_rebuilt(self):
        first = ChromaKnowledge(self.data, self.encoder, self.root)
        first.collection.delete(ids=[self.data.evidence[0].id])
        second = ChromaKnowledge(self.data, self.encoder, self.root)
        self.assertEqual(second.collection.count(), len(self.data.evidence))
        self.assertEqual(self.encoder.documents, 2)

    def test_invalid_query_is_rejected_before_encoding(self):
        store = ChromaKnowledge(self.data, self.encoder, self.root)
        for query, k in [(" ", 8), ("x", 0)]:
            with self.assertRaises(ValueError):
                store.search(query, top_k=k)
