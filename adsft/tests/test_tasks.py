import sys
import os
import json


import unittest
from mock import patch
from adsft import app, tasks, checker
from adsmsg import FulltextUpdate
import httpretty


class TestWorkers(unittest.TestCase):

    def setUp(self):
        unittest.TestCase.setUp(self)
        self.proj_home = tasks.app.conf['PROJ_HOME']
        self.grobid_service = tasks.app.conf['GROBID_SERVICE']
        self._app = tasks.app
        self.app = app.ADSFulltextCelery('test', proj_home=self.proj_home, local_config=\
            {
                "CELERY_ALWAYS_EAGER": False,
                "CELERY_EAGER_PROPAGATES_EXCEPTIONS": False,
                'RUN_NER_FACILITIES_AFTER_EXTRACTION': True,
            })
        tasks.app = self.app # monkey-patch the app object


    def tearDown(self):
        unittest.TestCase.tearDown(self)
        self.app.close_app()
        tasks.app = self._app



    def test_task_check_if_extract(self):
        with patch.object(tasks.task_extract, 'delay', return_value=None) as task_extract:

            message = {'bibcode': 'fta', 'provider': 'MNRAS',
                       'ft_source': '{}/tests/test_integration/stub_data/full_test.txt'.format(self.proj_home)}
            tasks.task_check_if_extract(message)
            self.assertTrue(task_extract.called)
            expected = {'bibcode': 'fta', 'file_format': 'txt',
                        #'index_date': '2017-06-30T22:45:47.800112Z',
                        'UPDATE': 'NOT_EXTRACTED_BEFORE',
                        'meta_path': u'{}/ft/a/meta.json'.format(self.app.conf['FULLTEXT_EXTRACT_PATH']),
                        'ft_source': '{}/tests/test_integration/stub_data/full_test.txt'.format(self.proj_home),
                        'provider': 'MNRAS'}
            actual = task_extract.call_args[0][0]
            self.assertTrue(set(expected).issubset(actual))
            self.assertTrue('index_date' in actual)


        with patch.object(tasks.task_extract, 'delay', return_value=None) as task_extract:

            message = {'bibcode': 'fta', 'provider': 'MNRAS',
                       'ft_source': '{}/tests/test_integration/stub_data/full_test.pdf'.format(self.proj_home)}
            tasks.task_check_if_extract(message)
            self.assertTrue(task_extract.called)

            expected = {'bibcode': 'fta', 'file_format': 'pdf',
                        #'index_date': '2017-06-30T22:45:47.800112Z',
                        'UPDATE': 'NOT_EXTRACTED_BEFORE',
                        'meta_path': u'{}/ft/a/meta.json'.format(self.app.conf['FULLTEXT_EXTRACT_PATH']),
                        'ft_source': '{}/tests/test_integration/stub_data/full_test.pdf'.format(self.proj_home),
                        'provider': 'MNRAS'}
            actual = task_extract.call_args[0][0]
            self.assertTrue(set(expected).issubset(actual))
            self.assertTrue('index_date' in actual)



    def test_task_extract_standard(self):
        with patch('adsft.writer.write_content', return_value=None) as task_write_text:
            msg = {'bibcode': 'fta', 'file_format': 'xml',
                        'index_date': '2017-06-30T22:45:47.800112Z',
                        'UPDATE': 'NOT_EXTRACTED_BEFORE',
                        'meta_path': u'{}/ft/a/meta.json'.format(self.app.conf['FULLTEXT_EXTRACT_PATH']),
                        'ft_source': '{}/tests/test_integration/stub_data/full_test.xml'.format(self.proj_home),
                        'provider': 'MNRAS'}
            with patch.object(tasks.task_output_results, 'delay', return_value=None) as task_output_results:
                with patch.object(tasks.task_identify_facilities, 'delay', return_value=None) as identify_facilities:
                    tasks.task_extract(msg)
                    self.assertTrue(task_write_text.called)
                    self.assertTrue(identify_facilities.called)
                    actual = task_write_text.call_args[0][0]

                    self.assertEqual(u'I. INTRODUCTION INTRODUCTION GOES HERE Manual Entry TABLE I. TEXT a NOTES a TEXT\nAPPENDIX: APPENDIX TITLE GOES HERE APPENDIX CONTENT', actual['fulltext'])
                    self.assertEqual(u'Acknowledgments WE ACKNOWLEDGE.', actual['acknowledgements'])
                    self.assertEqual([u'ADS/Sa.CXO#Obs/11458'], actual['dataset'])
                    self.assertTrue(task_output_results.called)

                    output_msg = task_output_results.call_args[0][0]
                    self.assertNotIn('das', output_msg)
                    self.assertNotIn('body_links', output_msg)
                    self.assertNotIn('ack_links', output_msg)

    def test_task_extract_forwards_das(self):
        with patch('adsft.writer.write_content', return_value=None) as task_write_text:
            msg = {'bibcode': 'fta', 'file_format': 'xml',
                        'index_date': '2017-06-30T22:45:47.800112Z',
                        'UPDATE': 'NOT_EXTRACTED_BEFORE',
                        'meta_path': u'{}/ft/a/meta.json'.format(self.app.conf['FULLTEXT_EXTRACT_PATH']),
                        'ft_source': '{}/tests/test_unit/stub_data/test_das.xml'.format(self.proj_home),
                        'provider': 'MNRAS'}
            with patch.object(tasks.task_output_results, 'delay', return_value=None) as task_output_results:
                with patch.object(tasks.task_identify_facilities, 'delay', return_value=None) as identify_facilities:
                    tasks.task_extract(msg)
                    self.assertTrue(task_write_text.called)
                    self.assertTrue(identify_facilities.called)
                    self.assertTrue(task_output_results.called)

                    actual = task_write_text.call_args[0][0]
                    self.assertIn('DAS from section type dataAvailability.', actual['das'])
                    self.assertNotIn('DAS from section type dataAvailability.', actual['fulltext'])

                    output_msg = task_output_results.call_args[0][0]
                    self.assertIn('das', output_msg)
                    self.assertIn('DAS from section type dataAvailability.', output_msg['das'])

    def test_task_extract_does_not_forward_doi_link_metadata(self):
        extracted = {
            'bibcode': 'fta',
            'fulltext': 'Body text',
            'body_links': ['https://doi.org/10.1234/body'],
            'ack_links': ['https://doi.org/10.5678/credit'],
            'aas_data_links': ['https://doi.org/10.3847/1234/data1'],
        }
        with patch('adsft.extraction.extract_content', return_value=[extracted]):
            with patch('adsft.writer.write_content', return_value=None):
                with patch.object(tasks.task_output_results, 'delay',
                                  return_value=None) as output_results:
                    with patch.object(tasks.task_identify_facilities, 'delay',
                                      return_value=None):
                        tasks.task_extract({'unused': True})

        output_msg = output_results.call_args[0][0]
        self.assertNotIn('body_links', output_msg)
        self.assertNotIn('ack_links', output_msg)
        self.assertNotIn('aas_data_links', output_msg)

    def test_task_extract_forwards_mast_dataset_doi_from_das(self):
        with patch('adsft.writer.write_content', return_value=None) as task_write_text:
            msg = {'bibcode': '2026AJ....171..191M', 'file_format': 'xml',
                        'index_date': '2026-03-01T00:00:00.000000Z',
                        'UPDATE': 'NOT_EXTRACTED_BEFORE',
                        'meta_path': u'{}/20/26/meta.json'.format(self.app.conf['FULLTEXT_EXTRACT_PATH']),
                        'ft_source': '{}/tests/test_unit/stub_data/test_das_mast.xml'.format(self.proj_home),
                        'provider': 'IOP'}
            with patch.object(tasks.task_output_results, 'delay', return_value=None) as task_output_results:
                with patch.object(tasks.task_identify_facilities, 'delay', return_value=None) as identify_facilities:
                    tasks.task_extract(msg)
                    self.assertTrue(task_write_text.called)
                    self.assertTrue(identify_facilities.called)
                    self.assertTrue(task_output_results.called)

                    expected_dataset = u'https://doi.org/10.17909/qk5z-7p30'
                    actual = task_write_text.call_args[0][0]
                    self.assertIn(expected_dataset, actual['dataset'])
                    self.assertIn('MAST data are available at', actual['das'])

                    output_msg = task_output_results.call_args[0][0]
                    self.assertIn(expected_dataset, output_msg['dataset'])
                    self.assertIn('MAST data are available at', output_msg['das'])

    def test_task_extract_pdf(self):
        if self.grobid_service is not None:
            httpretty.enable()
            expected_grobid_fulltext = "<hello/>"
            httpretty.register_uri(httpretty.POST, self.grobid_service,
                           body=expected_grobid_fulltext,
                           status=200)
        with patch('adsft.writer.write_content', return_value=None) as task_write_text:
            msg = {'bibcode': 'fta', 'file_format': 'pdf',
                        'index_date': '2017-06-30T22:45:47.800112Z',
                        'UPDATE': 'NOT_EXTRACTED_BEFORE',
                        'meta_path': u'{}/ft/a/meta.json'.format(self.app.conf['FULLTEXT_EXTRACT_PATH']),
                        'ft_source': '{}/tests/test_integration/stub_data/full_test.pdf'.format(self.proj_home),
                        'provider': 'MNRAS'}
            with patch.object(tasks.task_identify_facilities, 'delay', return_value=None) as identify_facilities:
                with patch.object(tasks.task_output_results, 'delay', return_value=None) as task_output_results:
                    with patch.object(tasks.task_output_results, 'delay', return_value=None) as task_output_results:
                        tasks.task_extract(msg)
                        self.assertTrue(identify_facilities.called)
                        self.assertTrue(task_write_text.called)
                        actual = task_write_text.call_args[0][0]
                        self.assertNotIn('body_links', actual)
                        self.assertNotIn('ack_links', actual)
                        #self.assertEqual(u'Introduction\nTHIS IS AN INTERESTING TITLE\n', actual['fulltext']) # PDFBox
                        self.assertEqual(u'Introduction THIS IS AN INTERESTING TITLE', actual['fulltext']) # pdftotext
                        if self.grobid_service is not None:
                            self.assertEqual(expected_grobid_fulltext, actual['grobid_fulltext'])
                        self.assertTrue(task_output_results.called)

    def test_task_output_results(self):
        with patch('adsft.app.ADSFulltextCelery.forward_message', return_value=None) as forward_message:
            msg = {
                    'bibcode': 'fta',
                    'body': 'Introduction\nTHIS IS AN INTERESTING TITLE\n'
                    }
            tasks.task_output_results(msg)
            self.assertTrue(forward_message.called)
            actual = forward_message.call_args[0][0]
            #self.assertEqual(u'Introduction\n\nTHIS IS AN INTERESTING TITLE\n', actual['fulltext'])
            self.assertTrue(isinstance(actual, FulltextUpdate))
            self.assertEqual(actual.bibcode, msg['bibcode'])
            self.assertEqual(actual.body, msg['body'])

    def test_task_identify_facilities(self):

        with patch('adsft.writer.write_file', return_value=None) as task_write_text:
            msg = {
                    'bibcode': 'fta',
                    'file_format': 'pdf',
                    'meta_path': u'{}/ft/a/meta.json'.format(self.app.conf['FULLTEXT_EXTRACT_PATH']),
                    'acknowledgements': 'We thank the Alma team.',
                    }

            with patch('adsft.checker.load_meta_file', return_value=msg) as load_meta:
                msg = {
                        'bibcode': 'fta',
                        'file_format': 'pdf',
                        'meta_path': u'{}/ft/a/meta.json'.format(self.app.conf['FULLTEXT_EXTRACT_PATH']),
                        'acknowledgements': 'We thank the Alma team.',
                        'fulltext': 'Introduction\nTHIS IS AN INTERESTING TITLE\n'
                        }

                with patch('adsft.reader.read_content', return_value=msg) as read_content:
                    facs = ['facility0', 'facility1', 'facility1']

                    with patch('adsft.ner.get_facilities', return_value=facs) as get_facs:
                        tasks.task_identify_facilities(msg)
                        self.assertTrue(load_meta.called)
                        self.assertTrue(read_content.called)
                        self.assertTrue(get_facs.called)
                        self.assertTrue(task_write_text.called)

                        actual = task_write_text.call_args[0][1]
                        self.assertEqual(actual['facility-ack'], list(set(facs)))
                        self.assertEqual(actual['facility-ft'], list(set(facs)))

                    # test when facilties are not found, this will test the logic with logs when we move to python3
                    with patch('adsft.ner.get_facilities', return_value=[]) as get_facs:
                        tasks.task_identify_facilities(msg)
                        # use logging to check logic here when we switch to python3

                # send empty acknowledgements, test logging in python3
                msg = {
                        'bibcode': 'fta',
                        'file_format': 'pdf',
                        'meta_path': u'{}/ft/a/meta.json'.format(self.app.conf['FULLTEXT_EXTRACT_PATH']),
                        }

                with patch('adsft.checker.load_meta_file', return_value=msg) as load_meta:
                    tasks.task_identify_facilities(msg)
                    # use logging to check logic here when we switch to python3


if __name__ == '__main__':
    unittest.main()
