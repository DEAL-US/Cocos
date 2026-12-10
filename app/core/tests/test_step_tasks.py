"""run_step and poll_step on single tasks, with Celery running eagerly and the fake bio service."""
import json
from datetime import timedelta

from celery.exceptions import WorkerLostError
from celery.signals import task_failure, worker_ready
from django.core.files.base import ContentFile
from django.test import TestCase
from django.utils import timezone

from conversion.models import ConversionTask
from core.models import Failure, File, AnnotatedGene, ProcessGroup, TaskStatus
from core.steps import get_step
from core.tasks import LOST_REASON, MAX_JOB_TIME, UNREACHABLE_REASON, failure_message, poll_step, run_step
from core.testing import ASSEMBLY_FASTA, BAKTA_JSON, FakeBioService, FlowTestMixin
from notifications.models import TaskNotification


class StepTasksTests(FlowTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.process = ProcessGroup.objects.create(name='sample.fastq.gz', user=self.user)

    def make_file(self, file_type, content, name):
        file = File(user=self.user, file_type=file_type)
        file.file.save(name, ContentFile(content), save=True)
        return file

    def make_task(self, step_key, inputs, parameters=None):
        step = get_step(step_key)
        task = ConversionTask.objects.create(process=self.process, step=step_key,
                                             parameters=step.build_parameters(parameters))
        for role, file in inputs.items():
            task.add_input(role, file)
        return task

    def ont_task(self, step_key='assembly_ont'):
        return self.make_task(step_key, {'reads': self.make_file(File.FileType.FASTQ, b'READS', 'reads.fastq.gz')})

    def run_task(self, task):
        run_step.delay(task.id)
        task.refresh_from_db()
        return task

    def events(self, task):
        return list(TaskNotification.objects.filter(task=task).order_by('id').values_list('event_type', 'message'))

    def test_external_step_runs_until_its_job_finishes(self):
        with FakeBioService(status_sequence=['running', 'assembled', 'annotation_pending', 'annotated']) as bio:
            task = self.run_task(self.ont_task('assembly_ont_annotated'))

        self.assertEqual(task.status, TaskStatus.COMPLETED)
        self.assertTrue(task.external_job_id)
        self.assertEqual(bio.deleted, [task.external_job_id])  # its results are in Cocos: the service frees its disk
        self.assertIsNotNone(task.started_at)
        self.assertGreaterEqual(task.finished_at, task.started_at)
        with task.output_file('assembly').file.open('rb') as f:
            self.assertEqual(f.read(), ASSEMBLY_FASTA)
        self.assertEqual(task.output_file('annotation').file_type, File.FileType.JSON)
        self.assertEqual(self.events(task), [
            (TaskNotification.EVENT_STARTED, 'The Assembly + Annotation · ONT for the sample sample.fastq.gz has started and is now running.'),
            (TaskNotification.EVENT_COMPLETED, 'The Assembly + Annotation · ONT for the sample sample.fastq.gz is complete. You can now access your results.'),
        ])

    def test_local_step_runs_at_once(self):
        annotation = self.make_file(File.FileType.JSON, json.dumps(BAKTA_JSON).encode(), 'annotation.json')
        task = self.run_task(self.make_task('extract_bakta_json', {'annotation': annotation}))

        self.assertEqual(task.status, TaskStatus.COMPLETED)
        self.assertIsNone(task.external_job_id)
        self.assertIsNotNone(task.finished_at)
        self.assertEqual(AnnotatedGene.objects.filter(file=annotation).count(), len(BAKTA_JSON['features']))

    def test_local_step_failure_is_reported_with_its_message(self):
        annotation = self.make_file(File.FileType.JSON, b'{not json', 'annotation.json')
        task = self.run_task(self.make_task('extract_bakta_json', {'annotation': annotation}))

        self.assertEqual(task.status, TaskStatus.FAILED)
        self.assertIn((TaskNotification.EVENT_FAILED, failure_message(task, permanent=True, reason='Error decoding JSON file.')),
                      self.events(task))

    def test_busy_service_retries_and_then_fails_the_task_so_it_can_be_retried(self):
        with FakeBioService(start_behavior='busy') as bio:
            task = self.run_task(self.ont_task())

        self.assertGreater(len(bio.submissions_to('assembly/ont')), 1)
        self.assertEqual(task.status, TaskStatus.FAILED)
        self.assertEqual(task.failure, Failure.TRANSIENT)
        self.assertEqual(self.events(task), [(TaskNotification.EVENT_FAILED, failure_message(
            task, reason='the service that runs it was busy for too long'))])

    def test_failure_messages_say_which_step_of_which_sample_and_whether_to_run_it_again(self):
        task = self.ont_task()
        self.assertEqual(failure_message(task),
                         'The Assembly · ONT for the sample sample.fastq.gz could not finish. Running it again may work.')
        self.assertEqual(failure_message(task, permanent=True, reason='The file is empty.'),
                         'The Assembly · ONT for the sample sample.fastq.gz could not process its input: The file is '
                         'empty. Running it again with the same input would fail too.')

    def test_failed_and_missing_jobs_fail_the_task(self):
        cases = [
            ('failed job', {'status_sequence': ['running', 'failed']}, None),
            ('missing job', {'missing_jobs': True}, 'the service that ran it lost the job'),
        ]
        for label, fake_options, reason in cases:
            with self.subTest(label), FakeBioService(**fake_options) as bio:
                task = self.run_task(self.ont_task())
                self.assertEqual(task.status, TaskStatus.FAILED)
                # Which step of which sample, and whether to run it again; the error of the job stays in the task
                permanent = task.failure == Failure.PERMANENT
                self.assertIn((TaskNotification.EVENT_FAILED, failure_message(task, permanent, reason)), self.events(task))
                self.assertFalse(task.task_outputs.exists())
                self.assertEqual(bio.deleted, [])

    def test_results_that_cannot_be_collected_fail_after_retries(self):
        with FakeBioService(annotation_payload='not a bakta json'):
            task = self.run_task(self.ont_task('assembly_ont_annotated'))

        self.assertEqual(task.status, TaskStatus.FAILED)
        self.assertIn((TaskNotification.EVENT_FAILED, failure_message(task, reason='its results could not be downloaded')),
                      self.events(task))

    def test_only_pending_tasks_are_started(self):
        task = self.ont_task()
        task.status = TaskStatus.FAILED
        task.save()
        with FakeBioService() as bio:
            self.run_task(task)
        self.assertEqual(bio.submissions, [])

    def running(self, task, job_id=None):
        task.status = TaskStatus.RUNNING
        task.started_at = timezone.now()
        task.external_job_id = job_id
        task.save()
        return task

    def test_a_long_job_is_followed_beyond_the_retries_for_errors(self):
        with FakeBioService(status_sequence=['running'] * 150 + ['assembled']):
            task = self.run_task(self.ont_task())

        self.assertEqual(task.status, TaskStatus.COMPLETED)

    def test_a_job_that_runs_for_too_long_fails_the_task(self):
        with FakeBioService(status_sequence=['running']) as bio:
            task = self.running(self.ont_task(), job_id=bio._new_job('assembly', False))
            task.started_at = timezone.now() - MAX_JOB_TIME - timedelta(minutes=1)
            task.save()
            poll_step.delay(task.id)

        task.refresh_from_db()
        self.assertEqual(task.status, TaskStatus.FAILED)
        self.assertIn((TaskNotification.EVENT_FAILED, failure_message(task, reason='the service that runs it took too long')),
                      self.events(task))

    def test_task_whose_worker_process_died_is_failed(self):
        task = self.running(self.make_task('extract_bakta_json', {
            'annotation': self.make_file(File.FileType.JSON, json.dumps(BAKTA_JSON).encode(), 'annotation.json')}))
        lost = WorkerLostError('Worker exited prematurely: signal 9 (SIGKILL).')

        task_failure.send(sender=run_step, task_id='x', exception=lost, args=(task.id,), kwargs={})

        task.refresh_from_db()
        self.assertEqual(task.status, TaskStatus.FAILED)
        self.assertEqual(task.failure, Failure.TRANSIENT)
        self.assertIn('WorkerLostError', task.error)
        self.assertIn((TaskNotification.EVENT_FAILED, failure_message(task, reason=LOST_REASON)), self.events(task))

    def test_a_task_whose_service_stays_unreachable_is_failed(self):
        pending = self.ont_task()
        running = self.running(self.ont_task(), job_id='job-1')

        task_failure.send(sender=run_step, task_id='x', exception=ConnectionError('refused'), args=(pending.id,), kwargs={})
        task_failure.send(sender=poll_step, task_id='x', exception=ConnectionError('refused'), args=(running.id,), kwargs={})

        for task in (pending, running):
            task.refresh_from_db()
            self.assertEqual(task.status, TaskStatus.FAILED)
            self.assertEqual(task.failure, Failure.TRANSIENT)
            self.assertIn((TaskNotification.EVENT_FAILED, failure_message(task, reason=UNREACHABLE_REASON)), self.events(task))

    def test_a_poll_lost_with_its_worker_is_sent_again(self):
        with FakeBioService() as bio:
            task = self.running(self.ont_task(), job_id=bio._new_job('assembly', False))
            task_failure.send(sender=poll_step, task_id='x', exception=WorkerLostError(), args=(task.id,), kwargs={})

        task.refresh_from_db()
        self.assertEqual(task.status, TaskStatus.COMPLETED)

    def test_lost_worker_handler_ignores_tasks_that_are_not_running(self):
        task = self.make_task('extract_bakta_json', {
            'annotation': self.make_file(File.FileType.JSON, json.dumps(BAKTA_JSON).encode(), 'annotation.json')})
        task.status = TaskStatus.COMPLETED
        task.save()

        task_failure.send(sender=run_step, task_id='x', exception=WorkerLostError(), args=(task.id,), kwargs={})

        task.refresh_from_db()
        self.assertEqual(task.status, TaskStatus.COMPLETED)

    def test_worker_start_fails_local_tasks_left_running_and_polls_external_ones_again(self):
        local = self.running(self.make_task('extract_bakta_json', {
            'annotation': self.make_file(File.FileType.JSON, json.dumps(BAKTA_JSON).encode(), 'annotation.json')}))
        with FakeBioService() as bio:
            external = self.running(self.ont_task(), job_id=bio._new_job('assembly', False))
            worker_ready.send(sender=None)

        local.refresh_from_db()
        external.refresh_from_db()
        self.assertEqual(local.status, TaskStatus.FAILED)
        self.assertEqual(local.error, 'Worker restarted while the task was running')
        self.assertEqual(external.status, TaskStatus.COMPLETED)
