"""Finding the chunks that answer a question, and citing them.

  citations.py  reads the citation header of a stored chunk (pure Python, no Cognee)
  search.py     runs Cognee's chunk search and returns chunks with their citations

Import from the submodules, so using the citations never loads Cognee:

    from research.retrieval.citations import Citation
    from research.retrieval.search import retrieve
"""