"""Owned task processes and a JSON desktop API; no GUI or model switching."""
from __future__ import annotations
import argparse, json, math, os, re, shutil, subprocess, sys, tempfile, threading, time, uuid
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vidbrief.llm_client import LMStudioClient
from vidbrief.pipeline import summarize_text, translate_text

class Cancelled(Exception):pass

def kill_owned(process):
    if process.poll() is not None:return
    if os.name=='nt':subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW,timeout=8)
    else:process.kill()
    try:process.wait(timeout=8)
    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=3)

def commit_file(source,output):
    source=Path(source);output=Path(output)
    for index in range(10000):
        name=source.name if not index else f'{source.stem} ({index+1}){source.suffix}';final=output/name
        try:descriptor=os.open(final,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        except FileExistsError:continue
        os.close(descriptor)
        try:os.replace(source,final)
        except BaseException:final.unlink(missing_ok=True);raise
        return final
    raise ValueError('Не удалось подобрать свободное имя результата.')

class Operation:
    def __init__(self):self.cancelled=threading.Event();self.lock=threading.Lock();self.process=None
    def cancel(self):
        self.cancelled.set()
        with self.lock:
            if self.process:kill_owned(self.process)
    def run(self,params,stage,callback):
        if self.cancelled.is_set():raise Cancelled()
        specification=stage/'task.json';specification.write_text(json.dumps(params,ensure_ascii=False),encoding='utf-8')
        args=[sys.executable,*([] if getattr(sys,'frozen',False) else ['-u',str(Path(__file__).resolve())]),'--task-file',str(specification)]
        with self.lock:
            if self.cancelled.is_set():raise Cancelled()
            self.process=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding='utf-8',errors='replace',creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        stderr=[]
        def drain():
            for line in self.process.stderr:stderr.append(line[-1000:]);stderr[:]=stderr[-10:]
        reader=threading.Thread(target=drain,daemon=True);reader.start();result=None;failure=''
        try:
            for line in self.process.stdout:
                try:event=json.loads(line)
                except ValueError:continue
                if event.get('result') is not None:result=event['result']
                elif event.get('error'):failure=event['error']
                else:callback(event)
            code=self.process.wait(timeout=5);reader.join(1)
            if self.cancelled.is_set():raise Cancelled()
            if code or failure or result is None:raise ValueError(failure or 'Загрузчик не завершил задачу. '+''.join(stderr)[-1200:])
            return result
        finally:
            with self.lock:
                if self.process.poll() is None:kill_owned(self.process)
                self.process.stdout.close();self.process.stderr.close()



DEFAULTS = dict(theme='light', whisper_size='medium', whisper_device='cpu', language='',
    lmstudio_url='http://localhost:1234/v1', summary_model='', translate_model='',
    do_summary=True, do_translate=False, target_lang='русский', chunk_chars=6000)

def validate_url(value):
    if not isinstance(value, str) or len(value)>8192 or any(ord(c)<32 for c in value):
        raise ValueError('Некорректная ссылка.')
    parsed=urlsplit(value.strip())
    if parsed.scheme not in ['http','https'] or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Нужна ссылка http/https без логина и пароля.')
    try: parsed.port
    except ValueError: raise ValueError('Некорректный порт.')
    return value.strip()

def display_source(value):
    if not str(value).startswith(('http://','https://')):return Path(value).name
    parsed=urlsplit(value);return f'{parsed.scheme}://{parsed.netloc}/…'

def safe_error(value):
    return re.sub(r'https?://[^\s<>]+', lambda m:display_source(m[0]), str(value))[:1800]

def validate_preferences(patch):
    if not isinstance(patch,dict) or set(patch)-set(DEFAULTS)-{'output'}:raise ValueError('Неизвестная настройка.')
    settings={**DEFAULTS,**patch}
    if settings['theme'] not in ['light','dark']:raise ValueError('Неизвестная тема.')
    if settings['whisper_size'] not in ['tiny','base','small','medium','large-v3']:raise ValueError('Неизвестная модель Whisper.')
    if settings['whisper_device'] not in ['cpu','cuda']:raise ValueError('Неизвестное устройство.')
    if type(settings['chunk_chars']) is not int or not 500<=settings['chunk_chars']<=50000:raise ValueError('Размер части: от 500 до 50000 символов.')
    for key in ['do_summary','do_translate']:
        if type(settings[key]) is not bool:raise ValueError('Нужен переключатель операции.')
    for key in ['language','summary_model','translate_model','target_lang']:
        if not isinstance(settings[key],str) or len(settings[key])>200 or any(ord(c)<32 for c in settings[key]):raise ValueError('Некорректное значение настройки.')
    if settings['language'] and not re.fullmatch('[a-z]{2,3}',settings['language']):raise ValueError('Язык речи: код ru/en или пусто для автоопределения.')
    if not settings['target_lang'].strip():raise ValueError('Укажите язык перевода.')
    url=validate_url(settings['lmstudio_url']).rstrip('/')
    parsed=urlsplit(url)
    if parsed.query or parsed.fragment:raise ValueError('Адрес LM Studio не должен содержать параметры.')
    settings['lmstudio_url']=url if parsed.path.rstrip('/').endswith('/v1') else url+'/v1'
    if 'output' in patch and (not isinstance(patch['output'],str) or not Path(patch['output']).is_absolute()):raise ValueError('Нужен полный путь папки.')
    return {key:settings[key] for key in patch}

def atomic_json(path, value):
    temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False),encoding='utf-8');os.replace(temporary,path)

