import json
import os
from pathlib import Path
from unittest.mock import patch
from unittest import skipUnless
from django.test import TestCase, Client, override_settings
from django.utils import timezone
from .models import Course, ClassSection, TeacherAssignment, Enrollment, PortalUser, SmartPracticeQuestion, SmartPracticeProgress, SmartPracticeAttempt
from .smart_practice import QuestionForm
from .smart_practice_judge import public_result

MIDDLEWARE=['django.contrib.sessions.middleware.SessionMiddleware','django.contrib.auth.middleware.AuthenticationMiddleware']
@override_settings(MIDDLEWARE=MIDDLEWARE)
class SmartPracticeTests(TestCase):
    def setUp(self):
        self.teacher=PortalUser.objects.create_user(username='practice-teacher',password='Test-password-123',role='TEACHER')
        self.student=PortalUser.objects.create_user(username='practice-student',password='Test-password-123',role='STUDENT')
        self.other=PortalUser.objects.create_user(username='practice-other',password='Test-password-123',role='STUDENT')
        self.teacher2=PortalUser.objects.create_user(username='practice-teacher2',password='Test-password-123',role='TEACHER')
        self.course=Course.objects.create(code='SP',name='Practice')
        self.section=ClassSection.objects.create(course=self.course,name='A')
        self.section2=ClassSection.objects.create(course=self.course,name='B')
        TeacherAssignment.objects.create(teacher=self.teacher,class_section=self.section)
        TeacherAssignment.objects.create(teacher=self.teacher2,class_section=self.section2)
        Enrollment.objects.create(student=self.student,class_section=self.section)
        self.question=SmartPracticeQuestion.objects.create(created_by=self.teacher,class_section=self.section,title='Sum with loops',language='C',topic='Loops',prefix_code='PREFIX',starter_code='START',suffix_code='SUFFIX',instructions='Write the loop.',previous_concepts='Input and output.',tests=[{'name':'Example','input':'5','expected':'15','hidden':False},{'name':'Private','input':'secret-input','expected':'secret-answer','hidden':True}],hints=['Repeat','Add','Boundary'],published=True)
        self.login(self.student)
    def login(self,user):
        self.client.force_login(user);session=self.client.session;session['portal_active_role']=user.role;session.save()
    def post(self,action='draft',**extra):
        value={'action':action,'revision':self.question.revision,'editable_code':'LOGIC',**extra}
        return self.client.post(f'/api/portal/smart-practice/{self.question.pk}/',json.dumps(value),content_type='application/json',secure=True,HTTP_ORIGIN='https://testserver')
    def form_data(self,**extra):
        return {'title':'New loops','class_section':self.section.pk,'language':'PYTHON','topic':'Loops','position':2,'previous_concepts':'Input/output','instructions':'Write only the loop.','prefix_code':'n=int(input())','starter_code':'# loop','suffix_code':'print(n)','comparison':'tokens','published':'on','revision':0,'tests_json':json.dumps([{'input':'1','expected':'1','hidden':False}]),'hints_text':'Use a loop',**extra}
    def test_anonymous_requires_login(self):
        self.client.logout();self.assertEqual(self.client.get('/portal/smart-practice/').status_code,302)
    def test_only_enrolled_students_see_published_questions(self):
        self.assertEqual(self.client.get(f'/portal/smart-practice/{self.question.pk}/').status_code,200)
        self.login(self.other);self.assertEqual(self.client.get(f'/portal/smart-practice/{self.question.pk}/').status_code,404)
        self.login(self.student);self.question.published=False;self.question.save();self.assertEqual(self.post().status_code,404)
    def test_unenrolled_and_inactive_class_is_denied(self):
        Enrollment.objects.filter(student=self.student).update(active=False);self.assertEqual(self.post().status_code,404)
        Enrollment.objects.filter(student=self.student).update(active=True);self.section.is_active=False;self.section.save();self.assertEqual(self.post().status_code,404)
    def test_student_cannot_create_question(self):
        response=self.client.post('/portal/smart-practice/',self.form_data(),secure=True,HTTP_ORIGIN='https://testserver');self.assertEqual(response.status_code,403)
    def test_teacher_creation_scoped_to_assigned_class(self):
        form=QuestionForm(self.form_data(),user=self.teacher);self.assertTrue(form.is_valid(),form.errors)
        form=QuestionForm(self.form_data(class_section=self.section2.pk),user=self.teacher);self.assertFalse(form.is_valid())
        self.login(self.teacher)
        response=self.client.post('/portal/smart-practice/',self.form_data(),secure=True,HTTP_ORIGIN='https://testserver');self.assertEqual(response.status_code,302)
        q=SmartPracticeQuestion.objects.get(title='New loops');self.assertEqual(q.created_by,self.teacher);self.assertEqual(q.language,'PYTHON')
    def test_other_teacher_cannot_edit_or_check(self):
        self.login(self.teacher2);self.assertEqual(self.client.get(f'/portal/smart-practice/{self.question.pk}/?edit=1').status_code,404);self.assertEqual(self.post('check').status_code,404)
    def test_form_rejects_invalid_and_all_private_cases(self):
        for cases in ['bad','[]',json.dumps([{'input':'1','expected':'2','hidden':True}]),json.dumps([{'input':'1','expected':'2','hidden':'false'}])]:
            self.assertFalse(QuestionForm(self.form_data(tests_json=cases),user=self.teacher).is_valid())
    def test_form_rejects_oversize_editable_zone(self):
        self.assertFalse(QuestionForm(self.form_data(starter_code='x'*32769),user=self.teacher).is_valid())
    def test_question_edit_creates_new_revision(self):
        self.login(self.teacher);data=self.form_data(revision=1);response=self.client.post(f'/portal/smart-practice/{self.question.pk}/',data,secure=True,HTTP_ORIGIN='https://testserver');self.assertEqual(response.status_code,302)
        self.question.refresh_from_db();self.assertEqual(self.question.revision,2)
        response=self.client.post(f'/portal/smart-practice/{self.question.pk}/',data,secure=True,HTTP_ORIGIN='https://testserver');self.assertEqual(response.status_code,200);self.question.refresh_from_db();self.assertEqual(self.question.revision,2)
    def test_draft_saved_and_restored(self):
        self.assertEqual(self.post(editable_code='for loop').status_code,200)
        response=self.client.get(f'/portal/smart-practice/{self.question.pk}/');self.assertContains(response,'for loop');self.assertEqual(SmartPracticeProgress.objects.get().editable_code,'for loop')
    def test_revision_and_locked_field_tampering_rejected(self):
        self.assertEqual(self.post(revision=99).status_code,409)
        self.assertEqual(self.post(prefix_code='ATTACK').status_code,400)
        self.assertEqual(self.post(editable_code='x'*32769).status_code,400)
        self.assertFalse(SmartPracticeProgress.objects.exists())
    def test_preview_uses_original_readonly_code(self):
        response=self.post('preview');self.assertEqual(response.json()['source'],'PREFIX'+chr(10)+'LOGIC'+chr(10)+'SUFFIX');self.assertFalse(SmartPracticeAttempt.objects.exists())
    @patch('workbench.smart_practice.checker_ready',return_value=True)
    @patch('workbench.smart_practice.check_code')
    def test_server_reassembles_and_withholds_private_results(self,check,ready):
        check.return_value={'passed':2,'total':2,'verified':True,'tests':[{'name':'Private','hidden':True,'input':'secret-input','expected':'secret-answer','actual':'secret-answer','error':'private-error','status':'success','passed':True}]}
        response=self.post('check');self.assertEqual(response.status_code,200)
        self.assertEqual(check.call_args.args[1],'PREFIX'+chr(10)+'LOGIC'+chr(10)+'SUFFIX')
        body=response.content.decode();self.assertNotIn('secret-input',body);self.assertNotIn('secret-answer',body);self.assertNotIn('private-error',body)
        attempt=SmartPracticeAttempt.objects.get();self.assertEqual(attempt.assembled_code,check.call_args.args[1]);self.assertEqual(attempt.status,'passed');self.assertTrue(SmartPracticeProgress.objects.get().passed)
    @patch('workbench.smart_practice.checker_ready',return_value=True)
    @patch('workbench.smart_practice.check_code',side_effect=RuntimeError('Checker failed'))
    def test_checker_failure_does_not_mark_passed(self,check,ready):
        self.assertEqual(self.post('check').status_code,503);self.assertEqual(SmartPracticeAttempt.objects.get().status,'error');self.assertFalse(SmartPracticeProgress.objects.get().passed)
    @patch('workbench.smart_practice.checker_ready',return_value=True)
    def test_parallel_attempt_admission(self,ready):
        SmartPracticeAttempt.objects.create(question=self.question,user=self.student,revision=1,editable_code='old',assembled_code='old')
        self.assertEqual(self.post('check').status_code,429)
    def test_hints_reveal_progressively_without_sending_all(self):
        self.assertEqual(self.post('hint').json()['hints'],['Repeat']);self.assertEqual(self.post('hint').json()['hints'],['Repeat','Add'])
        self.post('hint');self.assertEqual(self.post('hint').json()['hintsUsed'],3)
    def test_readonly_panels_and_no_private_tests_in_page(self):
        response=self.client.get(f'/portal/smart-practice/{self.question.pk}/')
        for value in ['id="spPrefix"','id="spSuffix"','id="spLogic"','smart-practice.js','Smart Practice']:self.assertContains(response,value)
        self.assertNotContains(response,'secret-input');self.assertNotContains(response,'secret-answer')
        directory=os.environ.get('SMART_PRACTICE_PREVIEW')
        if directory:
            Path(directory,'student.html').write_bytes(response.content)
            self.login(self.teacher);Path(directory,'teacher.html').write_bytes(self.client.get('/portal/smart-practice/').content)
    def test_cross_origin_rejected(self):
        response=self.client.post(f'/api/portal/smart-practice/{self.question.pk}/',json.dumps({'action':'draft','revision':1,'editable_code':'logic'}),content_type='application/json',secure=True,HTTP_ORIGIN='https://evil.invalid');self.assertEqual(response.status_code,403)
    def test_csrf_required(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.student)
        with override_settings(MIDDLEWARE=MIDDLEWARE+['django.middleware.csrf.CsrfViewMiddleware']):
            url=f'/api/portal/smart-practice/{self.question.pk}/'
            self.assertEqual(client.post(url,{},secure=True,HTTP_ORIGIN='https://testserver').status_code,403)
            client.get(f'/portal/smart-practice/{self.question.pk}/',secure=True)
            from django.conf import settings
            token=client.cookies[settings.CSRF_COOKIE_NAME].value
            response=client.post(url,json.dumps({'action':'draft','revision':1,'editable_code':'logic'}),content_type='application/json',secure=True,HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=token);self.assertEqual(response.status_code,200)

    @skipUnless(os.environ.get('SMART_PRACTICE_REAL_CHECKS')=='1','Enable real browser checker integration explicitly.')
    def test_real_c_and_python_api_checks(self):
        cases=[{'name':'Example','input':'5','expected':'15','hidden':False},{'name':'Zero','input':'0','expected':'0','hidden':True}]
        samples=[('CPP','#include <iostream>'+chr(10)+'int main(){int n,sum=0;std::cin>>n;','for(int i=1;i<=n;i++)sum+=i;','std::cout<<sum;return 0;}'),('C','#include <stdio.h>'+chr(10)+'int main(void){int n,sum=0;scanf("%d",&n);','for(int i=1;i<=n;i++)sum+=i;','printf("%d",sum);return 0;}'),('PYTHON','n=int(input())'+chr(10)+'total=0','for i in range(1,n+1):'+chr(10)+'    total+=i','print(total)')]
        for language,prefix,logic,suffix in samples:
            self.question.language=language;self.question.prefix_code=prefix;self.question.suffix_code=suffix;self.question.tests=cases;self.question.revision+=1;self.question.save()
            SmartPracticeAttempt.objects.filter(user=self.student).update(created_at=timezone.now()-__import__('datetime').timedelta(seconds=10))
            response=self.post('check',editable_code=logic)
            self.assertEqual(response.status_code,200,response.content)
            self.assertEqual(response.json()['status'],'passed');self.assertTrue(response.json()['result']['verified'])
            self.assertEqual(response.json()['result']['passed'],2)
            self.assertNotIn('expected',response.json()['result']['tests'][1])
