import argparse
import json
from pathlib import Path
import yaml
from geoworkflow.contracts.problem import DataRequirement
from geoworkflow.contracts.files import load_requirement, save_requirement
from geoworkflow.intent.service import prompt_bundle

def main():
    parser = argparse.ArgumentParser(description="Intent module development tools")
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="Validate requirement YAML or JSON")
    validate.add_argument("path", type=Path)
    validate.add_argument("--output", type=Path, help="Save as YAML or JSON")
    prompt = sub.add_parser("prompt", help="Prepare an inspectable LLM request")
    prompt.add_argument("path", type=Path)
    understand = sub.add_parser("understand", help="Call the configured LLM to extract a requirement")
    understand.add_argument("path", type=Path, help="UTF-8 task text")
    understand.add_argument("--config", type=Path, default=Path("config/llm.local.toml"))
    understand.add_argument("--output", type=Path, required=True)
    sub.add_parser("schema", help="Print requirement JSON Schema")
    args = parser.parse_args()
    try:
        if args.command == "validate":
            requirement = load_requirement(args.path)
            if args.output:
                save_requirement(requirement, args.output)
            print(requirement.model_dump_json(indent=2))
        elif args.command == "understand":
            from geoworkflow.intent.llm import LLMConfig, DeepSeekGenerator
            from geoworkflow.intent import IntentService
            requirement = IntentService(DeepSeekGenerator(LLMConfig.load(args.config))).understand(
                args.path.read_text(encoding="utf-8-sig"))
            save_requirement(requirement, args.output)
            print(requirement.model_dump_json(indent=2))
        elif args.command == "prompt":
            print(prompt_bundle(args.path.read_text(encoding="utf-8-sig")))
        else:
            print(json.dumps(DataRequirement.model_json_schema(), ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError, yaml.YAMLError) as exc:
        parser.exit(1, f"{exc}\n")

if __name__ == "__main__":
    main()
