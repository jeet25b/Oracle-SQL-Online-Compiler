"""Class-scoped scaffolded programming and Oracle practice with server-owned assembly."""
import json
from decimal import Decimal
from datetime import timedelta
from django import forms
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST, require_http_methods
from .models import (SmartPracticeQuestion, SmartPracticeProgress, SmartPracticeAttempt, Enrollment, ClassSection, PortalUser)
from .assessment_library import teaching_classes
from .smart_practice_judge import check_code, checker_ready, public_result, CheckerBusy
from .smart_practice_scoring import case_weight, weighted_grade
from .smart_practice_oracle import check_oracle, checked_sql, input_binds, expected_rows

LANGUAGE_LABELS = {"C":"C", "CPP":"C++", "PYTHON":"Python", "SQL":"SQL", "PLSQL":"PL/SQL"}

def validate_tests(value, language=None):
    if not isinstance(value,list) or not 1 <= len(value) <= 5: raise ValueError('Provide 1–5 test cases.')
    result=[]
    for i,test in enumerate(value,1):
        if not isinstance(test,dict): raise ValueError('Each test must be an object.')
        inp,out=test.get('input',''),test.get('expected')
        hidden=test.get('hidden',False)
        if not isinstance(inp,str) or not isinstance(out,str) or type(hidden) is not bool or chr(0) in inp+out: raise ValueError('Each test needs text input, expected output and a boolean hidden flag.')
        if len(inp.encode())>4096 or len(out.encode())>8192: raise ValueError('Each case allows 4 KB input and 8 KB expected output.')
        if language in {'SQL','PLSQL'}: input_binds(inp)
        if language=='SQL': expected_rows(out)
        result.append({'name':str(test.get('name') or 'Case '+str(i))[:80],'input':inp,'expected':out,'hidden':hidden,'weight':str(case_weight(test.get('weight',1)))})
    if all(t['hidden'] for t in result): raise ValueError('Include at least one public example.')
    return result

