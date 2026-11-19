"""Require a tab-held capability in addition to the shared portal cookie."""
import hashlib
import re
from django.contrib.auth import logout
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect

HEADER = 'X-Compiler-Tab'
TOKEN_KEY = 'compiler_tab_hash'
COMPILER_PAGES = {'/oracle-sql/', '/oraclesql/workspace/', '/online-compiler', '/online-compiler/', '/oraclesql/'}
LOGIN_PATHS = {'/api/portal/login', '/accounts/login/', '/admin/login/'}

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest() if re.fullmatch(r'[a-f0-9]{64}', value or '') else ''

BOOT = r"""<script>
(()=>{
 if(window.compilerTabInstalled)return;window.compilerTabInstalled=true;
 const key='compiler-tab-key-v1';
 const read=()=>{try{return sessionStorage.getItem(key)||'';}catch{return '';}};
 const make=()=>{let token=read();if(!token){token=Array.from(crypto.getRandomValues(new Uint8Array(32)),b=>b.toString(16).padStart(2,'0')).join('');sessionStorage.setItem(key,token);}return token;};
 const original=window.fetch.bind(window);
 window.fetch=(input,options)=>{const req=new Request(input,options);if(new URL(req.url).origin===location.origin){const headers=new Headers(req.headers);headers.set('X-Compiler-Tab',make());return original(new Request(req,{headers}));}return original(req);};
 document.addEventListener('submit',event=>{const form=event.target;if(!(form instanceof HTMLFormElement)||form.method.toLowerCase()!=='post')return;if(new URL(form.action).origin!==location.origin)return;let field=form.querySelector('input[name="compiler_tab_token"]');if(!field){field=document.createElement('input');field.type='hidden';field.name='compiler_tab_token';form.append(field);}field.value=make();},true);
 window.addEventListener('pageshow',event=>{if(event.persisted&&document.body?.dataset.compilerTabProtected==='true')location.reload();});
})();
</script>"""

class CompilerTabMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
    def close(self, request):
        from .views import _oracle_sessions, _close_oracle_session, _lock
        with _lock:
            state = _oracle_sessions.get(request.session.session_key)
        _close_oracle_session(state)
        from oraplay.oracle_service import close_remote_oracle_session
        close_remote_oracle_session(request.session.session_key)
        logout(request)
    def __call__(self, request):
        from django.conf import settings
        login = getattr(settings, 'COMPILER_TAB_LOGIN_URL', '/portal/')
        if request.path == '/compiler-tab/end':
            # This endpoint accepts only same-origin scripted POSTs; no GET logout.
            expected = request.build_absolute_uri('/').rstrip('/')
            if request.method != 'POST' or request.headers.get('Origin') != expected:
                return HttpResponse(status=403)
            self.close(request)
            response = JsonResponse({'next': login})
            response.delete_cookie('ora_compiler_session', samesite='Strict')
            response['Cache-Control'] = 'no-store'
            return response
        was_authenticated = request.user.is_authenticated
        page = request.path in COMPILER_PAGES
        api = request.path.startswith('/api/compiler/') or request.path in {'/api/connect', '/api/connect-saved', '/api/disconnect', '/api/status', '/api/execute', '/api/explain', '/api/objects', '/api/files'} or request.path.startswith(('/api/objects/', '/api/files/'))
        supplied = request.headers.get(HEADER, '')
        valid = bool(digest(supplied) and digest(supplied) == request.session.get(TOKEN_KEY))
        if page and not was_authenticated:
            response = redirect(login)
            response.delete_cookie('ora_compiler_session', samesite='Strict')
            return response
        if api and (not was_authenticated or not valid):
            return JsonResponse({'error': 'Open the compiler in the signed-in tab, or sign in again.', 'sessionExpired': True, 'next': login}, status=401)
        if page and not valid:
            # Navigation cannot attach a custom header. Bootstrap from tab-only
            # storage before returning any authenticated compiler document.
            script = r"""<script>(async()=>{try{const token=sessionStorage.getItem('compiler-tab-key-v1');if(token){const response=await fetch(location.href,{headers:{'X-Compiler-Tab':token},cache:'no-store'});if(response.ok&&response.headers.get('X-Compiler-Tab-Verified')==='1'){const html=await response.text();document.open();document.write(html);document.close();return;}}}catch(error){}try{const ended=await fetch('/compiler-tab/end',{method:'POST',credentials:'same-origin'});if(!ended.ok)throw new Error('Session reset failed');location.replace(LOGIN);}catch(error){document.body.textContent='Unable to verify your session. Check your connection, then refresh this page.';}})();</script>""".replace('LOGIN',repr(login))
            response = HttpResponse('<!doctype html><meta charset="utf-8"><title>Verify compiler session</title>'+script)
            response['Cache-Control'] = 'no-store'
            return response
        response = self.get_response(request)
        if not was_authenticated and request.user.is_authenticated and request.path in LOGIN_PATHS:
            token = supplied or request.POST.get('compiler_tab_token', '')
            if not digest(token):
                self.close(request)
                return HttpResponse('Enable JavaScript and sign in again.',status=403)
            request.session[TOKEN_KEY] = digest(token)
        if response.status_code == 200 and not response.streaming and 'text/html' in response.get('Content-Type','') and not response.get('Content-Encoding'):
            content=response.content
            position=content.lower().find(b'>',content.lower().find(b'<head'))
            if position>=0:
                content=content[:position+1]+BOOT.encode()+content[position+1:]
                if page:
                    content=re.sub(br'<body\b',b'<body data-compiler-tab-protected="true"',content,count=1)
                response.content=content
                if response.has_header('Content-Length'):response['Content-Length']=str(len(content))
        if page:
            response['X-Compiler-Tab-Verified']='1'
            response['Cache-Control']='no-store'
        return response
