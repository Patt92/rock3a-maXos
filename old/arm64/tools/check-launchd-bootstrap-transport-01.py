#!/usr/bin/env python3
"""Exercise only extracted production UART batching and result-parser code."""
from pathlib import Path
from types import SimpleNamespace
import ast,hashlib,json,re,select,time

r=Path(__file__).resolve().parents[2]/'arm64'
source=r/'tools/run-launchd-bootstrap-regression-01.py'
before=r/'build/bootstrap-transport-source-before-01.py'
source_text=source.read_text()
tree=ast.parse(source_text)
def assigned(node,name):
    return isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in node.targets)
names={'PROMPT','GROUP_LINE_BYTES','WRITE_CHUNK_BYTES','WRITE_PAUSE_SECONDS'}
functions={'bootstrap_operations','group_commands','group_completion','PromptCommandBatch','paced_write'}
nodes=[n for n in tree.body if (isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in functions) or
       (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in names for t in n.targets))]
env={'re':re,'select':select,'time':time}
exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),'exec'),env)
start=next(i for i,n in enumerate(tree.body) if assigned(n,'keys'))
end=next(i for i,n in enumerate(tree.body) if i>=start and assigned(n,'passed'))
parser=ast.Module(body=tree.body[start:end+1],type_ignores=[])
assert not any(isinstance(n,ast.Subscript) and isinstance(n.slice,ast.Tuple) for n in ast.walk(parser))
parser_code=compile(parser,str(source),'exec')
def parser_span(s):
    return s[s.index("keys=['PRINT-JOB-STATUS'"):s.index("\ndata={",s.index("keys=['PRINT-JOB-STATUS'"))]
assert parser_span(source_text)==parser_span(before.read_text())
def parse(serial,mutation=False):
    namespace={'re':re,'text':serial.replace('\r',''),'args':SimpleNamespace(mutation_probe=mutation),'initial_shell':True,'complete':True}
    exec(parser_code,namespace)
    return {'passed':namespace['passed'],'checks':namespace['checks'],'results':namespace['results']}
rows=[]
def okay(name,condition):
    assert condition,name
    rows.append({'name':name,'result':'PASS'})
def raises(name,expected,call):
    try:
        call()
    except expected:
        okay(name,True)
    else:
        raise AssertionError(name)
group_commands=env['group_commands'];operations=env['bootstrap_operations']
Batch=env['PromptCommandBatch'];completion=env['group_completion'];paced=env['paced_write'];prompt=env['PROMPT']
plans={}
original_tree=ast.parse(before.read_text())
original_command=next(n.value for n in ast.walk(original_tree) if isinstance(n,ast.Constant) and isinstance(n.value,str) and n.value.startswith('/bin/launchctl print system/org.ravyn.arm64-probe;'))
for mutation in (False,True):
    plan=group_commands(operations(mutation));plans[str(mutation)]=plan
    okay('all guest lines <=320 bytes, mutation='+str(mutation),all(len(g['command'].encode())<=320 for g in plan))
    okay('one canonical line per group, mutation='+str(mutation),all(g['command'].endswith('\n') and g['command'].count('\n')==1 and '\r' not in g['command'] for g in plan))
    okay('unique ordered sentinels, mutation='+str(mutation),[g['marker'] for g in plan]==[f'RAVYN-BOOTSTRAP-GROUP-{i+1:02d}-DONE' for i in range(len(plan))])
    flattened='; '.join(g['command'][:-len('; echo '+g['marker']+'\n')] for g in plan)
    okay('operation order and atomic status pairs, mutation='+str(mutation),flattened=='; '.join(operations(mutation)) and all(any(operation in g['command'] for g in plan) for operation in operations(mutation)))
    if not mutation:
        okay('same exact original command order',flattened==original_command.strip())
raises('reject empty plan',ValueError,lambda:group_commands([]))
raises('reject oversized atomic command',ValueError,lambda:group_commands(['x'*320]))
raises('reject multiline atomic command',ValueError,lambda:group_commands(['echo one\necho two']))
edge=group_commands(['echo edge'])[0]['command']
okay('accept exact byte budget',len(group_commands(['echo edge'],len(edge.encode()))[0]['command'].encode())==len(edge.encode()))
raises('reject one byte beyond budget',ValueError,lambda:group_commands(['echo edge'],len(edge.encode())-1))

