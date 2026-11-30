from types import SimpleNamespace

from django.test import SimpleTestCase

from prediction.adapters.registry import get_model_adapter_class
from prediction.steps import get_prediction


def file_with_genes(*genes):
    """A stand-in for a File whose genes have these identifiers (one list of identifiers per gene)."""
    gene_objects = [SimpleNamespace(identifiers_list=lambda ids=ids: list(ids)) for ids in genes]
    return SimpleNamespace(genes=SimpleNamespace(all=lambda: gene_objects))


class DemoCarbapenemaseAdapterTests(SimpleTestCase):
    def predict(self, *genes):
        return get_prediction('demo_carbapenemase', 'meropenem', file_with_genes(*genes))

    def test_a_carbapenemase_gene_is_resistance_with_that_gene_as_evidence(self):
        for gene in ('blaNDM-1', 'blaKPC-2', 'blaOXA-48', 'blaVIM-2', 'blaIMP-4'):
            with self.subTest(gene=gene):
                self.assertEqual(self.predict(['UniRef:UniRef50_A0A0', gene]),
                                 {'call': 'R', 'evidence': [{'gene': gene}]})

    def test_without_a_carbapenemase_gene_nothing_is_detected(self):
        self.assertEqual(self.predict(['blaEC-5', 'Metallo-beta-lactamase domain-containing protein']),
                         {'call': 'not_detected'})
        self.assertEqual(self.predict(), {'call': 'not_detected'})

    def test_the_product_of_a_gene_is_not_used(self):
        self.assertEqual(self.predict(['Metallo-beta-lactamase NDM-1 family protein']),
                         {'call': 'not_detected'})

    def test_it_only_predicts_meropenem(self):
        with self.assertRaises(ValueError):
            get_model_adapter_class('demo_carbapenemase')(antibiotic='amikacin')