class QuestionForm(forms.ModelForm):
    max_score=forms.DecimalField(label='Maximum marks',min_value=Decimal('0.01'),max_value=Decimal('10000'),max_digits=8,decimal_places=2,initial=100,help_text='Marks = passed case weights / total weights × maximum marks. Hints and retries have no penalty.')
    tests_json=forms.CharField(label='Examples and private checks (JSON)',widget=forms.Textarea(attrs={'rows':6}),help_text='1–5 cases: [{"name":"Sum","input":"5","expected":"15","hidden":false}]. Keep at least one example public.')
    hints_text=forms.CharField(required=False,label='Progressive hints',widget=forms.Textarea(attrs={'rows':3}),help_text='Up to three hints, one per line.')
    revision=forms.IntegerField(widget=forms.HiddenInput,required=False)
    class Meta:
        model=SmartPracticeQuestion
        fields=['title','class_section','language','topic','position','previous_concepts','instructions','setup_sql','prefix_code','starter_code','suffix_code','comparison','max_score','published']
        labels={'prefix_code':'Provided code before logic (read-only for students)','starter_code':'Student editable starter','suffix_code':'Provided code after logic (read-only for students)','previous_concepts':'Previous concepts already provided','position':'Practice order','setup_sql':'Oracle setup: tables and sample data (read-only for students)'}
        widgets={name:forms.Textarea(attrs={'rows':rows,'spellcheck':'false'}) for name,rows in [('setup_sql',7),('prefix_code',7),('starter_code',4),('suffix_code',5),('instructions',3),('previous_concepts',2)]}
    def __init__(self,*args,user,admin=False,**kwargs):
        if args and args[0] is not None and 'max_score' not in args[0]:
            data=args[0].copy();data['max_score']=getattr(kwargs.get('instance'),'max_score',Decimal('100.00'));args=(data,*args[1:])
        super().__init__(*args,**kwargs)
        self.fields['setup_sql'].help_text='Optional for SQL/PLSQL. CREATE TABLE and INSERT sample data are prepared automatically in a fresh schema for every case.'
        self.fields['tests_json'].help_text+=' Each case can include a positive weight (default 1); weights allow two decimal places, from 0.01 to 1000.'
        self.fields['tests_json'].help_text+=' Oracle input: a JSON object of bind values. SQL expected output: JSON rows; PL/SQL expected output: DBMS_OUTPUT text.'
        self.fields['class_section'].queryset=ClassSection.objects.filter(is_active=True,course__is_active=True) if admin else teaching_classes(user)
        if self.instance.pk:
            self.initial.update(tests_json=json.dumps(self.instance.tests,indent=2),hints_text=chr(10).join(self.instance.hints),revision=self.instance.revision)
        else:
            self.initial.update(language='C',topic='Loops',position=1,revision=0,tests_json=json.dumps([{'name':'Sum to five','input':'5','expected':'15','hidden':False},{'name':'Zero','input':'0','expected':'0','hidden':True}],indent=2))
    def clean(self):
        data=super().clean()
        try: data['cases']=validate_tests(json.loads(data.get('tests_json','')),data.get('language'))
        except (ValueError,TypeError) as error: self.add_error('tests_json',str(error) or 'Enter 1–5 valid cases; at least one must be public.')
        if data.get('language') in {'SQL','PLSQL'}:
            try: checked_sql(data.get('setup_sql',''),data['language'],setup=True)
            except ValueError as error: self.add_error('setup_sql',str(error))
            if data['language']=='SQL' and data.get('comparison') not in {'rows','exact'}: self.add_error('comparison','SQL row comparison must be exact (ordered) or SQL rows (ignore order).')
        elif data.get('setup_sql'):
            self.add_error('setup_sql','Table setup is available only for SQL/PLSQL.')
        if data.get('language')!='SQL' and data.get('comparison')=='rows': self.add_error('comparison','Row comparison is available only for SQL queries.')
        data['hints']=[line.strip() for line in data.get('hints_text','').splitlines() if line.strip()]
        if len(data['hints'])>3 or any(len(h)>1000 for h in data['hints']): self.add_error('hints_text','Provide up to three hints of at most 1,000 characters each.')
        source=chr(10).join(data.get(k,'') for k in ('prefix_code','starter_code','suffix_code'))
        if data.get('language') in {'SQL','PLSQL'} and len(source.encode())>32768: self.add_error('starter_code','Complete Oracle query/block must be at most 32 KB.')
        if len(data.get('starter_code','').encode())>32768: self.add_error('starter_code','Editable starter must be at most 32 KB.')
        if chr(0) in source or len(source.encode())>65536: self.add_error('starter_code','Complete code must be at most 64 KB without NUL characters.')
        if self.instance.pk and data.get('revision')!=self.instance.revision: self.add_error(None,'This question was changed elsewhere. Reload before saving.')
        return data

def scope(request):
    from .portal_views import _active_portal_role
    role=_active_portal_role(request)
    qs=SmartPracticeQuestion.objects.select_related('created_by','class_section__course')
    if role=='TEACHER': qs=qs.filter(created_by=request.user,class_section__in=teaching_classes(request.user))
    elif role=='STUDENT': qs=qs.filter(published=True,class_section__is_active=True,class_section__course__is_active=True,class_section_id__in=Enrollment.objects.filter(student=request.user,active=True).values('class_section_id'))
    elif role!='ADMIN': qs=qs.none()
    return role,qs

def assemble(question,logic):
    return chr(10).join((question.prefix_code,logic,question.suffix_code))

def context(request,role,**values):
    from .project_lab_files import _dashboard_context
    value=_dashboard_context(request,role,**values)
    value.update(is_project_lab_files_page=False,is_smart_practice_page=True)
    return value

