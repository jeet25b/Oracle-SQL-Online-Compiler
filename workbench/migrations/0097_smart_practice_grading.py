from decimal import Decimal, ROUND_HALF_UP
from django.db import migrations, models
import django.db.models.deletion
import django.core.validators

def backfill(apps,schema_editor):
    Attempt=apps.get_model('workbench','SmartPracticeAttempt')
    Progress=apps.get_model('workbench','SmartPracticeProgress')
    best={}
    for attempt in Attempt.objects.filter(status__in=['passed','failed']).order_by('pk').iterator(chunk_size=200):
        result=attempt.result or {};cases=result.get('tests')
        if result.get('verified') is not True or not isinstance(cases,list) or not cases or result.get('total')!=len(cases):continue
        if any(not isinstance(case,dict) or type(case.get('passed')) is not bool or (case['passed'] and case.get('status')!='success') for case in cases):continue
        passed=sum(case['passed'] for case in cases)
        percentage=(Decimal(passed)*100/len(cases)).quantize(Decimal('0.000001'),rounding=ROUND_HALF_UP)
        score=percentage.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        maximum=Decimal('100.00')
        result['grading']={'score':str(score),'max_score':str(maximum),'percentage':str(percentage),'passed_weight':str(Decimal(passed).quantize(Decimal('0.01'))),'total_weight':str(Decimal(len(cases)).quantize(Decimal('0.01')))}
        Attempt.objects.filter(pk=attempt.pk).update(score=score,max_score=maximum,percentage=percentage,result=result)
        key=(attempt.question_id,attempt.user_id,attempt.revision)
        if key not in best or percentage>best[key][0]:best[key]=(percentage,score,attempt.pk)
    for (question,user,revision),(percentage,score,attempt) in best.items():
        Progress.objects.filter(question_id=question,user_id=user,revision=revision).update(best_percentage=percentage,best_score=score,best_attempt_id=attempt)

class Migration(migrations.Migration):
    dependencies=[('workbench','0096_smart_practice_oracle')]
    operations=[
        migrations.AddField(model_name='smartpracticequestion',name='max_score',field=models.DecimalField(max_digits=8,decimal_places=2,default=Decimal('100.00'),db_default=Decimal('100.00'),validators=[django.core.validators.MinValueValidator(Decimal('0.01')),django.core.validators.MaxValueValidator(Decimal('10000'))])),
        migrations.AddField(model_name='smartpracticeattempt',name='score',field=models.DecimalField(max_digits=8,decimal_places=2,null=True,blank=True)),
        migrations.AddField(model_name='smartpracticeattempt',name='max_score',field=models.DecimalField(max_digits=8,decimal_places=2,null=True,blank=True)),
        migrations.AddField(model_name='smartpracticeattempt',name='percentage',field=models.DecimalField(max_digits=9,decimal_places=6,null=True,blank=True)),
        migrations.AddField(model_name='smartpracticeprogress',name='best_score',field=models.DecimalField(max_digits=8,decimal_places=2,null=True,blank=True)),
        migrations.AddField(model_name='smartpracticeprogress',name='best_percentage',field=models.DecimalField(max_digits=9,decimal_places=6,null=True,blank=True)),
        migrations.AddField(model_name='smartpracticeprogress',name='best_attempt',field=models.ForeignKey(to='workbench.smartpracticeattempt',null=True,blank=True,on_delete=django.db.models.deletion.SET_NULL,related_name='best_for_progress')),
        migrations.RunPython(backfill,migrations.RunPython.noop),
    ]
