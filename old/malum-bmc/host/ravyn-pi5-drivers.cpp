/* Native Raspberry Pi 5 (BCM2712 + RP1) Hardware Driver Suite for ravynOS / XNU ARM64.
 *
 * Brings up real physical Raspberry Pi 5 peripherals directly inside XNU:
 *   1. RP1 Gigabit Ethernet (Cadence GEM / MACB @ 0x1c00100000, BCM54213PE PHY):
 *      - Registers native macOS BSD/DLIL `en0` Gigabit Ethernet interface.
 *      - Includes built-in low-latency UDP Framebuffer Screenshot Server (port 9999)
 *        + ARP responder for 192.168.77.2 so live 1024x768x32 macOS Big Sur Desktop
 *        screenshots can be captured over 1 Gbps Ethernet in ~100 ms.
 *   2. RP1 USB 3.0 xHCI Host Controllers (Synopsys DWC3 @ 0x1c00200000 & 0x1c00300000):
 *      - Enables RP1 USB VBUS GPIO, initializes DWC3 host mode + xHCI rings in
 *        32-bit DMA-safe low RAM (0x04200000), enumerates root-hub ports & USB devices.
 *   3. Onboard CYW43455 Bluetooth 5.0 HCI UART (brcm,bcm7271-uart 16550A @ 0x107d50c000):
 *      - Powers BT_ON (BCM2712 GIO @ 0x107d508500 pin 29), runs 115200 8N1 H4 HCI
 *        Reset / Read Local Version / Read BD_ADDR live against the CYW43455 radio.
 *   4. Onboard CYW43455 802.11ac Wi-Fi SDIO (BCM2712 SDHCI mmc1 @ 0x1001100000):
 *      - Powers WL_ON (BCM2712 GIO @ 0x107d508500 pin 28), runs SDIO CMD5/CMD3/CMD7/CMD52
 *        enumeration, reads CCCR + CIS VID/PID (0x02d0:0xa9a6) + Func 1 ChipCommon ID.
 */
#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <IOKit/IOUserClient.h>
#include <pexpert/pexpert.h>
#include <kern/clock.h>
#include <IOKit/hidsystem/IOHIPointing.h>
#include <IOKit/hidsystem/IOHIKeyboard.h>
#include <IOKit/IOCPU.h>
extern "C" {
void ravyn_pi5_gic_init_cpu(void);
void ravyn_pi5_gic_send_sgi(uint32_t target_cpu_num);
int  ravyn_pi5_get_cpu_boot_info(uint32_t cpu_num, uint64_t *out_start_pa,
                                 uint64_t *out_bootargs_pa, uint64_t *out_cpudata_pa);
unsigned int ml_get_cpu_count(void);
kern_return_t processor_start(processor_t processor);
void ravyn_pi5_v3d_start(void);
}

extern "C" {
#include <net/if.h>
#include <net/ethernet.h>
#include <net/if_ether.h>
#include <net/if_types.h>
#include <net/kpi_interface.h>
#include <sys/kpi_mbuf.h>
#include <sys/socket.h>
#include <net/if_dl.h>
#include <sys/errno.h>
extern errno_t ether_attach_inet(ifnet_t ifp, protocol_family_t proto_family);
extern errno_t ether_attach_inet6(ifnet_t ifp, protocol_family_t proto_family);
}


/* =========================================================================
 * 0. Pi 5 Virtual HID Mouse & Keyboard (IOHIPointing + IOHIKeyboard)
 *    Driven over 1 Gbps RP1 Ethernet UDP :9999 ("RVMS" / "RVKY")
 * ========================================================================= */
class RavynPi5Mouse final : public IOHIPointing {
    OSDeclareDefaultStructors(RavynPi5Mouse)
public:
    bool start(IOService *provider) override {
        setName("Ravyn Pi 5 HID Mouse");
        return IOHIPointing::start(provider);
    }
    IOItemCount buttonCount() override { return 3; }
    void injectMove(int dx, int dy, unsigned buttons) {
        AbsoluteTime now;
        clock_get_uptime(&now);
        dispatchRelativePointerEvent(dx, dy, buttons, now);
    }
};
OSDefineMetaClassAndStructors(RavynPi5Mouse, IOHIPointing)

class RavynPi5Keyboard final : public IOHIKeyboard {
    OSDeclareDefaultStructors(RavynPi5Keyboard)
public:
    bool start(IOService *provider) override {
        setName("Ravyn Pi 5 HID Keyboard");
        return IOHIKeyboard::start(provider);
    }
    UInt32 interfaceID() override { return NX_EVS_DEVICE_INTERFACE_ADB; }
    UInt32 deviceType() override { return 2; }
    const unsigned char *defaultKeymapOfLength(UInt32 *length) override {
        static const unsigned char appleUSAKeyMap[] = {
        0x00,0x00,
        
        // Modifier Defs
        0x0a,   //Number of modifier keys.  Was 7
        //0x00,0x01,0x39,  //CAPSLOCK, uses one byte.
        0x01,0x01,0x38,
        0x02,0x01,0x3b,
        0x03,0x01,0x3a,
        0x04,0x01,0x37,
        0x05,0x15,0x52,0x41,0x4c,0x53,0x54,0x55,0x45,0x58,0x57,0x56,0x5b,0x5c,
        0x43,0x4b,0x51,0x7b,0x7d,0x7e,0x7c,0x4e,0x59,
        0x06,0x01,0x72,
        0x09,0x01,0x3c, //Right shift
        0x0a,0x01,0x3e, //Right control
        0x0b,0x01,0x3d, //Right Option
        0x0c,0x01,0x36, //Right Command
        
        // key deffs
        0xa2,
        0x0d,0x00,0x61,0x00,0x41,0x00,0x01,0x00,0x01,0x00,0xca,0x00,0xc7,0x00,0x01,0x00,0x01, //00
        0x0d,0x00,0x73,0x00,0x53,0x00,0x13,0x00,0x13,0x00,0xfb,0x00,0xa7,0x00,0x13,0x00,0x13, //01
        0x0d,0x00,0x64,0x00,0x44,0x00,0x04,0x00,0x04,0x01,0x44,0x01,0xb6,0x00,0x04,0x00,0x04, //02
        0x0d,0x00,0x66,0x00,0x46,0x00,0x06,0x00,0x06,0x00,0xa6,0x01,0xac,0x00,0x06,0x00,0x06, //03
        0x0d,0x00,0x68,0x00,0x48,0x00,0x08,0x00,0x08,0x00,0xe3,0x00,0xeb,0x00,0x00,0x18,0x00, //04
        0x0d,0x00,0x67,0x00,0x47,0x00,0x07,0x00,0x07,0x00,0xf1,0x00,0xe1,0x00,0x07,0x00,0x07, //05
        0x0d,0x00,0x7a,0x00,0x5a,0x00,0x1a,0x00,0x1a,0x00,0xcf,0x01,0x57,0x00,0x1a,0x00,0x1a, //06
        0x0d,0x00,0x78,0x00,0x58,0x00,0x18,0x00,0x18,0x01,0xb4,0x01,0xce,0x00,0x18,0x00,0x18, //07
        0x0d,0x00,0x63,0x00,0x43,0x00,0x03,0x00,0x03,0x01,0xe3,0x01,0xd3,0x00,0x03,0x00,0x03, //08
        0x0d,0x00,0x76,0x00,0x56,0x00,0x16,0x00,0x16,0x01,0xd6,0x01,0xe0,0x00,0x16,0x00,0x16, //09
        0x02,0x00,0x3c,0x00,0x3e, //0a
        0x0d,0x00,0x62,0x00,0x42,0x00,0x02,0x00,0x02,0x01,0xe5,0x01,0xf2,0x00,0x02,0x00,0x02, //0b
        0x0d,0x00,0x71,0x00,0x51,0x00,0x11,0x00,0x11,0x00,0xfa,0x00,0xea,0x00,0x11,0x00,0x11, //0c
        0x0d,0x00,0x77,0x00,0x57,0x00,0x17,0x00,0x17,0x01,0xc8,0x01,0xc7,0x00,0x17,0x00,0x17, //0d
        0x0d,0x00,0x65,0x00,0x45,0x00,0x05,0x00,0x05,0x00,0xc2,0x00,0xc5,0x00,0x05,0x00,0x05, //0e
        0x0d,0x00,0x72,0x00,0x52,0x00,0x12,0x00,0x12,0x01,0xe2,0x01,0xd2,0x00,0x12,0x00,0x12, //0f
        0x0d,0x00,0x79,0x00,0x59,0x00,0x19,0x00,0x19,0x00,0xa5,0x01,0xdb,0x00,0x19,0x00,0x19, //10
        0x0d,0x00,0x74,0x00,0x54,0x00,0x14,0x00,0x14,0x01,0xe4,0x01,0xd4,0x00,0x14,0x00,0x14, //11
        0x0a,0x00,0x31,0x00,0x21,0x01,0xad,0x00,0xa1, //12
        0x0e,0x00,0x32,0x00,0x40,0x00,0x32,0x00,0x00,0x00,0xb2,0x00,0xb3,0x00,0x00,0x00,0x00, //13
        0x0a,0x00,0x33,0x00,0x23,0x00,0xa3,0x01,0xba, //14
        0x0a,0x00,0x34,0x00,0x24,0x00,0xa2,0x00,0xa8, //15
        0x0e,0x00,0x36,0x00,0x5e,0x00,0x36,0x00,0x1e,0x00,0xb6,0x00,0xc3,0x00,0x1e,0x00,0x1e, //16
        0x0a,0x00,0x35,0x00,0x25,0x01,0xa5,0x00,0xbd, //17
        0x0a,0x00,0x3d,0x00,0x2b,0x01,0xb9,0x01,0xb1, //18
        0x0a,0x00,0x39,0x00,0x28,0x00,0xac,0x00,0xab, //19
        0x0a,0x00,0x37,0x00,0x26,0x01,0xb0,0x01,0xab, //1a
        0x0e,0x00,0x2d,0x00,0x5f,0x00,0x1f,0x00,0x1f,0x00,0xb1,0x00,0xd0,0x00,0x1f,0x00,0x1f, //1b
        0x0a,0x00,0x38,0x00,0x2a,0x00,0xb7,0x00,0xb4, //1c
        0x0a,0x00,0x30,0x00,0x29,0x00,0xad,0x00,0xbb, //1d
        0x0e,0x00,0x5d,0x00,0x7d,0x00,0x1d,0x00,0x1d,0x00,0x27,0x00,0xba,0x00,0x1d,0x00,0x1d, //1e
        0x0d,0x00,0x6f,0x00,0x4f,0x00,0x0f,0x00,0x0f,0x00,0xf9,0x00,0xe9,0x00,0x0f,0x00,0x0f, //1f
        0x0d,0x00,0x75,0x00,0x55,0x00,0x15,0x00,0x15,0x00,0xc8,0x00,0xcd,0x00,0x15,0x00,0x15, //20
        0x0e,0x00,0x5b,0x00,0x7b,0x00,0x1b,0x00,0x1b,0x00,0x60,0x00,0xaa,0x00,0x1b,0x00,0x1b, //21
        0x0d,0x00,0x69,0x00,0x49,0x00,0x09,0x00,0x09,0x00,0xc1,0x00,0xf5,0x00,0x09,0x00,0x09, //22
        0x0d,0x00,0x70,0x00,0x50,0x00,0x10,0x00,0x10,0x01,0x70,0x01,0x50,0x00,0x10,0x00,0x10, //23
        0x10,0x00,0x0d,0x00,0x03, //24
        0x0d,0x00,0x6c,0x00,0x4c,0x00,0x0c,0x00,0x0c,0x00,0xf8,0x00,0xe8,0x00,0x0c,0x00,0x0c, //25
        0x0d,0x00,0x6a,0x00,0x4a,0x00,0x0a,0x00,0x0a,0x00,0xc6,0x00,0xae,0x00,0x0a,0x00,0x0a, //26
        0x0a,0x00,0x27,0x00,0x22,0x00,0xa9,0x01,0xae, //27
        0x0d,0x00,0x6b,0x00,0x4b,0x00,0x0b,0x00,0x0b,0x00,0xce,0x00,0xaf,0x00,0x0b,0x00,0x0b, //28
        0x0a,0x00,0x3b,0x00,0x3a,0x01,0xb2,0x01,0xa2, //29
        0x0e,0x00,0x5c,0x00,0x7c,0x00,0x1c,0x00,0x1c,0x00,0xe3,0x00,0xeb,0x00,0x1c,0x00,0x1c, //2a
        0x0a,0x00,0x2c,0x00,0x3c,0x00,0xcb,0x01,0xa3, //2b
        0x0a,0x00,0x2f,0x00,0x3f,0x01,0xb8,0x00,0xbf, //2c
        0x0d,0x00,0x6e,0x00,0x4e,0x00,0x0e,0x00,0x0e,0x00,0xc4,0x01,0xaf,0x00,0x0e,0x00,0x0e, //2d
        0x0d,0x00,0x6d,0x00,0x4d,0x00,0x0d,0x00,0x0d,0x01,0x6d,0x01,0xd8,0x00,0x0d,0x00,0x0d, //2e
        0x0a,0x00,0x2e,0x00,0x3e,0x00,0xbc,0x01,0xb3, //2f
        0x02,0x00,0x09,0x00,0x19, //30
        0x0c,0x00,0x20,0x00,0x00,0x00,0x80,0x00,0x00, //31
        0x0a,0x00,0x60,0x00,0x7e,0x00,0x60,0x01,0xbb, //32
        0x02,0x00,0x7f,0x00,0x08, //33
        0xff, //34
        0x02,0x00,0x1b,0x00,0x7e, //35
        0xff, //36
        0xff, //37
        0xff, //38
        0xff, //39
        0xff, //3a
        0xff, //3b
        0xff, //3c
        0xff, //3d
        0xff, //3e
        0xff, //3f
        0x00,0xfe,0x36, //40 is F17
        0x00,0x00,0x2e, //41
        0xff, //42
        0x00,0x00,0x2a, //43
        0xff, //44
        0x00,0x00,0x2b, //45
        0xff, //46
        0x00,0x00,0x1b, //47
        0xff, //48
        0xff, //49
        0xff, //4a
        0x0e,0x00,0x2f,0x00,0x5c,0x00,0x2f,0x00,0x1c,0x00,0x2f,0x00,0x5c,0x00,0x00,0x0a,0x00, //4b
        0x00,0x00,0x0d,  //4c //XX03
        0xff, //4d
        0x00,0x00,0x2d, //4e
        0x00,0xfe,0x37, //4f is F18
        0x00,0xfe,0x38, //50 is F19
        0x0e,0x00,0x3d,0x00,0x7c,0x00,0x3d,0x00,0x1c,0x00,0x3d,0x00,0x7c,0x00,0x00,0x18,0x46, //51
        0x00,0x00,0x30, //52
        0x00,0x00,0x31, //53
        0x00,0x00,0x32, //54
        0x00,0x00,0x33, //55
        0x00,0x00,0x34, //56
        0x00,0x00,0x35, //57
        0x00,0x00,0x36, //58
        0x00,0x00,0x37, //59
        0x00,0xfe,0x39, //5a is F20
        0x00,0x00,0x38, //5b
        0x00,0x00,0x39, //5c
        0xff, //5d
        0xff, //5e
        0xff, //5f
        0x00,0xfe,0x24, //60
        0x00,0xfe,0x25, //61
        0x00,0xfe,0x26, //62
        0x00,0xfe,0x22, //63
        0x00,0xfe,0x27, //64
        0x00,0xfe,0x28, //65
        0xff, //66
        0x00,0xfe,0x2a, //67
        0xff, //68
        0x00,0xfe,0x32, //69
        0x00,0xfe,0x35, //6a
        0x00,0xfe,0x33, //6b
        0xff, //6c
        0x00,0xfe,0x29, //6d
        0xff, //6e
        0x00,0xfe,0x2b, //6f
        0xff, //70
        0x00,0xfe,0x34, //71
        0xff, //72
        0x00,0xfe,0x2e, //73
        0x00,0xfe,0x30, //74
        0x00,0xfe,0x2d, //75
        0x00,0xfe,0x23, //76
        0x00,0xfe,0x2f, //77
        0x00,0xfe,0x21, //78
        0x00,0xfe,0x31, //79
        0x00,0xfe,0x20, //7a
        0x00,0x01,0xac, //ADB=0x7b is left arrow
        0x00,0x01,0xae, //ADB = 0x7c is right arrow
        0x00,0x01,0xaf, //ADB=0x7d is down arrow.  
        0x00,0x01,0xad, //ADB=0x7e is up arrow	 

            0x00,0x00,0x00, 
            0x00,0x00,0x00, 
            0x00,0x00,0x00, // Virtual = 0x81 is Spotlight
            0x00,0x00,0x00, // Virtual = 0x82 is Dashboard
            0x00,0x00,0x00, // Virtual = 0x83 is Launchpad
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00, // Virtual = 0x90 is Main Brightness Up
            0x00,0x00,0x00, // Virtual = 0x91 is Main Brightness Down
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00,
            0x00,0x00,0x00, // Virtual = 0xa0 is Exposes All
            0x00,0x00,0x00, // Virtual = 0xa1 is Expose Desktop

        
        0x0f, // 15 sequences
        0x02,0xff,0x04,0x00,0x31,
        0x02,0xff,0x04,0x00,0x32,
        0x02,0xff,0x04,0x00,0x33,
        0x02,0xff,0x04,0x00,0x34,
        0x02,0xff,0x04,0x00,0x35,
        0x02,0xff,0x04,0x00,0x36,
        0x02,0xff,0x04,0x00,0x37,
        0x02,0xff,0x04,0x00,0x38,
        0x02,0xff,0x04,0x00,0x39,
        0x02,0xff,0x04,0x00,0x30,
        0x02,0xff,0x04,0x00,0x2d,
        0x02,0xff,0x04,0x00,0x3d,
        0x02,0xff,0x04,0x00,0x70,
        0x02,0xff,0x04,0x00,0x5d,
        0x02,0xff,0x04,0x00,0x5b,
            
            0x07, // following are 7 special keys
            0x04,0x39,  //caps lock
            0x05,0x72,  //NX_KEYTYPE_HELP is 5, ADB code is 0x72
            0x06,0x7f,  //NX_POWER_KEY is 6, ADB code is 0x7f
            0x07,0x4a,  //NX_KEYTYPE_MUTE is 7, ADB code is 0x4a
            0x00,0x48,  //NX_KEYTYPE_SOUND_UP is 0, ADB code is 0x48
            0x01,0x49,  //NX_KEYTYPE_SOUND_DOWN is 1, ADB code is 0x49
            0x0a,0x47   //NX_KEYTYPE_NUM_LOCK is 10, ADB combines with CLEAR key for numlock
    };
        *length = sizeof(appleUSAKeyMap);
        return appleUSAKeyMap;
    }
    void injectKey(unsigned keyCode, bool down) {
        AbsoluteTime now;
        clock_get_uptime(&now);
        dispatchKeyboardEvent(keyCode, down, now);
    }
};
OSDefineMetaClassAndStructors(RavynPi5Keyboard, IOHIKeyboard)

