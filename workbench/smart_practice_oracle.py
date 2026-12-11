"""Fresh, broker-owned Oracle schemas for scaffolded SQL/PLSQL practice."""
import json
import math
import re
import time
from collections import Counter
from django.utils import timezone
from .sql_lexer import tokens, split_statements, prepare_statement, bind_names
from .models import ProjectRunnerConfiguration, ProjectExecution
from .project_schemas import file_credentials, remove_schema
from .views import open_oracle_connection, connect_options, connect_info, driver_binds, json_value

LANGUAGES={'SQL','PLSQL'}

def oracle_ready():
    return ProjectRunnerConfiguration.objects.filter(pk=1).exists()

def input_binds(text):
    try: value=json.loads(text or '{}',parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Invalid number')))
    except (ValueError,TypeError): raise ValueError('Oracle test input must be a JSON object of bind values, for example {"n":5}.')
    if not isinstance(value,dict) or len(value)>30: raise ValueError('Use up to 30 named input binds.')
    for name,item in value.items():
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,29}',name) or not isinstance(item,(str,int,float,bool,type(None))) or (isinstance(item,float) and not math.isfinite(item)):
            raise ValueError('Bind names must be simple names and values must be text, numbers, booleans or null.')
    if len({name.upper() for name in value})!=len(value): raise ValueError('Bind names must be unique ignoring case.')
    return value

def expected_rows(text):
    try: value=json.loads(text)
    except (ValueError,TypeError): raise ValueError('SQL expected output must be JSON rows, for example [["Asha",85]].')
    if not isinstance(value,list) or len(value)>200 or any(not isinstance(row,list) or len(row)>100 or any(not isinstance(item,(str,int,float,bool,type(None))) or (isinstance(item,float) and not math.isfinite(item)) for item in row) for row in value):
        raise ValueError('SQL expected output must contain up to 200 rows of simple JSON values.')
    if value and any(len(row)!=len(value[0]) for row in value): raise ValueError('Expected SQL rows must have the same column count.')
    return value

def checked_sql(source,language,setup=False):
    if not isinstance(source,str) or len(source.encode())>32768 or chr(0) in source: raise ValueError('Oracle code must be at most 32 KB without NUL characters.')
    statements=split_statements(source,sqlplus=True,infer_block_end=True)
    if setup and len(statements)>50: raise ValueError('Setup allows at most 50 CREATE TABLE / INSERT statements.')
    if not setup and len(statements)!=1: raise ValueError('Write one SQL query or one anonymous PL/SQL block.')
    for statement in statements:
        parts=[t for t in tokens(statement) if t['kind'] not in {'comment','literal'}]
        words=[t['text'].strip('"').upper() for t in parts if t['kind'] in {'word','identifier'}]
        if not words: continue
        if setup:
            if words[:2]!=['CREATE','TABLE'] and words[0]!='INSERT': raise ValueError('Setup accepts only CREATE TABLE and INSERT statements.')
            if bind_names(statement): raise ValueError('Use literal sample data in setup; test input binds belong to the query or block.')
        elif language=='SQL' and words[0] not in {'SELECT','WITH'}: raise ValueError('SQL practice runs one SELECT/WITH query.')
        elif language=='PLSQL' and words[0] not in {'DECLARE','BEGIN'}: raise ValueError('PL/SQL practice runs one DECLARE/BEGIN anonymous block.')
        banned={'ALTER','DROP','TRUNCATE','GRANT','REVOKE','CONNECT','HOST','SPOOL','EXECUTE','IMMEDIATE','PRAGMA','JAVA','EXTERNAL','AUTHID','COMMIT','ROLLBACK','SAVEPOINT','LOCK','XMLTYPE','XMLQUERY','XMLTABLE','HTTPURITYPE','URITYPE','SYS','SYSTEM','PCHK_BROKER','SYS_CONTEXT','USERENV','DBTIMEZONE','CALL'}
        if not setup: banned.add('CREATE')
        in_from=False
        for index,part in enumerate(parts):
            name=part['text'].strip('"').upper()
            if name in {'FROM','JOIN'}: in_from=True
            if name in {'WHERE','GROUP','ORDER','HAVING','UNION','MINUS','INTERSECT'}: in_from=False
            if in_from and name==',' and index+2<len(parts) and parts[index+2]['text']=='.': raise ValueError('Use only local sample tables, without schema qualification.')
            if name in banned or name.startswith(('UTL_','PCHK_')) or (name.startswith('DBMS_') and name!='DBMS_OUTPUT') or part['text']=='@':
                raise ValueError('Use only the local practice tables, basic SQL/PLSQL and DBMS_OUTPUT; administrative, dynamic and external operations are unavailable.')
            previous=parts[index-1]['text'].strip('"').upper() if index else ''
            if (previous in {'FROM','JOIN','INTO','UPDATE','TABLE','REFERENCES'} or (in_from and previous==',')) and name.startswith(('DBA_','V$','GV$','ALL_','USER_')):
                raise ValueError('Dictionary views are unavailable; use the local sample tables.')
            if name=='DBMS_OUTPUT':
                member=parts[index+2]['text'].upper() if index+2<len(parts) and parts[index+1]['text']=='.' else ''
                if member not in {'PUT','PUT_LINE','NEW_LINE'}: raise ValueError('Only DBMS_OUTPUT.PUT, PUT_LINE and NEW_LINE are available in practice code.')
            if name in {'FROM','JOIN','INTO','UPDATE','TABLE','REFERENCES'} and index+2<len(parts) and parts[index+2]['text']=='.':
                raise ValueError('Schema-qualified tables are unavailable; use the local sample table names.')
        # No arbitrary packaged procedure/function calls. Table aliases remain usable.
        for index,part in enumerate(parts[:-2]):
            if parts[index+1]['text']=='.' and index+3<len(parts) and parts[index+3]['text']=='(' and part['text'].upper()!='DBMS_OUTPUT':
                raise ValueError('Package calls are unavailable except DBMS_OUTPUT.')
    return [prepare_statement(statement) for statement in statements]

