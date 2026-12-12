import argparse
import json
from pathlib import Path

from src.evaluator import evaluate
from src.verifier import verify


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    cases = [json.loads(line) for line in args.input.read_text().splitlines() if line]
    results = []
    for case in cases:
        evaluation = evaluate(case)
        results.append(
            {
                "case_id": case["case_id"],
                "criterion": case["criterion"],
                "evidence": case["hits"],
                "evaluation": evaluation,
                "verification": verify(case, evaluation),
            }
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in results) + "\n")
    valid = sum(result["verification"]["valid"] for result in results)
    print(f"Processed {len(results)} cases; {valid} valid; output={args.output}")


if __name__ == "__main__":
    main()