static RavynPi5Mouse    *gPi5Mouse = nullptr;
static RavynPi5Keyboard *gPi5Kbd   = nullptr;

/* =========================================================================
 * 0b. Pi 5 4-Core SMP Bring-Up (RavynPi5CPU : IOCPU + PSCI CPU_ON + GICv2 SGI)
 * ========================================================================= */
static constexpr uint64_t kPi5SmpTrampPa   = 0x04080000ULL;
static constexpr uint64_t kPi5SmpHandoffPa = 0x04080100ULL;
static volatile uint64_t *gPi5SmpHandoffVa = nullptr;
static IOMemoryDescriptor *gPi5SmpMd       = nullptr;
static IOMemoryMap        *gPi5SmpMap      = nullptr;

static int64_t pi5PsciCpuOn(uint64_t mpidr, uint64_t entryPa, uint64_t ctxId) {
    register uint64_t x0 __asm__("x0") = 0xC4000003ULL; /* PSCI_0_2_FN64_CPU_ON */
    register uint64_t x1 __asm__("x1") = mpidr;
    register uint64_t x2 __asm__("x2") = entryPa;
    register uint64_t x3 __asm__("x3") = ctxId;
    __asm__ volatile("dsb sy\n\tsmc #0\n\tdsb sy"
                     : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3)
                     :
                     : "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11",
                       "x12", "x13", "x14", "x15", "x16", "x17", "memory");
    return static_cast<int64_t>(x0);
}

class RavynPi5CPU final : public IOCPU {
    OSDeclareDefaultStructors(RavynPi5CPU)
public:
    uint32_t cpuNum_ = 0;
    uint32_t physId_ = 0;
    const OSSymbol *cpuNameSym_ = nullptr;

    bool startWithId(IOService *provider, uint32_t num, uint32_t physId) {
        cpuNum_ = num;
        physId_ = physId;
        char nm[24];
        snprintf(nm, sizeof(nm), "Cortex-A76-%u", num);
        setName(nm);
        cpuNameSym_ = OSSymbol::withCString(nm);
        if (!IOCPU::start(provider))
            return false;
        setCPUNumber(num);
        setCPUState(num == 0 ? kIOCPUStateRunning : kIOCPUStateStopped);

        ml_processor_info_t pinfo;
        bzero(&pinfo, sizeof(pinfo));
        pinfo.cpu_id        = reinterpret_cast<cpu_id_t>(this);
        pinfo.log_id        = num;
        pinfo.phys_id       = physId;
        pinfo.cluster_id    = 0;
        pinfo.cluster_type  = CLUSTER_TYPE_SMP;
        pinfo.l2_cache_id   = num;
        pinfo.l2_cache_size = 512 * 1024;
        pinfo.l3_cache_id   = 0;
        pinfo.l3_cache_size = 2 * 1024 * 1024;

        perfmon_interrupt_handler_func pmi = nullptr;
        kern_return_t kr = ml_processor_register(&pinfo, &machProcessor, &ipi_handler, &pmi);
        if (kr != KERN_SUCCESS) {
            IOLog("RAVYN PI5 SMP: ml_processor_register(cpu=%u) failed kr=0x%x\n", num, kr);
            return false;
        }
        IOLog("RAVYN PI5 SMP: registered cpu=%u mpidr=0x%x machProcessor=%p\n",
              num, physId, machProcessor);
        return true;
    }

    void initCPU(bool boot) override {
        (void)boot;
        if (cpuNum_ != 0) {
            ravyn_pi5_gic_init_cpu();
        }
        setCPUState(kIOCPUStateRunning);
    }

    void quiesceCPU(void) override {}
    void haltCPU(void) override {}

    kern_return_t startCPU(vm_offset_t start_paddr, vm_offset_t arg_paddr) override {
        (void)start_paddr;
        (void)arg_paddr;
        if (!gPi5SmpHandoffVa || cpuNum_ == 0 || cpuNum_ >= 4)
            return KERN_FAILURE;
        uint64_t startPa = 0, bootArgsPa = 0, cpuDataPa = 0;
        if (!ravyn_pi5_get_cpu_boot_info(cpuNum_, &startPa, &bootArgsPa, &cpuDataPa)) {
            IOLog("RAVYN PI5 SMP: boot info unavailable for cpu=%u\n", cpuNum_);
            return KERN_FAILURE;
        }
        volatile uint64_t *slot = gPi5SmpHandoffVa + (cpuNum_ * 4u);
        slot[0] = startPa;
        slot[1] = bootArgsPa;
        slot[2] = cpuDataPa;
        slot[3] = 0;
        __asm__ volatile("dsb sy" ::: "memory");

        const uint64_t slotPa = kPi5SmpHandoffPa + static_cast<uint64_t>(cpuNum_) * 32ULL;
        const int64_t rc = pi5PsciCpuOn(static_cast<uint64_t>(physId_), kPi5SmpTrampPa, slotPa);
        IOLog("RAVYN PI5 SMP: PSCI CPU_ON cpu=%u mpidr=0x%x start=0x%llx ba=0x%llx cd=0x%llx -> rc=%lld\n",
              cpuNum_, physId_, startPa, bootArgsPa, cpuDataPa, rc);
        return (rc == 0) ? KERN_SUCCESS : KERN_FAILURE;
    }

    void signalCPU(IOCPU *target) override {
        if (target)
            ravyn_pi5_gic_send_sgi(target->getCPUNumber());
    }
    void signalCPUDeferred(IOCPU *target) override {
        if (target)
            ravyn_pi5_gic_send_sgi(target->getCPUNumber());
    }
    void signalCPUCancel(IOCPU *target) override { (void)target; }
    const OSSymbol *getCPUName(void) override {
        if (cpuNameSym_) cpuNameSym_->retain();
        return cpuNameSym_;
    }
};
OSDefineMetaClassAndStructors(RavynPi5CPU, IOCPU)

static void pi5SmpBringup() {
    const unsigned int ncpus = ml_get_cpu_count();
    if (ncpus <= 1) {
        IOLog("RAVYN PI5 SMP: single-core mode (avail_cpus=%u)\n", ncpus);
        return;
    }
    IOService *plat = IOService::getPlatform();
    if (!plat) return;

    gPi5SmpMd = IOMemoryDescriptor::withPhysicalAddress(kPi5SmpTrampPa, 0x1000, kIODirectionInOut);
    gPi5SmpMap = gPi5SmpMd ? gPi5SmpMd->map(kIOMapInhibitCache) : nullptr;
    if (!gPi5SmpMap || !gPi5SmpMap->getVirtualAddress()) {
        IOLog("RAVYN PI5 SMP: failed to map handoff region @ 0x%llx\n", kPi5SmpTrampPa);
        return;
    }
    gPi5SmpHandoffVa = reinterpret_cast<volatile uint64_t *>(gPi5SmpMap->getVirtualAddress() + 0x100);

    const unsigned int count = (ncpus > 4) ? 4 : ncpus;
    RavynPi5CPU *cpus[4] = {};
    for (unsigned int i = 0; i < count; ++i) {
        auto *c = new RavynPi5CPU;
        if (c && c->init() && c->attach(plat) && c->startWithId(plat, i, i << 8)) {
            cpus[i] = c;
        } else if (c) {
            c->detach(plat);
            c->release();
        }
    }
    /* Start secondary Cortex-A76 cores sequentially so XNU serializes bring-up cleanly */
    for (unsigned int i = 1; i < count; ++i) {
        if (cpus[i] && cpus[i]->getMachProcessor()) {
            IOLog("RAVYN PI5 SMP: starting secondary core cpu=%u via processor_start()...\n", i);
            kern_return_t kr = processor_start(cpus[i]->getMachProcessor());
            IOLog("RAVYN PI5 SMP: processor_start(cpu=%u) -> kr=0x%x state=%u\n",
                  i, kr, static_cast<unsigned>(cpus[i]->getCPUState()));
            IOSleep(50);
        }
    }
    IOLog("RAVYN PI5 SMP: 4-core bring-up complete (avail_cpus=%u)!\n", count);
}

/* =========================================================================
 * 0b. Minimal Honest AppleKeyStore (No-SEP Hardware) IOKit Service
 *     Prevents libAppleKeyStore / securityd_service / MobileKeyBag /
 *     opendirectoryd from blocking 30.0 s per call in CFRunLoopRunInMode
 *     waiting for IOService:/IOResources/AppleKeyStore to appear.
 *     - IOServiceOpen() succeeds immediately, bypassing the 30 s wait.
 *     - externalMethod() honestly returns kIOReturnUnsupported (0xe00002c7),
 *       so selector 0 cleanly closes & returns kAKSConnInvalid (0) in ~0.1 ms
 *       instead of 30,000 ms (eliminating ~8-9 minutes of cold-boot stalls!).
 * ========================================================================= */
class AppleKeyStoreUserClient final : public IOUserClient {
    OSDeclareDefaultStructors(AppleKeyStoreUserClient)
public:
    bool initWithTask(task_t task, void *security, UInt32 type, OSDictionary *properties) override {
        return IOUserClient::initWithTask(task, security, type, properties);
    }
    bool start(IOService *provider) override {
        return IOUserClient::start(provider);
    }
    IOReturn clientClose() override {
        terminate();
        return kIOReturnSuccess;
    }
    IOReturn externalMethod(uint32_t selector, IOExternalMethodArguments *args,
                            IOExternalMethodDispatch *, OSObject *, void *) override {
        (void)args;
        static uint32_t sCallLogs = 0;
        if (__atomic_fetch_add(&sCallLogs, 1, __ATOMIC_RELAXED) < 12) {
            IOLog("RAVYN-AKS: externalMethod sel=%u -> kIOReturnUnsupported (fast no-SEP)\n", selector);
        }
        return kIOReturnUnsupported;
    }
};
OSDefineMetaClassAndStructors(AppleKeyStoreUserClient, IOUserClient)

class AppleKeyStore final : public IOService {
    OSDeclareDefaultStructors(AppleKeyStore)
public:
    bool start(IOService *provider) override {
        if (!IOService::start(provider))
            return false;
        setName("AppleKeyStore");
        registerService();
        return true;
    }
    IOReturn newUserClient(task_t task, void *security, UInt32 type,
                           OSDictionary *properties, IOUserClient **handler) override {
        auto *client = OSTypeAlloc(AppleKeyStoreUserClient);
        if (!client)
            return kIOReturnNoMemory;
        if (!client->initWithTask(task, security, type, properties) || !client->attach(this)) {
            client->release();
            return kIOReturnNoMemory;
        }
        if (!client->start(this)) {
            client->detach(this);
            client->release();
            return kIOReturnNotReady;
        }
        *handler = client;
        return kIOReturnSuccess;
    }
};
OSDefineMetaClassAndStructors(AppleKeyStore, IOService)

