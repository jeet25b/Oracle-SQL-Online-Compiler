"""Class-scoped C/C++ assignments and server-calculated grading."""
import json
from decimal import Decimal
from django import forms
from django.contrib.auth.decorators import login_required
from django.db import transaction, DatabaseError
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from django.views.decorators.cache import never_cache
from .models import ClassworkItem, ClassworkSubmission, Enrollment, PortalUser, NativeProgrammingAssignment, NativeProgrammingAttempt
from .assessment_library import teaching_classes
from .native_grading import project_data,test_data,judge,JudgeBusy,public_result,judge_available
from .native_standards import STANDARDS

class ProgrammingAssignmentForm(forms.Form):
    title=forms.CharField(max_length=200)
    class_section=forms.ModelChoiceField(queryset=None,label='Class')
    language=forms.ChoiceField(choices=[('C','C'),('CPP','C++')])
    standard=forms.ChoiceField(choices=[(s,s) for values in STANDARDS.values() for s in values])
    instructions=forms.CharField(widget=forms.Textarea(attrs={'rows':4}),max_length=10000)
    max_score=forms.DecimalField(min_value=Decimal('.01'),max_value=Decimal('9999'),decimal_places=2,initial=100)
    comparison=forms.ChoiceField(choices=[('exact','Exact output (line endings normalized)'),('tokens','Whitespace-separated tokens')])
    tests=forms.CharField(widget=forms.Textarea(attrs={'rows':8}),help_text='JSON list: [{"name":"Sum","input":"2 3\n","expected":"5\n","hidden":false}]. Maximum 10 cases.')
    opens_at=forms.DateTimeField(required=False,widget=forms.DateTimeInput(attrs={'type':'datetime-local'}))
    due_at=forms.DateTimeField(required=False,widget=forms.DateTimeInput(attrs={'type':'datetime-local'}))
    published=forms.BooleanField(required=False,initial=True)
    def __init__(self,*args,teacher,**kwargs):
        super().__init__(*args,**kwargs);self.fields['class_section'].queryset=teaching_classes(teacher)
    def clean(self):
        data=super().clean()
        if data.get('language') and data.get('standard') not in STANDARDS[data['language']]:self.add_error('standard','Choose a standard for the selected language.')
        try:data['cases']=test_data(json.loads(data.get('tests','')))
        except (ValueError,UnicodeError):self.add_error('tests','Enter 1–10 valid input/expected-output cases within the size limits.')
        if data.get('opens_at') and data.get('due_at') and data['opens_at']>=data['due_at']:self.add_error('due_at','Due date must follow the opening date.')
        return data

def scope(request):
    from .portal_views import _active_portal_role
    role=_active_portal_role(request)
    records=NativeProgrammingAssignment.objects.select_related('item__class_section','item__created_by')
    if role=='TEACHER':records=records.filter(item__created_by=request.user,item__class_section__in=teaching_classes(request.user))
    elif role=='STUDENT':records=records.filter(item__published=True,item__class_section_id__in=Enrollment.objects.filter(student=request.user,active=True).values('class_section_id'))
    else:records=records.none()
    return role,records

@never_cache
@login_required(login_url='/portal/')
@require_http_methods(['GET','POST'])
def assignments(request,assignment_id=None):
    from .project_lab_files import _dashboard_context
    role,records=scope(request)
    if role not in {'TEACHER','STUDENT'}:return HttpResponseForbidden('Teacher or student role required.')
    form=ProgrammingAssignmentForm(request.POST or None,teacher=request.user) if role=='TEACHER' else None
    if request.method=='POST':
        from .views import same_origin
        if not same_origin(request):return HttpResponseForbidden('Cross-origin request blocked.')
        if role!='TEACHER':return HttpResponseForbidden('Only teachers create assignments.')
        if form.is_valid():
            d=form.cleaned_data
            with transaction.atomic():
                item=ClassworkItem.objects.create(created_by=request.user,class_section=d['class_section'],title=d['title'],instructions=d['instructions'],max_score=d['max_score'],opens_at=d['opens_at'],due_at=d['due_at'],published=d['published'],kind='assignment',topic=d['language']+' programming')
                assignment=NativeProgrammingAssignment.objects.create(item=item,language=d['language'],standard=d['standard'],comparison=d['comparison'],tests=d['cases'])
            return redirect('native_programming_assignment',assignment_id=assignment.pk)
    assignment=get_object_or_404(records,pk=assignment_id) if assignment_id else None
    attempts=NativeProgrammingAttempt.objects.filter(assignment__in=records).select_related('student','assignment__item').order_by('-pk')
    if role=='STUDENT':attempts=attempts.filter(student=request.user)
    if assignment:attempts=attempts.filter(assignment=assignment)
    cards=[]
    for attempt in attempts[:100]:cards.append({'attempt':attempt,'report':json.dumps(public_result(attempt.result,role=='TEACHER'),indent=2),'files':attempt.files if role=='TEACHER' else []})
    public_tests=[{'name':t['name'],'input':t['input'],'expected':t['expected']} for t in assignment.tests if not t['hidden']] if assignment else []
    context=_dashboard_context(request,role,native_assignments=list(records.order_by('-pk')[:100]),assignment=assignment,assignment_form=form,attempt_cards=cards,public_tests=public_tests,judge_ready=judge_available())
    return render(request,'native-assignments.html',context)

