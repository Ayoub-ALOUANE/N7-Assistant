"""Protège l'examen du RAG : le fichier de questions reste valide et le script tourne.
Aucun seuil de score ici : les scores évoluent avec le moteur, ils se lisent dans le rapport."""
from scripts.evaluate_rag import check_questions, evaluate, load_questions


def test_questions_point_to_real_sections():
    assert check_questions(load_questions()) == []


def test_every_type_is_present():
    types = {item["type"] for item in load_questions()}
    assert types == {"direct", "reformulee", "hors_sujet"}


def test_scores_are_between_zero_and_one():
    scores, _ = evaluate(load_questions(), k=3)
    for kind, values in scores.items():
        for name, value in values.items():
            if name != "n":
                assert 0 <= value <= 1, (kind, name, value)
    assert scores["global"]["n"] > 0
