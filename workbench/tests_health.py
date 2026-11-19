import json
import shutil
import subprocess
from pathlib import Path
from django.test import SimpleTestCase,override_settings
from django.conf import settings

@override_settings(SECURE_SSL_REDIRECT=False)
class ProcessHealthTests(SimpleTestCase):
    def test_anonymous_health_has_no_database_or_login_dependency(self):
        response=self.client.get('/health/')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json(),{'status':'ok'})
        self.assertEqual(response['Cache-Control'],'no-store')
    def test_health_rejects_mutations(self):
        self.assertEqual(self.client.post('/health/').status_code,405)
    def test_expired_status_polling_stops_and_reenters_login_gate_once(self):
        if not shutil.which('node'):self.skipTest('Node unavailable')
        root=Path(settings.BASE_DIR)
        modern=(root/'online-oracle-compiler/oracle-sql-ide.js').read_text(encoding='utf-8')
        modern=modern[modern.index('  let statusRequest = null;'):modern.index('  function updateEditorCursorPosition')]
        legacy=(root/'app.js').read_text(encoding='utf-8')
        legacy=legacy[legacy.index('let statusRefreshPromise=null;'):legacy.index('let activeFloatingPopup=null;')]
        harness=r"""
const vm=require('vm');
async function check(code){
 let requests=0,redirects=0;
 const context={fetch:async()=>{requests++;return {status:401,ok:false};},AbortSignal:{timeout:()=>null},window:{location:{replace:()=>redirects++}},setStatus:()=>{}};
 vm.createContext(context);vm.runInContext(code,context);
 await vm.runInContext('refreshStatus()',context);
 await vm.runInContext('refreshStatus()',context);
 if(requests!==1||redirects!==1)throw Error('Expired session kept polling or redirecting');
}
(async()=>{for(const code of JSON.parse(process.argv[1]))await check(code);})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        result=subprocess.run(['node','-e',harness,json.dumps([modern,legacy])],capture_output=True,encoding='utf-8')
        self.assertEqual(result.returncode,0,result.stderr)
