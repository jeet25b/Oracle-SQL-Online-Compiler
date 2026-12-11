"""Practice checks run in isolated browser workers, never host Python."""
import json
import os
import shutil
import subprocess
from pathlib import Path
from threading import BoundedSemaphore
from django.conf import settings

_slot = BoundedSemaphore(1)
class CheckerBusy(Exception): pass

def checker_ready(language=None):
    if language in {"SQL","PLSQL"}:
        from .smart_practice_oracle import oracle_ready
        return oracle_ready()
    runner = settings.BASE_DIR/'tools/smart-practice-runtime/judge.cjs'
    module = runner.parent/'node_modules/playwright-core/package.json'
    chrome = Path(os.environ.get('SMART_PRACTICE_CHROME','C:/Program Files/Google/Chrome/Application/chrome.exe'))
    return bool(shutil.which('node') and runner.is_file() and module.is_file() and chrome.is_file())

def check_code(language, source, tests, comparison):
    if not checker_ready(): raise RuntimeError('Practice checker is unavailable. Configure Node.js, Playwright Core and Chrome.')
    if not _slot.acquire(blocking=False): raise CheckerBusy('Another practice check is running. Try again shortly.')
    try:
        payload={'language':language,'source':source,'inputs':[test['input'] for test in tests]}
        allowed={'PATH','PATHEXT','SYSTEMROOT','WINDIR','SYSTEMDRIVE','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMW6432','SMART_PRACTICE_CHROME','HOME'}
        environment={key:value for key,value in os.environ.items() if key.upper() in allowed}
        proc=subprocess.Popen([shutil.which('node'),str(settings.BASE_DIR/'tools/smart-practice-runtime/judge.cjs')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=settings.BASE_DIR,env=environment,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try: stdout,_=proc.communicate(json.dumps(payload).encode(),timeout=65)
        except subprocess.TimeoutExpired:
            if os.name=='nt': subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            else: proc.kill()
            proc.communicate()
            raise RuntimeError('Practice checker exceeded its time limit.')
        try: result=json.loads(stdout)
        except (ValueError,UnicodeError): raise RuntimeError('Practice checker did not return a valid result.')
        if result.get('error'): raise RuntimeError(result['error'])
        raw=result.get('tests',[])
        if len(raw)!=len(tests): raise RuntimeError('Practice checker did not complete every case.')
        def normal(value):
            value=value.replace(chr(13)+chr(10),chr(10)).replace(chr(13),chr(10))
            return value.split() if comparison=='tokens' else value
        cases=[]
        for test,actual in zip(tests,raw):
            cases.append({'name':test['name'],'hidden':test['hidden'],'input':test['input'],'expected':test['expected'],'actual':actual['stdout'],'error':actual['stderr'],'status':actual['status'],'passed':actual['status']=='success' and normal(actual['stdout'])==normal(test['expected'])})
        return {'passed':sum(c['passed'] for c in cases),'total':len(cases),'tests':cases,'verified':True}
    finally: _slot.release()

def public_result(result, teacher=False):
    return {**result,'tests':[dict(case) if teacher or not case.get('hidden') else {k:case[k] for k in ('name','hidden','status','passed','weight','earned_weight') if k in case} for case in result.get('tests',[])]}
