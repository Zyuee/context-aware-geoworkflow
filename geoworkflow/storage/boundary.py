"""Read vector geometries without extracting uploaded archives to disk."""
import json
from math import isfinite
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

import shapefile
from pyproj import CRS, Transformer
from pyproj.exceptions import ProjError
from shapely import force_2d
from shapely.errors import ShapelyError
from shapely.geometry import mapping, shape
from shapely.ops import transform, unary_union


def read_vector(name: str, content: bytes, *, boundary: bool = False) -> dict:
    try:
        if name.lower().endswith(('.geojson', '.json')):
            data = json.loads(content)
            if data.get('type') == 'FeatureCollection':
                parts = [shape(feature['geometry']) for feature in data['features'] if feature['geometry']]
            else:
                parts = [shape(data['geometry'] if data.get('type') == 'Feature' else data)]
        elif name.lower().endswith('.zip'):
            parts = _read_shapefile(content)
        else:
            raise ValueError('Use GeoJSON or a ZIP containing one Shapefile and its .prj')
        parts = [_geometry(item, boundary) for item in parts]
        if not parts:
            raise ValueError('The vector layer contains no geometries')
        if boundary:
            return mapping(unary_union(parts))
        return {'type': 'FeatureCollection', 'features': [
            {'type': 'Feature', 'geometry': mapping(item), 'properties': {}} for item in parts
        ]}
    except (BadZipFile, AttributeError, KeyError, TypeError, OSError, RuntimeError,
            ProjError, ShapelyError, shapefile.ShapefileException) as exc:
        raise ValueError('Cannot read the boundary file') from exc


def _geometry(data, boundary):
    geometry = force_2d(data)
    if geometry.is_empty or not geometry.is_valid:
        raise ValueError('The layer must contain valid, non-empty geometries')
    if boundary and geometry.geom_type not in {'Polygon', 'MultiPolygon'}:
        raise ValueError('A study area requires a polygon layer')
    min_x, min_y, max_x, max_y = geometry.bounds
    if not all(map(isfinite, geometry.bounds)) or not (-180 <= min_x <= max_x <= 180 and -90 <= min_y <= max_y <= 90):
        raise ValueError('Coordinates must be in the WGS84 longitude/latitude bounds')
    return geometry


def _read_shapefile(content):
    with ZipFile(BytesIO(content)) as archive:
        shapes = [entry for entry in archive.infolist() if PurePosixPath(entry.filename).suffix.lower() == '.shp']
        if len(shapes) != 1:
            raise ValueError('The ZIP must contain exactly one Shapefile')
        shp = shapes[0]
        prj_name = str(PurePosixPath(shp.filename).with_suffix('.prj')).casefold()
        projections = [entry for entry in archive.infolist() if entry.filename.casefold() == prj_name]
        if len(projections) != 1 or projections[0].file_size > 65536 or shp.file_size > 32 * 1024 * 1024:
            raise ValueError('The Shapefile must have a matching .prj and fit within 32 MiB')
        crs = CRS.from_wkt(archive.read(projections[0]).decode('utf-8-sig'))
        to_wgs84 = Transformer.from_crs(crs, 'EPSG:4326', always_xy=True)
        with shapefile.Reader(shp=BytesIO(archive.read(shp))) as reader:
            return [transform(to_wgs84.transform, shape(item.__geo_interface__))
                    for item in reader.iterShapes() if item.shapeType != shapefile.NULL]
