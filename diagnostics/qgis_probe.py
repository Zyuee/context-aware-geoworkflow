"""Inspect the local QGIS runtime and run an in-memory Processing smoke check."""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from qgis.core import QgsApplication, Qgis

app = QgsApplication([], False)
app.initQgis()
sys.path.insert(0, os.path.join(QgsApplication.pkgDataPath(), "python", "plugins"))
import processing
from processing.core.Processing import Processing

Processing.initialize()
registry = QgsApplication.processingRegistry()
report = {
    "qgis_version": Qgis.QGIS_VERSION,
    "python_version": sys.version,
    "prefix_path": QgsApplication.prefixPath(),
    "providers": [
        {"id": p.id(), "active": p.isActive(), "algorithm_count": len(p.algorithms())}
        for p in registry.providers()
    ],
    "algorithm_count": len(registry.algorithms()),
}
result = processing.run("native:creategrid", {
    "TYPE": 2,
    "EXTENT": "0,100,0,100 [EPSG:3857]",
    "HSPACING": 50,
    "VSPACING": 50,
    "HOVERLAY": 0,
    "VOVERLAY": 0,
    "CRS": "EPSG:3857",
    "OUTPUT": "memory:",
})
grid = result["OUTPUT"]
report["smoke_test"] = {
    "algorithm": "native:creategrid",
    "valid": grid.isValid(),
    "feature_count": grid.featureCount(),
    "crs": grid.crs().authid(),
}
assert grid.isValid() and grid.featureCount() == 4
print(json.dumps(report, ensure_ascii=True, indent=2))
grid = None
result = None
app.exitQgis()