@login_required(login_url='/portal/')
@require_POST
def verify(request,language,assignment_id=None):
    from .views import same_origin
    if not judge_available():
        return JsonResponse({'error': 'Automatic grading is unavailable: required compiler files are missing.'}, status=503)
    try:
        from . import native_admission
        from .native_compiler import has_access
    except ModuleNotFoundError as exc:
        if not (exc.name or '').startswith('workbench.native_'):
            raise
        return JsonResponse({'error': 'Automatic grading is unavailable: required compiler files are missing.'}, status=503)
    if not same_origin(request):return JsonResponse({'error':'Cross-origin request blocked.'},status=403)
    if language not in STANDARDS or not has_access(request,language):return JsonResponse({'error':'Compiler unavailable.'},status=403)
    if len(request.body)>384*1024:return JsonResponse({'error':'Submission too large.'},status=413)
    audit_id=None;attempt=None
    try:
        data=json.loads(request.body);files,entry=project_data(data,language)
        assignment=None
        if assignment_id:
            role,records=scope(request)
            assignment=records.filter(pk=assignment_id,language=language).first()
            if role!='STUDENT' or assignment is None:return JsonResponse({'error':'Assignment unavailable.'},status=403)
            now=timezone.now();item=assignment.item
            if (item.opens_at and now<item.opens_at) or (item.due_at and now>item.due_at):return JsonResponse({'error':'Assignment is outside its submission window.'},status=403)
            tests=test_data(assignment.tests);standard=assignment.standard;comparison=assignment.comparison
        else:
            tests=test_data(data.get('tests'));standard=data.get('standard');comparison=data.get('comparison','exact')
            if not isinstance(standard,str) or standard not in STANDARDS[language] or not isinstance(comparison,str) or comparison not in {'exact','tokens'}:raise ValueError('Choose valid standard/comparison settings.')
        audit_id=native_admission.admit(request.user.pk,language,'grade' if assignment else 'verify')
        if audit_id is None:return JsonResponse({'error':'Maximum 15 server submissions per minute.'},status=429)
        if assignment:
            with transaction.atomic():
                PortalUser.objects.select_for_update().get(pk=request.user.pk)
                if NativeProgrammingAttempt.objects.filter(student=request.user,assignment=assignment).count()>=20:return JsonResponse({'error':'Maximum 20 attempts for this assignment.'},status=429)
                attempt=NativeProgrammingAttempt.objects.create(student=request.user,assignment=assignment,files=files,entry_path=entry)
        result=judge(language,files,entry,tests,standard,comparison)
        native_admission.complete(audit_id,result['status'],result['durationMs'])
        if attempt:
            score=(assignment.item.max_score*Decimal(result['passed'])/result['total']).quantize(Decimal('.01'))
            with transaction.atomic():
                PortalUser.objects.select_for_update().get(pk=request.user.pk)
                attempt.result=result;attempt.score=score;attempt.status='graded';attempt.save(update_fields=['result','score','status'])
                submission,_=ClassworkSubmission.objects.get_or_create(item=assignment.item,student=request.user)
                if int((submission.answers or {}).get('nativeAttemptId',0))<=attempt.pk:
                    submission.status='graded';submission.score=score;submission.submitted_at=timezone.now();submission.is_late=False;submission.response='C/C++ source project submitted through automatic grading.';submission.answers={'nativeAttemptId':attempt.pk};submission.feedback=f"{result['passed']}/{result['total']} cases passed; {comparison} output comparison. Server WebAssembly judge.";submission.save()
            return JsonResponse({'attemptId':attempt.pk,'score':str(score),'maxScore':str(assignment.item.max_score),'result':public_result(result)})
        return JsonResponse({'result':public_result(result,True)})
    except JudgeBusy as error:
        native_admission.complete(audit_id,'busy')
        if attempt:attempt.status='busy';attempt.save(update_fields=['status'])
        return JsonResponse({'error':str(error)},status=429)
    except (ValueError,UnicodeError) as error:
        native_admission.complete(audit_id,'invalid')
        return JsonResponse({'error':str(error)},status=400)
    except (RuntimeError,OSError,DatabaseError) as error:
        native_admission.complete(audit_id,'runner_error')
        if attempt:
            attempt.status='runner_error';attempt.save(update_fields=['status'])
        return JsonResponse({'error':str(error)[:400]},status=503)
