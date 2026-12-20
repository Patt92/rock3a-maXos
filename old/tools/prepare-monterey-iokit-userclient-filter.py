from pathlib import Path
root = Path('/mnt/build/ravynOS/src/ravynos/Kernel/xnu')
header = root / 'iokit/IOKit/IOUserClient.h'
source = root / 'iokit/Kernel/IOUserClient.cpp'
exports = root / 'config/IOKit.exports'

def replace_once(path, old, new):
    text = path.read_text()
    n = text.count(old)
    if n != 1:
        raise SystemExit(f'{path}: expected one anchor, found {n}: {old[:100]!r}')
    path.write_text(text.replace(old, new, 1))

replace_once(header,
'''\tkIOUCForegroundOnly = 0x00000010,\n};\n''',
'''\tkIOUCForegroundOnly = 0x00000010,\n};\n\n#ifdef XNU_KERNEL_PRIVATE\nclass IOUserClient;\ntypedef uintptr_t io_filter_policy_t;\nenum io_filter_type_t {\n\tio_filter_type_external_method       = 1,\n\tio_filter_type_external_async_method = 2,\n\tio_filter_type_trap                  = 3,\n};\ntypedef IOReturn (*io_filter_resolver_t)(task_t task, IOUserClient *client,\n\tuint32_t type, io_filter_policy_t *filterp);\ntypedef IOReturn (*io_filter_applier_t)(IOUserClient *client,\n\tio_filter_policy_t filter, io_filter_type_t type, uint32_t selector);\ntypedef void (*io_filter_release_t)(io_filter_policy_t filter);\nstruct io_filter_callbacks {\n\tio_filter_resolver_t io_filter_resolver;\n\tio_filter_applier_t io_filter_applier;\n\tio_filter_release_t io_filter_release;\n};\nstruct IOUCFilterPolicy;\n#endif /* XNU_KERNEL_PRIVATE */\n''')

replace_once(header,
'''#else\n\tvoid *iokitstatsReserved;\n#endif\n\t};\n''',
'''#else\n\t\tvoid *iokitstatsReserved;\n#endif\n\t\tIOLock *filterLock;\n\t\tIOUCFilterPolicy *filterPolicies;\n\t};\n''')

replace_once(header,
'''\tIOReturn registerOwner(task_t task);\n\tvoid     noMoreSenders(void);\n''',
'''\tIOReturn registerOwner(task_t task);\n\tvoid     noMoreSenders(void);\n\tstatic IOReturn registerFilterCallbacks(const struct io_filter_callbacks *callbacks,\n\t    size_t size);\n\tio_filter_policy_t filterForTask(task_t task);\n\tIOReturn resolveFilterForTask(task_t task, uint32_t type);\n\tIOReturn applyFilterForTask(task_t task, io_filter_type_t type,\n\t    uint32_t selector);\n''')

replace_once(source,
'''IOLock       * gIOUserClientOwnersLock;\n\nvoid\nIOUserClient::initialize( void )\n{\n\tgIOObjectPortLock       = IOLockAlloc();\n\tgIOUserClientOwnersLock = IOLockAlloc();\n\tgIOUserServerLock       = IOLockAlloc();\n\tassert(gIOObjectPortLock && gIOUserClientOwnersLock);\n}\n''',
'''IOLock       * gIOUserClientOwnersLock;\nstatic IOLock *gIOUCFilterCallbacksLock;\nstatic struct io_filter_callbacks gIOUCFilterCallbacksStorage;\nstatic const struct io_filter_callbacks * volatile gIOUCFilterCallbacks;\nstatic_assert(sizeof(struct io_filter_callbacks) == 3 * sizeof(void *),\n    "IOUserClient filter callback ABI");\n\nvoid\nIOUserClient::initialize( void )\n{\n\tgIOObjectPortLock       = IOLockAlloc();\n\tgIOUserClientOwnersLock = IOLockAlloc();\n\tgIOUserServerLock       = IOLockAlloc();\n\tgIOUCFilterCallbacksLock = IOLockAlloc();\n\tassert(gIOObjectPortLock && gIOUserClientOwnersLock &&\n\t    gIOUCFilterCallbacksLock);\n}\n\nIOReturn\nIOUserClient::registerFilterCallbacks(\n    const struct io_filter_callbacks *callbacks, size_t size)\n{\n\tif (!callbacks || size < sizeof(*callbacks)) {\n\t\treturn kIOReturnBadArgument;\n\t}\n\tif (!gIOUCFilterCallbacksLock) {\n\t\treturn kIOReturnNotReady;\n\t}\n\n\tIOLockLock(gIOUCFilterCallbacksLock);\n\tif (gIOUCFilterCallbacks) {\n\t\tIOLockUnlock(gIOUCFilterCallbacksLock);\n\t\treturn kIOReturnBusy;\n\t}\n\n\t/* Copy the descriptor so the caller may use temporary descriptor storage. */\n\tgIOUCFilterCallbacksStorage.io_filter_resolver = callbacks->io_filter_resolver;\n\tgIOUCFilterCallbacksStorage.io_filter_applier = callbacks->io_filter_applier;\n\tgIOUCFilterCallbacksStorage.io_filter_release = callbacks->io_filter_release;\n\tif (!OSCompareAndSwapPtr(NULL, &gIOUCFilterCallbacksStorage,\n\t    (void * volatile *)&gIOUCFilterCallbacks)) {\n\t\tIOLockUnlock(gIOUCFilterCallbacksLock);\n\t\treturn kIOReturnBusy;\n\t}\n\tIOLockUnlock(gIOUCFilterCallbacksLock);\n\treturn kIOReturnSuccess;\n}\n''')