def rows_match(actual,expected,comparison):
    canonical=lambda row:json.dumps([int(value) if isinstance(value,float) and value.is_integer() else value for value in row],ensure_ascii=False,separators=(',',':'),sort_keys=True)
    if comparison=='exact': return list(map(canonical,actual))==list(map(canonical,expected))
    return Counter(map(canonical,actual))==Counter(map(canonical,expected))

def set_deadline(connection,deadline):
    remaining=deadline-time.monotonic()
    if remaining<=0: raise TimeoutError('Oracle practice execution deadline reached.')
    connection.call_timeout=max(1,min(10000,int(remaining*1000)))

def _execute_case(connection,statement,language,binds,deadline=None):
    with connection.cursor() as cursor:
        cursor.arraysize=100
        if language=='PLSQL': cursor.callproc('DBMS_OUTPUT.ENABLE',[65536])
        if deadline: set_deadline(connection,deadline)
        cursor.execute(statement,driver_binds(statement,binds))
        if language=='SQL':
            if not cursor.description: raise ValueError('The SQL practice statement must return rows.')
            if deadline: set_deadline(connection,deadline)
            raw=cursor.fetchmany(201)
            if len(raw)>200 or len(cursor.description)>100: raise ValueError('Result limit exceeded (200 rows / 100 columns).')
            rows=[[json_value(value) for value in row] for row in raw]
            output=json.dumps(rows,ensure_ascii=False,separators=(',',':'))
            if len(output.encode())>65536: raise ValueError('Output limit exceeded (64 KB).')
            return output,rows
        lines=[];size=0
        line=cursor.var(str,size=32767);status=cursor.var(int)
        for _ in range(1000):
            if deadline: set_deadline(connection,deadline)
            cursor.callproc('DBMS_OUTPUT.GET_LINE',[line,status])
            if status.getvalue()!=0: break
            value=line.getvalue() or '';size+=len(value.encode())+1
            if size>65536: raise ValueError('Output limit exceeded (64 KB).')
            lines.append(value)
        else: raise ValueError('Output limit exceeded (1,000 lines).')
        return chr(10).join(lines)+(chr(10) if lines else ''),None

def check_oracle(question,source,tests,owner):
    from .smart_practice_judge import _slot,CheckerBusy
    setup=checked_sql(question.setup_sql,question.language,setup=True)
    statement=checked_sql(source,question.language)[0]
    prepared=[(test,input_binds(test['input']),expected_rows(test['expected']) if question.language=='SQL' else None) for test in tests]
    config=ProjectRunnerConfiguration.objects.select_related('sandbox_connection').filter(pk=1).first()
    if not config: raise RuntimeError('Configure the Oracle project sandbox before checking SQL/PLSQL practice.')
    if not _slot.acquire(blocking=False): raise CheckerBusy('Another practice check is running. Try again shortly.')
    results=[];started=time.monotonic()
    try:
        for test,binds,expected in prepared:
            if time.monotonic()-started>60: raise RuntimeError('Oracle practice check exceeded its time limit.')
            run=ProjectExecution.objects.create(owner=owner,name='Smart Practice · '+question.language,activity_kind='practice',activity_id=question.pk,sandbox_connection=config.sandbox_connection,source_text=question.setup_sql+chr(10)+source,statements=setup+[statement],status='running')
            connection=None
            try:
                username,password,dsn=file_credentials(run)
                connection=open_oracle_connection(connect_options({'user':username,'password':password,'connectString':dsn}));connection.call_timeout=10000
                connect_info(connection,dsn,username)
                with connection.cursor() as cursor:
                    cursor.execute("ALTER SESSION SET NLS_NUMERIC_CHARACTERS='.,'")
                    for part in setup:
                        set_deadline(connection,started+60)
                        cursor.execute(part)
                try:
                    actual,rows=_execute_case(connection,statement,question.language,binds,deadline=started+60)
                    passed=rows_match(rows,expected,question.comparison) if question.language=='SQL' else ((actual.split()==test['expected'].split()) if question.comparison=='tokens' else actual==test['expected'].replace(chr(13)+chr(10),chr(10)))
                    result={'name':test['name'],'hidden':test['hidden'],'input':test['input'],'expected':test['expected'],'actual':actual,'error':'','status':'success','passed':passed}
                except Exception as error:
                    result={'name':test['name'],'hidden':test['hidden'],'input':test['input'],'expected':test['expected'],'actual':'','error':str(error)[:4000],'status':'runtime_error','passed':False}
                results.append(result)
            except Exception as error:
                raise RuntimeError('Oracle setup/provisioning failed. '+str(error)[:500]) from error
            finally:
                try:
                    if connection: connection.close()
                finally:
                    removed=remove_schema(run)
                    ProjectExecution.objects.filter(pk=run.pk).update(status='completed' if removed is not False else 'cancelled',slot_reserved=False,schema_expires_at=timezone.now())
                    if removed is False: raise RuntimeError('Temporary practice schema cleanup is pending. Retry after the sandbox is available.')
        return {'passed':sum(result['passed'] for result in results),'total':len(results),'tests':results,'verified':True}
    finally: _slot.release()
