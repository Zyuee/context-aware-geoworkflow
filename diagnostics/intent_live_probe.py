"""Explicit live smoke test. Run from the project root; writes ignored outputs."""
import json
import time
from pathlib import Path
from geoworkflow.intent.llm import LLMConfig, DeepSeekGenerator
from geoworkflow.intent.service import IntentService
from geoworkflow.contracts.files import save_requirement

CASES = [
    ("terrain", "请使用我提供的DEM和研究区边界，生成研究区的坡度栅格，用于地形分析，坡度单位为度。"),
    ("interpolation", "我有研究区内气象站的2025年年降水量观测，想通过空间插值得到研究区年降水量分布栅格，用于气候分析。必须使用克里金插值，优先考虑计算速度。"),
    ("ambiguous", "帮我做一下空间分析。"),
]
def main():
    config = LLMConfig.load()
    generator = DeepSeekGenerator(config)
    service = IntentService(generator)
    output = Path("outputs/intent-live")
    output.mkdir(parents=True, exist_ok=True)
    report = {"model": config.model, "knowledge_connected": False, "cases": []}
    for name, text in CASES:
        start = time.monotonic()
        try:
            requirement = service.understand(text)
            save_requirement(requirement, output / (name + ".yaml"))
            checks = {
                "source_preserved": requirement.source.original_text == text,
                "environment_not_invented": requirement.geographic_environment is None,
                "no_resource_ids_invented": not requirement.available_resources.dataset_ids and not requirement.available_resources.model_ids,
            }
            if name == "ambiguous":
                checks["clarification_required"] = not requirement.ready_for_reasoning and any(
                    x.blocking for x in requirement.additional_information.unresolved)
            else:
                checks["target_described"] = bool(requirement.semantics.description)
                checks["requirements_present"] = bool(requirement.requirements) if name == "terrain" else True
            if name == "interpolation":
                checks["constraint_preserved"] = bool(requirement.additional_information.constraints)
                checks["preference_preserved"] = bool(requirement.additional_information.preferences)
            item = {"case":name,"validated":True,"checks":checks,"usage":generator.last_usage}
        except Exception as exc:
            # Validation messages may contain response data; only log exception type.
            item = {"case":name,"validated":False,"error_type":type(exc).__name__}
            from geoworkflow.intent.llm import LLMError
            if isinstance(exc, LLMError):
                item["error"] = str(exc)
        item["seconds"] = round(time.monotonic() - start, 2)
        report["cases"].append(item)
        print(json.dumps(item, ensure_ascii=False), flush=True)
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if not all(x.get("validated") and all(x["checks"].values()) for x in report["cases"]):
        raise SystemExit(1)

if __name__ == "__main__":
    main()
