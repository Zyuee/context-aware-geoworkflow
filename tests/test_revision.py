import json
import unittest

from pydantic import ValidationError

from geoworkflow.contracts.problem import DataRequirement
from geoworkflow.intent.revision import revise_requirement


class ReplyGenerator:
    def __init__(self, changes):
        self.changes = changes

    def generate(self, **_kwargs):
        return json.dumps({'changes': self.changes})


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.draft = DataRequirement.model_validate({
            'id': 'slope',
            'source': {'original_text': 'Prepare a slope raster.'},
            'semantics': {'name': 'Slope', 'description': 'Terrain slope'},
            'requirements': 'Raster, measured in degrees.',
            'spatial_extent': {'name': 'Area A', 'boundary_resource_id': 'saved-area'},
            'additional_information': {'constraints': ['Use DEM inputs only.']},
        })

    def test_update_and_add_leave_unrelated_information_in_place(self):
        updated = revise_requirement(ReplyGenerator([
            {'field': 'requirements', 'value': 'Raster, measured in percent, 10 m resolution.'},
            {'field': 'semantics.purpose', 'value': 'Terrain analysis'},
        ]), self.draft, 'Use percent and 10 m resolution for terrain analysis.')
        self.assertIn('percent', updated.requirements)
        self.assertEqual(updated.semantics.purpose, 'Terrain analysis')
        self.assertEqual(updated.source, self.draft.source)
        self.assertEqual(updated.spatial_extent, self.draft.spatial_extent)
        self.assertEqual(updated.additional_information, self.draft.additional_information)
        self.assertIn('degrees', self.draft.requirements)

    def test_no_changes_keeps_same_document(self):
        updated = revise_requirement(ReplyGenerator([]), self.draft, 'Use degrees as planned.')
        self.assertEqual(updated, self.draft)

    def test_clarification_cannot_change_boundary_id(self):
        with self.assertRaises(ValidationError):
            revise_requirement(ReplyGenerator([
                {'field': 'spatial_extent.boundary_resource_id', 'value': 'other-area'},
            ]), self.draft, 'Use a different area.')