@never_cache
@login_required(login_url='/portal/')
@ensure_csrf_cookie
@require_http_methods(['GET','POST'])
def home(request,question_id=None):
    role,questions=scope(request)
    if role not in {'TEACHER','STUDENT','ADMIN'}: return HttpResponseForbidden('Teacher or student role required.')
    teacher=role in {'TEACHER','ADMIN'}
    question=get_object_or_404(questions,pk=question_id) if question_id else None
    form=None
    if teacher and (question is None or request.GET.get('edit')=='1' or request.method=='POST'):
        form=QuestionForm(request.POST if request.method=='POST' else None,instance=question,user=request.user,admin=role=='ADMIN')
        if request.method=='POST':
            from .views import same_origin
            if not same_origin(request): return HttpResponseForbidden('Same-origin access required.')
            if form.is_valid():
                with transaction.atomic():
                    if question:
                        locked=SmartPracticeQuestion.objects.select_for_update().get(pk=question.pk)
                        if locked.revision!=form.cleaned_data['revision']:
                            form.add_error(None,'Question changed elsewhere. Reload before saving.')
                        else: form.instance.revision=locked.revision+1
                    if not form.errors:
                        entry=form.save(commit=False)
                        if not question: entry.created_by=request.user
                        entry.tests=form.cleaned_data['cases'];entry.hints=form.cleaned_data['hints'];entry.save()
                        return redirect('smart_practice_question',question_id=entry.pk)
    elif request.method=='POST': return HttpResponseForbidden('Only teachers can create questions.')
    language=request.GET.get('language','');topic=request.GET.get('topic','')
    filtered=questions
    if language in LANGUAGE_LABELS: filtered=filtered.filter(language=language)
    if topic: filtered=filtered.filter(topic=topic)
    topics=list(questions.values_list('topic',flat=True).distinct().order_by('topic'))
    entries=list(filtered.order_by('language','position','pk')[:200])
    progress={p.question_id:p for p in SmartPracticeProgress.objects.filter(user=request.user,question__in=entries,revision=F('question__revision'))}
    for entry in entries:
        p=progress.get(entry.pk);entry.practice_passed=bool(p and p.revision==entry.revision and p.passed);entry.practice_best=p.best_score if p else None
    initial=None;latest=[];next_question=None
    if question:
        p=SmartPracticeProgress.objects.filter(user=request.user,question=question,revision=question.revision).first()
        initial={'id':question.pk,'revision':question.revision,'language':question.language,'userId':request.user.pk,'logic':p.editable_code if p else question.starter_code,'starter':question.starter_code,'savedAt':p.updated_at.isoformat() if p else None,'revealedHints':question.hints[:p.hints_used] if p else [],'hintsUsed':p.hints_used if p else 0,'hintCount':len(question.hints),'prefix':question.prefix_code,'suffix':question.suffix_code,'bestScore':str(p.best_score) if p and p.best_score is not None else None,'maxScore':str(question.max_score),'endpoint':f'/api/portal/smart-practice/{question.pk}/'}
        candidates=list(questions.filter(language=question.language,class_section=question.class_section).order_by('position','pk'))
        for index,item in enumerate(candidates):
            if item.pk==question.pk and index+1<len(candidates): next_question=candidates[index+1];break
    attempts=SmartPracticeAttempt.objects.filter(question__in=questions).select_related('question','user').order_by('-pk')
    if not teacher: attempts=attempts.filter(user=request.user)
    if question: attempts=attempts.filter(question=question)
    for attempt in attempts[:40]: latest.append({'attempt':attempt,'report':json.dumps(public_result(attempt.result,teacher),indent=2)})
    return render(request,'smart-practice.html',context(request,role,teacher_mode=teacher,practice_question=question,practice_form=form,practice_questions=entries,practice_topics=topics,practice_language=language,practice_topic=topic,practice_initial=initial,practice_best_score=p.best_score if question and p else None,practice_examples=[t for t in question.tests if not t['hidden']] if question else [],practice_attempts=latest,next_practice=next_question,practice_ready=checker_ready(question.language if question else None),practice_languages=LANGUAGE_LABELS.items()))