def process_task(task, send):
    from vidbrief import downloader, transcriber
    settings=task['settings'];source=task['source'];audio=None
    def log(message):send({'message':safe_error(message)})
    try:
        send({'phase':'loading','progress':5})
        audio=downloader.load_local(Path(source)) if task['local'] else downloader.download_audio(source,log)
        send({'title':audio.title,'duration':audio.duration_sec,'phase':'transcribing','progress':20})
        transcript=transcriber.transcribe(audio.audio_path,model_size=settings['whisper_size'],device=settings['whisper_device'],language=settings['language'] or None,progress_cb=log)
        if not transcript.segments:raise ValueError('Речь не найдена. Проверьте файл и выбранный язык.')
        segments=[dict(start=s.start,end=s.end,text=s.text.strip()) for s in transcript.segments]
        send({'result_part':'transcript','text':transcript.as_timestamped_text(),'segments':segments,'language':transcript.language,'progress':60})
    finally:
        if audio and audio.is_temp:shutil.rmtree(audio.audio_path.parent)
    client=LMStudioClient(settings['lmstudio_url'])
    if settings['do_summary']:
        send({'phase':'summarizing','progress':65})
        text=summarize_text(client,settings['summary_model'],transcript.text,chunk_chars=settings['chunk_chars'],progress_cb=log)
        if not text:raise ValueError('Модель вернула пустую выжимку.')
        send({'result_part':'summary','text':text,'progress':85})
    if settings['do_translate']:
        send({'phase':'translating','progress':88})
        text=translate_text(client,settings['translate_model'],transcript.text,target_lang=settings['target_lang'],chunk_chars=settings['chunk_chars'],progress_cb=log)
        if not text:raise ValueError('Модель вернула пустой перевод.')
        send({'result_part':'translation','text':text,'progress':98})
    return {'title':audio.title}

