"""Caller policy regressions; recognizers and network are stood in for."""
import os
import tempfile
os.environ['PEAKCUT_DATA'] = tempfile.mkdtemp(prefix='pc-v2-options-')
os.environ['DATABASE_URL'] = ''
import sys
sys.path.insert(0, '.')
import unittest
from unittest.mock import patch
import numpy as np
from studio import jobs, editor_tasks, content_profiles, processing_options, speech, brain


class ProcessingIntegration(unittest.TestCase):
    def test_non_gaming_profile_removes_gaming_instruction(self):
        words=[{'w':'A complete useful sentence.', 's':i*3., 'e':i*3.+2} for i in range(5)]
        with patch.object(brain,'ask_ai',return_value=([], 'fake', 0)) as ask:
            brain.find_clips(words, np.zeros(20), 20, game='GTA6',
                             profile=content_profiles.resolve_profile('lecture'))
        prompt=ask.call_args.args[0]
        self.assertNotIn('gaming and streaming videos',prompt)
        self.assertNotIn('Pick the moments that only mean something with that game',prompt)
        self.assertNotIn('category: one of funny, fail, clutch',prompt)

    def test_capabilities_does_not_load_weights_or_expose_paths(self):
        with patch.object(speech,'_get_model',side_effect=AssertionError('No load')):
            caps=processing_options.capabilities()
        self.assertEqual(len(caps['profiles']),9)
        self.assertNotIn('path',str(caps).lower())
        self.assertNotIn('100%',caps['faster-whisper']['quality_note'])

    def test_artifact_change_invalidates_new_legacy_identity(self):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as temporary, patch('studio.transcribe.REMOTE',''), patch('studio.fetch_model.folder',return_value=Path(temporary)):
            artifact=Path(temporary)/'encoder.onnx'
            artifact.write_bytes(b'first')
            first=processing_options.snapshot({'lang':'en'})
            artifact.write_bytes(b'second-version')
            second=processing_options.snapshot({'lang':'en'})
        self.assertNotEqual(first['request']['revision'],second['request']['revision'])

    def test_job_recognition_uses_optional_snapshot(self):
        saved=processing_options.snapshot({'lang':'hi','asr_provider':'faster-whisper'})
        job={'speech_snapshot':saved,'options':{'lang':'hi','asr_provider':'faster-whisper'}}
        result=speech.TranscriptResult([{'w':'hello','s':0.,'e':.5}],[],'hi',1.,'word',
                                       'faster-whisper','tiny','pin',1.,.1,[])
        with patch.object(processing_options,'recognize',return_value=result), patch.object(jobs,'save'):
            self.assertEqual(jobs._recognize(job,np.zeros(16000)), result.words)
        self.assertEqual(job['lang'],'hi')
    def test_explicit_language_never_silently_becomes_english(self):
        for options in ({'lang':'hi'}, {'lang':'xx'}, {'lang':'auto','asr_provider':'legacy'}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                jobs.clean_options(options)
        self.assertEqual(jobs.clean_options({}), {})

    def test_optional_and_manual_options_survive(self):
        value={'lang':'hinglish','asr_provider':'faster-whisper','content_profile':'lecture'}
        self.assertEqual(jobs.clean_options(value), value)
        for field,value in (('asr_provider','bogus'),('content_profile','bogus')):
            with self.assertRaises(ValueError): jobs.clean_options({field:value})
        for options in ({'asr_provider':[]},{'content_profile':[]},{'lang':{}}):
            with self.subTest(options=options), self.assertRaises(ValueError): jobs.clean_options(options)

    def test_studio_old_payload_unchanged(self):
        self.assertEqual(editor_tasks._options('captions',{'lang':'en'}), {'lang':'en'})
        self.assertEqual(editor_tasks._options('captions',{'lang':'hi','asr_provider':'faster-whisper'}),
                         {'lang':'hi','asr_provider':'faster-whisper'})
        with self.assertRaises(ValueError): editor_tasks._options('captions',{'lang':'hi'})

    def test_snapshot_pins_deployment_config(self):
        snapshot=processing_options.snapshot({'lang':'hi','asr_provider':'faster-whisper'})
        self.assertEqual(snapshot['request']['language'],'hi')
        self.assertEqual(snapshot['request']['provider'],'faster-whisper')
        self.assertNotEqual(snapshot['request']['revision'],'main')
        self.assertNotIn('path',snapshot['request'])

    def test_pcm_bridge_normalizes_once_and_passes_cancel(self):
        snapshot=processing_options.snapshot({'lang':'hi','asr_provider':'faster-whisper'})
        cancel=lambda: None
        with patch.object(speech,'transcribe_audio',return_value='result') as run:
            self.assertEqual(processing_options.recognize(np.array([-32768,16384],dtype=np.int16),
                             snapshot,check_cancel=cancel),'result')
        np.testing.assert_array_equal(run.call_args.args[0],[-1.,.5])
        self.assertIs(run.call_args.kwargs['check_cancel'],cancel)

    def test_remote_legacy_is_available_without_local_model(self):
        with patch('studio.transcribe.REMOTE','https://example.invalid/asr'), patch('studio.fetch_model.ready',return_value=False):
            self.assertTrue(processing_options.available(processing_options.snapshot({'lang':'ar'})))


if __name__=='__main__': unittest.main()
