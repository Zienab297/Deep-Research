from research.retrieval.search import flatten


def test_flatten_unwraps_per_dataset_results():
    wrapped = [{"dataset_name": "ws", "search_result": [{"text": "a"}, {"text": "b"}]}]
    assert flatten(wrapped) == [{"text": "a"}, {"text": "b"}]


def test_flatten_passes_plain_chunks_through():
    plain = [{"text": "a"}, {"text": "b"}]
    assert flatten(plain) == plain