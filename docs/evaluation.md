# Evaluation plan

| Part | Metric |
|---|---|
| Classification | accuracy, precision, recall, F1 |
| OCR | character error rate |
| Extraction | field-level accuracy |
| RAG | correct section cited, on a list of test questions |
| End to end | the demo scenario in `backend/tests` |

Record each result with the model version and the dataset used.

## RAG retrieval (student 2)

Exam: `data/evaluation/rag_questions.yaml`, run with `python -m scripts.evaluate_rag` from
`backend/`. Three kinds of questions: `direct` (same words as the corpus), `reformulee`
(other words) and `hors_sujet` (answer not in the corpus: nothing should be returned).

| Metric | Meaning |
|---|---|
| Recall@1 | the expected section is ranked first |
| Recall@3 | the expected section is in the first 3 results |
| MRR | mean of 1 / rank of the expected section (0 if missing) |
| Abstention | share of off-topic questions for which nothing is returned |

### Baseline: BM25 (2026-12-20, 32 questions)

| Type | n | R@1 | R@3 | MRR | Abstention |
|---|---|---|---|---|---|
| direct | 11 | 1.00 | 1.00 | 1.00 | - |
| reformulee | 12 | 0.33 | 0.50 | 0.42 | - |
| hors_sujet | 9 | - | - | - | 0.33 |
| global (direct + reformulee) | 23 | 0.65 | 0.74 | 0.70 | - |

