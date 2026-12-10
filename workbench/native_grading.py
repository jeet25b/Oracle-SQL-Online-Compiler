"""Server-calculated test verdicts using the pinned virtual WASI runner."""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from threading import BoundedSemaphore
from decimal import Decimal
from django.conf import settings
from .native_standards import STANDARDS

_slot=BoundedSemaphore(1)

class JudgeBusy(Exception):pass

def project_data(data,language):
    if not isinstance(data,dict):raise ValueError('Send a JSON object.')
    files=data.get('files');entry=data.get('entryPath')
    if not isinstance(files,list) or not 1<=len(files)<=20:raise ValueError('Select 1–20 source/header files.')
    seen=set();clean=[];size=0
    extensions={'c','h'} if language=='C' else {'cpp','cc','cxx','h','hpp','hh','hxx'}
    for file in files:
        if not isinstance(file,dict):raise ValueError('Invalid project file.')
        path=file.get('path');contents=file.get('contents')
        if not isinstance(path,str) or len(path)>120 or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]*\.[A-Za-z]+',path) or path.rsplit('.',1)[-1] not in extensions or path.casefold() in seen:raise ValueError('Invalid or duplicate filename. Use one source language and simple filenames.')
        if not isinstance(contents,str) or '\x00' in contents:raise ValueError('Use UTF-8 source text without NUL.')
        size+=len(contents.encode('utf-8'));seen.add(path.casefold());clean.append({'path':path,'contents':contents})
    if size>65536:raise ValueError('Maximum 64 KB of source.')
    if not isinstance(entry,str) or entry not in {f['path'] for f in clean} or entry.rsplit('.',1)[-1] not in ({'c'} if language=='C' else {'cpp','cc','cxx'}):raise ValueError('Choose a primary source file.')
    return clean,entry

def test_data(value):
    if not isinstance(value,list) or not 1<=len(value)<=10:raise ValueError('Provide 1–10 test cases.')
    result=[];total=0
    for index,test in enumerate(value,1):
        if not isinstance(test,dict):raise ValueError('Invalid test case.')
        inp,out=test.get('input',''),test.get('expected')
        if not isinstance(inp,str) or not isinstance(out,str) or '\x00' in inp+out:raise ValueError('Each test needs input and expected output text.')
        size=len(inp.encode('utf-8'))+len(out.encode('utf-8'));total+=size
        if len(inp.encode('utf-8'))>32768 or len(out.encode('utf-8'))>65536 or total>131072:raise ValueError('Test input/output limits exceeded.')
        result.append({'name':str(test.get('name') or 'Test '+str(index))[:100],'input':inp,'expected':out,'hidden':test.get('hidden') is True})
    return result

def node_path():
    value=os.environ.get('NATIVE_JUDGE_NODE') or shutil.which('node')
    if not value:
        candidate=Path('C:/Program Files/nodejs/node.exe')
        value=str(candidate) if candidate.is_file() else None
    return value

def judge_available():
    return bool(node_path() and (settings.BASE_DIR / 'tools/native-judge.cjs').is_file()
                and (settings.BASE_DIR / 'workbench/native_admission.py').is_file()
                and (settings.BASE_DIR / 'workbench/native_safety.py').is_file()
                and any((settings.BASE_DIR / 'online-oracle-compiler/vendor/clang-wasm').rglob('*.wasm')))

def normalized(text,mode):
    text=text.replace('\r\n','\n').replace('\r','\n')
    return text.split() if mode=='tokens' else text

def judge(language,files,entry,tests,standard,comparison='exact'):
    if language not in STANDARDS or standard not in STANDARDS[language] or comparison not in {'exact','tokens'}:raise ValueError('Invalid language standard or output comparison.')
    node=node_path()
    if not node:raise RuntimeError('Server WebAssembly judge requires Node.js. Configure NATIVE_JUDGE_NODE.')
    if not _slot.acquire(blocking=False):raise JudgeBusy('The grading slot is busy. Try again shortly.')
    started=time.monotonic()
    try:
        payload={'language':language,'standard':standard,'files':files,'entryPath':entry,'tests':[{'input':t['input']} for t in tests]}
        run=subprocess.run([node,'--max-old-space-size=512',str(settings.BASE_DIR/'tools/native-judge.cjs')],input=json.dumps(payload).encode('utf-8'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=85,cwd=settings.BASE_DIR,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:result=json.loads(run.stdout)
        except (ValueError,UnicodeError):raise RuntimeError('The server judge could not return a valid result.')
        if result.get('status')=='runner_error':raise RuntimeError('Server WebAssembly compiler unavailable: '+str(result.get('diagnostics',''))[:300])
        raw=result.get('tests',[]);verdicts=[]
        for index,test in enumerate(tests):
            actual=raw[index] if index<len(raw) else {'status':result.get('status','runner_error'),'stdout':'','stderr':'','exitCode':None}
            passed=actual.get('status')=='success' and normalized(actual.get('stdout',''),comparison)==normalized(test['expected'],comparison)
            verdicts.append({'name':test['name'],'hidden':test['hidden'],'passed':passed,**actual})
        passed=sum(v['passed'] for v in verdicts)
        return {'status':result['status'],'diagnostics':result.get('diagnostics',''),'tests':verdicts,'passed':passed,'total':len(tests),'percentage':str((Decimal(passed)*100/len(tests)).quantize(Decimal('.01'))),'durationMs':round((time.monotonic()-started)*1000),'comparison':comparison}
    except subprocess.TimeoutExpired:raise RuntimeError('Server compilation/grading deadline reached.')
    finally:_slot.release()

def public_result(result,teacher=False):
    return {**result,'tests':[({**test} if teacher or not test.get('hidden') else {'name':test['name'],'hidden':True,'passed':test['passed'],'status':test['status']}) for test in result.get('tests',[])]}
