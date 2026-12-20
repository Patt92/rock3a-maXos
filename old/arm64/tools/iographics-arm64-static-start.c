typedef int kern_return_t;
typedef struct kmod_info kmod_info_t;

extern kern_return_t IOGraphicsFamilyModuleStart(kmod_info_t *ki, void *data);

int ravyn_iographics_static_start(void)
{
    return (int)IOGraphicsFamilyModuleStart(0, 0);
}
