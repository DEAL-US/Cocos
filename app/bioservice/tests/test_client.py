from unittest.mock import MagicMock, patch
import requests
from django.test import TestCase

from bioservice.client import (
    annotate_from_fasta,
    delete_job,
    download_assembly_fasta_result,
    download_bakta_json_result,
    get_job_software,
    get_job_status,
    sequence_illumina,
    sequence_ont,
)

class BioApiClientTests(TestCase):
    @patch("bioservice.client.requests.get")
    def test_get_job_status_success(self, mock_get):
        response = MagicMock(status_code=200)
        response.json.return_value = {"status": "running"}
        mock_get.return_value = response
        self.assertEqual(get_job_status("job-1"), ("running", 200))

    @patch("bioservice.client.requests.get")
    def test_get_job_status_missing_job_returns_404_without_raising(self, mock_get):
        mock_get.return_value = MagicMock(status_code=404)
        self.assertEqual(get_job_status("job-1"), (None, 404))

    @patch("bioservice.client.requests.get")
    def test_get_job_software(self, mock_get):
        response = MagicMock(status_code=200)
        response.json.return_value = {"status": "annotated", "software": [{"name": "Bakta", "version": "1.12.1"}]}
        mock_get.return_value = response
        self.assertEqual(get_job_software("job-1"), [{"name": "Bakta", "version": "1.12.1"}])

    @patch("bioservice.client.requests.get")
    def test_get_job_software_of_a_job_the_service_does_not_know(self, mock_get):
        mock_get.return_value = MagicMock(status_code=404)
        self.assertEqual(get_job_software("job-1"), [])

    @patch("bioservice.client.requests.get")
    def test_download_bakta_json_result_success(self, mock_get):
        response = MagicMock(status_code=200)
        response.json.return_value = {"features": []}
        mock_get.return_value = response
        out = download_bakta_json_result("job-1")
        self.assertEqual(out["features"], [])

    @patch("bioservice.client.requests.get")
    def test_download_assembly_fasta_success(self, mock_get):
        response = MagicMock(status_code=200)
        response.content = b">x\nATG\n"
        mock_get.return_value = response
        self.assertEqual(download_assembly_fasta_result("job-1"), b">x\nATG\n")

    @patch("bioservice.client.requests.delete")
    def test_delete_job_accepts_a_job_the_service_no_longer_has(self, mock_delete):
        mock_delete.return_value = MagicMock(status_code=404)
        delete_job("job-1")
        mock_delete.return_value = MagicMock(status_code=500, raise_for_status=MagicMock(side_effect=requests.HTTPError()))
        with self.assertRaises(requests.HTTPError):
            delete_job("job-1")
        self.assertTrue(mock_delete.call_args.kwargs.get("timeout"))

    @patch("bioservice.client.requests.get")
    def test_no_request_waits_forever_for_the_service(self, mock_get):
        response = MagicMock(status_code=200, content=b"")
        response.json.return_value = {"status": "running", "features": []}
        mock_get.return_value = response
        for call in (get_job_status, get_job_software, download_bakta_json_result, download_assembly_fasta_result):
            with self.subTest(call.__name__):
                mock_get.reset_mock()
                call("job-1")
                self.assertTrue(mock_get.call_args.kwargs.get("timeout"))

    @patch("bioservice.client.requests.post")
    def test_annotate_from_fasta_success(self, mock_post):
        response = MagicMock(status_code=200)
        response.json.return_value = {"job_id": "a1", "status": "running"}
        mock_post.return_value = response
        out = annotate_from_fasta(b"fasta")
        self.assertEqual(out["job_id"], "a1")
        self.assertEqual(out["status"], "running")

    @patch("bioservice.client.requests.post")
    def test_sequence_illumina_success(self, mock_post):
        response = MagicMock(status_code=200)
        response.json.return_value = {"job_id": "s1", "status": "running"}
        mock_post.return_value = response
        out = sequence_illumina(b"r1", b"r2")
        self.assertEqual(out["job_id"], "s1")
        self.assertEqual(out["status"], "running")

    @patch("bioservice.client.requests.post")
    def test_sequence_ont_success(self, mock_post):
        response = MagicMock(status_code=200)
        response.json.return_value = {"job_id": "s2", "status": "running"}
        mock_post.return_value = response
        out = sequence_ont(b"reads")
        self.assertEqual(out["job_id"], "s2")
        self.assertEqual(out["status"], "running")

    def test_raise_http_error(self):
        cases = [
            (get_job_status, "get", ("job-1",)),
            (download_bakta_json_result, "get", ("job-1",)),
            (download_assembly_fasta_result, "get", ("job-1",)),
        ]
        for function, method, args in cases:
            with self.subTest(fn=function.__name__):
                with patch(f"bioservice.client.requests.{method}") as mock_req:
                    response = MagicMock(status_code=500)
                    response.raise_for_status.side_effect = requests.exceptions.HTTPError("boom")
                    mock_req.return_value = response
                    with self.assertRaises(requests.exceptions.HTTPError):
                        function(*args)

    def test_busy_503_returns_json(self):
        cases = [
            (annotate_from_fasta, (b"fasta",)),
            (sequence_illumina, (b"r1", b"r2")),
            (sequence_ont, (b"reads",)),
        ]
        for function, args in cases:
            with self.subTest(fn=function.__name__):
                with patch("bioservice.client.requests.post") as mock_post:
                    response = MagicMock(status_code=503)
                    response.json.return_value = {"status": "busy"}
                    mock_post.return_value = response
                    self.assertEqual(function(*args)["status"], "busy")

    @patch("bioservice.client.requests.post")
    def test_sequence_ont_timeout_returns_busy_status(self, mock_post):
        mock_post.side_effect = requests.exceptions.ReadTimeout()
        self.assertEqual(sequence_ont(b"reads")["status"], "busy")

    @patch("bioservice.client.requests.post")
    def test_sequence_ont_request_exception_is_raised(self, mock_post):
        mock_post.side_effect = requests.exceptions.RequestException("connection")
        with self.assertRaises(requests.exceptions.RequestException):
            sequence_ont(b"reads")
