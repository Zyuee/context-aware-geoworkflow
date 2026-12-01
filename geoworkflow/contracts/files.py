"""Safe YAML/JSON persistence for editable data requirements."""
import json
from pathlib import Path
import yaml
from .problem import DataRequirement

class UniqueKeyLoader(yaml.SafeLoader):
    pass

def _mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if key in result:
            raise ValueError(f"Duplicate YAML key: {key}")
        result[key] = loader.construct_object(value_node)
    return result

UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)

def load_requirement(path: str | Path) -> DataRequirement:
    path = Path(path)
    content = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        data = json.loads(content)
    elif path.suffix.lower() in {".yaml", ".yml"}:
        data = yaml.load(content, Loader=UniqueKeyLoader)
    else:
        raise ValueError("Expected .json, .yaml or .yml")
    return DataRequirement.model_validate(data)

def save_requirement(requirement: DataRequirement, path: str | Path) -> None:
    """Serialize values; existing editorial YAML comments are not retained."""
    path = Path(path)
    data = requirement.model_dump(mode="json")
    if path.suffix.lower() == ".json":
        content = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    elif path.suffix.lower() in {".yaml", ".yml"}:
        content = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    else:
        raise ValueError("Expected .json, .yaml or .yml")
    path.write_text(content, encoding="utf-8")
