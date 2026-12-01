from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.test import TestCase
from core.models import AnnotatedGene, File
from conversion.parsers import PARSERS, get_parser, parse_file, register_parser
from parsers.bakta_json.parser import BaktaJsonParser
from prediction.adapters.input_utils import presence_from_list
from pathlib import Path
import json

User = get_user_model()

class ParserRegistryTests(TestCase):
    def test_registered_and_unknown_parser_lookup(self):
        cases = [
            ("bakta_json", True),
            ("unknown_parser", False),
        ]
        for parser_name, should_exist in cases:
            with self.subTest(parser_name=parser_name):
                parser = get_parser(parser_name)
                if should_exist:
                    self.assertIsNotNone(parser)
                    self.assertTrue(hasattr(parser, "parse"))
                else:
                    self.assertIsNone(parser)

    def test_register_and_parse_dispatch(self):
        
        self.addCleanup(PARSERS.pop, "dummy_parser_test", None)

        @register_parser("dummy_parser_test")
        class DummyParser:
            def parse(self, data, file, user=None, options=None):
                return {"ok": True, "data": data, "file_name": file.name, "user": user}

        out = parse_file("dummy_parser_test", {"x": 1}, ContentFile(b"", name="x.dat"), user="u")
        self.assertEqual(out["ok"], True)
        self.assertEqual(out["data"], {"x": 1})
        self.assertEqual(out["file_name"], "x.dat")
        self.assertEqual(out["user"], "u")

    def test_parse_file_raises_for_unknown_parser(self):
        with self.assertRaises(RuntimeError):
            parse_file("not_registered", {}, ContentFile(b"", name="x.json"), user=None)


class BaktaJsonParserTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="pass1234")
        self.parser = BaktaJsonParser()
        self.fixture_path = Path(__file__).parent / "fixtures" / "small.json"

    def _json_file(self):
        return File.objects.create(user=self.user, file_type=File.FileType.JSON)

    def _load_small_payload(self):
        return json.loads(self.fixture_path.read_text(encoding="utf-8"))

    def test_correct_parsing(self):
        payload = self._load_small_payload()
        feature = payload["features"][0]
        single_feature_payload = {"features": [feature]}
        cases = [
            ({"complete_version": False}, None, None, None, None),
            (
                {"complete_version": True},
                feature["start"],
                feature["stop"],
                feature["nt"],
                feature["aa"],
            ),
        ]
        for options, expected_start, expected_stop, expected_nt, expected_aa in cases:
            with self.subTest(options=options):
                upload = self.parser.parse(
                    single_feature_payload,
                    self._json_file(),
                    user=self.user,
                    options=options,
                )
                self.assertIsInstance(upload, File)
                self.assertEqual(upload.annotated_genes.count(), 1)
                gene = upload.annotated_genes.get()
                self.assertEqual(gene.identifiers, [*feature["db_xrefs"], feature["product"], feature["gene"]])
                self.assertEqual(gene.expert, feature["expert"][0]["type"])
                self.assertEqual(gene.start, expected_start)
                self.assertEqual(gene.stop, expected_stop)
                self.assertEqual(gene.nt, expected_nt)
                self.assertEqual(gene.aa, expected_aa)

    def test_each_feature_is_its_own_gene(self):
        # Bakta gives almost every CDS the same SO:0001217 cross-reference, and several CDS the same product.
        payload = self._load_small_payload()
        upload = self.parser.parse(payload, self._json_file(), user=self.user)
        self.assertEqual(upload.annotated_genes.count(), len(payload["features"]))

    def test_genes_of_different_files_are_not_merged(self):
        payload = self._load_small_payload()
        first = self.parser.parse({"features": [payload["features"][0]]}, self._json_file(), user=self.user)
        second = self.parser.parse({"features": [payload["features"][2]]}, self._json_file(), user=self.user)
        features = ["UniRef:UniRef50_B2TYL0", "UniRef:UniRef50_P23830"]
        self.assertEqual(presence_from_list(features, first), [1, 0])
        self.assertEqual(presence_from_list(features, second), [0, 1])

    def test_parsing_a_file_again_replaces_its_genes(self):
        payload = self._load_small_payload()
        upload = self._json_file()
        self.parser.parse(payload, upload, user=self.user)
        self.parser.parse(payload, upload, user=self.user)
        self.assertEqual(upload.annotated_genes.count(), len(payload["features"]))

    def test_annotated_gene_requires_json_file(self):
        fasta_file = File.objects.create(user=self.user, file_type=File.FileType.FASTA)
        gene = AnnotatedGene(file=fasta_file, identifiers=['gatA'], expert='expert')

        with self.assertRaises(ValidationError):
            gene.save()
