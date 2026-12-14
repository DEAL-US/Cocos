import copy
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import DCTERMS, RDF

from conversion.tests.test_flows import ConversionFlowMixin, bakta_json
from core.models import TaskInput, TaskOutput, TaskStatus
from core.testing import FakeBioService
from prediction.models import PredictionRun, PredictionTask
from semantics.checks import check_trust_rules
from semantics.namespaces import COCOS, DQV, OA, OBO, PREFIXES, SCHEMA
from semantics.registry.graph import registry_graph
from semantics.sample import sample_graph
from semantics.trust import (DECLARED_WEIGHTS, RULES, RULES_FILE, RulesError, antibiotic_iri, assess, check_rules, evidence,
                             load_rules, rules_file)


class TrustRulesFileTests(SimpleTestCase):
    """trust_rules.toml holds every rule, and its mistakes are reported."""

    def setUp(self):
        self.config = load_rules(RULES_FILE)

    def broken(self, change):
        config = copy.deepcopy(self.config)
        change(config)
        with self.assertRaises(RulesError) as raised:
            check_rules(config)
        return str(raised.exception)

    def test_the_file_of_cocos_has_every_rule_and_level(self):
        self.assertEqual(set(self.config['rules']), set(RULES))
        self.assertEqual(self.config['levels']['serious'], 'Low')
        self.assertEqual(check_trust_rules(None), [])

    def test_mistakes_are_reported(self):
        cases = {
            'unknown rule': (lambda c: c['rules'].update(nonsense={}), 'nonsense'),
            'missing rule': (lambda c: c['rules'].pop('weights'), 'weights] is missing'),
            'threshold as text': (lambda c: c['rules']['antibiotic_isolates'].update(caution_below='500'),
                                  'caution_below must be a number'),
            'unknown judgement': (lambda c: c['rules']['species'].update(unknown='maybe'), 'unknown must be one of'),
            'missing text': (lambda c: c['rules']['model_quality']['text'].pop('caution'), 'has no "caution"'),
            'unknown value': (lambda c: c['rules']['model_quality']['text'].update(caution='{auc}'), 'unknown value'),
            'missing level': (lambda c: c['levels'].pop('caution'), '[levels] has no "caution"'),
            'levels not a table': (lambda c: c.update(levels=5), '[levels] must be a table'),
            'rule not a table': (lambda c: c['rules'].update(species=True), '[rules.species] must be a table'),
            'texts not a table': (lambda c: c['rules']['species'].update(text='x'), '[rules.species.text] must be a table'),
            'attribute of a value': (lambda c: c['rules']['model_quality']['text'].update(caution='{f1.x}'),
                                     'unknown value'),
        }
        for label, (change, message) in cases.items():
            with self.subTest(label):
                self.assertIn(message, self.broken(change))

    def test_a_file_that_cannot_be_read_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'rules.toml'
            path.write_text('[levels\n', encoding='utf-8')
            with self.assertRaisesMessage(RulesError, 'cannot be read'):
                load_rules(path)

    def test_a_copy_in_config_replaces_the_file_of_cocos_while_it_exists(self):
        with tempfile.TemporaryDirectory() as folder, override_settings(CONFIG_DIR=Path(folder)):
            self.assertEqual(rules_file(), RULES_FILE)
            local = Path(folder) / 'trust_rules.toml'
            local.write_text(RULES_FILE.read_text(encoding='utf-8').replace('"Low"', '"Very low"', 1), encoding='utf-8')
            self.assertEqual(rules_file(), local)
            self.assertEqual(load_rules()['levels']['serious'], 'Very low')
            local.unlink()
            self.assertEqual(load_rules()['levels']['serious'], 'Low')


SAMPLE = URIRef('https://cocos.example/processes/1')
MODEL = COCOS['model/base_bakta_50']
AMIKACIN = OBO.ARO_0000013


