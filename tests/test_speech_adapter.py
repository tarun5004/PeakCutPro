import unittest
from dataclasses import FrozenInstanceError
from types import SimpleNamespace as NS
from unittest.mock import patch
import numpy as np
from studio import speech, ctx

class SpeechTests(unittest.TestCase):
    def setUp(self):
        speech._cache.clear()
        self.audio = np.zeros(16000, dtype=np.float32)
    def test_validation(self):
        for kw in ({'language':'fr'}, {'provider':'legacy','language':'hi'}, {'device':'cuda'}, {'threads':0}):
            with self.assertRaises(ValueError): speech.TranscriptionRequest(**kw)
        r = speech.TranscriptionRequest()
        with self.assertRaises(FrozenInstanceError): r.language='ar'
    def test_legacy_and_owner_cache(self):
        r=speech.TranscriptionRequest()
        with patch('studio.transcribe.transcribe', return_value=[{'w':'hi','s':0.,'e':.5}]) as f:
            with ctx.as_user('a'):
                x=speech.transcribe_audio(self.audio,r); speech.transcribe_audio(self.audio,r)
            with ctx.as_user('b'): speech.transcribe_audio(self.audio,r)
            self.assertEqual(f.call_count,2)
            self.assertEqual(x.to_dict()['words'][0]['w'],'hi')
    def test_legacy_display_times_become_bounded_canonical_words(self):
        display=[{'w':'one','s':.1,'e':.18},{'w':'two','s':.15,'e':.23},{'w':'end','s':.8,'e':1.32}]
        with ctx.as_user('a'), patch('studio.transcribe.transcribe',return_value=display):
            result=speech.transcribe_audio(self.audio,speech.TranscriptionRequest())
            self.assertEqual(result.words[0]['e'],.15)
            self.assertEqual(result.words[-1]['e'],1.)
            self.assertEqual(display[-1]['e'],1.32)
    def test_legacy_malformed_not_normalized_away(self):
        for words in [[{'w':'bad','s':.8,'e':.1}], [{'w':'bad','s':0,'e':float('inf')}],
                      [{'w':'bad','s':.5,'e':.6},{'w':'back','s':.2,'e':.3}]]:
            with ctx.as_user('a'), patch('studio.transcribe.transcribe',return_value=words), self.assertRaises(ValueError):
                speech.transcribe_audio(self.audio,speech.TranscriptionRequest())
    def test_bad_times_not_cached(self):
        with ctx.as_user('a'), patch('studio.transcribe.transcribe',return_value=[{'w':'x','s':0,'e':9}]):
            with self.assertRaises(ValueError): speech.transcribe_audio(self.audio,speech.TranscriptionRequest())
        self.assertFalse(speech._cache)
    def test_optional_lazy_unicode(self):
        seg=NS(start=0,end=.8,text='hello duniya',words=[NS(start=0,end=.8,word='\u0928\u092e\u0938\u094d\u0924\u0947')])
        model=NS(transcribe=lambda *a,**k: (iter([seg]),NS(language='hi',language_probability=.9)))
        with ctx.as_user('a'), patch.object(speech,'_get_model',return_value=model):
            x=speech.transcribe_audio(self.audio,speech.TranscriptionRequest(provider='faster-whisper',language='hinglish'))
            self.assertEqual(x.language,'hi'); self.assertEqual(x.timing_quality,'word')
            self.assertEqual(x.words[0]['w'],'\u0928\u092e\u0938\u094d\u0924\u0947')
    def test_cancellation_and_segment_only(self):
        def stop(): raise InterruptedError('cancel')
        with ctx.as_user('a'), self.assertRaises(InterruptedError):
            speech.transcribe_audio(self.audio,speech.TranscriptionRequest(),check_cancel=stop)
        seg=NS(start=0,end=.8,text='speech',words=None)
        model=NS(transcribe=lambda *a,**k:(iter([seg]),NS(language='hi',language_probability=.8)))
        with ctx.as_user('a'), patch.object(speech,'_get_model',return_value=model):
            x=speech.transcribe_audio(self.audio,speech.TranscriptionRequest(provider='faster-whisper',language='hi'))
            self.assertEqual(x.timing_quality,'segment-only'); self.assertEqual(x.words,[])
    def test_legacy_pcm_scaling(self):
        with ctx.as_user('a'), patch('studio.transcribe.transcribe',return_value=[]) as call:
            speech.transcribe_audio(np.ones(16000,dtype=np.float32)*.5,speech.TranscriptionRequest())
            self.assertAlmostEqual(float(call.call_args.args[0][0]),16384.)
    def test_lazy_generator_cancel_no_fallback(self):
        def segments():
            yield NS(start=0,end=.2,text='hello',words=[])
            raise InterruptedError('cancelled inside recognizer')
        model=NS(transcribe=lambda *a,**k:(segments(),NS(language='en',language_probability=.8)))
        with ctx.as_user('a'), patch.object(speech,'_get_model',return_value=model), patch('studio.transcribe.transcribe') as fallback:
            with self.assertRaises(InterruptedError):
                speech.transcribe_audio(self.audio,speech.TranscriptionRequest(provider='faster-whisper',fallback='legacy'))
            fallback.assert_not_called()
    def test_fallback_and_cache_version(self):
        with ctx.as_user('a'), patch.object(speech,'_get_model',side_effect=RuntimeError('unprepared')), patch('studio.transcribe.transcribe',return_value=[]) as f:
            r=speech.TranscriptionRequest(provider='faster-whisper',fallback='legacy')
            self.assertEqual(speech.transcribe_audio(self.audio,r).provider,'legacy')
            speech.transcribe_audio(self.audio,speech.TranscriptionRequest(provider='faster-whisper',fallback='legacy',revision='other'))
            self.assertEqual(f.call_count,2)
    def test_segment_times_and_explicit_language(self):
        for language,start,end in [('hi',0,.5),('en',.8,.2),('en',0,float('nan'))]:
            model=NS(transcribe=lambda *a,**k:(iter([NS(start=start,end=end,text='text',words=None)]),NS(language=language,language_probability=.8)))
            with ctx.as_user('a'), patch.object(speech,'_get_model',return_value=model), self.assertRaises(ValueError):
                speech.transcribe_audio(self.audio,speech.TranscriptionRequest(provider='faster-whisper'))
    def test_local_only_model_and_serial_initialization(self):
        import concurrent.futures, tempfile
        from pathlib import Path
        import sys
        r=speech.TranscriptionRequest(provider='faster-whisper')
        factory=__import__('unittest.mock',fromlist=['MagicMock']).MagicMock()
        factory.return_value.transcribe=lambda *a,**k:(iter([]),NS(language='en',language_probability=.8))
        speech._model=None; speech._model_key=None
        def run(owner):
            with ctx.as_user(owner): return speech.transcribe_audio(self.audio,r)
        with tempfile.TemporaryDirectory() as d, patch.object(speech,'_model_folder',return_value=Path(d)), patch.dict(sys.modules,{'faster_whisper':NS(WhisperModel=factory)}):
            for name in ['model.bin','config.json','tokenizer.json']: Path(d,name).touch()
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(run,['a','b']))
            self.assertEqual(factory.call_count,1)
            self.assertTrue(factory.call_args.kwargs['local_files_only'])
            self.assertEqual(factory.call_args.kwargs['compute_type'],'int8')
        speech._model=None; speech._model_key=None
    def test_unprepared_actionable_and_invalid_audio(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d, patch.object(speech,'_model_folder',return_value=Path(d)), ctx.as_user('a'):
            with self.assertRaisesRegex(RuntimeError,'not prepared'):
                speech.transcribe_audio(self.audio,speech.TranscriptionRequest(provider='faster-whisper'))
        for audio in [[],[float('nan')],[[0]], [30000]]:
            with self.assertRaises(ValueError): speech.transcribe_audio(audio,speech.TranscriptionRequest())
    def test_pinned_readiness(self):
        import tempfile
        from pathlib import Path
        r=speech.TranscriptionRequest(provider='faster-whisper',revision='pinned')
        with tempfile.TemporaryDirectory() as d, patch.object(speech,'_model_folder',return_value=Path(d)):
            self.assertFalse(speech.prepared(r))
            for name in ['model.bin','config.json','tokenizer.json']: Path(d,name).touch()
            self.assertTrue(speech.capabilities(r)['faster-whisper']['model_ready'])
    def test_capabilities_no_load(self):
        with patch.object(speech,'_get_model',side_effect=AssertionError('load')):
            self.assertIn('legacy',speech.capabilities())

if __name__=='__main__': unittest.main()
