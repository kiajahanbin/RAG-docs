from unittest.mock import patch
from django.test import SimpleTestCase
from PIL import Image, ImageDraw
from scripts.converter_entry import ocr_reading, ocr_scale, table_rows, read_table_rows, select_table_reading


class ConverterOCRTests(SimpleTestCase):
    def table(self):
        image=Image.new('L',(1400,1000),255)
        draw=ImageDraw.Draw(image)
        for y in (100,350,600):
            draw.rectangle((100,y,400,y+79),fill=0)
            draw.rectangle((900,y,1250,y+79),fill=0)
        self.addCleanup(image.close)
        return image

    def test_table_requires_aligned_gutter_and_bounded_rows(self):
        self.assertEqual(len(table_rows(self.table())),3)
        self.assertEqual(table_rows(self.page(80)),[])
        image=self.table()
        ImageDraw.Draw(image).rectangle((400,350,900,429),fill=0)
        self.assertEqual(table_rows(image),[])

    @patch('pytesseract.image_to_string')
    def test_table_preserves_header_with_block_fallback(self,read):
        read.side_effect=['','','عنوان مقدار']+['مبلغ ۸۰ تومان']*3+['مهلت ۱۵ روز']*3
        image=self.table()
        text=read_table_rows(image,table_rows(image))
        self.assertEqual(text,'عنوان مقدار\nمبلغ ۸۰ تومان\nمهلت ۱۵ روز')
        self.assertEqual(read.call_args_list[2].kwargs['config'],'--psm 13')

    @patch('pytesseract.image_to_string')
    def test_unreadable_table_row_rejects_partial_read(self,read):
        read.side_effect=['','','']
        image=self.table()
        self.assertEqual(read_table_rows(image,table_rows(image)),'')

    @patch('pytesseract.image_to_string')
    def test_table_numeric_disagreement_still_requires_review(self,read):
        read.side_effect=['مبلغ ۰ تومان']+['عنوان مقدار']*3+['مبلغ ۸۰ تومان']*3+['مهلت ۱۵ روز']*3
        text,quality=ocr_reading(self.table())
        self.assertIn('۸۰',text)
        self.assertTrue(quality['numeric_disagreement'])

    def test_agreement_selects_complete_reading_without_splicing_numbers(self):
        text,disagrees=select_table_reading(['مدت ۲۶ ماه','مدت ۳۶ ماه','مدت 36 ماه'])
        self.assertEqual(text,'مدت ۳۶ ماه')
        self.assertTrue(disagrees)
        text,disagrees=select_table_reading(['مبلغ ۱۲ روز ۳','مبلغ ۱ روز ۲۳','مبلغ ۴ روز ۵'])
        self.assertEqual(text,'مبلغ ۱۲ روز ۳')
        self.assertTrue(disagrees)

    @patch('pytesseract.image_to_string')
    def test_alternative_disagreement_is_not_hidden_by_agreement_with_original(self,read):
        read.side_effect=['مدت ۳۶ ماه\nمدت ۳۶ ماه\nمدت ۳۶ ماه']+['مدت ۲۶ ماه','مدت ۳۶ ماه','مدت ۳۶ ماه']*3
        text,quality=ocr_reading(self.table())
        self.assertNotIn('۲۶',text)
        self.assertTrue(quality['numeric_disagreement'])

    def page(self, height):
        image=Image.new('L',(600,1000),255)
        draw=ImageDraw.Draw(image)
        for y in (100,350,600):
            draw.rectangle((100,y,500,y+height-1),fill=0)
        self.addCleanup(image.close)
        return image

    def test_only_large_separated_print_is_scaled(self):
        self.assertEqual(ocr_scale(self.page(30)),1)
        self.assertAlmostEqual(ocr_scale(self.page(80)),.6)
        self.assertEqual(ocr_scale(self.page(200)),1)

    @patch('scripts.converter_entry.single_column_lines',return_value=[])
    @patch('pytesseract.image_to_string')
    def test_disagreement_is_propagated_without_inventing_digits(self,read,regions):
        read.side_effect=['مبلغ ۸۰ تومان','مبلغ ۰ تومان']
        text,quality=ocr_reading(self.page(80))
        self.assertEqual(text,'مبلغ ۰ تومان')
        self.assertTrue(quality['numeric_disagreement'])
        self.assertEqual(read.call_count,2)

    @patch('scripts.converter_entry.single_column_lines',return_value=[])
    @patch('pytesseract.image_to_string')
    def test_empty_second_read_cannot_destroy_first(self,read,regions):
        read.side_effect=['مبلغ ۸۰ تومان','']
        text,quality=ocr_reading(self.page(80))
        self.assertEqual(text,'مبلغ ۸۰ تومان')
        self.assertTrue(quality['ocr_fallback'])

    @patch('pytesseract.image_to_string')
    def test_small_text_uses_only_one_read(self,read):
        read.return_value='text'
        self.assertEqual(ocr_reading(self.page(20)),('text',{}))
        read.assert_called_once()

    def test_multi_column_or_dense_layout_is_not_read_as_single_lines(self):
        from scripts.converter_entry import single_column_lines
        image=self.page(80)
        ImageDraw.Draw(image).rectangle((240,0,420,999),fill=255)
        self.assertEqual(single_column_lines(image),[])
        self.assertEqual(single_column_lines(self.page(200)),[])

    @patch('pytesseract.image_to_string')
    def test_line_reading_recovers_omitted_exception(self,read):
        read.side_effect=['مبلغ ۸۰ تومان','مبلغ ۸۰ تومان','پرداخت پس از تأیید','سیل جریمه ندارد']
        text,quality=ocr_reading(self.page(80))
        self.assertIn('سیل جریمه ندارد',text)
        self.assertFalse(quality['numeric_disagreement'])
        self.assertEqual(read.call_count,4)

    @patch('pytesseract.image_to_string')
    def test_missing_ink_row_uses_whole_page_fallback(self,read):
        read.side_effect=['مبلغ ۸۰ تومان','', 'پرداخت پس از تأیید','سیل جریمه ندارد','مبلغ ۸۰ تومان؛ سیل جریمه ندارد']
        text,quality=ocr_reading(self.page(80))
        self.assertIn('۸۰',text)
        self.assertIn('سیل',text)
        self.assertEqual(read.call_count,5)