groups=plans['True'];first=groups[0]['marker']
raises('reject empty state machine',ValueError,lambda:Batch([]))
batch=Batch(groups)
raises('reject advance before start',RuntimeError,lambda:batch.advance(prompt))
stale='\n'+first+'\n'+prompt
okay('start emits first group only',batch.start(stale)==groups[0]['command'])
raises('reject duplicate start',RuntimeError,lambda:batch.start(stale))
okay('ignore stale sentinel and prompt',batch.advance(stale) is None and not batch.completed)
wire=stale+'\n'+groups[0]['command'].rstrip()+'\n'+prompt
okay('command echo does not satisfy sentinel',batch.advance(wire) is None and not batch.completed)
wire+='\n'+first+'-EXTRA\n'+prompt
okay('sentinel prefix does not satisfy completion',batch.advance(wire) is None and not batch.completed)
wire+='\nRAVYN-BOOTSTRAP-GROUP-99-DONE\n'+prompt
okay('wrong group sentinel does not advance',batch.advance(wire) is None and not batch.completed)
wire+='\n'+first[:12]
okay('partial sentinel does not advance',batch.advance(wire) is None and not batch.completed)
wire+=first[12:]+'\n'
okay('sentinel without returned prompt does not advance',batch.advance(wire) is None and not batch.completed)
wire+=prompt[:7]
okay('partial prompt does not advance',batch.advance(wire) is None and not batch.completed)
wire+=prompt[7:]
okay('exact sentinel plus full new prompt advances once',batch.advance(wire)==groups[1]['command'] and len(batch.completed)==1)
okay('repeated snapshot does not resend',batch.advance(wire) is None and len(batch.completed)==1)
batch=Batch(groups);wire=prompt;batch.start(wire)
wire+='\n'+first+'\n'+prompt+'\n'+groups[1]['marker']+'\n'+prompt
okay('one snapshot completes only pending group',batch.advance(wire)==groups[1]['command'] and len(batch.completed)==1)
okay('future stale marker is ignored after next submission',batch.advance(wire) is None and len(batch.completed)==1)

batch=Batch(groups);wire=prompt;emitted=[batch.start(wire)]
for i,group in enumerate(groups):
    block='\n'+group['marker']+'\n'+prompt
    outputs=[]
    for char in block:
        wire+=char
        command=batch.advance(wire)
        if command is not None:
            outputs.append(command);emitted.append(command)
    okay('fragmented group '+str(i+1)+' completes exactly once',len(batch.completed)==i+1 and outputs==([groups[i+1]['command']] if i+1<len(groups) else []))
okay('all sentinels required for done',batch.done and [g['marker'] for g in batch.completed]==[g['marker'] for g in groups])
okay('one ordered send for every group',emitted==[g['command'] for g in groups])
okay('no sends after done',batch.advance(wire) is None)
batch=Batch(groups);batch.start(prompt);wire=prompt
for i,group in enumerate(groups):
    wire+='\n'+group['marker']+'\n'
    if i==len(groups)-1:
        okay('last sentinel without prompt remains incomplete',batch.advance(wire) is None and not batch.done)
    wire+=prompt
    batch.advance(wire)
okay('last prompt completes batch',batch.done)
normalized=('\r\n'+first+'\r\n'+prompt).replace('\r','')
okay('normalized CRLF sentinel is accepted',completion(normalized,first,0)==len(normalized))

class Socket:
    def __init__(self,partial=999,block=False,closed=False):
        self.partial=partial;self.block=block;self.closed=closed;self.requests=[];self.delivered=bytearray()
    def send(self,data):
        self.requests.append(bytes(data))
        if self.closed:return 0
        if self.block:self.block=False;raise BlockingIOError()
        count=min(len(data),self.partial);self.delivered.extend(data[:count]);return count