replace_once(source,
'''\tif (!reserved) {\n\t\treserved = IONew(ExpansionData, 1);\n\t\tif (!reserved) {\n\t\t\treturn false;\n\t\t}\n\t}\n\tsetTerminateDefer(NULL, true);\n''',
'''\tif (!reserved) {\n\t\treserved = IONewZero(ExpansionData, 1);\n\t\tif (!reserved) {\n\t\t\treturn false;\n\t\t}\n\t}\n\tif (!reserved->filterLock) {\n\t\treserved->filterLock = IOLockAlloc();\n\t\tif (!reserved->filterLock) {\n\t\t\tIODelete(reserved, ExpansionData, 1);\n\t\t\treserved = NULL;\n\t\t\treturn false;\n\t\t}\n\t}\n\tsetTerminateDefer(NULL, true);\n''')

replace_once(source,
'''\treturn KERN_SUCCESS;\n}\n\nvoid\nIOUserClient::free()\n''',
'''\treturn KERN_SUCCESS;\n}\n\nstruct IOUCFilterPolicy {\n\ttask_t task;\n\tio_filter_policy_t filterPolicy;\n\tIOUCFilterPolicy *next;\n};\n\nio_filter_policy_t\nIOUserClient::filterForTask(task_t task)\n{\n\tIOUCFilterPolicy *elem;\t\n\tio_filter_policy_t policy = 0;\n\tif (!task || !reserved || !reserved->filterLock) {\n\t\treturn 0;\n\t}\n\n\tIOLockLock(reserved->filterLock);\n\tfor (elem = reserved->filterPolicies; elem; elem = elem->next) {\n\t\tif (elem->task == task) {\n\t\t\tpolicy = elem->filterPolicy;\n\t\t\tbreak;\n\t\t}\n\t}\n\tIOLockUnlock(reserved->filterLock);\n\treturn policy;\n}\n\nIOReturn\nIOUserClient::resolveFilterForTask(task_t task, uint32_t type)\n{\n\tconst struct io_filter_callbacks *callbacks = gIOUCFilterCallbacks;\n\tIOUCFilterPolicy *elem;\n\tio_filter_policy_t policy = 0;\n\tIOReturn ret;\n\n\tif (!task || !reserved || !reserved->filterLock) {\n\t\treturn kIOReturnNotReady;\n\t}\n\tif (!callbacks || !callbacks->io_filter_resolver || filterForTask(task)) {\n\t\treturn kIOReturnSuccess;\n\t}\n\n\tret = callbacks->io_filter_resolver(task, this, type, &policy);\n\tif (ret == kIOReturnUnsupported) {\n\t\treturn kIOReturnSuccess;\n\t}\n\tif (ret != kIOReturnSuccess || !policy) {\n\t\treturn ret;\n\t}\n\n\telem = (IOUCFilterPolicy *)IOMalloc(sizeof(*elem));\n\tif (!elem) {\n\t\tif (callbacks->io_filter_release) {\n\t\t\tcallbacks->io_filter_release(policy);\n\t\t}\n\t\treturn kIOReturnNoMemory;\n\t}\n\telem->task = task;\n\telem->filterPolicy = policy;\n\ttask_reference(task);\n\n\tIOLockLock(reserved->filterLock);\n\tfor (IOUCFilterPolicy *existing = reserved->filterPolicies; existing;\n\t    existing = existing->next) {\n\t\tif (existing->task == task) {\n\t\t\tIOLockUnlock(reserved->filterLock);\n\t\t\ttask_deallocate(task);\n\t\t\tIOFree(elem, sizeof(*elem));\n\t\t\tif (callbacks->io_filter_release) {\n\t\t\t\tcallbacks->io_filter_release(policy);\n\t\t\t}\n\t\t\treturn kIOReturnSuccess;\n\t\t}\n\t}\n\telem->next = reserved->filterPolicies;\n\treserved->filterPolicies = elem;\n\tIOLockUnlock(reserved->filterLock);\n\treturn kIOReturnSuccess;\n}\n\nIOReturn\nIOUserClient::applyFilterForTask(task_t task, io_filter_type_t type,\n    uint32_t selector)\n{\n\tconst struct io_filter_callbacks *callbacks = gIOUCFilterCallbacks;\n\tio_filter_policy_t policy = filterForTask(task);\n\tif (policy && callbacks && callbacks->io_filter_applier) {\n\t\treturn callbacks->io_filter_applier(this, policy, type, selector);\n\t}\n\treturn kIOReturnSuccess;\n}\n\nvoid\nIOUserClient::free()\n''')

