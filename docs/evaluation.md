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
