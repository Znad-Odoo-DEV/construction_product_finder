# -*- coding: utf-8 -*-
from odoo.tests import BaseCase, tagged

from ..services.extractor import Spec, extract_specs, specs_conflict, specs_match
from ..services.normalizer import detect_language, normalize, tokenize


@tagged('post_install', '-at_install', 'construction_product_finder')
class TestNormalizer(BaseCase):

    def test_arabic_indic_digits_and_units(self):
        self.assertEqual(normalize("كبل نحاس ٤ كور ١٠ ملم"), "كبل نحاس 4core 10mm")
        self.assertEqual(normalize("كوع بي في سي قياس ٢ إنش"), "كوع بي في سي قياس 2in")

    def test_english_units_and_symbols(self):
        self.assertEqual(normalize('Copper Cable 4C x 10mm²'), "copper cable 4core 10sqmm")
        self.assertEqual(normalize('PVC Elbow 2"'), "pvc elbow 2in")
        self.assertEqual(normalize("2.5 sq.mm wire"), "2.5sqmm wire")
        self.assertEqual(normalize("PPR Pipe 1/2\" PN20"), "ppr pipe 1/2in pn20")

    def test_syrian_number_words(self):
        self.assertEqual(normalize("بدي كوع بي في سي تنين إنش"), "بدي كوع بي في سي 2in")
        self.assertEqual(normalize("عطيني كبل نحاس أربع كور عشرة ميلي"), "عطيني كبل نحاس 4core 10mm")
        # A number word without a unit after it stays a word.
        self.assertEqual(normalize("four seasons paint"), "four seasons paint")

    def test_mixed_language(self):
        self.assertEqual(normalize("كبل نحاس 4 core 10 ملم"), "كبل نحاس 4core 10mm")
        self.assertEqual(normalize("PVC كوع 2 انش"), "pvc كوع 2in")
        self.assertEqual(normalize("خشب plywood 18mm"), "خشب plywood 18mm")

    def test_arabic_letter_folding_and_clitics(self):
        self.assertEqual(normalize("والكبل بالمخزن"), "كبل مخزن")
        self.assertEqual(normalize("أسلاك"), "اسلاك")
        self.assertEqual(normalize("لوحة"), "لوحه")
        self.assertEqual(normalize("شو عندكم مواد للتكييف؟"), "شو عندكم مواد تكييف")

    def test_dimensions_and_threads(self):
        self.assertEqual(normalize("LED panel 60 x 60"), "led panel 60x60")
        self.assertEqual(normalize("Board 1200×2400×18"), "board 1200x2400x18")
        self.assertEqual(normalize("M 16 anchor bolt"), "m16 anchor bolt")
        self.assertEqual(tokenize("Anchor Bolt M16x150"), ["anchor", "bolt", "m16x150"])

    def test_language_detection(self):
        self.assertEqual(detect_language("كبل نحاس 4 core"), 'ar')
        self.assertEqual(detect_language("copper cable كبل"), 'en')
        self.assertEqual(detect_language("10mm"), 'en')


@tagged('post_install', '-at_install', 'construction_product_finder')
class TestExtractor(BaseCase):

    def test_extract(self):
        specs = extract_specs(tokenize("copper cable 4 core 10 mm 60x60 M16 90 min"))
        self.assertEqual([(s.value, s.unit) for s in specs],
                         [('4', 'core'), ('10', 'mm'), ('60x60', 'dim'), ('16', 'thread'), ('90', 'min')])

    def test_families(self):
        self.assertTrue(specs_match(Spec('10', 'mm', '10mm'), Spec('10', 'sqmm', '10sqmm')))
        self.assertTrue(specs_match(Spec('2', 'in', '2in'), Spec('2', 'in', '2in')))
        self.assertTrue(specs_match(Spec('1/2', 'in', '1/2in'), Spec('0.5', 'in', '0.5in')))
        self.assertFalse(specs_match(Spec('10', 'mm', '10mm'), Spec('16', 'mm', '16mm')))
        self.assertFalse(specs_match(Spec('4', 'core', '4core'), Spec('4', 'mm', '4mm')))

    def test_conflicts(self):
        self.assertTrue(specs_conflict(Spec('10', 'mm', '10mm'), Spec('16', 'sqmm', '16sqmm')))
        self.assertFalse(specs_conflict(Spec('10', 'mm', '10mm'), Spec('4', 'core', '4core')))
        self.assertFalse(specs_conflict(Spec('10', '', '10'), Spec('16', 'mm', '16mm')))
        self.assertTrue(specs_conflict(Spec('60x60', 'dim', '60x60'), Spec('600x600', 'dim', '600x600')))
