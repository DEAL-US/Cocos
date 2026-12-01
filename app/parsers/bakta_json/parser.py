"""Parser for the JSON feature files written by Bakta."""
import json

from django.db import transaction

from conversion.parsers import BaseParser, register_parser
from core.models import AnnotatedGene


@register_parser('bakta_json')
class BaktaJsonParser(BaseParser):
    default_options = {'complete_version': False}

    def read(self, file):
        try:
            with file.file.open('rb') as stored_file:
                return json.load(stored_file)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError(f'Invalid JSON: {error}')

    def parse(self, data, file, user=None, options=None):
        """
        Parse a Bakta JSON feature file and create an AnnotatedGene for each feature with identifiers.

        Reads `complete_version` from `options` (defaults to False).
        """
        complete_version = False if options is None else bool(options.get('complete_version', False))

        with transaction.atomic():
            file.annotated_genes.all().delete()
            try:
                for feature in data.get('features', []):
                    candidates = [*(feature.get('db_xrefs') or []), feature.get('product'), feature.get('gene')]
                    # Without repetitions, in the order of the feature.
                    identifiers = list(dict.fromkeys(i.strip() for i in candidates if i and i.strip()))
                    if not identifiers:
                        continue

                    expert = (feature.get('expert') or [{}])[0].get('type') or 'unknown'
                    gene = AnnotatedGene(file=file, identifiers=identifiers, expert=expert)
                    if complete_version:
                        gene.start = feature.get('start')
                        gene.stop = feature.get('stop')
                        gene.nt = feature.get('nt')
                        gene.aa = feature.get('aa')
                    gene.save()

            except Exception as e:
                transaction.set_rollback(True)
                raise RuntimeError(f'Error parsing features: {str(e)}')

            return file