namespace {

static constexpr uint64_t kBcmPcie2Phys    = 0x1000120000ULL;
static constexpr uint64_t kBcmIommu5Phys   = 0x1000005280ULL;
static constexpr uint64_t kRp1EthPhys      = 0x1c00100000ULL;
static constexpr uint64_t kRp1EthSize      = 0x4000ULL;
static constexpr uint64_t kRp1GpioPhys     = 0x1c000d0000ULL;
static constexpr uint64_t kRp1Usb0Phys     = 0x1c00200000ULL;
static constexpr uint64_t kRp1Usb1Phys     = 0x1c00300000ULL;
static constexpr uint64_t kRp1UsbSize      = 0x10000ULL;

static constexpr uint64_t kBcmPinctrlPhys  = 0x107d504100ULL;
static constexpr uint64_t kBcmGioPhys      = 0x107d508500ULL;
static constexpr uint64_t kBcmBtUartPhys   = 0x107d50c000ULL;
static constexpr uint64_t kBcmWifiSdioPhys = 0x1001100000ULL;

/* RP1 PCIe inbound DMA window: EEPROM's live GEM RBQP/TBQP is 0x00000000:3b3b1660,
 * matching RP1's 32-bit inbound window (RP1 0x00_xxxxxxxx -> PCIe 0x10_xxxxxxxx -> DRAM 0x00_xxxxxxxx). */
static constexpr uint32_t kRp1DmaAddrHi    = 0x00000000u;

/* Clean 32-bit-DMA-safe low RAM pools (above atf@0 0x80000, below VideoCore 0x28000000,
 * completely outside XNU's upper 7 GiB aperture 0x40000000..0x1ffffffff). */
static constexpr uint64_t kEthDmaPhys      = 0x04100000ULL;
static constexpr uint64_t kEthDmaSize      = 0x00100000ULL; /* 1 MiB */
static constexpr uint64_t kUsbDmaPhys      = 0x04200000ULL;
static constexpr uint64_t kUsbDmaSize      = 0x00100000ULL; /* 1 MiB */

static constexpr uint32_t kPi5IpBe         = 0xC0A84D02u; /* 192.168.77.2 */

inline uint32_t mmioRead32(volatile uint32_t *base, uint32_t off) {
    uint32_t v = base[off >> 2];
    __asm__ volatile("dsb sy" ::: "memory");
    return v;
}
inline void mmioWrite32(volatile uint32_t *base, uint32_t off, uint32_t val) {
    __asm__ volatile("dsb sy" ::: "memory");
    base[off >> 2] = val;
    __asm__ volatile("dsb sy" ::: "memory");
}

/* Safe helpers for kIOMapInhibitCache (ARM64 Device-nGnRnE) DMA memory:
 * avoids XNU bzero's `dc zva` and memcpy's unaligned wide vector accesses. */
static void dmaZero(volatile void *dst, size_t len) {
    volatile uint8_t *p8 = reinterpret_cast<volatile uint8_t *>(dst);
    while (len > 0 && (reinterpret_cast<uintptr_t>(p8) & 3u)) {
        *p8++ = 0;
        --len;
    }
    volatile uint32_t *p32 = reinterpret_cast<volatile uint32_t *>(p8);
    size_t n32 = len >> 2;
    for (size_t i = 0; i < n32; ++i) p32[i] = 0;
    p8 = reinterpret_cast<volatile uint8_t *>(p32 + n32);
    for (size_t i = 0; i < (len & 3u); ++i) p8[i] = 0;
    __asm__ volatile("dsb sy" ::: "memory");
}
static void dmaCopyTo(volatile void *dst, const void *src, size_t len) {
    volatile uint8_t *d = reinterpret_cast<volatile uint8_t *>(dst);
    const uint8_t *s = reinterpret_cast<const uint8_t *>(src);
    for (size_t i = 0; i < len; ++i) d[i] = s[i];
    __asm__ volatile("dsb sy" ::: "memory");
}
static void dmaCopyFrom(void *dst, const volatile void *src, size_t len) {
    uint8_t *d = reinterpret_cast<uint8_t *>(dst);
    const volatile uint8_t *s = reinterpret_cast<const volatile uint8_t *>(src);
    __asm__ volatile("dsb sy" ::: "memory");
    for (size_t i = 0; i < len; ++i) d[i] = s[i];
}

struct MappedRegion {
    IOMemoryDescriptor *md = nullptr;
    IOMemoryMap *map = nullptr;
    volatile uint32_t *reg = nullptr;
    uint8_t *bytes = nullptr;

