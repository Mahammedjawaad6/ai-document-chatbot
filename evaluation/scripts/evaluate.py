"""Small evaluation harness skeleton for verified RAG question-answer pairs."""
import json
from pathlib import Path


def evaluate(dataset_path: str) -> dict:
    questions = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    return {
        "question_count": len(questions),
        "status": "add retrieval-grounded assertions and RAGAS metrics per verified document",
    }


if __name__ == "__main__":
    print(json.dumps(evaluate("evaluation/datasets/verified-qa.json"), indent=2))
