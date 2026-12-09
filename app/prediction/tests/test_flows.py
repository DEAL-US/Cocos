"""End-to-end prediction flows through the views.

Genes come from a real Bakta JSON upload; models are small fake adapters registered for the
test (plus one smoke test with the real base_bakta_50 model). These tests describe
user-visible behaviour and must keep passing unchanged across internal refactors.
"""
import csv
import io
import json

from django.contrib import messages
from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import File, ProcessGroup, TaskStatus
from core.testing import BAKTA_JSON, FakeBioService, FlowTestMixin
from prediction.models import PredictionRun
from prediction.adapters.registry import MODEL_ANTIBIOTICS, get_model_endpoint
from conversion.tests.test_flows import ConversionFlowMixin
from prediction.results import CALLS
from prediction.testing import FAKE_MODEL_VERSION, register_fake_models


class ConstantModel:
    value = 0.25

    def __init__(self, antibiotic):
        self.antibiotic = antibiotic

    def load(self):
        pass

    def predict(self, file):
        return self.value if self.antibiotic == 'amikacin' else 1 - self.value


class GeneCountModel(ConstantModel):
    def predict(self, file):
        return file.annotated_genes.count() / 10


class BrokenModel(ConstantModel):
    def predict(self, file):
        raise RuntimeError('model exploded')


FAKE_MODELS = {
    'fake_constant': (ConstantModel, ['amikacin', 'ampicillin']),
    'fake_genes': (GeneCountModel, ['amikacin']),
    'fake_broken': (BrokenModel, ['amikacin', 'ampicillin']),
}