sock=Socket(partial=7,block=True);pauses=[];writable=[]
def ready():writable.append(True);return True
count=paced(sock,groups[0]['command'],sleep=pauses.append,writable=ready)
okay('paced partial writes preserve every byte',bytes(sock.delivered)==groups[0]['command'].encode() and count==len(sock.delivered))
okay('write bursts <=48 bytes',all(len(chunk)<=48 for chunk in sock.requests))
okay('EAGAIN retries on writable readiness',len(writable)==1)
okay('inter-burst pacing is 10ms',pauses and all(delay==.01 for delay in pauses))
raises('closed socket fails transport',ConnectionError,lambda:paced(Socket(closed=True),'echo x\n',sleep=lambda _:None))
raises('socket readiness timeout fails transport',TimeoutError,lambda:paced(Socket(block=True),'echo x\n',sleep=lambda _:None,writable=lambda:False))
for payload in ('echo x','echo x\necho y\n','echo x\r\n'):
    raises('reject invalid paced payload '+repr(payload),ValueError,lambda payload=payload:paced(Socket(),payload,sleep=lambda _:None))

prior=json.loads((r/'logs/arm-launchd-bootstrap-parser-check-01.json').read_text())
positive=prior['synthetic_positive_input'];parser_rows=[]
def parser_case(name,serial,expected,mutation=True,failed_key=None):
    parsed=parse(serial,mutation)
    assert parsed['passed']==expected,(name,parsed)
    if failed_key:assert parsed['checks'][failed_key] is False,(name,parsed)
    parser_rows.append({'name':name,'expected_passed':expected,'passed':parsed['passed'],'failed_checks':[k for k,v in parsed['checks'].items() if not v]})
parser_case('positive with mutations and launchctl denial5',positive,True)
parser_case('positive with launchctl denial1',positive.replace('RAVYN-BOOTSTRAP-NONROOT-LAUNCHCTL-STATUS=5','RAVYN-BOOTSTRAP-NONROOT-LAUNCHCTL-STATUS=1'),True)
without_mutation='\n'.join(line for line in positive.splitlines() if not line.startswith('RAVYN-MUTATION-'))+'\n'
parser_case('positive with mutation option off and no mutation records',without_mutation,True,mutation=False)
for value in (0,113):
    parser_case('reject nonroot launchctl status'+str(value),positive.replace('RAVYN-BOOTSTRAP-NONROOT-LAUNCHCTL-STATUS=5','RAVYN-BOOTSTRAP-NONROOT-LAUNCHCTL-STATUS='+str(value)),False,failed_key='guest_bootstrap_negatives')
