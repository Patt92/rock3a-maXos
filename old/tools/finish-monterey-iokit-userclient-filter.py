from pathlib import Path
root=Path('/mnt/build/ravynOS/src/ravynos/Kernel/xnu')
s=root/'iokit/Kernel/IOUserClient.cpp'; e=root/'config/IOKit.exports'
def first(path, old, new):
 t=path.read_text(); n=t.count(old)
 if n < 1: raise SystemExit(f'{path}: anchor missing: {old[:80]!r}')
 path.write_text(t.replace(old,new,1))
first(s,'''\tIOStatisticsClientCall();\n\tret = client->externalMethod( selector, &args );\n''','''\tIOStatisticsClientCall();\n\tret = client->applyFilterForTask(current_task(),\n\t    io_filter_type_external_method, selector);\n\tif (kIOReturnSuccess == ret) {\n\t\tret = client->externalMethod( selector, &args );\n\t}\n''')
first(s,'''\tIOStatisticsClientCall();\n\tret = client->externalMethod( selector, &args );\n''','''\tIOStatisticsClientCall();\n\tret = client->applyFilterForTask(current_task(),\n\t    io_filter_type_external_method, selector);\n\tif (kIOReturnSuccess == ret) {\n\t\tret = client->externalMethod( selector, &args );\n\t}\n''')
first(s,'''\tIOStatisticsClientCall();\n\tret = client->externalMethod( selector, &args );\n''','''\tIOStatisticsClientCall();\n\tret = client->applyFilterForTask(current_task(),\n\t    io_filter_type_external_async_method, selector);\n\tif (kIOReturnSuccess == ret) {\n\t\tret = client->externalMethod( selector, &args );\n\t}\n''')
old='''\t\tIOExternalTrap *trap;\n\t\tIOService *target = NULL;\n\n\t\ttrap = userClient->getTargetAndTrapForIndex(&target, args->index);\n\n\t\tif (trap && target) {\n\t\t\tIOTrap func;\n\n\t\t\tfunc = trap->func;\n\n\t\t\tif (func) {\n\t\t\t\tresult = (target->*func)(args->p1, args->p2, args->p3, args->p4, args->p5, args->p6);\n\t\t\t}\n\t\t}\n'''
new='''\t\tIOExternalTrap *trap = NULL;\n\t\tIOService *target = NULL;\n\n\t\tresult = userClient->applyFilterForTask(current_task(),\n\t\t    io_filter_type_trap, args->index);\n\t\tif (result == kIOReturnSuccess) {\n\t\t\t/* Keep the legacy bad-index result when no trap is installed. */\n\t\t\tresult = kIOReturnBadArgument;\n\t\t\ttrap = userClient->getTargetAndTrapForIndex(&target, args->index);\n\t\t}\n\t\tif (trap && target && trap->func) {\n\t\t\tIOTrap func = trap->func;\n\t\t\tresult = (target->*func)(args->p1, args->p2, args->p3,\n\t\t\t    args->p4, args->p5, args->p6);\n\t\t}\n'''
first(s,old,new)
first(e,'''_IOFreeData\n''','''_IOFreeData\n__ZN12IOUserClient23registerFilterCallbacksEPK19io_filter_callbacksm\n''')
print('Added method, async method and trap enforcement callsites')