class TrustTests(ConversionFlowMixin, TestCase):
    """The trust of a prediction, from the provenance of its sample and the descriptor of its model."""

    def predict(self, organism='NCBITaxon:562'):
        """A prediction of amikacin by base_bakta_50 on the genes of the latest sample."""
        process = self.latest_process()
        process.organism = organism
        process.save(update_fields=['organism'])
        genes = TaskOutput.objects.get(task__process=process, role='genes').file
        run = PredictionRun.objects.create(process=process, selected_models=['base_bakta_50'],
                                           selected_antibiotics=['amikacin'])
        task = PredictionTask.objects.create(process=process, run=run, step='predict_base_bakta_50',
                                             status=TaskStatus.COMPLETED, parameters={'antibiotics': ['amikacin']},
                                             results={'amikacin': 0.2})
        TaskInput.objects.create(task=task, file=genes, role='genes')
        task.software = task.get_step().software(task)
        task.save(update_fields=['software'])
        return process, task

    def trust(self, process, task):
        graph = sample_graph(process, str(SAMPLE), with_provenance=True)
        facts = evidence(registry_graph(), graph, SAMPLE, URIRef(f'{SAMPLE}#task-{task.pk}'), MODEL, AMIKACIN)
        result = assess(registry_graph(), facts, 'amikacin')
        result['by_rule'] = {item['rule']: item for item in result['evidence']}
        return result

    def test_a_prediction_on_a_sample_annotated_by_cocos(self):
        with FakeBioService():
            self.run_assembly('ont', annotate=True)
        result = self.trust(*self.predict())
        by_rule = {rule: item['judgement'] for rule, item in result['by_rule'].items()}

        self.assertEqual(by_rule, {
            'species': 'for', 'antibiotic_isolates': 'for', 'class_balance': 'caution', 'species_isolates': 'for',
            'model_quality': 'for', 'same_annotation': 'caution', 'weights': 'for', 'annotation_origin': 'for',
        })
        self.assertEqual(result['level'], 'With reservations')
        self.assertEqual(result['evidence'][0]['judgement'], 'caution')  # worst first
        self.assertEqual(result['by_rule']['antibiotic_isolates']['text'],
                         'The model had 7,288 isolates with a known susceptibility to amikacin.')
        self.assertEqual(result['by_rule']['same_annotation']['text'],
                         'The input was annotated with Bakta 1.12.1 and Bakta database 6.0 (light), '
                         'and the data of the model with Bakta 1.9.4 and Bakta database (full).')
        self.assertIn('Escherichia coli', result['by_rule']['species_isolates']['text'])

    def test_only_the_databases_of_the_training_are_compared(self):
        with FakeBioService():
            self.run_assembly('ont', annotate=True)
        process, task = self.predict()
        annotation = process.tasks.order_by('id').first()
        annotation.software.append({'name': 'AMRFinderPlus database', 'version': '2026-08-07.1', 'type': 'database'})
        annotation.save(update_fields=['software'])

        self.assertNotIn('AMRFinderPlus', self.trust(process, task)['by_rule']['same_annotation']['text'])

    def test_an_uploaded_annotation_cannot_be_compared_with_the_training(self):
        with FakeBioService():
            self.client.post(reverse('conversion:annotation_from_json'), data={'feature_file': bakta_json()})
        result = self.trust(*self.predict())

        self.assertEqual(result['by_rule']['annotation_origin']['judgement'], 'caution')
        self.assertNotIn('same_annotation', result['by_rule'])

    def test_an_organism_the_model_was_not_built_for_is_low(self):
        with FakeBioService():
            self.run_assembly('ont', annotate=True)
        result = self.trust(*self.predict(organism='NCBITaxon:9606'))

        self.assertEqual(result['by_rule']['species']['judgement'], 'serious')
        self.assertEqual(result['by_rule']['species_isolates']['judgement'], 'caution')  # absent from its data
        self.assertEqual(result['level'], 'Low')

    def test_an_unknown_organism_skips_the_species_data(self):
        with FakeBioService():
            self.run_assembly('ont', annotate=True)
        result = self.trust(*self.predict(organism=''))

        self.assertEqual(result['by_rule']['species']['judgement'], 'caution')
        self.assertNotIn('species_isolates', result['by_rule'])

    def test_weights_that_are_not_the_declared_ones_are_serious(self):
        with FakeBioService():
            self.run_assembly('ont', annotate=True)
        process, task = self.predict()
        task.software[0]['weights'][0]['sha256'] = 'ab' * 32
        task.save(update_fields=['software'])

        self.assertEqual(self.trust(process, task)['by_rule']['weights']['judgement'], 'serious')

    def test_the_weights_for_all_antibiotics_must_be_the_declared_ones_too(self):
        with FakeBioService():
            self.run_assembly('ont', annotate=True)
        process, task = self.predict()
        registry = registry_graph() + Graph()  # a copy, with a file about no antibiotic
        shared = URIRef(f'{MODEL}#weights-shared')
        registry.add((MODEL, SCHEMA.hasPart, shared))
        registry.add((shared, SCHEMA.sha256, Literal('cd' * 32)))

        def judgement():
            graph = sample_graph(process, str(SAMPLE), with_provenance=True)
            facts = evidence(registry, graph, SAMPLE, URIRef(f'{SAMPLE}#task-{task.pk}'), MODEL, AMIKACIN)
            return {item['rule']: item for item in assess(registry, facts, 'amikacin')['evidence']}['weights']['judgement']

        self.assertEqual(judgement(), 'serious')
        task.software[0]['weights'].append({'sha256': 'cd' * 32})
        task.save(update_fields=['software'])
        self.assertEqual(judgement(), 'for')

    def test_thresholds_and_switches_come_from_the_rules(self):
        with FakeBioService():
            self.run_assembly('ont', annotate=True)
        process, task = self.predict()
        graph = sample_graph(process, str(SAMPLE), with_provenance=True)
        facts = evidence(registry_graph(), graph, SAMPLE, URIRef(f'{SAMPLE}#task-{task.pk}'), MODEL, AMIKACIN)
        rules = load_rules()
        rules['rules']['antibiotic_isolates']['serious_below'] = 10_000
        rules['rules']['same_annotation']['enabled'] = False

        result = assess(registry_graph(), facts, 'amikacin', rules)
        judgements = {item['rule']: item['judgement'] for item in result['evidence']}
        self.assertEqual(judgements['antibiotic_isolates'], 'serious')
        self.assertNotIn('same_annotation', judgements)
        self.assertEqual(result['level'], 'Low')

    def test_the_antibiotic_of_a_model_by_its_name(self):
        self.assertEqual(antibiotic_iri(registry_graph(), MODEL, 'amikacin'), AMIKACIN)
        self.assertIsNone(antibiotic_iri(registry_graph(), MODEL, 'penicillin'))

    def test_the_rdf_of_the_sample_has_the_trust_of_each_prediction(self):
        with FakeBioService():
            self.run_assembly('ont', annotate=True)
        process, task = self.predict()
        response = self.client.get(reverse('semantics:process_rdf', args=[process.id]), {'format': 'ttl'})
        graph = Graph().parse(data=response.content, format='turtle')

        [annotation] = graph.subjects(RDF.type, DQV.QualityAnnotation)
        self.assertEqual(str(graph.value(annotation, OA.hasTarget)).rsplit('#', 1)[1], f'task-{task.pk}')
        self.assertEqual(graph.value(annotation, OA.motivatedBy), DQV.qualityAssessment)
        self.assertEqual(graph.value(annotation, OBO.IAO_0000136), AMIKACIN)
        self.assertNotIn(OA.bodyValue, set(graph.predicates(annotation)))  # not with oa:hasBody (Web Annotation)
        [level] = [body for body in graph.objects(annotation, OA.hasBody) if graph.value(body, OA.hasPurpose) == OA.assessing]
        self.assertEqual(graph.value(level, RDF.value), Literal('With reservations', lang='en'))
        bodies = {str(graph.value(body, DCTERMS.identifier)): body for body in graph.objects(annotation, OA.hasBody)
                  if graph.value(body, DCTERMS.identifier) is not None}
        self.assertEqual(len(bodies), 8)
        self.assertEqual(graph.value(bodies['class_balance'], DCTERMS.type), Literal('caution'))
        self.assertIn('8%', str(graph.value(bodies['class_balance'], RDF.value)))


