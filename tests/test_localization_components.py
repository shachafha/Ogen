from contextlib import redirect_stdout
from io import StringIO
import math
from pathlib import Path
import tempfile
import unittest

from app.domain.localization.indexing import NodeFeatureIndexer
from app.domain.localization.json_utils import JsonResponseParser
from app.domain.localization.models import (
    DistanceEstimate,
    LocalizationRequest,
    NodeDescription,
    QueryDescription,
    ReasoningResult,
    RetrievalResult,
)
from app.domain.localization.pipeline import LocalizationPipeline
from app.domain.localization.reasoning import LocalizationReasoner
from app.domain.localization.retrieval import (
    HybridNodeRetriever,
    NodeFeatureRetriever,
    NodeImageRetriever,
    RetrievalConfig,
    build_feature_frequency_table,
    softmax_aggregate,
)
from tests.helpers import (
    FakeEmbedder,
    FakeMatch,
    FakeReasoningClient,
    FakeVectorIndex,
    description_payload,
    visual_feature,
)


class LocalizationComponentTests(unittest.TestCase):
    def test_json_parser_extracts_fenced_object(self):
        parsed = JsonResponseParser.parse_object(
            '```json\n{"identified_location": 7, "facing_direction": "north"}\n```'
        )

        self.assertEqual(parsed["identified_location"], 7)
        self.assertEqual(parsed["facing_direction"], "north")

    def test_softmax_aggregate_matches_existing_log_sum_exp_behavior(self):
        self.assertEqual(softmax_aggregate([]), float("-inf"))
        self.assertAlmostEqual(softmax_aggregate([0.2, 0.2]), math.log(2 + 1e-9))

    def test_feature_frequency_table_counts_prompt_feature_types(self):
        nodes = [
            NodeDescription(
                filename="node1_north.jpg",
                location=1,
                direction="north",
                description=description_payload(
                    visual_feature(feature_type="sign"),
                    visual_feature(feature_type="door"),
                ),
            ),
            NodeDescription(
                filename="node2_east.jpg",
                location=2,
                direction="east",
                description=description_payload(visual_feature(feature_type="sign")),
            ),
        ]

        self.assertEqual(build_feature_frequency_table(nodes), {"sign": 2, "door": 1})

    def test_indexer_uses_shared_floor_metadata_and_skips_empty_features(self):
        embedder = FakeEmbedder()
        index = FakeVectorIndex()
        node = NodeDescription(
            filename="node3_west.jpg",
            location=3,
            direction="west",
            model_tag="gpt_5_mini",
            description=description_payload(
                visual_feature(feature_type="exit", text="exit sign above the door"),
                visual_feature(feature_type="blank", text=""),
            ),
        )

        indexed = NodeFeatureIndexer(
            embedder=embedder,
            index=index,
            description_model_tag="gpt_5_mini",
        ).index_nodes(floor_id="floor_a", nodes=[node])

        self.assertEqual(len(indexed), 1)
        self.assertEqual(indexed[0].id, "floor_a__3_west__vf_0__gpt_5_mini")
        self.assertEqual(indexed[0].metadata["floor_id"], "floor_a")
        self.assertEqual(indexed[0].metadata["node_id"], "node_3")
        self.assertEqual(indexed[0].metadata["vlm_model"], "gpt_5_mini")
        self.assertEqual(index.upserts[0][0]["metadata"]["feature_type"], "exit")

    def test_retriever_filters_by_floor_and_model_and_aggregates_candidates(self):
        nodes = [
            NodeDescription(
                filename="node1_north.jpg",
                location=1,
                direction="north",
                description=description_payload(visual_feature(feature_type="sign")),
            ),
            NodeDescription(
                filename="node2_east.jpg",
                location=2,
                direction="east",
                description=description_payload(visual_feature(feature_type="door")),
            ),
        ]
        query = QueryDescription(
            filename="query.jpg",
            description=description_payload(visual_feature(feature_type="sign")),
        )
        index = FakeVectorIndex(
            matches=[
                FakeMatch("floor_a__1_north__vf_0__gpt_5_mini", 0.9),
                FakeMatch("floor_a__1_north__vf_1__gpt_5_mini", 0.8),
                FakeMatch("floor_a__2_east__vf_0__gpt_5_mini", 0.95),
            ]
        )

        result = NodeFeatureRetriever(
            embedder=FakeEmbedder(),
            index=index,
            node_descriptions=nodes,
            config=RetrievalConfig(
                floor_id="floor_a",
                topk=10,
                description_model_tag="gpt_5_mini",
            ),
        ).retrieve(query)

        self.assertEqual(index.queries[0]["filter"], {"floor_id": "floor_a", "vlm_model": "gpt_5_mini"})
        self.assertEqual(result.top_candidates[0].node_key, "1_north")
        self.assertEqual(result.top_candidates[0].floor_id, "floor_a")

    def test_image_retriever_scores_local_node_images(self):
        class FakeImageEmbedder:
            def encode_file(self, image_path):
                name = str(image_path)
                if "query" in name:
                    return [1.0, 0.0]
                if "node1" in name:
                    return [0.9, 0.1]
                return [0.0, 1.0]

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            query_path = tmp_path / "query.jpg"
            node1_path = tmp_path / "node1_north.jpg"
            node2_path = tmp_path / "node2_east.jpg"
            for path in (query_path, node1_path, node2_path):
                path.write_bytes(b"test")

            nodes = [
                NodeDescription(
                    filename="node1_north.jpg",
                    image_path=str(node1_path),
                    location=1,
                    direction="north",
                    description=description_payload(visual_feature(feature_type="sign")),
                ),
                NodeDescription(
                    filename="node2_east.jpg",
                    image_path=str(node2_path),
                    location=2,
                    direction="east",
                    description=description_payload(visual_feature(feature_type="door")),
                ),
            ]
            query = QueryDescription(
                filename="query.jpg",
                image_path=str(query_path),
                description=description_payload(visual_feature(feature_type="sign")),
            )

            retriever = NodeImageRetriever(
                embedder=FakeImageEmbedder(),
                node_descriptions=nodes,
                config=RetrievalConfig(
                    floor_id="floor_a",
                    topk=10,
                    image_topk=15,
                    description_model_tag="gpt_5_mini",
                ),
            )
            result = retriever.retrieve(query)

            self.assertGreater(result["1_north"], result["2_east"])

    def test_hybrid_retriever_keeps_overlap_and_limits_to_topk_by_rag_score(self):
        nodes = [
            NodeDescription(
                filename="node1_north.jpg",
                location=1,
                direction="north",
                description=description_payload(visual_feature(feature_type="sign")),
            ),
            NodeDescription(
                filename="node2_east.jpg",
                location=2,
                direction="east",
                description=description_payload(visual_feature(feature_type="door")),
            ),
            NodeDescription(
                filename="node3_west.jpg",
                location=3,
                direction="west",
                description=description_payload(visual_feature(feature_type="desk")),
            ),
        ]
        query = QueryDescription(
            filename="query.jpg",
            description=description_payload(visual_feature(feature_type="sign")),
        )
        rag = NodeFeatureRetriever(
            embedder=FakeEmbedder(),
            index=FakeVectorIndex(
                matches=[
                    FakeMatch("floor_a__1_north__vf_0__gpt_5_mini", 0.9),
                    FakeMatch("floor_a__2_east__vf_0__gpt_5_mini", 0.85),
                    FakeMatch("floor_a__3_west__vf_0__gpt_5_mini", 0.8),
                ]
            ),
            node_descriptions=nodes,
            config=RetrievalConfig(
                floor_id="floor_a",
                topk=2,
                rag_topk=15,
                image_topk=15,
                description_model_tag="gpt_5_mini",
            ),
        )

        class StubImageRetriever:
            def retrieve(self, _query):
                return {"2_east": 0.91, "3_west": 0.88}

        result = HybridNodeRetriever(
            rag_retriever=rag,
            image_retriever=StubImageRetriever(),
        ).retrieve(query)

        self.assertEqual([candidate.node_key for candidate in result.top_candidates], ["2_east"])
        self.assertEqual(result.overlap_node_keys, ["2_east"])
        self.assertIn("2_east", result.image_node_scores)

    def test_reasoner_builds_candidate_constrained_prompt_and_parses_response(self):
        client = FakeReasoningClient(
            '{"identified_location": "4", "facing_direction": "South", '
            '"reasoning": "matches exit sign", "full_answer": "node 4 south"}'
        )
        candidate = NodeDescription(
            filename="node4_south.jpg",
            location=4,
            direction="south",
            description=description_payload(visual_feature()),
        )
        retrieval = RetrievalResult(
            node_scores={"4_south": 1.0},
            top_candidates=[
                type(
                    "Candidate",
                    (),
                    {"description": candidate},
                )()
            ],
        )

        with redirect_stdout(StringIO()):
            result = LocalizationReasoner(client=client, model="gpt-test").reason(
                query_description={"visual_feature": []},
                retrieval=retrieval,
                relative_locations_text="node 4 is near the exit",
            )

        self.assertEqual(result.identified_location, "4")
        self.assertEqual(result.facing_direction, "south")
        self.assertEqual(client.calls[0]["model"], "gpt-test")
        joined_messages = "\n".join(message["content"] for message in client.calls[0]["messages"])
        self.assertIn("You may only answer with one of these candidates", joined_messages)
        self.assertIn("4 south", joined_messages)

    def test_pipeline_orchestrates_retrieval_reasoning_and_distance(self):
        class StubRetriever:
            nodes_by_key = {
                "8_north": NodeDescription(
                    filename="node8_north.jpg",
                    location=8,
                    direction="north",
                    description=description_payload(visual_feature()),
                )
            }

            def __init__(self):
                self.queries = []

            def retrieve(self, query):
                self.queries.append(query)
                return RetrievalResult(node_scores={"8_north": 1.0}, top_candidates=[])

        class StubReasoner:
            def reason(self, **kwargs):
                return ReasoningResult(
                    identified_location="8",
                    facing_direction="north",
                    reasoning="strong match",
                    full_answer="node 8 north",
                    raw_response="{}",
                )

        class StubDistanceEstimator:
            def __init__(self):
                self.calls = []

            def estimate(self, **kwargs):
                self.calls.append(kwargs)
                return DistanceEstimate(
                    distance_m=1.5,
                    relative_location="slightly ahead",
                    confidence=0.7,
                    reason="feature scale changed",
                    key_cues=["sign"],
                )

        retriever = StubRetriever()
        distance_estimator = StubDistanceEstimator()
        query = QueryDescription(
            filename="query.jpg",
            description=description_payload(visual_feature()),
        )

        results = LocalizationPipeline(
            retriever=retriever,
            reasoner=StubReasoner(),
            relative_locations_text="relative nodes",
            distance_estimator=distance_estimator,
        ).localize(
            LocalizationRequest(
                floor_id="floor_a",
                query=query,
                topk=10,
                reasoning_runs=2,
                include_distance=True,
            )
        )

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0].node_id, "node_8")
        self.assertEqual(results[0].distance.distance_m, 1.5)
        self.assertEqual(len(distance_estimator.calls), 2)


if __name__ == "__main__":
    unittest.main()
