import os
from pathlib import Path
from django.test import TestCase, override_settings
from django.urls import resolve
from .models import PortalUser

@override_settings(MIDDLEWARE=['django.contrib.sessions.middleware.SessionMiddleware','django.contrib.auth.middleware.AuthenticationMiddleware'])
class PythonCompilerTests(TestCase):
    def test_authentication_and_workspace(self):
        response=self.client.get('/portal/compiler/PYTHON/')
        self.assertEqual(response.status_code,302)
        user=PortalUser.objects.create_user(username='python-student',password='python-test-password',role='STUDENT')
        self.client.force_login(user)
        session=self.client.session;session['portal_active_role']='STUDENT';session.save()
        response=self.client.get('/portal/compiler/PYTHON/')
        self.assertEqual(response.status_code,200)
        for marker in ['Python programming workspace','python-compiler.js','native-terminal-ui.js','data-native-edit="paste"','data-native-font="editor:increase"','python-workspace.js','data-terminal-layout="right"','data-terminal-layout="bottom"','nativeCommandDialog','nativePanelResize','pythonNotebookOpen','nbAddCode','nbRunAll','nbUpload','python-notebook.js']:
            self.assertContains(response,marker)
        self.assertEqual(response['Cross-Origin-Opener-Policy'],'same-origin')
        self.assertEqual(response['Cross-Origin-Embedder-Policy'],'require-corp')
        self.assertEqual(response['Cache-Control'],'no-store')
        self.assertEqual(self.client.post('/portal/compiler/PYTHON/').status_code,405)
        if os.environ.get('PYTHON_PREVIEW'):
            Path(os.environ['PYTHON_PREVIEW']).write_bytes(response.content)
    def test_public_asset_registration_and_isolation(self):
        from .portal_views import PORTAL_ASSETS
        self.assertTrue({'python-compiler.js','python-worker.js','python-compiler.css','python-notebook.js','python-notebook-worker.js','python-notebook.css'} <= PORTAL_ASSETS)
        from oraplay.native_isolation import isolated_response
        seen=[]
        wrapped=isolated_response(lambda status,headers:seen.extend(headers),'/portal/assets/python-worker.js')
        wrapped('200 OK',[])
        self.assertIn(('Cross-Origin-Embedder-Policy','require-corp'),seen)

    def test_notebook_worker_requires_cross_origin_isolation(self):
        from oraplay.native_isolation import isolated_response
        headers=[]
        isolated_response(lambda status,values:headers.extend(values),'/portal/assets/python-notebook-worker.js')('200 OK',[])
        self.assertIn(('Cross-Origin-Embedder-Policy','require-corp'),headers)
        self.assertIn(('Cross-Origin-Resource-Policy','same-origin'),headers)
