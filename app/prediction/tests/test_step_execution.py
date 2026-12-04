"""Prediction steps run on their own, with small fake models."""
import csv
import hashlib
import io
import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch, sentinel

from django.core.files.base import ContentFile
from django.test import TestCase

from conversion.parsers import parse_file
from core.models import File, ProcessGroup
from core.steps import StepError, get_step
from core.testing import BAKTA_JSON, FlowTestMixin
from prediction.models import NO_RESULT, PredictionRun, PredictionTask
from prediction.testing import FAKE_MODEL_VERSION, register_fake_models
from prediction.steps import get_prediction


class HalfModel:
    def __init__(self, antibiotic):
        self.antibiotic = antibiotic

    def load(self):
        pass

    def predict(self, file):
        if self.antibiotic == 'colistin':
            raise RuntimeError('no weights for colistin')
        return 0.123456 if self.antibiotic == 'amikacin' else file.annotated_genes.count() / 10


class BrokenModel(HalfModel):
    def predict(self, file):
        raise RuntimeError('model exploded')


class RuleModel(HalfModel):
    """Gives a verdict and its evidence instead of a probability, like a rule-based tool."""
    def predict(self, file):
        if self.antibiotic == 'amikacin':
            return {'call': 'R', 'evidence': [{'gene': "aac(6')-Ib"}]}
        if self.antibiotic == 'ampicillin':
            return {'call': 'not_detected'}
        return {'call': 'resistant'}  # not a known call


class PredictionStepTests(FlowTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        register_fake_models(self, {'fake_half': HalfModel, 'fake_broken': BrokenModel, 'fake_rules': RuleModel})

        self.process = ProcessGroup.objects.create(name='sample', user=self.user)
        self.genes = File(user=self.user, file_type=File.FileType.JSON)
        self.genes.file.save('genes.json', ContentFile(json.dumps(BAKTA_JSON).encode()), save=True)
        parse_file('bakta_json', BAKTA_JSON, self.genes, user=self.user)

    def make_task(self, model, antibiotics):
        step = get_step(f'predict_{model}')
        run = PredictionRun.objects.create(process=self.process, selected_models=[model], selected_antibiotics=antibiotics)
        task = PredictionTask.objects.create(process=self.process, step=step.key, run=run,
                                             parameters=step.build_parameters({'antibiotics': antibiotics}))
        task.add_input('genes', self.genes)
        return task

    def test_predicts_each_antibiotic_and_stores_results_and_csv(self):
        task = self.make_task('fake_half', ['amikacin', 'ampicillin', 'colistin'])

        task.get_step().process(task)

        task.refresh_from_db()
        n_genes = self.genes.annotated_genes.count()
        self.assertEqual(task.results, {'amikacin': {'score': 0.123456}, 'ampicillin': {'score': n_genes / 10},
                                        'colistin': NO_RESULT})
        with task.output_file('predictions').file.open('rb') as f:
            rows = list(csv.reader(io.StringIO(f.read().decode())))
        self.assertEqual(rows, [['antibiotic', 'probability', 'call'], ['amikacin', '0.1235', ''],
                                ['ampicillin', str(round(n_genes / 10, 4)), ''], ['colistin', '', '']])

    def test_a_model_can_give_a_verdict_and_its_evidence_instead_of_a_probability(self):
        task = self.make_task('fake_rules', ['amikacin', 'ampicillin', 'colistin'])

        task.get_step().process(task)

        task.refresh_from_db()
        self.assertEqual(task.results, {'amikacin': {'call': 'R', 'evidence': [{'gene': "aac(6')-Ib"}]},
                                        'ampicillin': {'call': 'not_detected'},
                                        'colistin': NO_RESULT})  # an unknown call is no result
        with task.output_file('predictions').file.open('rb') as f:
            rows = list(csv.reader(io.StringIO(f.read().decode())))
        self.assertEqual(rows, [['antibiotic', 'probability', 'call'], ['amikacin', '', 'Resistant'],
                                ['ampicillin', '', 'Not detected'], ['colistin', '', '']])

    def test_the_software_is_the_model_its_version_and_the_sha256_of_its_weights(self):
        task = self.make_task('fake_half', ['amikacin', 'colistin'])
        with tempfile.TemporaryDirectory() as directory:
            weights = Path(directory) / 'amikacin.pt'
            weights.write_bytes(b'WEIGHTS')

            shared = Path(directory) / 'shared.pt'
            shared.write_bytes(b'SHARED')

            def declared(model_name, antibiotic):
                # colistin has no weights; shared.pt is for all the antibiotics
                return {'amikacin': [weights], '': [shared]}.get(antibiotic, [])

            with patch('prediction.steps.get_model_weights', side_effect=declared):
                software = task.get_step().software(task)

        self.assertEqual(software, [{
            'name': 'fake_half', 'version': FAKE_MODEL_VERSION, 'type': 'model',
            'weights': [{'antibiotic': 'amikacin', 'sha256': hashlib.sha256(b'WEIGHTS').hexdigest()},
                        {'sha256': hashlib.sha256(b'SHARED').hexdigest()}],
        }])

    def test_a_model_that_predicts_nothing_fails_but_keeps_its_results(self):
        task = self.make_task('fake_broken', ['amikacin', 'ampicillin'])

        with self.assertRaisesMessage(StepError, 'None of the selected antibiotics could be predicted.'):
            task.get_step().process(task)

        task.refresh_from_db()
        self.assertEqual(task.results, {'amikacin': NO_RESULT, 'ampicillin': NO_RESULT})
        self.assertFalse(task.task_outputs.exists())


GET_MODEL_ADAPTER = "prediction.steps.get_model_adapter_class"


def make_mock_adapter(predict_return_value=0.73):
    fake_adapter = MagicMock()
    fake_adapter.predict.return_value = predict_return_value
    fake_cls = MagicMock(return_value=fake_adapter)
    return fake_cls, fake_adapter


class GetPredictionTests(TestCase):
    @patch(GET_MODEL_ADAPTER)
    def test_builds_adapter_loads_and_predicts(self, mock_get_adapter):
        fake_cls, fake_adapter = make_mock_adapter(0.73)
        mock_get_adapter.return_value = fake_cls
        call_order = []
        fake_adapter.load.side_effect = lambda: call_order.append("load")
        fake_adapter.predict.side_effect = lambda _: call_order.append("predict") or 0.73

        result = get_prediction("base_bakta_50", "amikacin", file=sentinel.upload)

        self.assertEqual(result, 0.73)
        mock_get_adapter.assert_called_once_with("base_bakta_50")
        fake_cls.assert_called_once_with(antibiotic="amikacin")
        fake_adapter.predict.assert_called_once_with(sentinel.upload)
        self.assertEqual(call_order, ["load", "predict"])

    @patch(GET_MODEL_ADAPTER, return_value=None)
    def test_unknown_model_raises_with_its_name(self, _):
        with self.assertRaisesRegex(ValueError, "does_not_exist"):
            get_prediction("does_not_exist", "amikacin", file=None)
