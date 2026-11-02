"""Pure rank-fusion behavior over synthetic evidence; no retrieval or models."""

from dataclasses import FrozenInstanceError
import unittest

from agent_harness.rag.hybrid import fuse_rankings
from agent_harness.rag.schema import Corpus, Hit
from test_rag_retrieval import corpus


class FusionTests(unittest.TestCase):
    def setUp(self):
        self.corpus = corpus()
        self.a, self.b, self.c, self.d = self.corpus.evidence

    def test_shared_evidence_gets_one_contribution_per_route(self):
        result = fuse_rankings(self.corpus, {
            "bm25": (Hit(self.a, 10000), Hit(self.b, 1)),
            "bge-m3": (Hit(self.b, 0.9), Hit(self.c, 0.8)),
        })
        self.assertEqual([row.hit.evidence.id for row in result], [self.b.id, self.a.id, self.c.id])
        self.assertAlmostEqual(result[0].hit.score, 1 / 61 + 1 / 62)
        self.assertEqual([(c.route, c.rank, c.raw_score) for c in result[0].contributions],
                         [("bge-m3", 1, 0.9), ("bm25", 2, 1)])
        self.assertAlmostEqual(result[0].contributions[0].rrf_score, 1 / 61)
        self.assertAlmostEqual(result[0].contributions[1].rrf_score, 1 / 62)

    def test_raw_score_scale_does_not_change_fused_order_or_score(self):
        first = fuse_rankings(self.corpus, {
            "bm25": (Hit(self.a, 1e20), Hit(self.b, 1e10)),
            "bge-m3": (Hit(self.b, 0.9), Hit(self.a, 0.1)),
        })
        second = fuse_rankings(self.corpus, {
            "bm25": (Hit(self.a, 2), Hit(self.b, 1)),
            "bge-m3": (Hit(self.b, -0.1), Hit(self.a, -0.9)),
        })
        self.assertEqual(tuple(row.hit for row in first), tuple(row.hit for row in second))
        self.assertNotEqual(first[0].contributions, second[0].contributions)

    def test_ties_follow_corpus_order_rather_than_route_or_identifier_order(self):
        reversed_corpus = Corpus("reversed", tuple(reversed(self.corpus.evidence)))
        rankings = {"bm25": (Hit(self.a, 20),), "bge-m3": (Hit(self.d, 0.1),)}
        first = fuse_rankings(reversed_corpus, rankings)
        second = fuse_rankings(reversed_corpus, dict(reversed(tuple(rankings.items()))))
        self.assertEqual(first, second)
        self.assertEqual([row.hit.evidence.id for row in first], [self.d.id, self.a.id])

    def test_empty_or_missing_routes_add_no_phantom_contributions(self):
        self.assertEqual(fuse_rankings(self.corpus, {}), ())
        self.assertEqual(fuse_rankings(self.corpus, {"bm25": (), "bge-m3": ()}), ())
        single = {"bge-m3": (Hit(self.c, 0.5),)}
        self.assertEqual(fuse_rankings(self.corpus, single),
                         fuse_rankings(self.corpus, single | {"bm25": ()}))
        row, = fuse_rankings(self.corpus, single)
        self.assertEqual(len(row.contributions), 1)
        self.assertAlmostEqual(row.hit.score, 1 / 61)

    def test_zero_and_negative_finite_scores_still_participate(self):
        result = fuse_rankings(self.corpus, {"bge-m3": (Hit(self.c, 0), Hit(self.a, -0.8))})
        self.assertEqual([row.hit.evidence.id for row in result], [self.c.id, self.a.id])
        self.assertEqual(result[1].contributions[0].raw_score, -0.8)

    def test_duplicate_evidence_in_one_route_is_rejected_instead_of_double_counted(self):
        with self.assertRaisesRegex(ValueError, "Duplicate.*route"):
            fuse_rankings(self.corpus, {"bm25": (Hit(self.a, 2), Hit(self.a, 1))})

    def test_unknown_or_conflicting_evidence_cannot_be_merged_by_id_alone(self):
        for changed in [self.a.model_copy(update={"id": "Effffffffffffffff"}),
                        self.a.model_copy(update={"version": "different"}),
                        self.a.model_copy(update={"text": "Unrelated replacement text"})]:
            with self.subTest(evidence=changed), self.assertRaisesRegex(ValueError, "corpus"):
                fuse_rankings(self.corpus, {"bm25": (Hit(changed, 1),)})

    def test_equal_copies_use_canonical_corpus_evidence(self):
        copied = self.a.model_copy()
        self.assertIsNot(copied, self.a)
        result = fuse_rankings(self.corpus, {"bm25": (Hit(copied, 1),)})
        self.assertIs(result[0].hit.evidence, self.a)

    def test_ambiguous_duplicate_corpus_ids_are_rejected(self):
        invalid = Corpus("duplicate", (self.a, self.a.model_copy()))
        with self.assertRaisesRegex(ValueError, "Duplicate.*corpus"):
            fuse_rankings(invalid, {})

    def test_nonfinite_or_nonnumeric_raw_scores_are_rejected(self):
        for score in [float("nan"), float("inf"), -float("inf"), True, "0.5", 10 ** 1000]:
            with self.subTest(score=score), self.assertRaises(ValueError):
                fuse_rankings(self.corpus, {"bm25": (Hit(self.a, score),)})

    def test_rank_constant_uses_shared_positive_integer_validation(self):
        for value in [0, -1, True, 1.5, "60", None]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                fuse_rankings(self.corpus, {"bm25": (Hit(self.a, 1),)}, rank_constant=value)
        result = fuse_rankings(self.corpus, {"bm25": (Hit(self.a, 1),)}, rank_constant=1)
        self.assertEqual(result[0].hit.score, 0.5)

    def test_blank_route_names_are_rejected(self):
        for name in ["", "  "]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                fuse_rankings(self.corpus, {name: (Hit(self.a, 1),)})

    def test_inputs_and_prior_results_are_not_mutated_by_later_calls(self):
        hits = [Hit(self.a, 3), Hit(self.b, 2)]
        original = tuple(hits)
        result = fuse_rankings(self.corpus, {"bm25": hits})
        self.assertEqual(tuple(hits), original)
        fuse_rankings(self.corpus, {"bge-m3": (Hit(self.a, 0.8),)})
        hits.clear()
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0].contributions[0].route, "bm25")
        with self.assertRaises(FrozenInstanceError):
            setattr(result[0].contributions[0], "rank", 99)

    def test_all_union_candidates_are_retained_before_caller_cutoff(self):
        units = tuple(self.a.model_copy(update={"id": f"E{n:016x}"}) for n in range(12))
        source = Corpus("many", units)
        result = fuse_rankings(source, {"bm25": tuple(Hit(unit, 100 - n) for n, unit in enumerate(units))})
        self.assertEqual(len(result), 12)
        self.assertEqual(result[-1].contributions[0].rank, 12)