class VerdictRulesTests(SimpleTestCase):
    """The rules about the verdict of a tool: inferred from a class, or nothing found."""

    def trust(self, result):
        facts = {'organism': None, 'range': [], 'f1': None, 'antibiotic': {}, 'species': {}, 'trained': {},
                 'used': {}, 'declared_weights': set(), 'used_weights': set(), 'result': result}
        return {item['rule']: item for item in assess(registry_graph(), facts, 'meropenem')['evidence']}

    def test_a_verdict_inferred_from_a_class_is_with_reservations(self):
        by_rule = self.trust({'call': 'possible', 'inferred_from': ['ARO:0000020']})

        self.assertEqual(by_rule['inferred_from_class']['judgement'], 'caution')
        self.assertEqual(by_rule['inferred_from_class']['text'],
                         'The verdict comes from what the tool found for carbapenem, not for meropenem itself.')
        self.assertNotIn('not_detected', by_rule)

    def test_a_verdict_about_the_antibiotic_itself_is_for(self):
        self.assertEqual(self.trust({'call': 'R'})['inferred_from_class']['judgement'], 'for')

    def test_nothing_found_is_not_susceptible(self):
        by_rule = self.trust({'call': 'not_detected', 'inferred_from': ['ARO:0000020']})

        self.assertEqual(by_rule['not_detected']['judgement'], 'caution')
        self.assertNotIn('inferred_from_class', by_rule)

    def test_a_probability_has_neither(self):
        self.assertEqual(self.trust({'score': 0.8}), {})


class DeclaredWeightsTests(SimpleTestCase):
    """The weights a model declares for an antibiotic: those about it and those about none (shared)."""

    MODEL = URIRef('https://w3id.org/cocos/model/example')

    def setUp(self):
        self.graph = Graph()
        for name, about in (('amikacin', OBO.ARO_0000013), ('meropenem', OBO.ARO_0000073), ('shared', None)):
            weights = URIRef(f'{self.MODEL}#weights-{name}')
            self.graph.add((self.MODEL, SCHEMA.hasPart, weights))
            self.graph.add((weights, SCHEMA.sha256, Literal(name)))
            if about is not None:
                self.graph.add((weights, OBO.IAO_0000136, about))

    def declared(self, query_text, **bindings):
        return {str(row.sha256) for row in self.graph.query(query_text, initNs=PREFIXES, initBindings=bindings)}

    def test_those_of_the_antibiotic_and_the_shared_ones(self):
        self.assertEqual(self.declared(DECLARED_WEIGHTS, model=self.MODEL, antibiotic=OBO.ARO_0000013),
                         {'amikacin', 'shared'})

    def test_also_under_standard_sparql_semantics(self):
        """With the model and antibiotic given in the query (VALUES), as a SPARQL endpoint would get them."""
        values = f'VALUES (?model ?antibiotic) {{ (<{self.MODEL}> <{OBO.ARO_0000013}>) }}'
        self.assertEqual(self.declared(DECLARED_WEIGHTS.replace('WHERE {', 'WHERE {\n    ' + values, 1)),
                         {'amikacin', 'shared'})
