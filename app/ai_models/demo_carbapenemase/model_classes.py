"""Demonstration model, not for clinical use: meropenem resistance from the carbapenemase genes of a sample.

A sample is resistant to meropenem when one of its genes is a carbapenemase of the NDM, KPC, OXA-48, VIM
or IMP families, judged by the name Bakta gave the gene (e.g. blaKPC-2), and not detected otherwise. The
product of a gene is not used: many proteins of other families are called metallo-beta-lactamases.
"""
import re

from prediction.adapters import ModelInterface, register_model

# The name of the gene, in lower case, as the identifiers of a gene keep it: blandm-1, blakpc-2, blaoxa-48.
CARBAPENEMASE_GENE = re.compile(r'^bla(ndm|kpc|oxa-48|vim|imp)(-\d+)?$')


@register_model("demo_carbapenemase")
class DemoCarbapenemaseAdapter(ModelInterface):
    """Rule-based adapter: a call of R with the carbapenemase genes as evidence, or not_detected."""

    def __init__(self, antibiotic: str):
        if antibiotic != 'meropenem':
            raise ValueError(f'This model only predicts meropenem, not {antibiotic}.')
        self.antibiotic = antibiotic

    def features(self) -> list[str]:
        return []

    def load(self) -> None:
        pass

    def predict(self, file) -> dict:
        genes = sorted({identifier
                        for identifiers in file.annotated_genes.values_list('identifiers', flat=True)
                        for identifier in identifiers
                        if CARBAPENEMASE_GENE.match(identifier.lower())})
        if genes:
            return {'call': 'R', 'evidence': [{'gene': gene} for gene in genes]}
        return {'call': 'not_detected'}