@never_cache
@login_required(login_url='/portal/')
@require_POST
def action(request,question_id):
    from .views import same_origin
    if not same_origin(request): return JsonResponse({'error':'Same-origin access required.'},status=403)
    role,questions=scope(request)
    question=get_object_or_404(questions,pk=question_id)
    if len(request.body)>72000: return JsonResponse({'error':'Request too large.'},status=413)
    try:
        data=json.loads(request.body)
        if not isinstance(data,dict) or set(data)-{'action','revision','editable_code'}: raise ValueError('Send only the editable code, question revision and action.')
        if type(data.get('revision')) is not int or data['revision']!=question.revision: return JsonResponse({'error':'This question has changed. Copy your logic, then reload to use the new version.'},status=409)
        kind=data.get('action')
        if kind not in {'draft','hint','preview','check'}: raise ValueError('Unknown practice action.')
        logic=data.get('editable_code','')
        if not isinstance(logic,str) or chr(0) in logic or len(logic.encode())>32768: raise ValueError('Editable logic must be text, at most 32 KB, without NUL characters.')
        source=assemble(question,logic)
        if len(source.encode())>65536: raise ValueError('Complete code exceeds 64 KB.')
        if kind=='check' and question.language in {'SQL','PLSQL'}: checked_sql(source,question.language)
    except (ValueError,TypeError,UnicodeError) as error: return JsonResponse({'error':str(error) or 'Invalid request.'},status=400)
    if kind=='preview': return JsonResponse({'source':source})
    with transaction.atomic():
        # Serialize updates to this user's drafts, hints and active-run admission.
        PortalUser.objects.select_for_update().get(pk=request.user.pk)
        progress,_=SmartPracticeProgress.objects.get_or_create(question=question,user=request.user,revision=question.revision,defaults={'editable_code':question.starter_code})
        if kind=='hint':
            index=min(progress.hints_used,len(question.hints))
            if index<len(question.hints): progress.hints_used=index+1;progress.save(update_fields=['hints_used','updated_at'])
            return JsonResponse({'hints':question.hints[:progress.hints_used],'hintsUsed':progress.hints_used})
        progress.editable_code=logic;progress.save(update_fields=['editable_code','updated_at'])
        if kind=='draft': return JsonResponse({'saved':True})
        if not checker_ready(question.language): return JsonResponse({'error':'Practice checker is unavailable. Your logic is saved.'},status=503)
        cutoff=timezone.now()-timedelta(seconds=90)
        SmartPracticeAttempt.objects.filter(user=request.user,status='running',created_at__lt=cutoff).update(status='error',finished_at=timezone.now(),result={'error':'Previous check expired.'})
        if SmartPracticeAttempt.objects.filter(user=request.user,status='running').exists(): return JsonResponse({'error':'Your previous check is still running.'},status=429)
        if SmartPracticeAttempt.objects.filter(user=request.user,created_at__gte=timezone.now()-timedelta(seconds=3)).exists(): return JsonResponse({'error':'Wait a few seconds before checking again.'},status=429)
        attempt=SmartPracticeAttempt.objects.create(question=question,user=request.user,revision=question.revision,editable_code=logic,assembled_code=source)
    try:
        result=check_oracle(question,source,question.tests,request.user) if question.language in {'SQL','PLSQL'} else check_code(question.language,source,question.tests,question.comparison)
        score,maximum,percentage=weighted_grade(result,question.tests,question.max_score)
        with transaction.atomic():
            attempt.status='passed' if result['passed']==result['total'] else 'failed';attempt.result=result;attempt.finished_at=timezone.now();attempt.score=score;attempt.max_score=maximum;attempt.percentage=percentage
            attempt.save(update_fields=['status','result','finished_at','score','max_score','percentage'])
            progress=SmartPracticeProgress.objects.select_for_update().get(pk=progress.pk)
            if progress.best_percentage is None or percentage>progress.best_percentage:
                progress.best_score=score;progress.best_percentage=percentage;progress.best_attempt=attempt
            progress.passed=progress.passed or attempt.status=='passed'
            progress.save(update_fields=['best_score','best_percentage','best_attempt','passed'])
        return JsonResponse({'attemptId':attempt.pk,'status':attempt.status,'result':public_result(result,role!='STUDENT'),'bestScore':str(progress.best_score),'bestPercentage':str(progress.best_percentage),'maxScore':str(maximum)})
    except (RuntimeError,CheckerBusy,OSError) as error:
        attempt.status='error';attempt.result={'error':str(error)};attempt.finished_at=timezone.now();attempt.save(update_fields=['status','result','finished_at'])
        return JsonResponse({'error':str(error),'saved':True},status=503)
