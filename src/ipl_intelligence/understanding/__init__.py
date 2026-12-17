"""Query understanding and clarification (see docs/QUERY_ENGINE_SPEC.md "Query
understanding and clarification"): a lightweight, deterministic retrieval layer over
the dataset's own identity tables, a hand-authored cricket lexicon and the existing
capabilities. It maps a loosely-worded question onto the SAME validated
`StructuredQuery`/`StoryRequest` the rest of the pipeline already executes -- it never
builds SQL and never computes a statistic."""
