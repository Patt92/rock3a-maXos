// Private bridge between the RAM display and surfaces mapped by its task.
#pragma once
#include <IOKit/IOUserClient.h>
#include <libkern/c++/OSObject.h>

struct RavynSoftwareSurface {
    OSObject *object;
    const uint8_t *bytes;
    uint64_t length;
    uint32_t id, width, height, pitch, bytesPerElement, pixelFormat;
};

bool ravyn_surface_copy_for_task(task_t task, uint32_t id, RavynSoftwareSurface &view);
void ravyn_surface_release(RavynSoftwareSurface &view);
IOReturn ravyn_surface_copy_port(task_t task, const RavynSoftwareSurface &view, mach_port_name_t *name);