    bool init(uint64_t pa, uint64_t len, bool uncached = true) {
        md = IOMemoryDescriptor::withPhysicalAddress(pa, len, kIODirectionInOut);
        if (!md) return false;
        map = md->map(uncached ? kIOMapInhibitCache : 0);
        if (!map || !map->getVirtualAddress()) {
            OSSafeReleaseNULL(map);
            OSSafeReleaseNULL(md);
            return false;
        }
        reg = reinterpret_cast<volatile uint32_t *>(map->getVirtualAddress());
        bytes = reinterpret_cast<uint8_t *>(map->getVirtualAddress());
        return true;
    }
};

/* =========================================================================
 * 1. RP1 Gigabit Ethernet (Cadence GEM / MACB @ 0x1c00100000) +
 *    Native macOS `en0` + Live UDP Framebuffer Screenshot Server (port 9999)
 * ========================================================================= */
struct GemDesc64 {
    uint32_t addr_lo;
    uint32_t ctrl;
    uint32_t addr_hi;
    uint32_t rsvd;
};

static constexpr uint32_t kRxRingLen = 64;
static constexpr uint32_t kTxRingLen = 64;
static constexpr uint32_t kBufStride = 2048;

struct Rp1EthState {
    MappedRegion mmio;
    MappedRegion dma;
    MappedRegion fb;
    uint32_t fbW = 0, fbH = 0, fbPitch = 0;
    uint64_t fbPhys = 0;
    IOLock *txLock = nullptr;
    volatile GemDesc64 *rxRing = nullptr;
    volatile GemDesc64 *txRing = nullptr;
    uint8_t *rxBufBase = nullptr;
    uint8_t *txBufBase = nullptr;
    uint32_t rxIdx = 0;
    uint32_t txIdx = 0;
    uint8_t mac[6] = { 0x2c, 0xcf, 0x67, 0x6e, 0x16, 0xc1 };
    ifnet_t ifp = nullptr;
    bool dma64 = true;
    bool online = false;
    uint32_t frameSeq = 0;
    uint64_t rxPackets = 0;
    uint64_t txPackets = 0;
};

static Rp1EthState gEth;

static uint16_t rd16be(const uint8_t *p) { return (uint16_t(p[0]) << 8) | p[1]; }
static uint32_t rd32be(const uint8_t *p) {
    return (uint32_t(p[0]) << 24) | (uint32_t(p[1]) << 16) | (uint32_t(p[2]) << 8) | p[3];
}
static void wr16be(uint8_t *p, uint16_t v) { p[0] = uint8_t(v >> 8); p[1] = uint8_t(v); }
static void wr32be(uint8_t *p, uint32_t v) {
    p[0] = uint8_t(v >> 24); p[1] = uint8_t(v >> 16);
    p[2] = uint8_t(v >> 8);  p[3] = uint8_t(v);
}

static uint16_t ipv4Checksum(const uint8_t *hdr, size_t len) {
    uint32_t sum = 0;
    for (size_t i = 0; i < len; i += 2)
        sum += (uint32_t(hdr[i]) << 8) | hdr[i + 1];
    while (sum >> 16)
        sum = (sum & 0xFFFFu) + (sum >> 16);
    return static_cast<uint16_t>(~sum);
}

static bool rp1EthSendRaw(const uint8_t *frame, uint32_t len) {
    if (!gEth.online || len < 14 || len > 1536) return false;
    IOLockLock(gEth.txLock);

    /* Wait briefly for current TX descriptor to be marked USED by GEM */
    uint32_t idx = gEth.txIdx;
    bool avail = false;
    for (int spin = 0; spin < 5000; ++spin) {
        if (gEth.txRing[idx].ctrl & (1u << 31)) {
            avail = true;
            break;
        }
        IODelay(2);
    }
    if (!avail) {
        /* Reclaim / check TSR */
        IOLockUnlock(gEth.txLock);
        return false;
    }

    uint32_t padLen = (len < 60) ? 60 : len;
    volatile uint8_t *dst = gEth.txBufBase + idx * kBufStride;
    dmaCopyTo(dst, frame, len);
    if (padLen > len)
        dmaZero(dst + len, padLen - len);
    __asm__ volatile("dsb sy" ::: "memory");

    uint32_t ctrl = (padLen & 0x3FFFu) | (1u << 15); /* TX_LAST */
    if (idx == kTxRingLen - 1)
        ctrl |= (1u << 30); /* TX_WRAP */
    gEth.txRing[idx].ctrl = ctrl; /* bit 31 TX_USED = 0 -> hand to GEM */
    __asm__ volatile("dsb sy" ::: "memory");

    gEth.txIdx = (idx + 1) % kTxRingLen;
    gEth.txPackets++;

    /* Clear any TX completion/underrun status and kick TSTART (bit 9) */
    mmioWrite32(gEth.mmio.reg, 0x014, 0x000001FFu);
    uint32_t ncr = mmioRead32(gEth.mmio.reg, 0x000);
    mmioWrite32(gEth.mmio.reg, 0x000, ncr | (1u << 9));

    IOLockUnlock(gEth.txLock);
    return true;
}

static void rp1EthSendUdp(const uint8_t dstMac[6], uint32_t dstIpBe, uint16_t dstPort,
                          uint16_t srcPort, const uint8_t *payload, uint16_t payloadLen) {
    uint8_t pkt[1518];
    const uint16_t udpLen = 8 + payloadLen;
    const uint16_t ipLen = 20 + udpLen;
    if (14 + ipLen > sizeof(pkt)) return;

    /* Ethernet header */
    memcpy(pkt + 0, dstMac, 6);
    memcpy(pkt + 6, gEth.mac, 6);
    wr16be(pkt + 12, 0x0800);

    /* IPv4 header */
    uint8_t *ip = pkt + 14;
    bzero(ip, 20);
    ip[0] = 0x45;
    wr16be(ip + 2, ipLen);
    static uint16_t ipId = 1;
    wr16be(ip + 4, ipId++);
    wr16be(ip + 6, 0x4000); /* DF */
    ip[8] = 64;
    ip[9] = 17; /* UDP */
    wr32be(ip + 12, kPi5IpBe);
    wr32be(ip + 16, dstIpBe);
    wr16be(ip + 10, ipv4Checksum(ip, 20));

    /* UDP header (checksum 0 = optional for IPv4 UDP) */
    uint8_t *udp = ip + 20;
    wr16be(udp + 0, srcPort);
    wr16be(udp + 2, dstPort);
    wr16be(udp + 4, udpLen);
    wr16be(udp + 6, 0);
    memcpy(udp + 8, payload, payloadLen);

    rp1EthSendRaw(pkt, 14 + ipLen);
}

static void rp1EthEnsureFbMapped() {
    if (gEth.fb.bytes) return;
    PE_Video video = {};
    auto plat = IOService::getPlatform();
    if (plat && plat->getConsoleInfo(&video) == kIOReturnSuccess &&
        video.v_baseAddr && video.v_width && video.v_height) {
        gEth.fbPhys = video.v_baseAddr & ~3ULL;
        gEth.fbW = static_cast<uint32_t>(video.v_width);
        gEth.fbH = static_cast<uint32_t>(video.v_height);
        gEth.fbPitch = static_cast<uint32_t>(video.v_rowBytes);
        const uint64_t fbBytes = static_cast<uint64_t>(gEth.fbPitch) * gEth.fbH;
        if (gEth.fb.init(gEth.fbPhys, fbBytes, false)) {
            IOLog("RAVYN PI5 RP1-ETH: mapped live framebuffer %ux%u pitch=%u @ PA 0x%llx\n",
                  gEth.fbW, gEth.fbH, gEth.fbPitch, gEth.fbPhys);
        }
    }
}

static void rp1EthHandleControlPacket(const uint8_t *pkt, uint32_t len) {
    if (len < 42) return;
    const uint16_t ethType = rd16be(pkt + 12);

    /* 1. Built-in ARP responder for 192.168.77.2 so screenshot grabber works at ANY boot phase */
    if (ethType == 0x0806 && len >= 42) {
        const uint8_t *arp = pkt + 14;
        if (rd16be(arp + 0) == 1 && rd16be(arp + 2) == 0x0800 &&
            rd16be(arp + 6) == 1 && rd32be(arp + 24) == kPi5IpBe) {
            uint8_t rep[60];
            bzero(rep, sizeof(rep));
            memcpy(rep + 0, pkt + 6, 6);
            memcpy(rep + 6, gEth.mac, 6);
            wr16be(rep + 12, 0x0806);
            uint8_t *a = rep + 14;
            wr16be(a + 0, 1);
            wr16be(a + 2, 0x0800);
            a[4] = 6; a[5] = 4;
            wr16be(a + 6, 2); /* Reply */
            memcpy(a + 8, gEth.mac, 6);
            wr32be(a + 14, kPi5IpBe);
            memcpy(a + 18, arp + 8, 6);
            memcpy(a + 24, arp + 14, 4);
            rp1EthSendRaw(rep, 42);
        }
        return;
    }

    if (ethType != 0x0800 || len < 42) return;
    const uint8_t *ip = pkt + 14;
    if ((ip[0] >> 4) != 4) return;
    const uint32_t ihl = (ip[0] & 0x0Fu) * 4u;
    if (ihl < 20 || 14 + ihl + 8 > len) return;

    /* 2. Built-in ICMP Echo Reply for 192.168.77.2 (instant ping proof!) */
    if (ip[9] == 1 && rd32be(ip + 16) == kPi5IpBe) {
        const uint16_t ipLen = rd16be(ip + 2);
        if (ipLen >= ihl + 8 && 14 + ipLen <= len && ip[ihl] == 8) {
            uint8_t rep[1518];
            if (14 + ipLen <= sizeof(rep)) {
                memcpy(rep, pkt, 14 + ipLen);
                memcpy(rep + 0, pkt + 6, 6);
                memcpy(rep + 6, gEth.mac, 6);
                uint8_t *rip = rep + 14;
                wr32be(rip + 12, kPi5IpBe);
                wr32be(rip + 16, rd32be(ip + 12));
                wr16be(rip + 10, 0);
                wr16be(rip + 10, ipv4Checksum(rip, ihl));
                uint8_t *icmp = rip + ihl;
                icmp[0] = 0; /* Echo Reply */
                wr16be(icmp + 2, 0);
                wr16be(icmp + 2, ipv4Checksum(icmp, ipLen - ihl));
                rp1EthSendRaw(rep, 14 + ipLen);
            }
        }
        return;
    }

    /* 3. Live UDP Framebuffer Screenshot Server on UDP port 9999:
     *    Request:  "RVSS" (4B) + u16 start_row + u16 row_count (0 = all rows)
     *    Response: 4 packets per row ("RVFR" + u16 w + u16 h + u16 row + u16 sub + u32 seq + 1024B BGRA) */
    if (ip[9] != 17) return;
    const uint8_t *udp = ip + ihl;
    const uint16_t srcPort = rd16be(udp + 0);
    const uint16_t dstPort = rd16be(udp + 2);
    const uint16_t udpLen  = rd16be(udp + 4);
    if (dstPort != 9999 || udpLen < 16 || 14 + ihl + udpLen > len) return;
    const uint8_t *pay = udp + 8;
    const uint32_t dstIp = rd32be(ip + 12);
    const uint8_t *dstMac = pkt + 6;
    if (memcmp(pay, "RVKY", 4) == 0 && udpLen >= 16) {
        const uint8_t keyCode = pay[4];
        const bool down = (pay[5] != 0);
        if (gPi5Kbd) {
            gPi5Kbd->injectKey(keyCode, down);
        }
        const uint8_t ok[4] = { 'R', 'V', 'O', 'K' };
        rp1EthSendUdp(dstMac, dstIp, srcPort, 9999, ok, 4);
        return;
    }
    if (memcmp(pay, "RVMS", 4) == 0 && udpLen >= 18) {
        const int16_t dx = static_cast<int16_t>(rd16be(pay + 4));
        const int16_t dy = static_cast<int16_t>(rd16be(pay + 6));
        const uint8_t buttons = pay[8];
        if (gPi5Mouse) {
            gPi5Mouse->injectMove(dx, dy, buttons);
        }
        const uint8_t ok[4] = { 'R', 'V', 'O', 'K' };
        rp1EthSendUdp(dstMac, dstIp, srcPort, 9999, ok, 4);
        return;
    }
    if (memcmp(pay, "RVSS", 4) != 0) return;

    rp1EthEnsureFbMapped();
    if (!gEth.fb.bytes || !gEth.fbW || !gEth.fbH) {
        IOLog("RAVYN PI5 RP1-ETH: screenshot req received but framebuffer unavailable\n");
        return;
    }

    const uint16_t reqStart = rd16be(pay + 4);
    uint16_t reqCount = rd16be(pay + 6);
    if (reqCount == 0 || reqStart + reqCount > gEth.fbH)
        reqCount = (reqStart < gEth.fbH) ? static_cast<uint16_t>(gEth.fbH - reqStart) : 0;

    const uint32_t seq = ++gEth.frameSeq;
    const uint32_t rowBytes = gEth.fbW * 4u;
    const uint16_t subsPerRow = static_cast<uint16_t>((rowBytes + 1023u) / 1024u);

    uint8_t resp[16 + 1024];
    memcpy(resp + 0, "RVFR", 4);
    wr16be(resp + 4, static_cast<uint16_t>(gEth.fbW));
    wr16be(resp + 6, static_cast<uint16_t>(gEth.fbH));
    wr32be(resp + 12, seq);

    for (uint16_t r = 0; r < reqCount; ++r) {
        const uint16_t row = static_cast<uint16_t>(reqStart + r);
        const uint8_t *srcRow = gEth.fb.bytes + static_cast<size_t>(row) * gEth.fbPitch;
        wr16be(resp + 8, row);
        for (uint16_t sub = 0; sub < subsPerRow; ++sub) {
            const uint32_t off = static_cast<uint32_t>(sub) * 1024u;
            const uint16_t chunk = static_cast<uint16_t>((rowBytes - off > 1024u) ? 1024u : (rowBytes - off));
            wr16be(resp + 10, sub);
            memcpy(resp + 16, srcRow + off, chunk);
            rp1EthSendUdp(dstMac, dstIp, srcPort, 9999, resp, static_cast<uint16_t>(16 + chunk));
            /* Gentle 40us pacing so host UDP socket never overflows on 3,072-packet bursts */
            IODelay(40);
        }
    }
    if (seq <= 6) IOLog("RAVYN PI5 RP1-ETH: streamed live framebuffer rows %u..%u (seq=%u, %ux%u) over 1Gbps Ethernet!\n",
          reqStart, static_cast<uint32_t>(reqStart + reqCount - 1), seq, gEth.fbW, gEth.fbH);
}

/* BSD `en0` KPI callbacks */
static errno_t rp1IfOutput(ifnet_t ifp, mbuf_t m) {
    (void)ifp;
    if (!m) return 0;
    const size_t total = mbuf_pkthdr_len(m);
    if (total >= 14 && total <= 1518) {
        uint8_t tmp[1518];
        if (mbuf_copydata(m, 0, total, tmp) == 0) {
            rp1EthSendRaw(tmp, static_cast<uint32_t>(total));
        }
    }
    mbuf_freem(m);
    return 0;
}

static errno_t rp1IfIoctl(ifnet_t ifp, unsigned long cmd, void *data) {
    return ether_ioctl(ifp, static_cast<uint32_t>(cmd), data);
}

static errno_t rp1IfSetBpfTap(ifnet_t, bpf_tap_mode, bpf_packet_func) {
    return 0;
}

static void rp1IfDetached(ifnet_t) {}

static uint16_t rp1MdioRead(uint8_t phy, uint8_t reg) {
    /* Cadence GEM MAN (+0x34): SOF=1(30), RW=2(28,read), PHYA(23), REGA(18), MUST10=2(16) */
    for (int i = 0; i < 10000 && !(mmioRead32(gEth.mmio.reg, 0x008) & (1u << 2)); ++i) IODelay(2);
    uint32_t cmd = (1u << 30) | (2u << 28) | (uint32_t(phy & 0x1Fu) << 23) |
                   (uint32_t(reg & 0x1Fu) << 18) | (2u << 16);
    mmioWrite32(gEth.mmio.reg, 0x034, cmd);
    for (int i = 0; i < 10000 && !(mmioRead32(gEth.mmio.reg, 0x008) & (1u << 2)); ++i) IODelay(2);
    return static_cast<uint16_t>(mmioRead32(gEth.mmio.reg, 0x034) & 0xFFFFu);
}

static void rp1MdioWrite(uint8_t phy, uint8_t reg, uint16_t val) {
    for (int i = 0; i < 10000 && !(mmioRead32(gEth.mmio.reg, 0x008) & (1u << 2)); ++i) IODelay(2);
    uint32_t cmd = (1u << 30) | (1u << 28) | (uint32_t(phy & 0x1Fu) << 23) |
                   (uint32_t(reg & 0x1Fu) << 18) | (2u << 16) | val;
    mmioWrite32(gEth.mmio.reg, 0x034, cmd);
    for (int i = 0; i < 10000 && !(mmioRead32(gEth.mmio.reg, 0x008) & (1u << 2)); ++i) IODelay(2);
}

static void rp1EthSendGratuitousArp() {
    uint8_t pkt[60];
    bzero(pkt, sizeof(pkt));
    memset(pkt + 0, 0xFF, 6);
    memcpy(pkt + 6, gEth.mac, 6);
    wr16be(pkt + 12, 0x0806);
    uint8_t *a = pkt + 14;
    wr16be(a + 0, 1);
    wr16be(a + 2, 0x0800);
    a[4] = 6; a[5] = 4;
    wr16be(a + 6, 1); /* ARP Request / Announcement */
    memcpy(a + 8, gEth.mac, 6);
    wr32be(a + 14, kPi5IpBe);
    memset(a + 18, 0, 6);
    wr32be(a + 24, kPi5IpBe);
    rp1EthSendRaw(pkt, 42);
}

static void rp1EthPollLoop(void *) {
    IOLog("RAVYN PI5 RP1-ETH: RX/TX polling thread active (MAC=%02x:%02x:%02x:%02x:%02x:%02x, UDP SS :9999)\n",
          gEth.mac[0], gEth.mac[1], gEth.mac[2], gEth.mac[3], gEth.mac[4], gEth.mac[5]);

    rp1EthSendGratuitousArp();
    uint32_t tick = 0;
    uint32_t diagPrints = 0;

    for (;;) {
        int handled = 0;
        while (handled < 32) {
            const uint32_t idx = gEth.rxIdx;
            __asm__ volatile("dsb sy" ::: "memory");
            const uint32_t addrLo = gEth.rxRing[idx].addr_lo;
            if ((addrLo & 1u) == 0)
                break; /* still owned by GEM */

            const uint32_t status = gEth.rxRing[idx].ctrl;
            const uint32_t pktLen = status & 0x1FFFu;
            const bool valid = ((status & ((1u << 14) | (1u << 15))) == ((1u << 14) | (1u << 15))) &&
                               pktLen >= 14 && pktLen <= 1536;

            if (valid) {
                uint8_t rxTmp[1536];
                dmaCopyFrom(rxTmp, gEth.rxBufBase + idx * kBufStride, pktLen);
                gEth.rxPackets++;
                rp1EthHandleControlPacket(rxTmp, pktLen);

                /* Deliver packet to macOS BSD `en0` stack (always use 2048B cluster mbuf!) */
                if (gEth.ifp && pktLen <= 1536) {
                    mbuf_t m = nullptr;
                    if (mbuf_getpacket(MBUF_DONTWAIT, &m) == 0 && m) {
                        void *hdr = mbuf_data(m);
                        memcpy(hdr, rxTmp, pktLen);
                        mbuf_setlen(m, pktLen);
                        mbuf_pkthdr_setlen(m, pktLen);
                        mbuf_pkthdr_setrcvif(m, gEth.ifp);
                        mbuf_pkthdr_setheader(m, hdr);
                        mbuf_adj(m, ETHER_HDR_LEN);
                        if (ifnet_input(gEth.ifp, m, nullptr) != 0)
                            mbuf_freem(m);
                    }
                }
            }

            /* Return RX descriptor to GEM */
            gEth.rxRing[idx].ctrl = 0;
            __asm__ volatile("dsb sy" ::: "memory");
            gEth.rxRing[idx].addr_lo = static_cast<uint32_t>(kEthDmaPhys + 0x4000u + idx * kBufStride) |
                                       ((idx == kRxRingLen - 1) ? 2u : 0u);
            __asm__ volatile("dsb sy" ::: "memory");

            gEth.rxIdx = (idx + 1) % kRxRingLen;
            handled++;
        }

        /* Clear RX status bits if GEM reported buffer-not-available / overrun */
        const uint32_t rsr = mmioRead32(gEth.mmio.reg, 0x020);
        if (rsr)
            mmioWrite32(gEth.mmio.reg, 0x020, rsr);

        if (++tick >= 1500) { /* ~3 s */
            tick = 0;
            if (diagPrints < 2) {
                diagPrints++;
                const uint32_t ncr   = mmioRead32(gEth.mmio.reg, 0x000);
                const uint32_t tsr   = mmioRead32(gEth.mmio.reg, 0x014);
                const uint32_t rbqp  = mmioRead32(gEth.mmio.reg, 0x018);
                const uint32_t tbqp  = mmioRead32(gEth.mmio.reg, 0x01C);
                const uint32_t txOk  = mmioRead32(gEth.mmio.reg, 0x108);
                const uint32_t rxOk  = mmioRead32(gEth.mmio.reg, 0x158);
                const uint32_t rxRes = mmioRead32(gEth.mmio.reg, 0x1A0);
                IOLog("RAVYN PI5 RP1-ETH DIAG#%u: NCR=0x%x TSR=0x%x RSR=0x%x TX_OK=%u RX_OK=%u RX_RES=%u RBQP=0x%08x TBQP=0x%08x rx0=%08x/%08x tx0=%08x/%08x sw=%llu/%llu\n",
                      diagPrints, ncr, tsr, rsr, txOk, rxOk, rxRes, rbqp, tbqp,
                      gEth.rxRing[0].addr_lo, gEth.rxRing[0].ctrl,
                      gEth.txRing[0].addr_lo, gEth.txRing[0].ctrl,
                      gEth.rxPackets, gEth.txPackets);
                if (gEth.rxPackets == 0)
                    rp1EthSendGratuitousArp();
            }
        }

        IOSleep(handled > 0 ? 1 : 2);
    }
}

static bool rp1EthInit() {
    if (!gEth.mmio.init(kRp1EthPhys, kRp1EthSize, true)) {
        IOLog("RAVYN PI5 RP1-ETH: failed to map MMIO 0x%llx\n", kRp1EthPhys);
        return false;
    }
    if (!gEth.dma.init(kEthDmaPhys, kEthDmaSize, true)) {
        IOLog("RAVYN PI5 RP1-ETH: failed to map DMA pool 0x%llx\n", kEthDmaPhys);
        return false;
    }

    const uint32_t ncr0   = mmioRead32(gEth.mmio.reg, 0x000);
    const uint32_t ncfgr0 = mmioRead32(gEth.mmio.reg, 0x004);
    const uint32_t nsr0   = mmioRead32(gEth.mmio.reg, 0x008);
    const uint32_t dcfgr0 = mmioRead32(gEth.mmio.reg, 0x010);
    const uint32_t sab1   = mmioRead32(gEth.mmio.reg, 0x088);
    const uint32_t sat1   = mmioRead32(gEth.mmio.reg, 0x08C);
    const uint32_t mid    = mmioRead32(gEth.mmio.reg, 0x0FC);
    const uint32_t rbqpHi0 = mmioRead32(gEth.mmio.reg, 0x4D4);
    const uint32_t tbqpHi0 = mmioRead32(gEth.mmio.reg, 0x4C8);
    const uint32_t rbqpLo0 = mmioRead32(gEth.mmio.reg, 0x018);
    const uint32_t tbqpLo0 = mmioRead32(gEth.mmio.reg, 0x01C);

    IOLog("RAVYN PI5 RP1-ETH: GEM MID=0x%08x NCR=0x%08x NCFGR=0x%08x NSR=0x%08x DCFGR=0x%08x RBQP=%08x:%08x TBQP=%08x:%08x\n",
          mid, ncr0, ncfgr0, nsr0, dcfgr0, rbqpHi0, rbqpLo0, tbqpHi0, tbqpLo0);

    if (mid == 0xFFFFFFFFu || mid == 0) {
        IOLog("RAVYN PI5 RP1-ETH: RP1 GEM not responding (check pciex4_reset=0)\n");
        return false;
    }

    if (sab1 != 0 || (sat1 & 0xFFFFu) != 0) {
        gEth.mac[0] = static_cast<uint8_t>(sab1 & 0xFFu);
        gEth.mac[1] = static_cast<uint8_t>((sab1 >> 8) & 0xFFu);
        gEth.mac[2] = static_cast<uint8_t>((sab1 >> 16) & 0xFFu);
        gEth.mac[3] = static_cast<uint8_t>((sab1 >> 24) & 0xFFu);
        gEth.mac[4] = static_cast<uint8_t>(sat1 & 0xFFu);
        gEth.mac[5] = static_cast<uint8_t>((sat1 >> 8) & 0xFFu);
    }

    gEth.txLock = IOLockAlloc();
    if (!gEth.txLock) return false;

    /* Halt TX/RX cleanly while reprogramming descriptor rings (preserve PHY & RGMII link!) */
    mmioWrite32(gEth.mmio.reg, 0x000, (1u << 4) | (1u << 5)); /* MGT_EN + CLRSTAT, TX/RX off */
    mmioWrite32(gEth.mmio.reg, 0x02C, 0xFFFFFFFFu); /* mask all interrupts (polling) */
    mmioWrite32(gEth.mmio.reg, 0x014, 0xFFFFFFFFu); /* clear TSR */
    mmioWrite32(gEth.mmio.reg, 0x020, 0xFFFFFFFFu); /* clear RSR */
    (void)mmioRead32(gEth.mmio.reg, 0x024);         /* clear ISR */

    /* Inspect BCM54213PE PHY @ MDIO addr 1 (read BMSR twice because bit 2 is latch-low) */
    const uint16_t phyBmcr = rp1MdioRead(1, 0);
    (void)rp1MdioRead(1, 1);
    const uint16_t phyBmsr = rp1MdioRead(1, 1);
    const uint16_t phyId1  = rp1MdioRead(1, 2);
    const uint16_t phyId2  = rp1MdioRead(1, 3);
    IOLog("RAVYN PI5 RP1-ETH: BCM54213PE PHY1 BMCR=0x%04x BMSR=0x%04x ID=%04x:%04x TXBD=0x%x RXBD=0x%x\n",
          phyBmcr, phyBmsr, phyId1, phyId2,
          mmioRead32(gEth.mmio.reg, 0x4CC), mmioRead32(gEth.mmio.reg, 0x4D0));
    if (phyBmcr & (1u << 11)) {
        rp1MdioWrite(1, 0, static_cast<uint16_t>(phyBmcr & ~(1u << 11)));
    }

    /* Ensure standard 16-byte 64-bit descriptors (no PTP timestamp extension) */
    mmioWrite32(gEth.mmio.reg, 0x4CC, 0);
    mmioWrite32(gEth.mmio.reg, 0x4D0, 0);

    /* Preserve EEPROM's working 1Gbps RGMII-ID NCFGR & 64-bit DMA DCFGR (2048B RX bufs) */
    const uint32_t dcfgr = (dcfgr0 ? dcfgr0 : 0x4020071Fu) | (1u << 30); /* 64-bit desc mode */
    mmioWrite32(gEth.mmio.reg, 0x010, dcfgr);
    /* Keep broadcast ON, keep 1000Mbps FD RGMII from EEPROM, enable COPY_ALL (bit 4) */
    const uint32_t ncfgr = (ncfgr0 ? ncfgr0 : 0x00d40502u) | (1u << 4);
    mmioWrite32(gEth.mmio.reg, 0x004, ncfgr);
    /* Program our Pi 5 hardware MAC into SPEC_ADDR1_BOT/TOP */
    const uint32_t macBot = uint32_t(gEth.mac[0]) | (uint32_t(gEth.mac[1]) << 8) |
                            (uint32_t(gEth.mac[2]) << 16) | (uint32_t(gEth.mac[3]) << 24);
    const uint32_t macTop = uint32_t(gEth.mac[4]) | (uint32_t(gEth.mac[5]) << 8);
    mmioWrite32(gEth.mmio.reg, 0x088, macBot);
    mmioWrite32(gEth.mmio.reg, 0x08C, macTop);

    /* Zero DMA pool safely (no dc zva!) and set up 64-entry 16-byte RX/TX descriptor rings */
    dmaZero(gEth.dma.bytes, 0x8000);
    gEth.rxRing = reinterpret_cast<volatile GemDesc64 *>(gEth.dma.bytes + 0x0000);
    gEth.txRing = reinterpret_cast<volatile GemDesc64 *>(gEth.dma.bytes + 0x1000);
    gEth.rxBufBase = gEth.dma.bytes + 0x4000;
    gEth.txBufBase = gEth.dma.bytes + 0x44000;

    /* Match EEPROM's exact working RBQP_HI (0x00000000 on Pi 5 RP1 32-bit inbound window) */
    const uint32_t dmaHi = rbqpHi0;
    for (uint32_t i = 0; i < kRxRingLen; ++i) {
        gEth.rxRing[i].addr_lo = static_cast<uint32_t>(kEthDmaPhys + 0x4000u + i * kBufStride) |
                                 ((i == kRxRingLen - 1) ? 2u : 0u);
        gEth.rxRing[i].ctrl = 0;
        gEth.rxRing[i].addr_hi = dmaHi;
        gEth.rxRing[i].rsvd = 0;
    }
    for (uint32_t i = 0; i < kTxRingLen; ++i) {
        gEth.txRing[i].addr_lo = static_cast<uint32_t>(kEthDmaPhys + 0x44000u + i * kBufStride);
        gEth.txRing[i].ctrl = (1u << 31) | ((i == kTxRingLen - 1) ? (1u << 30) : 0u);
        gEth.txRing[i].addr_hi = dmaHi;
        gEth.txRing[i].rsvd = 0;
    }
    __asm__ volatile("dsb sy" ::: "memory");

    /* Program RX/TX queue base pointers with RP1 PCIe inbound high address (0x10) */
    mmioWrite32(gEth.mmio.reg, 0x4D4, dmaHi); /* RBQP_HI */
    mmioWrite32(gEth.mmio.reg, 0x4C8, dmaHi); /* TBQP_HI */
    mmioWrite32(gEth.mmio.reg, 0x018, static_cast<uint32_t>(kEthDmaPhys + 0x0000u));
    mmioWrite32(gEth.mmio.reg, 0x01C, static_cast<uint32_t>(kEthDmaPhys + 0x1000u));
    IOLog("RAVYN PI5 RP1-ETH: rings programmed with RP1 DMA_HI=0x%08x (RBQP=%08x:%08x TBQP=%08x:%08x)\n",
          dmaHi, dmaHi, static_cast<uint32_t>(kEthDmaPhys), dmaHi, static_cast<uint32_t>(kEthDmaPhys + 0x1000u));

    /* Enable RX + TX + MGT */
    mmioWrite32(gEth.mmio.reg, 0x000, (1u << 2) | (1u << 3) | (1u << 4));
    gEth.online = true;

    /* Register native macOS BSD `en0` Gigabit Ethernet interface */
    struct ifnet_init_params params = {};
    params.name = "en";
    params.unit = 0;
    params.type = IFT_ETHER;
    params.family = IFNET_FAMILY_ETHERNET;
    params.output = rp1IfOutput;
    params.demux = ether_demux;
    params.add_proto = ether_add_proto;
    params.del_proto = ether_del_proto;
    params.check_multi = ether_check_multi;
    params.framer = ether_frameout;
    params.softc = &gEth;
    params.ioctl = rp1IfIoctl;
    params.set_bpf_tap = rp1IfSetBpfTap;
    params.detach = rp1IfDetached;
    static const uint8_t bcast[6] = { 0xff, 0xff, 0xff, 0xff, 0xff, 0xff };
    params.broadcast_addr = bcast;
    params.broadcast_len = 6;

    errno_t err = ifnet_allocate(&params, &gEth.ifp);
    if (err == 0 && gEth.ifp) {
        ifnet_set_mtu(gEth.ifp, ETHERMTU);
        ifnet_set_addrlen(gEth.ifp, ETHER_ADDR_LEN);
        ifnet_set_hdrlen(gEth.ifp, ETHER_HDR_LEN);
        ifnet_set_baudrate(gEth.ifp, 1000000000ULL);
        ifnet_set_offload(gEth.ifp, 0);
        ifnet_set_flags(gEth.ifp, IFF_BROADCAST | IFF_SIMPLEX | IFF_MULTICAST | IFF_UP | IFF_RUNNING, 0xFFFF);

        struct sockaddr_dl ll = {};
        ll.sdl_len = sizeof(ll);
        ll.sdl_family = AF_LINK;
        ll.sdl_type = IFT_ETHER;
        ll.sdl_alen = ETHER_ADDR_LEN;
        memcpy(LLADDR(&ll), gEth.mac, ETHER_ADDR_LEN);
        err = ifnet_attach(gEth.ifp, &ll);
        if (err == 0) {
            ether_attach_inet(gEth.ifp, PF_INET);
            ether_attach_inet6(gEth.ifp, PF_INET6);
            IOLog("RAVYN PI5 RP1-ETH: attached native macOS BSD interface en0 (1Gbps, MAC %02x:%02x:%02x:%02x:%02x:%02x)\n",
                  gEth.mac[0], gEth.mac[1], gEth.mac[2], gEth.mac[3], gEth.mac[4], gEth.mac[5]);
        } else {
            IOLog("RAVYN PI5 RP1-ETH: ifnet_attach failed err=%d (UDP screenshot server still active)\n", err);
            gEth.ifp = nullptr;
        }
    } else {
        IOLog("RAVYN PI5 RP1-ETH: ifnet_allocate failed err=%d (UDP screenshot server still active)\n", err);
    }

    IOCreateThread(rp1EthPollLoop, nullptr);
    return true;
}

/* =========================================================================
 * 2. RP1 USB 3.0 xHCI Host Controllers (Synopsys DWC3 @ 0x1c00200000 & 0x1c00300000)
 *    Full Command/Event Ring DMA + Enable/Disable Slot Verification + Hotplug/HID Enumerator
 * ========================================================================= */
struct Rp1XhciCtrl {
    int idx = 0;
    uint64_t phys = 0;
    uint64_t dmaPa = 0;
    MappedRegion reg;
    MappedRegion dma;
    uint32_t opBase = 0;
    uint32_t dbOff = 0;
    uint32_t rtsOff = 0;
    uint32_t maxSlots = 0;
    uint32_t maxPorts = 0;
    uint32_t cmdIdx = 0;
    uint32_t cmdCycle = 1;
    uint32_t evIdx = 0;
    uint32_t evCycle = 1;
    bool online = false;
    bool portEnumerated[16] = {};
};

static Rp1XhciCtrl gXhci[2];

static bool xhciSubmitCmd(Rp1XhciCtrl &x, uint32_t d0, uint32_t d1, uint32_t d2, uint32_t d3,
                          uint32_t *outCompCode, uint32_t *outSlotId) {
    volatile uint32_t *cmdRing = reinterpret_cast<volatile uint32_t *>(x.dma.bytes + 0x1000);
    volatile uint32_t *evRing  = reinterpret_cast<volatile uint32_t *>(x.dma.bytes + 0x3000);
    const uint32_t ci = x.cmdIdx;
    cmdRing[ci * 4 + 0] = d0;
    cmdRing[ci * 4 + 1] = d1;
    cmdRing[ci * 4 + 2] = d2;
    __asm__ volatile("dsb sy" ::: "memory");
    cmdRing[ci * 4 + 3] = (d3 & ~1u) | x.cmdCycle;
    __asm__ volatile("dsb sy" ::: "memory");
    x.cmdIdx = (ci + 1) % 63u;
    if (x.cmdIdx == 0) {
        /* Link TRB back to ring start with Toggle Cycle */
        cmdRing[63 * 4 + 0] = static_cast<uint32_t>(x.dmaPa + 0x1000);
        cmdRing[63 * 4 + 1] = kRp1DmaAddrHi;
        cmdRing[63 * 4 + 2] = 0;
        cmdRing[63 * 4 + 3] = (6u << 10) | (1u << 1) | x.cmdCycle;
        x.cmdCycle ^= 1u;
    }

    mmioWrite32(x.reg.reg, x.dbOff + 0x00, 0u); /* Host Controller Doorbell 0 */

    for (int wait = 0; wait < 200; ++wait) {
        __asm__ volatile("dsb sy" ::: "memory");
        const uint32_t ei = x.evIdx;
        const uint32_t ev3 = evRing[ei * 4 + 3];
        if ((ev3 & 1u) == x.evCycle) {
            const uint32_t ev2 = evRing[ei * 4 + 2];
            const uint32_t trbType = (ev3 >> 10) & 0x3Fu;
            x.evIdx = (ei + 1) % 64u;
            if (x.evIdx == 0) x.evCycle ^= 1u;
            const uint32_t ir0 = x.rtsOff + 0x20u;
            mmioWrite32(x.reg.reg, ir0 + 0x18, static_cast<uint32_t>(x.dmaPa + 0x3000 + x.evIdx * 16u) | (1u << 3));
            mmioWrite32(x.reg.reg, ir0 + 0x1C, kRp1DmaAddrHi);
            if (trbType == 33u) { /* Command Completion Event */
                if (outCompCode) *outCompCode = (ev2 >> 24) & 0xFFu;
                if (outSlotId) *outSlotId = (ev3 >> 24) & 0xFFu;
                return ((ev2 >> 24) & 0xFFu) == 1u;
            }
        }
        IOSleep(1);
    }
    return false;
}

static bool xhciWaitTransferEvent(Rp1XhciCtrl &x, uint32_t *outCompCode) {
    volatile uint32_t *evRing = reinterpret_cast<volatile uint32_t *>(x.dma.bytes + 0x3000);
    for (int wait = 0; wait < 300; ++wait) {
        __asm__ volatile("dsb sy" ::: "memory");
        const uint32_t ei = x.evIdx;
        const uint32_t ev3 = evRing[ei * 4 + 3];
        if ((ev3 & 1u) == x.evCycle) {
            const uint32_t ev2 = evRing[ei * 4 + 2];
            const uint32_t trbType = (ev3 >> 10) & 0x3Fu;
            x.evIdx = (ei + 1) % 64u;
            if (x.evIdx == 0) x.evCycle ^= 1u;
            const uint32_t ir0 = x.rtsOff + 0x20u;
            mmioWrite32(x.reg.reg, ir0 + 0x18, static_cast<uint32_t>(x.dmaPa + 0x3000 + x.evIdx * 16u) | (1u << 3));
            mmioWrite32(x.reg.reg, ir0 + 0x1C, kRp1DmaAddrHi);
            if (trbType == 32u) { /* Transfer Event */
                if (outCompCode) *outCompCode = (ev2 >> 24) & 0xFFu;
                const uint32_t cc = (ev2 >> 24) & 0xFFu;
                return (cc == 1u || cc == 13u); /* Success or Short Packet */
            }
        }
        IOSleep(1);
    }
    return false;
}

static void xhciEnumeratePort(Rp1XhciCtrl &x, uint32_t portNum) {
    /* Reset port (PR=1) and wait for Port Enabled (PED=1) */
    const uint32_t portOff = x.opBase + 0x400u + (portNum - 1u) * 0x10u;
    uint32_t sc = mmioRead32(x.reg.reg, portOff);
    mmioWrite32(x.reg.reg, portOff, (sc & 0x0E00C3E0u) | (1u << 4) | (1u << 9)); /* PR | PP */
    IOSleep(60);
    for (int i = 0; i < 100; ++i) {
        sc = mmioRead32(x.reg.reg, portOff);
        if (!(sc & (1u << 4)) && (sc & 2u)) break;
        IOSleep(5);
    }
    const uint32_t speed = (sc >> 10) & 0xFu;
    if (!(sc & 2u)) {
        IOLog("RAVYN PI5 RP1-USB%d: port %u reset did not enable (PORTSC=0x%08x)\n", x.idx, portNum, sc);
        return;
    }

    uint32_t cc = 0, slotId = 0;
    if (!xhciSubmitCmd(x, 0, 0, 0, (9u << 10), &cc, &slotId) || slotId == 0 || slotId > 16) {
        IOLog("RAVYN PI5 RP1-USB%d: port %u EnableSlot failed cc=%u slot=%u\n", x.idx, portNum, cc, slotId);
        return;
    }

    /* Per-slot DMA layout inside x.dmaPa + 0x10000 + (slotId-1)*0x4000:
     *   +0x0000: Output Device Context (2048B)
     *   +0x1000: Input Context (2048B)
     *   +0x2000: EP0 Transfer Ring (1024B)
     *   +0x3000: Control Data Buffer (1024B) */
    const uint32_t slotOff = 0x10000u + (slotId - 1u) * 0x4000u;
    const uint64_t slotPa  = x.dmaPa + slotOff;
    dmaZero(x.dma.bytes + slotOff, 0x4000);

    volatile uint64_t *dcbaa = reinterpret_cast<volatile uint64_t *>(x.dma.bytes);
    dcbaa[slotId] = slotPa + 0x0000ULL;

    const uint32_t mps = (speed == 4u) ? 512u : ((speed == 3u) ? 64u : 8u);
    /* Input Control Context (+0x1000): Add A0 (Slot) + A1 (EP0) */
    volatile uint32_t *ic = reinterpret_cast<volatile uint32_t *>(x.dma.bytes + slotOff + 0x1000);
    ic[1] = 0x03u; /* A0 | A1 */
    /* Slot Context (+0x1020): ContextEntries=1, Speed, RootHubPort=portNum */
    ic[8 + 0] = (1u << 27) | (speed << 20);
    ic[8 + 1] = (portNum << 16);
    /* EP0 Context (+0x1040): CErr=3, EPType=Control(4), MPS, TRDeq=EP0Ring|DCS=1, AvgTRBLen=8 */
    ic[16 + 1] = (3u << 1) | (4u << 3) | (mps << 16);
    ic[16 + 2] = static_cast<uint32_t>(slotPa + 0x2000u) | 1u;
    ic[16 + 3] = kRp1DmaAddrHi;
    ic[16 + 4] = 8u;
    __asm__ volatile("dsb sy" ::: "memory");

    if (!xhciSubmitCmd(x, static_cast<uint32_t>(slotPa + 0x1000u), kRp1DmaAddrHi, 0,
                       (11u << 10) | (slotId << 24), &cc, nullptr)) {
        IOLog("RAVYN PI5 RP1-USB%d: port %u slot %u AddressDevice failed cc=%u\n", x.idx, portNum, slotId, cc);
        return;
    }

    /* Send GET_DESCRIPTOR(Device, 18 bytes) on EP0 Transfer Ring */
    volatile uint32_t *ep0 = reinterpret_cast<volatile uint32_t *>(x.dma.bytes + slotOff + 0x2000);
    /* TRB 0: Setup Stage (bmReq=0x80, bReq=6, wVal=0x0100, wIdx=0, wLen=18) */
    ep0[0] = 0x01000680u;
    ep0[1] = 0x00120000u;
    ep0[2] = 8u;
    ep0[3] = (2u << 10) | (1u << 6) | (3u << 16) | 1u; /* Setup | IDT | TRT=IN(3) | Cycle */
    /* TRB 1: Data Stage IN -> +0x3000 */
    ep0[4] = static_cast<uint32_t>(slotPa + 0x3000u);
    ep0[5] = kRp1DmaAddrHi;
    ep0[6] = 18u;
    ep0[7] = (3u << 10) | (1u << 16) | 1u; /* Data | DIR=IN | Cycle */
    /* TRB 2: Status Stage OUT + IOC */
    ep0[8]  = 0;
    ep0[9]  = 0;
    ep0[10] = 0;
    ep0[11] = (4u << 10) | (1u << 5) | 1u; /* Status | IOC | Cycle */
    __asm__ volatile("dsb sy" ::: "memory");

    mmioWrite32(x.reg.reg, x.dbOff + slotId * 4u, 1u); /* Ring Doorbell for slotId, EP0 (target=1) */
    uint32_t xferCc = 0;
    if (xhciWaitTransferEvent(x, &xferCc)) {
        uint8_t devDesc[18] = {};
        dmaCopyFrom(devDesc, x.dma.bytes + slotOff + 0x3000, 18);
        const uint16_t vid = uint16_t(devDesc[8]) | (uint16_t(devDesc[9]) << 8);
        const uint16_t pid = uint16_t(devDesc[10]) | (uint16_t(devDesc[11]) << 8);
        const uint16_t bcd = uint16_t(devDesc[2]) | (uint16_t(devDesc[3]) << 8);
        IOLog("RAVYN PI5 RP1-USB%d: ENUMERATED USB DEVICE! port=%u slot=%u speed=%u VID=0x%04x PID=0x%04x class=%02x:%02x:%02x USB=%x.%02x\n",
              x.idx, portNum, slotId, speed, vid, pid, devDesc[4], devDesc[5], devDesc[6], bcd >> 8, bcd & 0xFFu);
    } else {
        IOLog("RAVYN PI5 RP1-USB%d: port %u slot %u GET_DESCRIPTOR timeout/err cc=%u\n", x.idx, portNum, slotId, xferCc);
    }
}

static void rp1UsbHotplugThread(void *) {
    for (;;) {
        for (int c = 0; c < 2; ++c) {
            Rp1XhciCtrl &x = gXhci[c];
            if (!x.online) continue;
            for (uint32_t p = 1; p <= x.maxPorts && p < 16; ++p) {
                const uint32_t sc = mmioRead32(x.reg.reg, x.opBase + 0x400u + (p - 1u) * 0x10u);
                const bool connected = (sc & 1u) != 0;
                if (connected && !x.portEnumerated[p]) {
                    x.portEnumerated[p] = true;
                    IOLog("RAVYN PI5 RP1-USB%d: HOTPLUG DETECTED on port %u (PORTSC=0x%08x)\n", c, p, sc);
                    xhciEnumeratePort(x, p);
                } else if (!connected && x.portEnumerated[p]) {
                    x.portEnumerated[p] = false;
                    IOLog("RAVYN PI5 RP1-USB%d: device disconnected from port %u\n", c, p);
                }
            }
        }
        IOSleep(1000);
    }
}

static void rp1UsbProbeController(int idx, uint64_t phys) {
    Rp1XhciCtrl &x = gXhci[idx];
    x.idx = idx;
    x.phys = phys;
    if (!x.reg.init(phys, kRp1UsbSize, true)) {
        IOLog("RAVYN PI5 RP1-USB%d: failed to map 0x%llx\n", idx, phys);
        return;
    }
    const uint32_t capLenVer  = mmioRead32(x.reg.reg, 0x0000);
    const uint32_t hcsparams1 = mmioRead32(x.reg.reg, 0x0004);
    const uint32_t hccparams1 = mmioRead32(x.reg.reg, 0x0010);
    const uint32_t dwc3Id     = mmioRead32(x.reg.reg, 0xC120);
    const uint32_t dwc3Gctl   = mmioRead32(x.reg.reg, 0xC110);

    x.opBase   = capLenVer & 0xFFu;
    const uint32_t hciVer = (capLenVer >> 16) & 0xFFFFu;
    x.maxSlots = hcsparams1 & 0xFFu;
    x.maxPorts = (hcsparams1 >> 24) & 0xFFu;
    x.dbOff    = mmioRead32(x.reg.reg, 0x0014) & ~0x3u;
    x.rtsOff   = mmioRead32(x.reg.reg, 0x0018) & ~0x1Fu;

    IOLog("RAVYN PI5 RP1-USB%d: PA=0x%llx DWC3_ID=0x%08x GCTL=0x%08x xHCI=v%x.%02x capLen=0x%x slots=%u ports=%u hcc1=0x%08x\n",
          idx, phys, dwc3Id, dwc3Gctl, hciVer >> 8, hciVer & 0xFFu, x.opBase, x.maxSlots, x.maxPorts, hccparams1);

    if (x.opBase == 0 || x.opBase > 0x100 || x.maxPorts == 0 || x.maxPorts > 16) {
        IOLog("RAVYN PI5 RP1-USB%d: controller not active/clocked yet\n", idx);
        return;
    }

    /* Configure DWC3 PRTCAPDIR = Host (01) in GCTL[13:12] if not already set */
    if (((dwc3Gctl >> 12) & 3u) != 1u) {
        mmioWrite32(x.reg.reg, 0xC110, (dwc3Gctl & ~(3u << 12)) | (1u << 12));
        IOSleep(10);
    }

    /* Halt & Reset xHCI controller cleanly */
    uint32_t usbcmd = mmioRead32(x.reg.reg, x.opBase + 0x00);
    mmioWrite32(x.reg.reg, x.opBase + 0x00, usbcmd & ~1u); /* RS=0 */
    for (int i = 0; i < 100 && !(mmioRead32(x.reg.reg, x.opBase + 0x04) & 1u); ++i)
        IOSleep(1);

    mmioWrite32(x.reg.reg, x.opBase + 0x00, 2u); /* HCRST */
    for (int i = 0; i < 200 && (mmioRead32(x.reg.reg, x.opBase + 0x00) & 2u); ++i)
        IOSleep(1);
    for (int i = 0; i < 200 && (mmioRead32(x.reg.reg, x.opBase + 0x04) & (1u << 11)); ++i)
        IOSleep(1); /* wait CNR=0 */

    /* Program DCBAA, Command Ring, and Event Ring in 32-bit-DMA-safe low RAM (0x04200000 + idx*0x80000) */
    x.dmaPa = kUsbDmaPhys + static_cast<uint64_t>(idx) * 0x80000ULL;
    bool noopOk = false, slotOk = false;
    uint32_t testSlot = 0, cc = 0;
    if (x.dma.init(x.dmaPa, 0x80000, true)) {
        dmaZero(x.dma.bytes, 0x10000);
        mmioWrite32(x.reg.reg, x.opBase + 0x38, (x.maxSlots > 16) ? 16 : x.maxSlots); /* CONFIG */
        mmioWrite32(x.reg.reg, x.opBase + 0x30, static_cast<uint32_t>(x.dmaPa + 0x0000)); /* DCBAAP lo */
        mmioWrite32(x.reg.reg, x.opBase + 0x34, kRp1DmaAddrHi);
        mmioWrite32(x.reg.reg, x.opBase + 0x18, static_cast<uint32_t>(x.dmaPa + 0x1000) | 1u); /* CRCR lo | RCS */
        mmioWrite32(x.reg.reg, x.opBase + 0x1C, kRp1DmaAddrHi);

        /* Event Ring Segment Table @ +0x2000 pointing to Event Ring @ +0x3000 (64 TRBs) */
        volatile uint32_t *erst = reinterpret_cast<volatile uint32_t *>(x.dma.bytes + 0x2000);
        erst[0] = static_cast<uint32_t>(x.dmaPa + 0x3000);
        erst[1] = kRp1DmaAddrHi;
        erst[2] = 64u;
        erst[3] = 0u;
        __asm__ volatile("dsb sy" ::: "memory");

        const uint32_t ir0 = x.rtsOff + 0x20u;
        mmioWrite32(x.reg.reg, ir0 + 0x08, 1u); /* ERSTSZ = 1 */
        mmioWrite32(x.reg.reg, ir0 + 0x18, static_cast<uint32_t>(x.dmaPa + 0x3000)); /* ERDP lo */
        mmioWrite32(x.reg.reg, ir0 + 0x1C, kRp1DmaAddrHi);
        mmioWrite32(x.reg.reg, ir0 + 0x10, static_cast<uint32_t>(x.dmaPa + 0x2000)); /* ERSTBA lo */
        mmioWrite32(x.reg.reg, ir0 + 0x14, kRp1DmaAddrHi);

        mmioWrite32(x.reg.reg, x.opBase + 0x00, 1u); /* Run xHCI */
        IOSleep(10);

        /* Live silicon DMA self-test: NO-OP Command TRB + EnableSlot + DisableSlot */
        noopOk = xhciSubmitCmd(x, 0, 0, 0, (23u << 10), &cc, nullptr);
        if (noopOk && xhciSubmitCmd(x, 0, 0, 0, (9u << 10), &cc, &testSlot) && testSlot > 0) {
            slotOk = xhciSubmitCmd(x, 0, 0, 0, (10u << 10) | (testSlot << 24), &cc, nullptr);
        }
        x.online = noopOk;
    }

    const uint32_t usbsts = mmioRead32(x.reg.reg, x.opBase + 0x04);
    IOLog("RAVYN PI5 RP1-USB%d: xHCI running! USBSTS=0x%08x NOOP_DMA=%s SLOT_DMA=%s(slot=%u) scanning %u root-hub ports:\n",
          idx, usbsts, noopOk ? "PASS" : "wait", slotOk ? "PASS" : "fail", testSlot, x.maxPorts);
    for (uint32_t p = 0; p < x.maxPorts; ++p) {
        const uint32_t portsc = mmioRead32(x.reg.reg, x.opBase + 0x400 + p * 0x10);
        const uint32_t speed = (portsc >> 10) & 0xFu;
        IOLog("RAVYN PI5 RP1-USB%d:   port %u PORTSC=0x%08x (CCS=%u PED=%u PP=%u speed=%u)\n",
              idx, p + 1, portsc, portsc & 1u, (portsc >> 1) & 1u, (portsc >> 9) & 1u, speed);
    }
}

/* =========================================================================
 * 3. Onboard CYW43455 Bluetooth 5.0 HCI UART (16550A @ 0x107d50c000 + GIO pin 29)
 * ========================================================================= */
static void bcm2712GpioSetHigh(MappedRegion &gio, uint32_t pin) {
    /* brcm,brcmstb-gpio bank 0: +0x04 = DATA, +0x08 = IODIR (0 = output, 1 = input) */
    uint32_t data = mmioRead32(gio.reg, 0x04);
    mmioWrite32(gio.reg, 0x04, data | (1u << pin));
    uint32_t dir = mmioRead32(gio.reg, 0x08);
    mmioWrite32(gio.reg, 0x08, dir & ~(1u << pin));
}

static void btUartPutc(volatile uint32_t *u, uint8_t c) {
    for (int i = 0; i < 50000; ++i) {
        if (mmioRead32(u, 0x14) & 0x20u) break; /* LSR.THRE */
        IODelay(2);
    }
    mmioWrite32(u, 0x00, c);
}

static bool btUartGetc(volatile uint32_t *u, uint8_t *out, uint32_t timeoutMs) {
    const uint32_t loops = timeoutMs * 20u;
    for (uint32_t i = 0; i < loops; ++i) {
        if (mmioRead32(u, 0x14) & 0x01u) { /* LSR.DR */
            *out = static_cast<uint8_t>(mmioRead32(u, 0x00) & 0xFFu);
            return true;
        }
        IODelay(50);
    }
    return false;
}

static void pi5BluetoothProbe(MappedRegion &gio) {
    MappedRegion uart;
    if (!uart.init(kBcmBtUartPhys, 0x1000, true)) {
        IOLog("RAVYN PI5 BT: failed to map uarta 0x%llx\n", kBcmBtUartPhys);
        return;
    }

    /* Power cycle BT_ON (GIO pin 29) */
    uint32_t d = mmioRead32(gio.reg, 0x04);
    mmioWrite32(gio.reg, 0x04, d & ~(1u << 29));
    uint32_t dir = mmioRead32(gio.reg, 0x08);
    mmioWrite32(gio.reg, 0x08, dir & ~(1u << 29));
    IOSleep(20);
    bcm2712GpioSetHigh(gio, 29);
    IOSleep(200);

    /* Configure 16550A (brcm,bcm7271-uart @ 96 MHz) for 115200 8N1 + auto-RTS/CTS */
    mmioWrite32(uart.reg, 0x04, 0x00); /* IER = 0 */
    mmioWrite32(uart.reg, 0x0C, 0x83); /* LCR = DLAB | 8N1 */
    mmioWrite32(uart.reg, 0x00, 52);   /* DLL = 96000000 / (16 * 115200) = 52 */
    mmioWrite32(uart.reg, 0x04, 0);    /* DLM = 0 */
    mmioWrite32(uart.reg, 0x0C, 0x03); /* LCR = 8N1 */
    mmioWrite32(uart.reg, 0x08, 0x07); /* FCR = FIFO enable + RX/TX reset */
    mmioWrite32(uart.reg, 0x10, 0x22); /* MCR = Auto-Flow-Control (AFE) | RTS */
    IOSleep(20);

    /* Drain stale RX bytes */
    uint8_t dummy;
    for (int i = 0; i < 64 && btUartGetc(uart.reg, &dummy, 1); ++i) {}

    /* Send HCI_RESET (01 03 0C 00) */
    static const uint8_t hciReset[4] = { 0x01, 0x03, 0x0C, 0x00 };
    for (uint8_t b : hciReset) btUartPutc(uart.reg, b);

    uint8_t rx[32] = {};
    int got = 0;
    while (got < 7 && btUartGetc(uart.reg, &rx[got], 400)) got++;
    IOLog("RAVYN PI5 BT: HCI_RESET rx(%d): %02x %02x %02x %02x %02x %02x %02x (LSR=0x%02x MSR=0x%02x)\n",
          got, rx[0], rx[1], rx[2], rx[3], rx[4], rx[5], rx[6],
          mmioRead32(uart.reg, 0x14) & 0xFFu, mmioRead32(uart.reg, 0x18) & 0xFFu);

    if (got >= 7 && rx[0] == 0x04 && rx[1] == 0x0E && rx[6] == 0x00) {
        /* HCI_READ_LOCAL_VERSION (01 01 10 00) */
        static const uint8_t hciVer[4] = { 0x01, 0x01, 0x10, 0x00 };
        for (uint8_t b : hciVer) btUartPutc(uart.reg, b);
        bzero(rx, sizeof(rx));
        int vgot = 0;
        while (vgot < 15 && btUartGetc(uart.reg, &rx[vgot], 400)) vgot++;
        if (vgot >= 15) {
            uint16_t mfg = uint16_t(rx[11]) | (uint16_t(rx[12]) << 8);
            uint16_t rev = uint16_t(rx[8]) | (uint16_t(rx[9]) << 8);
            IOLog("RAVYN PI5 BT: CYW43455 LIVE! HCI_Ver=0x%02x Rev=0x%04x LMP=0x%02x Mfg=0x%04x\n",
                  rx[7], rev, rx[10], mfg);
        }
        /* HCI_READ_BD_ADDR (01 09 10 00) */
        static const uint8_t hciBd[4] = { 0x01, 0x09, 0x10, 0x00 };
        for (uint8_t b : hciBd) btUartPutc(uart.reg, b);
        bzero(rx, sizeof(rx));
        int bgot = 0;
        while (bgot < 13 && btUartGetc(uart.reg, &rx[bgot], 400)) bgot++;
        if (bgot >= 13) {
            IOLog("RAVYN PI5 BT: BD_ADDR=%02x:%02x:%02x:%02x:%02x:%02x\n",
                  rx[12], rx[11], rx[10], rx[9], rx[8], rx[7]);
        }

        /* Helper lambda to send an HCI command and read its Command Complete event */
        auto hciCmd = [&](const uint8_t *cmd, size_t len, uint8_t *out, size_t maxOut) -> int {
            for (size_t i = 0; i < len; ++i) btUartPutc(uart.reg, cmd[i]);
            uint8_t hdr[3] = {};
            for (int i = 0; i < 3; ++i) {
                if (!btUartGetc(uart.reg, &hdr[i], 300)) return 0;
            }
            if (hdr[0] != 0x04) return 0;
            size_t plen = hdr[2];
            size_t gotN = 3;
            if (maxOut >= 3) { out[0] = hdr[0]; out[1] = hdr[1]; out[2] = hdr[2]; }
            for (size_t i = 0; i < plen; ++i) {
                uint8_t b = 0;
                if (!btUartGetc(uart.reg, &b, 300)) break;
                if (gotN < maxOut) out[gotN] = b;
                gotN++;
            }
            return static_cast<int>(gotN);
        };

        /* HCI_READ_LOCAL_SUPPORTED_FEATURES (0x1003) & HCI_READ_BUFFER_SIZE (0x1005) */
        uint8_t ev[64] = {};
        static const uint8_t cmdFeat[4] = { 0x01, 0x03, 0x10, 0x00 };
        if (hciCmd(cmdFeat, sizeof(cmdFeat), ev, sizeof(ev)) >= 15 && ev[6] == 0) {
            IOLog("RAVYN PI5 BT: LMP_Features=%02x%02x%02x%02x%02x%02x%02x%02x\n",
                  ev[14], ev[13], ev[12], ev[11], ev[10], ev[9], ev[8], ev[7]);
        }
        static const uint8_t cmdBuf[4] = { 0x01, 0x05, 0x10, 0x00 };
        if (hciCmd(cmdBuf, sizeof(cmdBuf), ev, sizeof(ev)) >= 14 && ev[6] == 0) {
            uint16_t aclLen = uint16_t(ev[7]) | (uint16_t(ev[8]) << 8);
            uint16_t aclNum = uint16_t(ev[10]) | (uint16_t(ev[11]) << 8);
            IOLog("RAVYN PI5 BT: HCI_Buffers ACL=%uB x %u, SCO=%uB\n", aclLen, aclNum, ev[9]);
        }
        /* HCI_LE_READ_LOCAL_SUPPORTED_FEATURES (0x2003) */
        static const uint8_t cmdLeFeat[4] = { 0x01, 0x03, 0x20, 0x00 };
        if (hciCmd(cmdLeFeat, sizeof(cmdLeFeat), ev, sizeof(ev)) >= 15 && ev[6] == 0) {
            IOLog("RAVYN PI5 BT: BLE_Features=%02x%02x%02x%02x%02x%02x%02x%02x\n",
                  ev[14], ev[13], ev[12], ev[11], ev[10], ev[9], ev[8], ev[7]);
        }

        /* Enable LE Meta Events + brief 800 ms passive BLE 5.0 advertisement scan! */
        static const uint8_t cmdEvMask[12]   = { 0x01, 0x01, 0x0C, 0x08, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x3F };
        static const uint8_t cmdLeEvMask[12] = { 0x01, 0x01, 0x20, 0x08, 0x1F, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00 };
        static const uint8_t cmdLeScanP[11]  = { 0x01, 0x0B, 0x20, 0x07, 0x00, 0x10, 0x00, 0x10, 0x00, 0x00, 0x00 };
        static const uint8_t cmdLeScanOn[6]  = { 0x01, 0x0C, 0x20, 0x02, 0x01, 0x01 };
        static const uint8_t cmdLeScanOff[6] = { 0x01, 0x0C, 0x20, 0x02, 0x00, 0x00 };
        hciCmd(cmdEvMask, sizeof(cmdEvMask), ev, sizeof(ev));
        hciCmd(cmdLeEvMask, sizeof(cmdLeEvMask), ev, sizeof(ev));
        hciCmd(cmdLeScanP, sizeof(cmdLeScanP), ev, sizeof(ev));
        if (hciCmd(cmdLeScanOn, sizeof(cmdLeScanOn), ev, sizeof(ev)) >= 7 && ev[6] == 0) {
            int bleFound = 0;
            for (int iter = 0; iter < 8 && bleFound < 6; ++iter) {
                uint8_t h0 = 0, h1 = 0, h2 = 0;
                if (!btUartGetc(uart.reg, &h0, 100)) continue;
                if (h0 != 0x04) continue;
                if (!btUartGetc(uart.reg, &h1, 50) || !btUartGetc(uart.reg, &h2, 50)) break;
                uint8_t p[256] = {};
                for (int j = 0; j < h2; ++j) {
                    if (!btUartGetc(uart.reg, &p[j], 20)) break;
                }
                if (h1 == 0x3E && h2 >= 12 && p[0] == 0x02 && p[1] >= 1) {
                    const uint8_t *addr = &p[4];
                    const int8_t rssi = static_cast<int8_t>(p[h2 - 1]);
                    bleFound++;
                    IOLog("RAVYN PI5 BT: BLE_ADV#%d addr=%02x:%02x:%02x:%02x:%02x:%02x type=%u rssi=%d dBm\n",
                          bleFound, addr[5], addr[4], addr[3], addr[2], addr[1], addr[0], p[3], rssi);
                }
            }
            hciCmd(cmdLeScanOff, sizeof(cmdLeScanOff), ev, sizeof(ev));
            IOLog("RAVYN PI5 BT: BLE 5.0 passive scan complete (%d live nearby devices heard)\n", bleFound);
        }
    }
}

/* =========================================================================
 * 4. Onboard CYW43455 802.11ac Wi-Fi SDIO (BCM2712 SDHCI mmc1 @ 0x1001100000 + GIO pin 28)
 * ========================================================================= */
static bool sdioCmd(volatile uint32_t *r, uint32_t idx, uint32_t arg, uint32_t respFlags, uint32_t *outR0) {
    for (int i = 0; i < 100000 && (mmioRead32(r, 0x24) & 1u); ++i) IODelay(2);
    mmioWrite32(r, 0x30, 0xFFFFFFFFu);
    mmioWrite32(r, 0x08, arg);
    mmioWrite32(r, 0x0C, (((idx & 0x3Fu) << 8) | (respFlags & 0xFFu)) << 16);
    for (int i = 0; i < 100000; ++i) {
        uint32_t st = mmioRead32(r, 0x30);
        if (st & 0x8000u) {
            mmioWrite32(r, 0x30, st);
            mmioWrite32(r, 0x2C, mmioRead32(r, 0x2C) | (0x06u << 24));
            for (int j = 0; j < 10000 && ((mmioRead32(r, 0x2C) >> 24) & 0x06u); ++j) IODelay(2);
            return false;
        }
        if (st & 0x01u) {
            mmioWrite32(r, 0x30, 0x01u);
            if (outR0) *outR0 = mmioRead32(r, 0x10);
            return true;
        }
        IODelay(2);
    }
    return false;
}

static bool sdioCmd52(volatile uint32_t *r, bool write, uint32_t func, uint32_t addr, uint8_t val, uint8_t *outVal) {
    uint32_t arg = (write ? (1u << 31) : 0u) | ((func & 7u) << 28) | ((addr & 0x1FFFFu) << 9) | val;
    uint32_t r0 = 0;
    if (!sdioCmd(r, 52, arg, 0x1Au, &r0)) return false;
    if (outVal) *outVal = static_cast<uint8_t>(r0 & 0xFFu);
    return true;
}

static void pi5WifiSdioProbe(MappedRegion &gio) {
    MappedRegion s;
    if (!s.init(kBcmWifiSdioPhys, 0x1000, true)) {
        IOLog("RAVYN PI5 WIFI: failed to map sdio2 0x%llx\n", kBcmWifiSdioPhys);
        return;
    }

    /* Power on WL_ON (GIO pin 28) and wait 160 ms per DTB startup-delay-us */
    bcm2712GpioSetHigh(gio, 28);
    IOSleep(160);

    const uint32_t cap0 = mmioRead32(s.reg, 0x40);
    uint32_t baseMhz = (cap0 >> 8) & 0xFFu;
    if (!baseMhz) baseMhz = 200u;

    /* Reset SDHCI, 3.3V bus power, 400 kHz init clock */
    mmioWrite32(s.reg, 0x2C, 1u << 24);
    for (int i = 0; i < 50000 && (mmioRead32(s.reg, 0x2C) & (1u << 24)); ++i) IODelay(2);
    mmioWrite32(s.reg, 0x3C, 0);
    mmioWrite32(s.reg, 0x28, 0x00000F00u);
    IOSleep(15);
    mmioWrite32(s.reg, 0x34, 0xFFFF00FFu);
    mmioWrite32(s.reg, 0x38, 0);
    mmioWrite32(s.reg, 0x30, 0xFFFFFFFFu);

    uint32_t div = (baseMhz * 1000000u) / 800000u;
    uint32_t clk = ((div & 0xFFu) << 8) | (((div >> 8) & 3u) << 6) | 1u;
    mmioWrite32(s.reg, 0x2C, (0x0Eu << 16) | clk);
    for (int i = 0; i < 50000 && !(mmioRead32(s.reg, 0x2C) & 2u); ++i) IODelay(2);
    mmioWrite32(s.reg, 0x2C, (0x0Eu << 16) | clk | 4u);
    IOSleep(5);

    /* SDIO init: CMD5 (inquiry) -> CMD5 (3.3V OCR) -> CMD3 (RCA) -> CMD7 (select) */
    uint32_t r0 = 0;
    if (!sdioCmd(s.reg, 5, 0, 0x02u, &r0)) {
        IOLog("RAVYN PI5 WIFI: CMD5 inquiry failed (CAP0=0x%08x PSTATE=0x%08x)\n",
              cap0, mmioRead32(s.reg, 0x24));
        return;
    }
    const uint32_t numFuncs = (r0 >> 28) & 7u;
    bool ready = false;
    for (int i = 0; i < 200; ++i) {
        if (sdioCmd(s.reg, 5, 0x00FF8000u, 0x02u, &r0) && (r0 & 0x80000000u)) {
            ready = true;
            break;
        }
        IOSleep(5);
    }
    if (!ready) {
        IOLog("RAVYN PI5 WIFI: CMD5 OCR ready timeout (r0=0x%08x)\n", r0);
        return;
    }

    uint32_t rca = 0;
    if (!sdioCmd(s.reg, 3, 0, 0x1Au, &rca) || !sdioCmd(s.reg, 7, rca & 0xFFFF0000u, 0x1Bu, &r0)) {
        IOLog("RAVYN PI5 WIFI: CMD3/CMD7 failed (rca=0x%08x)\n", rca);
        return;
    }

    /* Read CCCR rev & CIS pointer (0x09..0x0B) to extract Broadcom CYW43455 VID/PID */
    uint8_t cccr0 = 0, cis0 = 0, cis1 = 0, cis2 = 0;
    sdioCmd52(s.reg, false, 0, 0x00, 0, &cccr0);
    sdioCmd52(s.reg, false, 0, 0x09, 0, &cis0);
    sdioCmd52(s.reg, false, 0, 0x0A, 0, &cis1);
    sdioCmd52(s.reg, false, 0, 0x0B, 0, &cis2);
    uint32_t cisPtr = uint32_t(cis0) | (uint32_t(cis1) << 8) | (uint32_t(cis2) << 16);

    uint16_t vid = 0, pid = 0;
    uint32_t p = cisPtr;
    for (int step = 0; step < 16 && p < 0x17000; ++step) {
        uint8_t code = 0, tlen = 0;
        if (!sdioCmd52(s.reg, false, 0, p, 0, &code) || code == 0xFF) break;
        if (!sdioCmd52(s.reg, false, 0, p + 1, 0, &tlen)) break;
        if (code == 0x20 && tlen >= 4) { /* CISTPL_MANFID */
            uint8_t b0 = 0, b1 = 0, b2 = 0, b3 = 0;
            sdioCmd52(s.reg, false, 0, p + 2, 0, &b0);
            sdioCmd52(s.reg, false, 0, p + 3, 0, &b1);
            sdioCmd52(s.reg, false, 0, p + 4, 0, &b2);
            sdioCmd52(s.reg, false, 0, p + 5, 0, &b3);
            vid = uint16_t(b0) | (uint16_t(b1) << 8);
            pid = uint16_t(b2) | (uint16_t(b3) << 8);
            break;
        }
        p += 2u + tlen;
    }

    /* Enable Func 1 (Backplane) and read ChipCommon ChipID @ 0x18000000 */
    uint32_t chipId = 0;
    if (sdioCmd52(s.reg, true, 0, 0x02, 0x02, nullptr)) {
        for (int i = 0; i < 50; ++i) {
            uint8_t ior = 0;
            if (sdioCmd52(s.reg, false, 0, 0x03, 0, &ior) && (ior & 0x02)) break;
            IOSleep(2);
        }
        /* Switch SDIO bus to 4-bit 25 MHz High-Speed mode! */
        uint8_t busIf = 0;
        if (sdioCmd52(s.reg, false, 0, 0x07, 0, &busIf) &&
            sdioCmd52(s.reg, true, 0, 0x07, static_cast<uint8_t>((busIf & ~3u) | 2u), nullptr)) {
            mmioWrite32(s.reg, 0x28, mmioRead32(s.reg, 0x28) | 0x02u); /* SDHCI 4-bit width */
            uint32_t d25 = (baseMhz * 1000000u) / 50000000u; /* base / (2 * 25MHz) */
            if (d25 < 1u) d25 = 1u;
            uint32_t clk25 = ((d25 & 0xFFu) << 8) | (((d25 >> 8) & 3u) << 6) | 1u;
            mmioWrite32(s.reg, 0x2C, (0x0Eu << 16) | clk25);
            for (int i = 0; i < 50000 && !(mmioRead32(s.reg, 0x2C) & 2u); ++i) IODelay(2);
            mmioWrite32(s.reg, 0x2C, (0x0Eu << 16) | clk25 | 4u);
            IOSleep(2);
        }

        /* Backplane 32-bit read helper via F1 window */
        auto bpRead32 = [&](uint32_t addr) -> uint32_t {
            const uint32_t win = addr & ~0x7FFFu;
            sdioCmd52(s.reg, true, 1, 0x1000A, static_cast<uint8_t>((win >> 8) & 0xFFu), nullptr);
            sdioCmd52(s.reg, true, 1, 0x1000B, static_cast<uint8_t>((win >> 16) & 0xFFu), nullptr);
            sdioCmd52(s.reg, true, 1, 0x1000C, static_cast<uint8_t>((win >> 24) & 0xFFu), nullptr);
            const uint32_t off = (addr & 0x7FFFu) | 0x8000u; /* SBSDIO_SB_ACCESS_2_4B_FLAG */
            uint8_t b0 = 0, b1 = 0, b2 = 0, b3 = 0;
            sdioCmd52(s.reg, false, 1, off + 0, 0, &b0);
            sdioCmd52(s.reg, false, 1, off + 1, 0, &b1);
            sdioCmd52(s.reg, false, 1, off + 2, 0, &b2);
            sdioCmd52(s.reg, false, 1, off + 3, 0, &b3);
            return uint32_t(b0) | (uint32_t(b1) << 8) | (uint32_t(b2) << 16) | (uint32_t(b3) << 24);
        };

        chipId = bpRead32(0x18000000u);
        const uint32_t eromPtr = bpRead32(0x180000FCu);
        IOLog("RAVYN PI5 WIFI: CYW43455 SDIO 4-bit 25MHz LIVE! RCA=0x%04x funcs=%u CCCR=0x%02x CIS=0x%x VID=0x%04x PID=0x%04x ChipID=0x%08x EROM=0x%08x\n",
              rca >> 16, numFuncs, cccr0, cisPtr, vid, pid, chipId, eromPtr);

        /* Walk Broadcom AXI Backplane EROM to discover ChipCommon, D11 802.11ac MAC, SDIO Dev, ARM CR4, SOCRAM */
        if ((eromPtr & 0xFFFF0000u) == 0x18100000u) {
            uint32_t ep = eromPtr;
            int coresFound = 0;
            for (int step = 0; step < 96 && coresFound < 10; ++step) {
                const uint32_t cia = bpRead32(ep); ep += 4;
                if (cia == 0x0000000Fu) break; /* EROM END */
                if ((cia & 3u) != 1u) continue; /* Component Descriptor A */
                const uint32_t cib = bpRead32(ep); ep += 4;
                const uint32_t cid = (cia >> 8) & 0xFFFu;
                const uint32_t rev = (cib >> 24) & 0xFFu;
                /* Scan following address descriptors for core base */
                uint32_t coreBase = 0;
                for (int k = 0; k < 12; ++k) {
                    const uint32_t ad = bpRead32(ep);
                    if ((ad & 3u) == 1u || ad == 0x0000000Fu) break;
                    ep += 4;
                    if ((ad & 3u) == 3u && ((ad >> 4) & 3u) == 0 && coreBase == 0)
                        coreBase = ad & 0xFFFFF000u;
                }
                if (cid == 0x800 || cid == 0x812 || cid == 0x829 || cid == 0x83E || cid == 0x80E || cid == 0x827) {
                    coresFound++;
                    const char *cname = (cid == 0x800) ? "ChipCommon" :
                                        (cid == 0x812) ? "D11-802.11ac" :
                                        (cid == 0x829) ? "SDIO-Dev" :
                                        (cid == 0x83E) ? "ARM-CR4" :
                                        (cid == 0x80E) ? "SOCRAM" : "PMU";
                    IOLog("RAVYN PI5 WIFI:   AXI core #%d: %s (id=0x%03x rev=%u base=0x%08x)\n",
                          coresFound, cname, cid, rev, coreBase);
                }
            }
        }
        return;
    }

    IOLog("RAVYN PI5 WIFI: CYW43455 SDIO LIVE! RCA=0x%04x funcs=%u CCCR=0x%02x CIS=0x%x VID=0x%04x PID=0x%04x ChipID=0x%08x\n",
          rca >> 16, numFuncs, cccr0, cisPtr, vid, pid, chipId);
}

static void bcm2712ConfigureWifiBtPinmux() {
    MappedRegion pc;
    if (!pc.init(kBcmPinctrlPhys, 0x100, true)) {
        IOLog("RAVYN PI5 PINCTRL: failed to map 0x%llx\n", kBcmPinctrlPhys);
        return;
    }
    const uint32_t old3 = mmioRead32(pc.reg, 0x0C);
    const uint32_t old4 = mmioRead32(pc.reg, 0x10);
    const uint32_t old9 = mmioRead32(pc.reg, 0x24);

    /* BCM2712 C0/C1 pinctrl@7d504100:
     *   reg 3 (+0x0C): gpio24=uart0(3), gpio25..27=uart0(4), gpio28..29=gpio(0), gpio30..31=sd2(4)
     *   reg 4 (+0x10): gpio32=sd2(4), gpio33=sd2(3), gpio34=sd2(4), gpio35=sd2(3)
     *   reg 9 (+0x24): 2-bit pull fields pb=1..12 (gpio24..35): UP(2) on CTS(25),RXD(27),CMD(31),D0..D3(32..35) */
    mmioWrite32(pc.reg, 0x0C, 0x44004443u);
    mmioWrite32(pc.reg, 0x10, (old4 & 0xFFFF0000u) | 0x3434u);
    uint32_t pad9 = old9 & ~0x03FFFFFCu; /* clear pb=1..12 (bits 2..25) */
    pad9 |= (2u << 4)  | (2u << 8)  | /* gpio25 CTS=UP, gpio27 RXD=UP */
            (2u << 16) | (2u << 18) | (2u << 20) | (2u << 22) | (2u << 24); /* CMD + D0..D3 = UP */
    mmioWrite32(pc.reg, 0x24, pad9);
    IOLog("RAVYN PI5 PINCTRL: muxed BT uart0 (gpio24..27) + Wi-Fi sd2 (gpio30..35) (old=%08x/%08x/%08x -> new=%08x/%08x/%08x)\n",
          old3, old4, old9, mmioRead32(pc.reg, 0x0C), mmioRead32(pc.reg, 0x10), mmioRead32(pc.reg, 0x24));
}

static void bcm2712Pcie2EnableRp1Dma() {
    MappedRegion pcie;
    if (!pcie.init(kBcmPcie2Phys, 0xA000, true)) {
        IOLog("RAVYN PI5 PCIE2: failed to map 0x%llx\n", kBcmPcie2Phys);
        return;
    }

    const uint32_t rcVidDid = mmioRead32(pcie.reg, 0x0000);
    const uint32_t rcCmd0   = mmioRead32(pcie.reg, 0x0004);
    const uint32_t miscCtrl = mmioRead32(pcie.reg, 0x4008);
    const uint32_t bar1Lo   = mmioRead32(pcie.reg, 0x402C);
    const uint32_t bar1Hi   = mmioRead32(pcie.reg, 0x4030);
    const uint32_t bar2Lo   = mmioRead32(pcie.reg, 0x4034);
    const uint32_t bar2Hi   = mmioRead32(pcie.reg, 0x4038);
    const uint32_t bar3Lo   = mmioRead32(pcie.reg, 0x403C);
    const uint32_t bar3Hi   = mmioRead32(pcie.reg, 0x4040);
    const uint32_t ubus1Lo  = mmioRead32(pcie.reg, 0x40AC);
    const uint32_t ubus1Hi  = mmioRead32(pcie.reg, 0x40B0);
    const uint32_t ubus2    = mmioRead32(pcie.reg, 0x40B4);
    const uint32_t bar4Lo   = mmioRead32(pcie.reg, 0x40D4);
    const uint32_t bar4Hi   = mmioRead32(pcie.reg, 0x40D8);
    const uint32_t ubus4Lo  = mmioRead32(pcie.reg, 0x410C);
    const uint32_t ubus4Hi  = mmioRead32(pcie.reg, 0x4110);

    /* Read RP1 Endpoint PCIe config space (Bus 1 Dev 0 Fn 0 via EXT_CFG_INDEX) */
    mmioWrite32(pcie.reg, 0x9000, 0x00100000u);
    const uint32_t epVidDid = mmioRead32(pcie.reg, 0x8000);
    const uint32_t epCmd0   = mmioRead32(pcie.reg, 0x8004);

    IOLog("RAVYN PI5 PCIE2: RC=%08x CMD=%08x EP=%08x EPCMD=%08x MISC=%08x\n",
          rcVidDid, rcCmd0, epVidDid, epCmd0, miscCtrl);
    IOLog("RAVYN PI5 PCIE2: BAR1=%08x:%08x UBUS1=%08x:%08x BAR2=%08x:%08x UBUS2=%08x BAR3=%08x:%08x BAR4=%08x:%08x UBUS4=%08x:%08x\n",
          bar1Hi, bar1Lo, ubus1Hi, ubus1Lo, bar2Hi, bar2Lo, ubus2, bar3Hi, bar3Lo, bar4Hi, bar4Lo, ubus4Hi, ubus4Lo);

    /* Ensure Root Complex and RP1 Endpoint both have Memory Space + Bus Master Enable */
    if ((rcCmd0 & 0x0006u) != 0x0006u) {
        mmioWrite32(pcie.reg, 0x0004, rcCmd0 | 0x0006u);
    }
    if ((epVidDid != 0xFFFFFFFFu) && ((epCmd0 & 0x0006u) != 0x0006u)) {
        mmioWrite32(pcie.reg, 0x9000, 0x00100000u);
        mmioWrite32(pcie.reg, 0x8004, epCmd0 | 0x0006u);
        IOLog("RAVYN PI5 PCIE2: enabled RP1 PCIe Bus Master! EPCMD %08x -> %08x\n",
              epCmd0, mmioRead32(pcie.reg, 0x8004));
    }

    /* Pi 5 EEPROM only opens an 8 MiB inbound window at 0x3b000000 (BAR2=00000000:3b000008, UBUS2=3b000001).
     * Widen RC_BAR2 to 1 GiB (0x00000000..0x3FFFFFFF, size code 0x0F = 2^30) mapped 1:1 to CPU DRAM 0x0
     * so RP1 Ethernet (0x04100000) and RP1 USB 3.0 xHCI #0/#1 (0x04200000) have full 32-bit DMA access! */
    mmioWrite32(pcie.reg, 0x4034, 0x0000000Fu); /* RC_BAR2_LO: base=0x0, size=1GiB (log2(1G)-15 = 0x0F) */
    mmioWrite32(pcie.reg, 0x4038, 0x00000000u); /* RC_BAR2_HI: 0x0 */
    mmioWrite32(pcie.reg, 0x40B4, 0x00000001u); /* UBUS_BAR2_REMAP: cpu_base=0x0 | ACCESS_ENABLE */
    IOLog("RAVYN PI5 PCIE2: widened RC_BAR2 -> 0x00000000..0x3FFFFFFF (1 GiB 1:1 DMA, BAR2=%08x:%08x UBUS2=%08x)\n",
          mmioRead32(pcie.reg, 0x4038), mmioRead32(pcie.reg, 0x4034), mmioRead32(pcie.reg, 0x40B4));

    /* Inspect BCM2712 IOMMU5 (PCIe2/RP1) status */
    MappedRegion iommu;
    if (iommu.init(kBcmIommu5Phys & ~0xFFFULL, 0x1000, true)) {
        const uint32_t off = static_cast<uint32_t>(kBcmIommu5Phys & 0xFFFULL);
        IOLog("RAVYN PI5 IOMMU5: r0=%08x r1=%08x r2=%08x r3=%08x\n",
              mmioRead32(iommu.reg, off + 0x00), mmioRead32(iommu.reg, off + 0x04),
              mmioRead32(iommu.reg, off + 0x08), mmioRead32(iommu.reg, off + 0x0C));
    }
}

static void pi5DriversBootstrapThread(void *) {
    /* Initialize wall-clock time to Fri Oct 1 12:00:00 PDT 2021 (1633114800) if RTC is at 1970,
     * so Big Sur certificate validity checks (trustd / SecurityAgent / loginwindow) pass on cold boot! */
    clock_sec_t secs = 0;
    clock_usec_t usecs = 0;
    clock_get_calendar_microtime(&secs, &usecs);
    if (secs < 1600000000) {
        clock_set_calendar_microtime(1633114800, 0);
        IOLog("RAVYN PI5 RTC: initialized wall clock -> 2021-10-01 19:00:00 UTC (epoch=1633114800)\n");
    }

    IOSleep(500); /* let early console & APFS root mount kick off without contention */
    IOLog("RAVYN PI5 DRIVERS: bringing up native RP1 Ethernet (en0 + SS), RP1 USB xHCI, BT HCI, Wi-Fi SDIO...\n");

    bcm2712Pcie2EnableRp1Dma();

    rp1EthInit();

    if (IOService *plat = IOService::getPlatform()) {
        auto *m = new RavynPi5Mouse;
        if (m && m->init() && m->attach(plat) && m->start(plat)) {
            gPi5Mouse = m;
        } else if (m) {
            m->detach(plat);
            m->release();
        }
        auto *k = new RavynPi5Keyboard;
        if (k && k->init() && k->attach(plat) && k->start(plat)) {
            gPi5Kbd = k;
        } else if (k) {
            k->detach(plat);
            k->release();
        }
        IOLog("RAVYN PI5 HID: virtual input registered with IOHIDSystem (mouse=%d kbd=%d, UDP :9999 RVMS/RVKY ready!)\n",
              gPi5Mouse ? 1 : 0, gPi5Kbd ? 1 : 0);
    }

    if (IOService *res = IOService::getResourceService()) {
        auto *aks = OSTypeAlloc(AppleKeyStore);
        if (aks) {
            bool attached = aks->init() && aks->attach(res);
            bool started = attached && aks->start(res);
            if (attached && !started)
                aks->detach(res);
            aks->release();
            if (started)
                IOLog("RAVYN-AKS: registered IOService:/IOResources/AppleKeyStore (no-SEP fast fail)\n");
        }
    }

    pi5SmpBringup();

    ravyn_pi5_v3d_start();

    rp1UsbProbeController(0, kRp1Usb0Phys);
    rp1UsbProbeController(1, kRp1Usb1Phys);
    if (gXhci[0].online || gXhci[1].online)
        IOCreateThread(rp1UsbHotplugThread, nullptr);

    bcm2712ConfigureWifiBtPinmux();
    MappedRegion gio;
    if (gio.init(kBcmGioPhys, 0x100, true)) {
        pi5WifiSdioProbe(gio);
        pi5BluetoothProbe(gio);
    } else {
        IOLog("RAVYN PI5 DRIVERS: failed to map BCM2712 GIO @ 0x%llx\n", kBcmGioPhys);
    }

    IOLog("RAVYN PI5 DRIVERS: hardware bring-up pass complete!\n");
}

} // namespace

extern "C" void ravyn_pi5_start_drivers(void) {
    static bool started = false;
    if (started) return;
    started = true;
    IOCreateThread(pi5DriversBootstrapThread, nullptr);
}
