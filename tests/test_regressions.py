import pytest
from vidbrief.pipeline import split_into_chunks, translate_text
from vidbrief.llm_client import LMStudioClient

@pytest.mark.parametrize("text", ["word "*1000, "x"*5000, "Первое предложение. "*300])
def test_chunks_never_exceed_the_context_budget(text):
    chunks=split_into_chunks(text,200,30)
    assert len(chunks)>1
    assert all(0<len(chunk)<=200 for chunk in chunks)

def test_no_overlap_preserves_all_words_once():
    words=[f"word{i}" for i in range(1000)]
    assert " ".join(split_into_chunks(" ".join(words),200,0)).split()==words

@pytest.mark.parametrize("limit,overlap", [(0,0),(-1,0),(100,100),(100,-1)])
def test_bad_limits_fail_instead_of_looping(limit,overlap):
    with pytest.raises(ValueError): split_into_chunks("abc",limit,overlap)

def test_empty_input_is_empty():
    assert split_into_chunks(" ")==[]

def test_translation_does_not_duplicate_overlap():
    class Echo:
        def chat(self, model, system, text, **kwargs): return text
    text=" ".join(f"word{i}" for i in range(1000))
    assert translate_text(Echo(),"local",text,chunk_chars=500).split()==text.split()

def test_stream_accepts_usage_only_frame(monkeypatch):
    class Response:
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def raise_for_status(self): pass
        def iter_lines(self,**kwargs):
            return iter([b'data: {"choices":[]}',b'data: {"choices":[{"delta":{"content":"hello"}}]}',b'data: [DONE]'])
    monkeypatch.setattr("vidbrief.llm_client.requests.post",lambda *a,**k:Response())
    assert LMStudioClient().chat("local","system","user")=="hello"