replace_once(source,
'''\tif (lock) {\n\t\tIOLockFree(lock);\n\t}\n\n\tIOStatisticsUnregisterCounter();\n''',
'''\tif (lock) {\n\t\tIOLockFree(lock);\n\t}\n\n\tif (reserved) {\n\t\tIOUCFilterPolicy *elem;\n\t\tIOLockLock(reserved->filterLock);\n\t\telem = reserved->filterPolicies;\n\t\treserved->filterPolicies = NULL;\n\t\tIOLockUnlock(reserved->filterLock);\n\t\twhile (elem) {\n\t\t\tIOUCFilterPolicy *next = elem->next;\n\t\t\tconst struct io_filter_callbacks *callbacks = gIOUCFilterCallbacks;\n\t\t\tif (callbacks && callbacks->io_filter_release) {\n\t\t\t\tcallbacks->io_filter_release(elem->filterPolicy);\n\t\t\t}\n\t\t\ttask_deallocate(elem->task);\n\t\t\tIOFree(elem, sizeof(*elem));\n\t\t\telem = next;\n\t\t}\n\t\tif (reserved->filterLock) {\n\t\t\tIOLockFree(reserved->filterLock);\n\t\t\treserved->filterLock = NULL;\n\t\t}\n\t}\n\n\tIOStatisticsUnregisterCounter();\n''')

replace_once(source,
'''#endif\n\n\t\t\tif (kIOReturnSuccess == res) {\n\t\t\t\tres = client->registerOwner(owningTask);\n\t\t\t}\n''',
'''#endif\n\n\t\t\tif (kIOReturnSuccess == res) {\n\t\t\t\tres = client->resolveFilterForTask(owningTask, connect_type);\n\t\t\t}\n\t\t\tif (kIOReturnSuccess == res) {\n\t\t\t\tres = client->registerOwner(owningTask);\n\t\t\t}\n''')

replace_once(source,
'''\tIOStatisticsClientCall();\n\tret = client->externalMethod( selector, &args );\n''',
'''\tIOStatisticsClientCall();\n\tret = client->applyFilterForTask(current_task(),\n\t    io_filter_type_external_method, selector);\n\tif (kIOReturnSuccess == ret) {\n\t\tret = client->externalMethod( selector, &args );\n\t}\n''')
replace_once(source,
'''\tIOStatisticsClientCall();\n\tret = client->externalMethod( selector, &args );\n''',
'''\tIOStatisticsClientCall();\n\tret = client->applyFilterForTask(current_task(),\n\t    io_filter_type_external_method, selector);\n\tif (kIOReturnSuccess == ret) {\n\t\tret = client->externalMethod( selector, &args );\n\t}\n''')
replace_once(source,
'''\tIOStatisticsClientCall();\n\tret = client->externalMethod( selector, &args );\n''',
'''\tIOStatisticsClientCall();\n\tret = client->applyFilterForTask(current_task(),\n\t    io_filter_type_external_async_method, selector);\n\tif (kIOReturnSuccess == ret) {\n\t\tret = client->externalMethod( selector, &args );\n\t}\n''')

replace_once(source,
'''\t\tIOExternalTrap *trap;\n\t\tIOService *target = NULL;\n\n\t\ttrap = userClient->getTargetAndTrapForIndex(&target, args->index);\n\n\t\tif (trap && target) {\n\t\t\tIOTrap func;\n\n\t\t\tfunc = trap->func;\n\n\t\t\tif (func) {\n\t\t\t\tresult = (target->*func)(args->p1, args->p2, args->p3, args->p4, args->p5, args->p6);\n\t\t\t}\n\t\t}\n''',
'''\t\tIOExternalTrap *trap = NULL;\n\t\tIOService *target = NULL;\n\n\t\tresult = userClient->applyFilterForTask(current_task(),\n\t\t    io_filter_type_trap, args->index);\n\t\tif (result == kIOReturnSuccess) {\n\t\t\t/* Keep the legacy bad-index result when no trap is installed. */\n\t\t\tresult = kIOReturnBadArgument;\n\t\t\ttrap = userClient->getTargetAndTrapForIndex(&target, args->index);\n\t\t}\n\t\tif (trap && target && trap->func) {\n\t\t\tIOTrap func = trap->func;\n\t\t\tresult = (target->*func)(args->p1, args->p2, args->p3,\n\t\t\t    args->p4, args->p5, args->p6);\n\t\t}\n''')

replace_once(exports,
'''_IOFreeData\n''',
'''_IOFreeData\n__ZN12IOUserClient23registerFilterCallbacksEPK19io_filter_callbacksm\n''')
print('Prepared Monterey IOUserClient filter backend')
