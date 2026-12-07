import json
from pathlib import Path
from unittest.mock import patch
import pytest
from backend.worker import Service, validate_preferences, validate_url, display_source, Cancelled
from vidbrief.pipeline import summarize_text

@pytest.fixture
def service(tmp_path):return Service(tmp_path/'profile',tmp_path/'output',lambda value:None)

@pytest.mark.parametrize('url',['ftp://example.com/a','https://u:p@example.com/a','https://example.com:abc/a','https://example.com/\nsecret'])
def test_bad_urls(url):
    with pytest.raises(ValueError):validate_url(url)

def test_display_hides_url_secrets():assert display_source('https://example.com/private?token=secret')=='https://example.com/…'

@pytest.mark.parametrize('patch',[{'chunk_chars':False},{'chunk_chars':499},{'whisper_device':'auto'},{'do_summary':'yes'},{'language':'russian'},{'lmstudio_url':'file:///tmp'},{'unknown':True}])
def test_bad_settings(patch):
    with pytest.raises(ValueError):validate_preferences(patch)

def test_normalizes_endpoint():assert validate_preferences({'lmstudio_url':'http://127.0.0.1:1234'})['lmstudio_url'].endswith('/v1')

def test_batch_atomic(service):
    with pytest.raises(ValueError):service.add({'sources':['https://example.com/video','bad']})
    assert service.jobs==[]

def test_settings_persist(service):
    service.configure({'theme':'dark','do_summary':False})
    new=Service(service.profile,'other',lambda value:None)
    assert new.preferences['theme']=='dark' and not new.preferences['do_summary']

def test_no_automatic_requests(service):
    with patch('vidbrief.llm_client.requests.get',side_effect=AssertionError('Network')):
        assert service.snapshot()['jobs']==[]

def test_start_requires_selected_model(service):
    service.add({'sources':['https://example.com/video']})
    with pytest.raises(ValueError):service.start()

def test_partial_result_survives_llm_failure_and_restart(service):
    service.configure({'summary_model':'test'})
    service.add({'sources':['https://example.com/private?token=secret','https://example.com/next']})
    count=[0]
    def run(operation,params,stage,cb):
        count[0]+=1;cb({'result_part':'transcript','text':'[00:00:00] Hello','segments':[{'start':0,'end':1,'text':'Hello'}]})
        if count[0]==1:raise ValueError('failed https://example.com/private?token=secret')
        cb({'result_part':'summary','text':'Idea'});return {'title':'test'}
    with patch('backend.worker.Operation.run',run):service.start();service.thread.join(5)
    assert [j['status'] for j in service.jobs]==['error','success']
    assert 'secret' not in service.jobs[0]['error']
    reopened=Service(service.profile,'other',lambda value:None)
    assert reopened.jobs[0]['transcript'] and not reopened.jobs[0]['source']
    assert 'secret' not in service.library_file.read_text(encoding='utf-8')

def test_cancel_preserves_transcript(service):
    service.configure({'do_summary':False});service.add({'sources':['https://example.com/video']})
    def run(operation,params,stage,cb):cb({'result_part':'transcript','text':'Hello'});raise Cancelled()
    with patch('backend.worker.Operation.run',run):service.start();service.thread.join(5)
    assert service.jobs[0]['status']=='cancelled' and service.jobs[0]['transcript']=='Hello'

def test_export_does_not_overwrite_and_clear_keeps_files(service):
    service.add({'sources':['https://example.com/video']});job=service.jobs[0];job.update(title='CON',transcript='Hello',status='success')
    args={'id':job['id'],'kind':'transcript'}
    first=Path(service.export(args));second=Path(service.export(args))
    assert first!=second and first.read_text(encoding='utf-8')=='Hello'
    service.handle('clear',{});assert first.is_file() and second.is_file()

def test_long_reduce_never_exceeds_budget():
    sizes=[]
    class Client:
        def chat(self,model,system,text,**kwargs):sizes.append(len(text));return text[:max(1,len(text)//5)]
    assert summarize_text(Client(),'model','Word '*5000,chunk_chars=500,overlap_chars=50)
    assert max(sizes)<=500

def test_nonshrinking_reduce_fails():
    class Client:
        def chat(self,model,system,text,**kwargs):return 'large '*1000
    with pytest.raises(ValueError,match='не сокращает'):summarize_text(Client(),'model','word '*500,chunk_chars=500,overlap_chars=50)

def test_empty_summary_no_network():
    class Client:
        def chat(self,*args,**kwargs):raise AssertionError('Network')
    assert summarize_text(Client(),'model','')==''

def test_failed_download_removes_own_directory(tmp_path,monkeypatch):
    from vidbrief import downloader
    created=tmp_path/'download';created.mkdir();(created/'partial').write_text('x')
    monkeypatch.setattr(downloader.tempfile,'mkdtemp',lambda **kwargs:str(created))
    class YDL:
        def __init__(self,*args,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def extract_info(self,*args,**kwargs):raise ValueError('Download failed')
    monkeypatch.setattr(downloader.yt_dlp,'YoutubeDL',YDL)
    with pytest.raises(ValueError):downloader.download_audio('https://example.com/video')
    assert not created.exists()
