"""Class-scoped current-revision progress reports for practice teachers."""
import csv
from decimal import Decimal, ROUND_HALF_UP
from collections import defaultdict
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max, Q, F
from django.core.paginator import Paginator
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from .models import Enrollment, SmartPracticeProgress, SmartPracticeAttempt, ClassSection
from .assessment_library import teaching_classes
from .smart_practice import scope, context, LANGUAGE_LABELS

ZERO=Decimal('0.00')
def percent(score,maximum):
    return (score*100/maximum).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP) if maximum else ZERO

def report_data(request):
    role,questions=scope(request)
    if role not in {'TEACHER','ADMIN'}: return None
    classes=ClassSection.objects.filter(is_active=True,course__is_active=True) if role=='ADMIN' else teaching_classes(request.user)
    questions=questions.filter(published=True)
    selected_class=request.GET.get('class','');language=request.GET.get('language','');topic=request.GET.get('topic','');selected_question=request.GET.get('question','')
    if selected_class:
        if not selected_class.isdigit():raise ValueError('Choose a valid class.')
        section=get_object_or_404(classes,pk=int(selected_class));questions=questions.filter(class_section=section)
    if language:
        if language not in LANGUAGE_LABELS:raise ValueError('Choose a valid language.')
        questions=questions.filter(language=language)
    if topic:questions=questions.filter(topic=topic)
    choices=list(questions.order_by('class_section_id','language','position','pk'))
    if selected_question:
        if not selected_question.isdigit():raise ValueError('Choose a valid question.')
        question=get_object_or_404(questions,pk=int(selected_question));questions=questions.filter(pk=question.pk)
    entries=list(questions.order_by('class_section_id','language','position','pk'))
    question_map={q.pk:q for q in entries};by_class=defaultdict(list)
    for q in entries:by_class[q.class_section_id].append(q)
    enrollments=list(Enrollment.objects.filter(active=True,class_section_id__in=by_class,student__is_active=True).select_related('student','class_section').order_by('student__username','class_section_id'))
    memberships=defaultdict(set);users={};class_members=defaultdict(set)
    for enrollment in enrollments:
        memberships[enrollment.student_id].add(enrollment.class_section_id);users[enrollment.student_id]=enrollment.student;class_members[enrollment.class_section_id].add(enrollment.student_id)
    progress={(p.user_id,p.question_id):p for p in SmartPracticeProgress.objects.filter(question__in=entries,user_id__in=users,revision=F('question__revision'))}
    attempts={(row['user_id'],row['question_id']):row for row in SmartPracticeAttempt.objects.filter(question__in=entries,user_id__in=users,revision=F('question__revision')).values('user_id','question_id').annotate(checks=Count('pk'),graded=Count('pk',filter=Q(score__isnull=False,status__in=['passed','failed'])),last=Max('created_at'))}
    rows=[];question_stats={q.pk:{'question':q,'assigned':len(class_members[q.class_section_id]),'completed':0,'graded':0,'checks':0,'sum':ZERO} for q in entries}
    for user_id,user in users.items():
        relevant=[q for class_id in memberships[user_id] for q in by_class[class_id]]
        score=ZERO;maximum=ZERO;completed=0;checks=0;graded=0;hints=0;last=None;has_score=False
        for q in relevant:
            maximum+=q.max_score;p=progress.get((user_id,q.pk));activity=attempts.get((user_id,q.pk),{})
            checks+=activity.get('checks',0);graded+=activity.get('graded',0);question_stats[q.pk]['checks']+=activity.get('checks',0)
            when=activity.get('last')
            if p:
                hints+=p.hints_used
                when=max(filter(None,[when,p.updated_at]))
                if p.passed:completed+=1;question_stats[q.pk]['completed']+=1
                if p.best_score is not None:
                    score+=p.best_score;has_score=True;question_stats[q.pk]['sum']+=p.best_score;question_stats[q.pk]['graded']+=1
            if when and (last is None or when>last):last=when
        rows.append({'user':user,'classes':' · '.join(sorted({str(q.class_section) for q in relevant})),'assigned':len(relevant),'completed':completed,'checks':checks,'graded':graded,'hints':hints,'score':score,'max_score':maximum,'percentage':percent(score,maximum),'has_score':has_score,'last':last})
    stats=[]
    for item in question_stats.values():
        item['average']=(item['sum']/item['assigned']).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP) if item['assigned'] else ZERO;stats.append(item)
    total_score=sum((row['score'] for row in rows),ZERO);total_max=sum((row['max_score'] for row in rows),ZERO)
    return {'role':role,'rows':rows,'question_rows':stats,'classes':classes,'question_choices':choices,'languages':LANGUAGE_LABELS.items(),'selected_class':selected_class,'selected_language':language,'selected_topic':topic,'selected_question':selected_question,'summary':{'students':len(rows),'questions':len(entries),'completed':sum(row['completed'] for row in rows),'checks':sum(row['checks'] for row in rows),'percentage':percent(total_score,total_max)}}

def safe_csv(value):
    value=str(value)
    return "'"+value if value and value[:1] in '=+-@'+chr(9)+chr(13)+chr(10) else value

@never_cache
@login_required(login_url='/portal/')
@require_GET
def progress_report(request):
    try:data=report_data(request)
    except ValueError as error:return HttpResponseBadRequest(str(error))
    if data is None:return HttpResponseForbidden('Teacher or administrator access required.')
    if request.GET.get('download')=='csv':
        response=HttpResponse(content_type='text/csv; charset=utf-8');response['Content-Disposition']='attachment; filename="smart-practice-progress.csv"'
        writer=csv.writer(response);writer.writerow(['Student ID','Name','Classes','Assigned questions','Completed','Checks','Verified graded checks','Hints used (free)','Best marks total','Maximum marks','Percentage','Last activity'])
        for row in data['rows']:
            writer.writerow([safe_csv(row['user'].username),safe_csv(row['user'].get_full_name() or row['user'].username),safe_csv(row['classes']),row['assigned'],row['completed'],row['checks'],row['graded'],row['hints'],str(row['score']) if row['has_score'] else '',str(row['max_score']),str(row['percentage']) if row['has_score'] else '',row['last'].isoformat() if row['last'] else ''])
        return response
    page=Paginator(data.pop('rows'),50).get_page(request.GET.get('page'))
    params=request.GET.copy();params.pop('page',None);params.pop('download',None)
    return render(request,'smart-practice-report.html',context(request,data['role'],report=data,report_page=page,report_query=params.urlencode()))
