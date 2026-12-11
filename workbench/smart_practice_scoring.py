"""Deterministic, server-only practice marks. Hints/retries never affect marks."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

def case_weight(value=1):
    try:
        if isinstance(value,bool): raise ValueError()
        weight=Decimal(str(value))
        if not weight.is_finite() or not Decimal('0.01')<=weight<=Decimal('1000') or weight!=weight.quantize(Decimal('0.01')): raise ValueError()
    except (ValueError,InvalidOperation,TypeError):
        raise ValueError('Each case weight must be a positive number from 0.01 to 1000, with at most two decimal places.')
    return weight.quantize(Decimal('0.01'))

def weighted_grade(result, tests, max_score):
    cases=result.get('tests')
    if result.get('verified') is not True or not isinstance(cases,list) or len(cases)!=len(tests) or result.get('total')!=len(tests) or not tests:
        raise RuntimeError('The checker did not return a complete verified result. No marks were recorded.')
    total=Decimal('0');earned=Decimal('0');passed=0
    for test,case in zip(tests,cases):
        if not isinstance(case,dict) or type(case.get('passed')) is not bool or not isinstance(case.get('status'),str) or (case['passed'] and case['status']!='success'):
            raise RuntimeError('The checker returned an invalid verdict. No marks were recorded.')
        weight=case_weight(test.get('weight',1));total+=weight
        if case['passed']:earned+=weight;passed+=1
        case.update(name=test['name'],hidden=test['hidden'],weight=str(weight),earned_weight=str(weight if case['passed'] else Decimal('0.00')))
    maximum=Decimal(str(max_score))
    if not maximum.is_finite() or not Decimal('0.01')<=maximum<=Decimal('10000'): raise RuntimeError('Question maximum marks are invalid.')
    percentage=(earned*100/total).quantize(Decimal('0.000001'),rounding=ROUND_HALF_UP)
    score=(earned*maximum/total).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
    result.update(passed=passed,total=len(tests),grading={'score':str(score),'max_score':str(maximum.quantize(Decimal('0.01'))),'percentage':str(percentage),'passed_weight':str(earned),'total_weight':str(total)})
    return score,maximum,percentage
