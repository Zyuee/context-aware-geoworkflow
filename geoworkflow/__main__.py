import argparse
from pathlib import Path

from pydantic import ValidationError

from geoworkflow.contracts.problem import StructuredProblem
from geoworkflow.intent.service import prompt_bundle


def main():
    parser = argparse.ArgumentParser(description="Intent module development tools")
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="Validate a handwritten problem JSON")
    validate.add_argument("path", type=Path)
    prompt = sub.add_parser("prompt", help="Prepare an inspectable LLM request")
    prompt.add_argument("path", type=Path, help="UTF-8 natural-language task file")
    sub.add_parser("schema", help="Print the problem JSON Schema")
    args = parser.parse_args()
    try:
        if args.command == "validate":
            print(StructuredProblem.model_validate_json(
                args.path.read_text(encoding="utf-8-sig")
            ).model_dump_json(indent=2))
        elif args.command == "prompt":
            print(prompt_bundle(args.path.read_text(encoding="utf-8-sig")))
        else:
            import json
            print(json.dumps(StructuredProblem.model_json_schema(), ensure_ascii=False, indent=2))
    except (OSError, ValueError, ValidationError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
