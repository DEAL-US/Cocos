from django.test import SimpleTestCase

from prediction.adapters.registry import list_registered_models
from semantics.discovery import Status, discover
from semantics.namespaces import OBO
from semantics.registry.graph import build_registry_graph
from semantics.tests.test_discovery import GENES, sample
from semantics.validation import validate, violations


class DemoCarbapenemaseModelTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.registry = build_registry_graph()

    def compatibility(self, taxon):
        genes = sample(('12', 'genes', GENES), taxon=taxon)
        return next(result for result in discover(self.registry, genes) if result.model == 'demo_carbapenemase')

    def test_its_descriptor_is_valid_and_it_is_registered(self):
        self.assertIn('demo_carbapenemase', list_registered_models())
        self.assertEqual(violations(validate(self.registry)), [])

    def test_a_klebsiella_pneumoniae_sample_gets_it(self):
        self.assertEqual(self.compatibility(OBO.NCBITaxon_573).status, Status.READY)

    def test_an_escherichia_coli_sample_gets_it_incompatible_with_the_reason_of_the_organism(self):
        result = self.compatibility(OBO.NCBITaxon_562)
        self.assertEqual(result.status, Status.INCOMPATIBLE)
        self.assertIn('This model is only for Klebsiella, and this sample is Escherichia coli.', result.reasons)