class PredictionFlowTests(FlowTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.real_model_antibiotics = dict(MODEL_ANTIBIOTICS)
        register_fake_models(self, FAKE_MODELS)

        payload = SimpleUploadedFile('sample.json', json.dumps(BAKTA_JSON).encode(), content_type='application/json')
        with FakeBioService():
            self.client.post(reverse('conversion:annotation_from_json'), data={'feature_file': payload})
        self.process = ProcessGroup.objects.get(user=self.user)
        self.genes_file = File.objects.get(user=self.user, file_type=File.FileType.JSON)

    def predict(self, models, antibiotics, sample_id=None):
        return self.client.post(reverse('prediction:prediction_matrix'), data={
            'models': models,
            'antibiotics': antibiotics,
            'sample_id': sample_id if sample_id is not None else self.process.id,
        })

    def predictions_on_status_page(self):
        response = self.client.get(reverse('conversion:process_status', args=[self.process.id]))
        self.assertEqual(response.status_code, 200)
        return response.context['predictions']

    def download_csv(self, prediction_id):
        response = self.client.post(reverse('prediction:download_csv', args=[prediction_id]))
        self.assertEqual(response.status_code, 200)
        content = b''.join(response.streaming_content).decode()
        return list(csv.reader(io.StringIO(content)))

    def test_prediction_page_lists_inputs_models_and_antibiotics(self):
        response = self.client.get(reverse('prediction:prediction'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(str(self.process.id), [option['id'] for option in response.context['sample_options']])
        self.assertContains(response, 'id="models-list"')
        options = response.context['available_antibiotics']
        self.assertTrue({('amikacin', 'Amikacin'), ('ampicillin', 'Ampicillin')} <= set(options))
        labels = [label for _, label in options]
        self.assertEqual(labels, sorted(labels, key=str.casefold))  # alphabetical, whatever the case of the name

    def broken_sample(self):
        """A sample whose annotation cannot be read: its gene extraction fails for good."""
        broken = SimpleUploadedFile('broken.json', json.dumps({'features': ['not a feature']}).encode(),
                                    content_type='application/json')
        with FakeBioService():
            self.client.post(reverse('conversion:annotation_from_json'), data={'feature_file': broken})
        return ProcessGroup.objects.filter(user=self.user).order_by('-id').first()

    def sample_models(self, sample):
        models = self.client.get(reverse('prediction:sample_models', args=[sample.id])).json()['models']
        return next(model for model in models if model['model'] == 'fake_constant')

    def test_a_step_that_failed_for_good_is_not_planned_again(self):
        sample = self.broken_sample()

        model = self.sample_models(sample)
        self.assertEqual(model['status'], 'incompatible')
        self.assertIn('The Gene extraction · Bakta JSON already failed on this sample and would fail again with the '
                      'same software. The sample page says why.', model['reasons'])
        self.assertEqual(self.predict(['fake_constant'], ['amikacin'], sample.id).status_code, 400)

    def test_a_new_version_of_the_software_tries_it_again(self):
        sample = self.broken_sample()

        with self.settings(COCOS_VERSION='99.0.0'):  # the extraction is part of Cocos
            model = self.sample_models(sample)
        self.assertEqual(model['status'], 'reachable')
        self.assertEqual(model['steps'], [{'label': 'Gene extraction · Bakta JSON', 'tools': [], 'software': []}])

    def test_prediction_with_several_models_builds_matrix_and_csv(self):
        response = self.predict(['fake_constant', 'fake_genes'], ['amikacin', 'ampicillin'])
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()['process_id'], self.process.id)

        [prediction] = self.predictions_on_status_page()
        self.assertEqual(prediction['status'], TaskStatus.COMPLETED)
        self.assertTrue(prediction['can_download'])
        self.assertEqual(prediction['matrix']['models'], ['fake_constant', 'fake_genes'])
        self.assertEqual(prediction['matrix']['antibiotics'], ['amikacin', 'ampicillin'])
        self.assertEqual(prediction['matrix']['antibiotic_labels'], ['Amikacin', 'Ampicillin'])  # for people
        self.assertEqual(prediction['matrix']['labels'], ['fake_constant', 'fake_genes'])  # no schema:name: their identifier
        n_genes = self.genes_file.annotated_genes.count()
        self.assertEqual(prediction['matrix']['data'][0], [{'score': 0.25}, {'score': n_genes / 10}])
        self.assertEqual(prediction['matrix']['data'][1][0], {'score': 0.75})

        rows = self.download_csv(prediction['id'])
        self.assertEqual(rows[0], ['Antibiotic', 'fake_constant', 'fake_genes', 'Average probability'])
        self.assertEqual(rows[1], ['Amikacin', '0.25', str(round(n_genes / 10, 4)), str(round((0.25 + n_genes / 10) / 2, 4))])
        self.assertEqual(rows[2][0], 'Ampicillin')
        self.assertEqual(rows[2][1], '0.75')

    def test_each_model_shows_its_version_the_tools_it_used_and_why_it_failed(self):
        self.predict(['fake_constant', 'fake_broken'], ['amikacin'])

        [prediction] = self.predictions_on_status_page()
        constant, broken = prediction['model_details']
        self.assertEqual((constant['name'], constant['version'], constant['error']), ('fake_constant', FAKE_MODEL_VERSION, ''))
        self.assertEqual(constant['software'][0], f'fake_constant {FAKE_MODEL_VERSION}')
        self.assertTrue(constant['software'][-1].startswith('Cocos'))
        self.assertEqual(broken['name'], 'fake_broken')
        self.assertEqual(broken['error'], 'None of the selected antibiotics could be predicted.')
        self.assertEqual([model['name'] for model in prediction['models_with_errors']], ['fake_broken'])

    def test_each_result_of_the_matrix_has_its_trust(self):
        self.predict(['fake_constant', 'fake_broken'], ['amikacin'])

        [prediction] = self.predictions_on_status_page()
        [[trust, no_result]] = prediction['matrix']['trust']
        self.assertIsNone(no_result)
        # A fake model for any bacteria, on a sample whose organism is unknown
        self.assertEqual(trust['level'], 'With reservations')
        self.assertEqual([item['rule'] for item in trust['evidence']], ['species'])

    def test_failing_model_gives_empty_cell_but_prediction_completes(self):
        self.predict(['fake_constant', 'fake_broken'], ['amikacin'])

        [prediction] = self.predictions_on_status_page()
        self.assertEqual(prediction['status'], TaskStatus.COMPLETED)
        self.assertEqual(prediction['matrix']['data'], [[{'score': 0.25}, 'NO_RESULT']])
        rows = self.download_csv(prediction['id'])
        self.assertEqual(rows[1], ['Amikacin', '0.25', '', '0.25'])

    def test_antibiotics_no_chosen_model_predicts_have_no_result_and_unknown_ones_are_dropped(self):
        self.predict(['fake_genes'], ['amikacin', 'ampicillin', 'unknown'])
        [prediction] = self.predictions_on_status_page()
        self.assertEqual(prediction['antibiotics'], ['amikacin', 'ampicillin'])
        self.assertEqual(prediction['matrix']['data'][1], ['NO_RESULT'])

    def test_invalid_requests_are_rejected(self):
        cases = [
            ('no models', [], ['amikacin'], None),
            ('no antibiotics', ['fake_constant'], [], None),
            ('no valid combination', ['fake_genes'], ['ampicillin'], None),
            ('no sample', ['fake_constant'], ['amikacin'], ''),
            ('unknown sample', ['fake_constant'], ['amikacin'], 999999),
        ]
        for label, models, antibiotics, sample_id in cases:
            with self.subTest(label):
                response = self.predict(models, antibiotics, sample_id)
                self.assertEqual(response.status_code, 400)
                # The page shows the error itself: no flash message is left for the next page
                self.assertFalse([m for m in get_messages(response.wsgi_request) if m.level == messages.ERROR])
        self.assertFalse(PredictionRun.objects.exists())

    def test_other_user_cannot_predict_on_or_download_my_results(self):
        self.predict(['fake_constant'], ['amikacin'])
        prediction = PredictionRun.objects.get()

        self.client.login(username='other-user', password='pass1234')
        self.assertEqual(self.predict(['fake_constant'], ['amikacin']).status_code, 400)
        response = self.client.post(reverse('prediction:download_csv', args=[prediction.id]))
        self.assertEqual(response.status_code, 404)

    def test_real_models_smoke(self):
        # The models that run in Cocos: those that run in a service need it, and the tests have none
        real_models = {name: antibiotics for name, antibiotics in self.real_model_antibiotics.items()
                       if antibiotics and not get_model_endpoint(name)}
        if not real_models:
            self.skipTest('No real models with weights are registered in this environment')

        # K. pneumoniae: the demonstration model of Klebsiella runs too, and the others are for Bacteria
        self.process.organism = 'NCBITaxon:573'
        self.process.save(update_fields=['organism'])

        for name, antibiotics in real_models.items():
            with self.subTest(model=name):
                run_id = self.predict([name], [antibiotics[0]]).json()['run_id']

                [prediction] = [p for p in self.predictions_on_status_page() if p['id'] == run_id]
                self.assertEqual(prediction['status'], TaskStatus.COMPLETED)
                cell = prediction['matrix']['data'][0][0]
                if 'score' in cell:  # a model that gives a probability
                    self.assertIsInstance(cell['score'], float)
                    self.assertTrue(0 <= cell['score'] <= 1)
                else:  # a rule-based model gives a call (e.g. R) instead
                    self.assertIn(cell['call'], CALLS)


class PredictionWithPreparationTests(ConversionFlowMixin, TestCase):
    """The prediction page offers every sample, and runs the preparation the selected models need."""

    def setUp(self):
        super().setUp()
        register_fake_models(self, FAKE_MODELS)

    def predict(self, sample, models=('fake_constant', 'fake_genes'), antibiotics=('amikacin',)):
        return self.client.post(reverse('prediction:prediction_matrix'), data={
            'models': list(models), 'antibiotics': list(antibiotics), 'sample_id': sample.id})

    def models_of(self, sample):
        response = self.client.get(reverse('prediction:sample_models', args=[sample.id]))
        self.assertEqual(response.status_code, 200)
        return {model['model']: model for model in response.json()['models']}

    def test_each_model_says_which_antibiotics_it_predicts(self):
        with FakeBioService():
            self.run_assembly('ont')
        models = self.models_of(self.latest_process())
        self.assertEqual(models['fake_constant']['antibiotics'], ['amikacin', 'ampicillin'])
        self.assertEqual(models['fake_genes']['antibiotics'], ['amikacin'])

    def test_an_assembly_is_annotated_once_and_then_every_model_predicts(self):
        with FakeBioService():
            self.run_assembly('ont')
        sample = self.latest_process()
        self.assertEqual([step['label'] for step in self.models_of(sample)['fake_constant']['steps']],
                         ['Annotation', 'Gene extraction · Bakta JSON'])

        with FakeBioService() as bio:
            response = self.predict(sample)

        self.assertEqual(response.status_code, 202)
        self.assertEqual(len(bio.submissions_to('annotation/upload')), 1)  # shared by both models
        run = PredictionRun.objects.get(process=sample)
        self.assertEqual(run.status, TaskStatus.COMPLETED)
        self.assertEqual(self.models_of(sample)['fake_constant']['status'], 'ready')

    def test_the_preparation_says_which_tools_it_will_use_and_the_models_their_version(self):
        with FakeBioService():
            self.run_assembly('ont')
            model = self.models_of(self.latest_process())['fake_constant']

        annotation = model['steps'][0]
        self.assertEqual(annotation['tools'], ['Bakta 1.12.1'])
        self.assertIn('Bakta database 6.0 (light)', annotation['software'])
        self.assertEqual(model['version'], FAKE_MODEL_VERSION)

    def test_the_reads_of_an_assembly_that_may_work_later_are_assembled_again(self):
        with FakeBioService(status_sequence=['failed'], error_kind='resources'):
            self.run_assembly('ont', annotate=True)
        sample = self.latest_process()
        self.assertEqual([step['label'] for step in self.models_of(sample)['fake_constant']['steps']],
                         ['Assembly + Annotation · ONT', 'Gene extraction · Bakta JSON'])

        with FakeBioService() as bio:
            self.predict(sample, models=['fake_constant'])

        self.assertEqual(len(bio.submissions_to('assembly/ont')), 1)
        self.assertEqual(PredictionRun.objects.get(process=sample).status, TaskStatus.COMPLETED)

    def test_reads_whose_assembly_failed_for_good_are_not_assembled_again_with_the_same_tools(self):
        with FakeBioService(status_sequence=['failed'], error_kind='input'):
            self.run_assembly('ont', annotate=True)
        sample = self.latest_process()

        with FakeBioService():  # what the service has installed: the same tools
            model = self.models_of(sample)['fake_constant']
        self.assertEqual(model['status'], 'incompatible')
        self.assertIn('The Assembly · ONT would run the same tools as the Assembly + Annotation · ONT, which already '
                      'failed on this sample. The sample page says why.', model['reasons'])

    def test_samples_being_processed_are_offered_disabled_and_rejected(self):
        with FakeBioService():
            self.run_assembly('ont')
        sample = self.latest_process()
        sample.tasks.update(status=TaskStatus.RUNNING)

        options = self.client.get(reverse('prediction:prediction')).context['sample_options']
        self.assertEqual([option['processing'] for option in options if option['id'] == str(sample.id)], [True])
        self.assertTrue(self.client.get(reverse('prediction:sample_models', args=[sample.id])).json()['processing'])
        self.assertEqual(self.predict(sample).status_code, 400)
        self.assertFalse(PredictionRun.objects.exists())

    def test_other_users_samples_are_not_found(self):
        with FakeBioService():
            self.run_assembly('ont')
        sample = self.latest_process()
        self.client.login(username='other-user', password='pass1234')

        self.assertEqual(self.client.get(reverse('prediction:sample_models', args=[sample.id])).status_code, 404)
        self.assertEqual(self.predict(sample).status_code, 400)