parser_case('reject UID501 service registration',positive.replace('RAVYN-PRINT-DENIED-AFTER-STATUS=113','RAVYN-PRINT-DENIED-AFTER-STATUS=0'),False,failed_key='PRINT-DENIED-AFTER-STATUS')
parser_case('reject root bootstrap EIO',positive.replace('RAVYN-BOOTSTRAP-STATUS=0','RAVYN-BOOTSTRAP-STATUS=5'),False,failed_key='BOOTSTRAP-STATUS')
parser_case('reject wrong child parent',positive.replace('45 1 0 /bin/sleep','45 99 0 /bin/sleep'),False,failed_key='reloaded_root_service_process')
parser_case('reject wrong child UID',positive.replace('45 1 0 /bin/sleep','45 1 501 /bin/sleep'),False,failed_key='reloaded_root_service_process')
parser_case('reject child remaining after kill',positive.replace('RAVYN-KILL-BOOTSTRAP-STATUS=0\n','RAVYN-KILL-BOOTSTRAP-STATUS=0\n 45 1 0 /bin/sleep\n'),False,failed_key='reloaded_service_removed_after_kill')
parser_case('reject missing-file bootstrap success',positive.replace('RAVYN-NOFILE-BOOTSTRAP-STATUS=5','RAVYN-NOFILE-BOOTSTRAP-STATUS=0'),False,failed_key='missing_file_still_fails')
parser_case('reject mutation failure',positive.replace('RAVYN-MUTATION-FAILURES=0','RAVYN-MUTATION-FAILURES=1'),False,failed_key='mutation_probe_passed')
parser_case('reject mutation exit failure',positive.replace('RAVYN-MUTATION-PROBE-STATUS=0','RAVYN-MUTATION-PROBE-STATUS=1'),False,failed_key='mutation_probe_passed')
parser_case('reject zero mutation count',positive.replace('RAVYN-MUTATION-CHECKS=18','RAVYN-MUTATION-CHECKS=0'),False,failed_key='mutation_probe_passed')
parser_case('reject missing mutation count',positive.replace('RAVYN-MUTATION-CHECKS=18\n',''),False,failed_key='mutation_probe_passed')
parser_case('reject duplicate mutation count',positive.replace('RAVYN-MUTATION-CHECKS=18\n','RAVYN-MUTATION-CHECKS=18\nRAVYN-MUTATION-CHECKS=18\n'),False,failed_key='mutation_probe_passed')
parser_case('reject denied-query success',positive.replace('RAVYN-BOOTSTRAP-NONROOT-DENIED=1','RAVYN-BOOTSTRAP-NONROOT-DENIED=0'),False,failed_key='guest_bootstrap_negatives')
actual_path=r/'logs/arm-launchd-bootstrap-current-02.json';actual=json.loads(actual_path.read_text());parsed=parse(actual['serial'])
assert not parsed['passed'] and not parsed['checks']['BOOTSTRAP-STATUS']
assert parsed['results']['BOOTSTRAP-STATUS']==[5] and parsed['results']['PRINT-BOOTOUT-STATUS']==[113]
assert parsed['checks']['guest_permission_negatives'] and parsed['checks']['port9_in_system_domain']
parser_rows.append({'name':'captured accepted-kernel EIO report is rejected','expected_passed':False,'passed':parsed['passed']})
assert [row['name'] for row in parser_rows]==[row['name'] for row in prior['cases']]
okay('all18 prior parser edges rerun',len(parser_rows)==18)
all_group_records=''.join('\n'+group['marker']+'\n'+prompt for group in groups)
parsed_plain=parse(positive,True);parsed_grouped=parse(positive+all_group_records,True)
okay('all batch sentinels preserve existing status extraction',parsed_grouped==parsed_plain and parsed_grouped['passed'])

failed_path=r/'logs/arm-sandbox-security-cold-01.json';review_path=r/'logs/arm-sandbox-security-cold-01-harness-review.json'
failed_bytes=failed_path.read_bytes();review_bytes=review_path.read_bytes()
failed=json.loads(failed_bytes);failed_parsed=parse(failed['serial'],True)
okay('failed long-line run remains incomplete',failed['stage']==3 and not failed_parsed['passed'] and failed['serial'].count('\x07')>0)
manifest={'failed_report':str(failed_path),'failed_report_sha256':hashlib.sha256(failed_bytes).hexdigest(),'failed_report_stage':failed['stage'],'failed_serial_BEL_count':failed['serial'].count('\x07'),'review':str(review_path),'review_sha256':hashlib.sha256(review_bytes).hexdigest(),'classification':'UART command truncation/input overflow in test harness; guest policy not exercised by the incomplete stage3 command'}
assert failed_path.read_bytes()==failed_bytes and review_path.read_bytes()==review_bytes
report={'status':'PASS synthetic UART batching/state/pacing and prior parser checks; no guest execution','transport_checks':rows,'transport_check_count':len(rows),'prior_parser_cases':parser_rows,'prior_parser_case_count':len(parser_rows),'plans':plans,'max_line_bytes':max(len(g['command'].encode()) for plan in plans.values() for g in plan),'result_parser_unchanged':True,'result_parser_sha256':hashlib.sha256(parser_span(source_text).encode()).hexdigest(),'runner':str(source),'runner_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'preserved_failed_run':manifest,'limitations':['Synthetic transport tests do not establish native UART runtime acceptance.','No QEMU or kernel build was started.']}
out=r/'logs/arm-launchd-bootstrap-transport-check-01.json'
assert not out.exists()
out.write_text(json.dumps(report,indent=2)+'\n')
print(report['status'])
print('transport_checks='+str(len(rows))+' prior_parser_cases='+str(len(parser_rows))+' max_line_bytes='+str(report['max_line_bytes']))
print(out)