Reading:
- Keyword search is perfect when the student uses the corpus words, and fails half the
  time with other words ("envoyer" vs "déposer", "justificatif de salaire" vs "attestation
  de revenus").
- It answers 6 off-topic questions out of 9 with an unrelated section: one shared word is
  enough.
- Limits: the questions were written by the RAG owner, who knows the corpus. The
  inscription and stage procedures have only 2 sections each, so Recall@3 is trivially
  reached there as soon as something is returned. Rerun after the corpus is enriched.

### Baseline v2: BM25 on the official corpus (2026-12-21, 45 questions)

Corpus change: `bourse` and `inscription` rewritten from official sources (ENSET
Mohammedia, Université Cadi Ayyad), see `docs/corpus-recherche.md`. `stage` unchanged
(still fictive). Exam updated: the amount and the complaints of the scholarship are now
answerable, new questions for the new sections. **This is the reference for task 6.**

| Type | n | R@1 | R@3 | MRR | Abstention |
|---|---|---|---|---|---|
| direct | 17 | 1.00 | 1.00 | 1.00 | - |
| reformulee | 19 | 0.53 | 0.74 | 0.63 | - |
| hors_sujet | 9 | - | - | - | 0.11 |
| global (direct + reformulee) | 36 | 0.75 | 0.86 | 0.81 | - |

Reading: rephrased questions still fail about half the time at rank 1, and BM25 answers
8 off-topic questions out of 9: a longer corpus means more shared words, so abstention
got worse (0.33 → 0.11).

### Dense search: embeddings + ChromaDB (2026-12-22, same 45 questions)

Model `intfloat/multilingual-e5-small` (CPU), one vector per chunk, section title
prepended to the embedded text, cosine similarity, search filtered by procedure,
abstention threshold `RAG_MIN_SIMILARITY = 0.82`. Default engine of `search()` since
task 5 (`RAG_SEARCH=auto`, BM25 fallback when ChromaDB is unavailable).
Reproduce: `python -m scripts.evaluate_rag --mode dense` (and `--mode bm25`).

| Type | n | R@1 | R@3 | MRR | Abstention |
|---|---|---|---|---|---|
| direct | 17 | 0.88 (BM25 1.00) | 1.00 (1.00) | 0.94 (1.00) | - |
| reformulee | 19 | **0.79** (0.53) | **0.95** (0.74) | **0.87** (0.63) | - |
| hors_sujet | 9 | - | - | - | 0.11 (0.11) |
| global | 36 | **0.83** (0.75) | **0.97** (0.86) | **0.90** (0.81) | - |

Threshold sweep (dense): 0.80 and 0.82 give the table above; 0.83 raises abstention to
0.44 but drops reformulee R@1 to 0.63; 0.84 gives 0.56 abstention but reformulee R@1 0.26.
Reason: with this model, the best similarity of an off-topic question (0.79 to 0.85)
overlaps the one of answerable questions (from 0.82). 0.82 is the highest value that
loses no correct answer.

Reading:
- meaning beats shared words on rephrased questions (+26 points R@1), the real use case;
- BM25 stays slightly better on direct questions, which reuse the corpus words: a
  hybrid (BM25 + dense) is the next idea to test (task 6);
- a similarity threshold cannot detect off-topic questions here: abstention must also
  come from the LLM, instructed to answer only from the passages (task 7);
- limits: the threshold was tuned on the same 45 questions it is evaluated on, so
  0.82 is optimistic; new questions written by teammates are needed to confirm it.

### Task 6 experiment: engines × embedding models (2026-12-22, same 45 questions)

Reproduce: `python -m scripts.experiment_rag` (from `backend/`). Each model runs in an
in-memory ChromaDB, the Docker one is not touched. For each model, the threshold is the
highest value that keeps the first answer of every answerable question (same rule as the
default 0.82). Hybrid = Reciprocal Rank Fusion of the dense and BM25 rankings, with the
dense threshold as abstention gate. CPU only (8 cores), time = mean per question.

| Engine | Model | Threshold | R@1 direct | R@1 reform. | R@1 global | R@3 global | MRR global | Abstention | ms/question |
|---|---|---|---|---|---|---|---|---|---|
| bm25 | - | - | 1.00 | 0.53 | 0.75 | 0.86 | 0.81 | 0.11 | 1 |
| dense | multilingual-e5-small (470 MB) | 0.824 | 0.88 | 0.79 | 0.83 | 0.92 | 0.88 | 0.11 | 17 |
| hybrid | multilingual-e5-small | 0.824 | 0.94 | 0.74 | 0.83 | 0.94 | 0.88 | 0.11 | 17 |
| dense | **multilingual-e5-base** (1.1 GB) | 0.804 | 0.88 | **0.95** | **0.92** | **1.00** | **0.95** | 0.33 | 42 |
| hybrid | multilingual-e5-base | 0.804 | 0.94 | 0.84 | 0.89 | 1.00 | 0.94 | 0.33 | 43 |
| dense | paraphrase-multilingual-MiniLM-L12-v2 (470 MB) | 0.261 | 0.76 | 0.79 | 0.78 | 0.86 | 0.82 | 0.22 | 24 |
| hybrid | paraphrase-multilingual-MiniLM-L12-v2 | 0.261 | 0.94 | 0.79 | 0.86 | 1.00 | 0.93 | 0.22 | 28 |
| dense | bge-m3 (2.3 GB) | 0.484 | 0.88 | 0.95 | 0.92 | 0.94 | 0.93 | **0.44** | 134 |
| hybrid | bge-m3 | 0.484 | 0.88 | 0.95 | 0.92 | 1.00 | **0.96** | **0.44** | 135 |

Reading:
- the model matters more than the engine: going from e5-small to e5-base raises
  rephrased R@1 from 0.79 to 0.95, the largest gain of the whole experiment;
- hybrid helps weak models (MiniLM: global R@1 0.78 → 0.86) and direct questions,
  but can hurt a strong one (e5-base: rephrased R@1 0.95 → 0.84): BM25 pushes up
  sections that share words without answering;
- bigger models separate off-topic questions better (abstention 0.11 → 0.33 → 0.44),
  but a threshold alone never reaches a good abstention: the LLM is still needed (task 7);
- best balance: **e5-base, dense**. bge-m3 is as accurate with a better abstention, but
  3 times slower and twice as large;
- e5-small differs slightly from the "dense search" table above (R@3 0.92 vs 0.97) because
  its threshold here is 0.824 instead of 0.82: passages ranked 2nd or 3rd are cut.

Limits: 45 questions, so one rephrased question is worth 5 points of R@1; thresholds
are tuned on the questions they are measured on; questions written by the RAG owner.