class Service:
    def __init__(self,profile,output,send):
        self.profile=Path(profile).resolve();self.profile.mkdir(parents=True,exist_ok=True)
        self.preferences={**DEFAULTS,'output':str(Path(output).resolve()/'VidBrief')};self.send=send
        self.lock=threading.RLock();self.revision=0;self.jobs=[];self.thread=None;self.operation=None;self.stopping=False;self.queue_status='idle';self.warning=''
        self.preferences_file=self.profile/'preferences.json';self.library_file=self.profile/'library.json'
        if self.preferences_file.exists():
            try:self.preferences.update(validate_preferences(json.loads(self.preferences_file.read_text(encoding='utf-8'))))
            except (ValueError,OSError):self.warning='Настройки не прочитаны; используются значения по умолчанию.'
        if self.library_file.exists():
            try:
                records=json.loads(self.library_file.read_text(encoding='utf-8'))
                if not isinstance(records,list) or len(records)>100:raise ValueError()
                self.jobs=records
                for item in self.jobs:
                    item['source']='';item['local']=True
                    if item['status'] in ['queued','running']:item.update(status='cancelled',phase='cancelled')
            except (ValueError,OSError,KeyError,TypeError):self.jobs=[];self.warning='Не удалось прочитать библиотеку результатов.'
    def snapshot(self):
        with self.lock:
            jobs=[{k:v for k,v in job.items() if k not in ['source','settings']} for job in self.jobs]
            return json.loads(json.dumps(dict(revision=self.revision,jobs=jobs,queue_status=self.queue_status,warning=self.warning)))
    def emit(self):
        with self.lock:self.revision+=1;state=self.snapshot()
        self.send({'event':'snapshot','payload':state})
    def persist(self):
        records=[{**job,'source':'','settings':{}} for job in self.jobs if job['transcript'] or job['summary'] or job['translation']]
        atomic_json(self.library_file,records[-100:])
    def bootstrap(self):
        import importlib.metadata
        return dict(preferences=dict(self.preferences),snapshot=self.snapshot(),health=dict(ffmpeg=bool(shutil.which('ffmpeg')),whisper=importlib.metadata.version('faster-whisper'),bundled=bool(getattr(sys,'frozen',False))))
    def configure(self,patch):
        with self.lock:
            next_settings={**self.preferences,**validate_preferences(patch)};atomic_json(self.preferences_file,next_settings);self.preferences=next_settings
        return self.bootstrap()
    def add(self,params):
        sources=params.get('sources');local=params.get('local',False)
        if type(local) is not bool or not isinstance(sources,list) or not 1<=len(sources)<=20:raise ValueError('Добавьте от 1 до 20 ссылок или файлов.')
        for source in sources:
            if local:
                if not isinstance(source,str) or not Path(source).is_absolute() or not Path(source).is_file():raise ValueError('Локальный файл не найден.')
            else:validate_url(source)
        with self.lock:
            if len(self.jobs)+len(sources)>100:raise ValueError('В библиотеке не больше 100 заданий. Уберите ненужные записи.')
            for source in sources:
                self.jobs.append(dict(id=str(uuid.uuid4()),source=source.strip(),local=local,display_url=display_source(source),title=Path(source).stem if local else urlsplit(source).hostname,settings={},save_dir='',status='queued',phase='queued',progress=0,details='',error='',outputs=[],logs=[],transcript='',summary='',translation='',segments=[],language='',duration=0))
        self.emit();return self.snapshot()
    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():raise ValueError('Обработка уже выполняется.')
            if not any(job['status']=='queued' for job in self.jobs):raise ValueError('Нет ожидающих заданий.')
            for enabled,model in [('do_summary','summary_model'),('do_translate','translate_model')]:
                if self.preferences[enabled] and not self.preferences[model].strip():raise ValueError('Выберите модель для включённой обработки текста.')
            self.settings=dict(self.preferences);self.stopping=False;self.queue_status='running';self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
        self.emit();return self.snapshot()
    def run(self):
        try:
            while True:
                with self.lock:
                    if self.stopping:break
                    job=next((j for j in self.jobs if j['status']=='queued'),None)
                    if not job:break
                    job.update(status='running',phase='loading',settings=dict(self.settings),save_dir=self.settings['output']);operation=Operation();self.operation=operation
                self.emit()
                def callback(event):
                    with self.lock:
                        if operation.cancelled.is_set():return
                        for key in ['phase','progress','title','duration','language','segments']:
                            if key in event:job[key]=event[key]
                        if event.get('result_part') in ['transcript','summary','translation']:
                            if event['result_part']=='transcript':job.update(summary='',translation='')
                            job[event['result_part']]=event['text'];self.persist()
                        if event.get('message'):job['details']=safe_error(event['message']);job['logs']=(job['logs']+[job['details']])[-150:]
                    self.emit()
                try:
                    with tempfile.TemporaryDirectory(prefix='vidbrief-task-') as directory:
                        # yt-dlp's own temporary audio also lives under the owned stage.
                        operation.run(dict(source=job['source'],local=job['local'],settings=job['settings']),Path(directory),callback)
                    with self.lock:job.update(status='success',phase='done',progress=100,details='Результаты готовы');self.persist()
                except Cancelled:
                    with self.lock:job.update(status='cancelled',phase='cancelled',details='Обработка остановлена');self.persist()
                except Exception as error:
                    with self.lock:job.update(status='error',phase='error',error=safe_error(error));job['logs']=(job['logs']+[job['error']])[-150:];self.persist()
                finally:
                    with self.lock:self.operation=None
                    self.emit()
        finally:
            with self.lock:self.queue_status='stopped' if self.stopping else 'completed'
            self.emit()
    def cancel(self):
        with self.lock:
            if not self.thread or not self.thread.is_alive():return self.snapshot()
            self.stopping=True;self.queue_status='stopping';operation=self.operation
        if operation:operation.cancel()
        self.emit();return self.snapshot()
    def modify(self,method,identifier):
        with self.lock:
            job=next((j for j in self.jobs if j['id']==identifier),None)
            if not job:raise ValueError('Задание не найдено.')
            if job['status']=='running':raise ValueError('Сначала остановите обработку.')
            if method=='remove':self.jobs.remove(job)
            else:
                if job['status'] not in ['error','cancelled']:raise ValueError('Повтор доступен после ошибки или отмены.')
                if not job['source']:raise ValueError('После перезапуска добавьте исходный файл или ссылку заново. Результаты сохранены.')
                job.update(status='queued',phase='queued',progress=0,error='',logs=[])
            self.persist()
        self.emit();return self.snapshot()
    def result(self,params):
        with self.lock:
            job=next((j for j in self.jobs if j['id']==params.get('id')),None);kind=params.get('kind')
            if not job or kind not in ['transcript','summary','translation'] or not job[kind]:raise ValueError('Результат ещё не готов.')
            return {'text':job[kind],'title':job['title']}
    def export(self,params):
        result=self.result(params);output=Path(self.preferences['output']);output.mkdir(parents=True,exist_ok=True)
        title=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',result['title']).strip(' .')[:120] or 'Видео'
        if re.fullmatch(r'(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])',title,re.I):title='_'+title
        suffix={'transcript':'транскрипт','summary':'выжимка','translation':'перевод'}[params['kind']]
        with tempfile.TemporaryDirectory(prefix='.vidbrief-',dir=output) as directory:
            file=Path(directory)/f'{title} — {suffix}.txt';file.write_text(result['text'],encoding='utf-8');final=commit_file(file,output)
        with self.lock:
            job=next(j for j in self.jobs if j['id']==params['id']);job['outputs'].append(str(final));self.persist()
        self.emit();return str(final)
    def shutdown(self):
        self.stopping=True
        if self.operation:self.operation.cancel()
        if self.thread and self.thread.is_alive():self.thread.join(12)
        return True
    def handle(self,method,params):
        if method=='bootstrap':return self.bootstrap()
        if method=='snapshot':return self.snapshot()
        if method=='configure':return self.configure(params)
        if method=='models':return LMStudioClient(self.preferences['lmstudio_url']).list_models()
        if method=='add':return self.add(params)
        if method=='start':return self.start()
        if method=='cancel':return self.cancel()
        if method in ['retry','remove']:return self.modify(method,params.get('id'))
        if method=='result':return self.result(params)
        if method=='export':return self.export(params)
        if method=='clear':
            with self.lock:self.jobs=[j for j in self.jobs if j['status'] not in ['success','error','cancelled']];self.persist()
            self.emit();return self.snapshot()
        if method=='shutdown':return self.shutdown()
        raise ValueError('Неизвестная команда.')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--profile-dir');parser.add_argument('--output-dir');parser.add_argument('--task-file');args=parser.parse_args()
    sys.stdin.reconfigure(encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');lock=threading.Lock()
    def send(value):
        with lock:
            try:print(json.dumps(value,ensure_ascii=False,allow_nan=False),flush=True)
            except (BrokenPipeError,OSError):pass
    if args.task_file:
        task=json.loads(Path(args.task_file).read_text(encoding='utf-8'))
        # All downloads/model scratch are owned by this operation; global model cache persists.
        tempfile.tempdir=str(Path(args.task_file).parent)
        try:send({'result':process_task(task,send)})
        except Exception as error:send({'error':safe_error(error)});sys.exit(1)
        return
    if not args.profile_dir or not args.output_dir:parser.error('Нужен профиль и папка результатов.')
    service=Service(args.profile_dir,args.output_dir,send)
    try:
        for line in sys.stdin:
            request=None
            try:
                request=json.loads(line);send({'id':request['id'],'result':service.handle(request['method'],request.get('params') or {})})
                if request['method']=='shutdown':break
            except Exception as error:send({'id':request.get('id') if isinstance(request,dict) else None,'error':safe_error(error)})
    finally:service.shutdown()
if __name__=='__main__':main()
