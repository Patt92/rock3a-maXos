/* Real IOKit block device for ARM Recovery & Installed-OS storage.
 * Supports three cleanly isolated hardware backends:
 *   1. Native Raspberry Pi 5 (BCM2712) SDHCI controller ("ravyn-pi5-sdhci"
 *      at physical 0x1000fff000, SDHCI v3.0 3.3V 4-bit polling PIO).
 *   2. QEMU paravirtual persistent MMIO block device ("ravyn-recovery-disk"
 *      at physical 0x10090e0000).
 *   3. Independent volatile RAM disk fallback if neither DT node is present.
 */
#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/storage/IOBlockStorageDevice.h>
#include <pexpert/device_tree.h>
#include <pexpert/pexpert.h>

extern "C" void ravyn_pi5_start_drivers(void);

class RavynRecoveryRAMDisk final : public IOBlockStorageDevice {
    OSDeclareDefaultStructors(RavynRecoveryRAMDisk)
public:
    bool start(IOService *) override;
    void stop(IOService *) override;
    void free() override;
    IOReturn doEjectMedia() override { return kIOReturnUnsupported; }
    IOReturn doFormatMedia(UInt64) override { return kIOReturnUnsupported; }
    UInt32 doGetFormatCapacities(UInt64 *, UInt32) const override;
    char *getVendorString() override {
        static char b[] = "Broadcom";
        static char v[] = "ravynOS";
        return sdhci_ ? b : v;
    }
    char *getProductString() override {
        static char s[] = "BCM2712 SDHCI SDXC";
        static char p[] = "Recovery Persistent Disk";
        static char r[] = "Recovery Test RAM Disk";
        if (sdhci_) return s;
        return persistent_ ? p : r;
    }
    char *getRevisionString() override { static char v[] = "1"; return v; }
    char *getAdditionalDeviceInfoString() override {
        static char s[] = "Pi 5 Native SDHCI";
        static char p[] = "Persistent MMIO";
        static char v[] = "Volatile";
        if (sdhci_) return s;
        return persistent_ ? p : v;
    }
    IOReturn reportBlockSize(UInt64 *) override;
    IOReturn reportMaxValidBlock(UInt64 *) override;
    IOReturn reportMediaState(bool *, bool *) override;
    IOReturn reportEjectability(bool *) override;
    IOReturn reportRemovability(bool *) override;
    IOReturn reportWriteProtection(bool *) override;
    IOReturn doAsyncReadWrite(IOMemoryDescriptor *, UInt64, UInt64,
        IOStorageAttributes *, IOStorageCompletion *) override;
    IOReturn doSynchronize(UInt64, UInt64, IOStorageSynchronizeOptions) override;
private:
    enum : UInt64 {
        blockSize = 512,
        maxChunkSectors = 64 * 1024 / blockSize,
    };

    /* SDHCI v3.0 register helpers (strictly 32-bit aligned with DSB). */
    inline uint32_t sdhciRead(uint32_t off) const {
        uint32_t v = registers_[off >> 2];
        __asm__ volatile("dsb sy" ::: "memory");
        return v;
    }
    inline void sdhciWrite(uint32_t off, uint32_t val) {
        __asm__ volatile("dsb sy" ::: "memory");
        registers_[off >> 2] = val;
        __asm__ volatile("dsb sy" ::: "memory");
    }
    bool sdhciResetLines(uint32_t mask);
    bool sdhciSetClock(uint32_t targetHz);
    bool sdhciWaitInhibit(uint32_t mask, uint32_t timeoutMs);
    bool sdhciSendCmd(uint32_t cmdIdx, uint32_t arg, uint32_t respFlags, uint32_t outResp[4]);
    bool sdhciInitCard();
    bool sdhciTransferOnce(UInt64 lba, uint32_t count, bool isRead, uint8_t *buf);
    bool sdhciTransfer(UInt64 lba, uint32_t count, bool isRead, uint8_t *buf);

    IOLock *lock_ = nullptr;
    IOMemoryDescriptor *memory_ = nullptr;
    IOMemoryMap *mapping_ = nullptr;
    volatile uint32_t *registers_ = nullptr;
    volatile uint8_t *buffer_ = nullptr;
    UInt8 *volatileBytes_ = nullptr;
    UInt8 *sdhciBounce_ = nullptr;
    UInt64 capacity_ = 32 * 1024 * 1024;
    UInt64 blockCount_ = (32 * 1024 * 1024) / blockSize;
    uint32_t sdhciBaseClockHz_ = 200000000u;
    uint32_t sdhciRca_ = 0;
    bool sdhciSdhc_ = true;
    bool sdhciReadOnly_ = false;
    bool sdhci_ = false;
    bool persistent_ = false;
    bool online_ = false;
};

OSDefineMetaClassAndStructors(RavynRecoveryRAMDisk, IOBlockStorageDevice)

/* SDHCI command response flags (placed in upper 16 bits of 0x0C) */
static constexpr uint32_t kSdhciRespNone    = 0x00u;
static constexpr uint32_t kSdhciResp136     = 0x01u | 0x08u; /* R2: 136-bit + CRC */
static constexpr uint32_t kSdhciResp48      = 0x02u | 0x08u | 0x10u; /* R1/R6/R7 */
static constexpr uint32_t kSdhciResp48NoCrc = 0x02u; /* R3 (ACMD41) */
static constexpr uint32_t kSdhciResp48Busy  = 0x03u | 0x08u | 0x10u; /* R1b (CMD7/CMD12) */

bool RavynRecoveryRAMDisk::sdhciResetLines(uint32_t mask)
{
    uint32_t reg = sdhciRead(0x2C);
    sdhciWrite(0x2C, (reg & 0x00FFFFFFu) | ((mask & 0x07u) << 24));
    for (uint32_t i = 0; i < 100000; ++i) {
        if (((sdhciRead(0x2C) >> 24) & mask) == 0)
            return true;
        IODelay(2);
    }
    return false;
}

bool RavynRecoveryRAMDisk::sdhciSetClock(uint32_t targetHz)
{
    /* Stop SD clock first while preserving timeout = 0x0E */
    sdhciWrite(0x2C, (0x0Eu << 16));
    IODelay(50);

    uint32_t div = 1;
    if (targetHz > 0 && sdhciBaseClockHz_ > targetHz) {
        div = (sdhciBaseClockHz_ + (2u * targetHz) - 1u) / (2u * targetHz);
        if (div == 0) div = 1;
        if (div > 1023u) div = 1023u;
    } else if (sdhciBaseClockHz_ <= targetHz) {
        div = 0;
    }

    uint32_t clk = ((div & 0xFFu) << 8) | (((div >> 8) & 0x03u) << 6) | 0x01u; /* INT_CLK_EN */
    sdhciWrite(0x2C, (0x0Eu << 16) | clk);

    bool stable = false;
    for (uint32_t i = 0; i < 50000; ++i) {
        if (sdhciRead(0x2C) & 0x02u) {
            stable = true;
            break;
        }
        IODelay(2);
    }
    if (!stable) {
        IOLog("RAVYN PI5 SDHCI: internal clock failed to stabilize (target=%u Hz)\n", targetHz);
        return false;
    }

    sdhciWrite(0x2C, (0x0Eu << 16) | clk | 0x04u); /* SD_CLK_EN */
    IODelay(2000);
    return true;
}

bool RavynRecoveryRAMDisk::sdhciWaitInhibit(uint32_t mask, uint32_t timeoutMs)
{
    const uint32_t iters = timeoutMs * 200u;
    for (uint32_t i = 0; i < iters; ++i) {
        if ((sdhciRead(0x24) & mask) == 0)
            return true;
        IODelay(5);
    }
    return false;
}

bool RavynRecoveryRAMDisk::sdhciSendCmd(uint32_t cmdIdx, uint32_t arg, uint32_t respFlags, uint32_t outResp[4])
{
    uint32_t inhibitMask = 0x01u; /* CMD_INHIBIT */
    if ((respFlags & 0x03u) == 0x03u && cmdIdx != 12)
        inhibitMask |= 0x02u; /* DAT_INHIBIT for busy responses */

    if (!sdhciWaitInhibit(inhibitMask, 500)) {
        IOLog("RAVYN PI5 SDHCI: CMD%u inhibit timeout (PSTATE=0x%08x)\n", cmdIdx, sdhciRead(0x24));
        return false;
    }

    sdhciWrite(0x30, 0xFFFFFFFFu); /* clear all pending status */
    sdhciWrite(0x08, arg);
    uint32_t cmdWord = ((cmdIdx & 0x3Fu) << 8) | (respFlags & 0xFFu);
    sdhciWrite(0x0C, cmdWord << 16); /* transfer mode = 0 */

    bool done = false;
    uint32_t st = 0;
    for (uint32_t i = 0; i < 200000; ++i) {
        st = sdhciRead(0x30);
        if (st & 0x8000u) { /* ERR_INT */
            sdhciWrite(0x30, st);
            sdhciResetLines(0x06u);
            return false;
        }
        if (st & 0x01u) { /* CMD_COMPLETE */
            sdhciWrite(0x30, 0x01u);
            done = true;
            break;
        }
        IODelay(2);
    }
    if (!done) {
        sdhciResetLines(0x06u);
        return false;
    }

    if ((respFlags & 0x03u) == 0x03u) {
        /* Wait for Transfer Complete (busy release) on R1b */
        for (uint32_t i = 0; i < 250000; ++i) {
            st = sdhciRead(0x30);
            if (st & 0x8000u) {
                sdhciWrite(0x30, st);
                sdhciResetLines(0x06u);
                return false;
            }
            if (st & 0x02u) {
                sdhciWrite(0x30, 0x02u);
                break;
            }
            IODelay(2);
        }
        sdhciWaitInhibit(0x02u, 500);
    }

    if (outResp) {
        outResp[0] = sdhciRead(0x10);
        outResp[1] = sdhciRead(0x14);
        outResp[2] = sdhciRead(0x18);
        outResp[3] = sdhciRead(0x1C);
    }
    return true;
}

bool RavynRecoveryRAMDisk::sdhciInitCard()
{
    const uint32_t cap0 = sdhciRead(0x40);
    const uint32_t cap1 = sdhciRead(0x44);
    const uint32_t pstate0 = sdhciRead(0x24);
    const uint32_t hctl0 = sdhciRead(0x28);
    const uint32_t clk0 = sdhciRead(0x2C);
    const uint32_t hctl2 = sdhciRead(0x3C);
    IOLog("RAVYN PI5 SDHCI: regs CAP0=0x%08x CAP1=0x%08x PSTATE=0x%08x HCTL=0x%08x CLK=0x%08x HCTL2=0x%08x\n",
          cap0, cap1, pstate0, hctl0, clk0, hctl2);

    uint32_t baseMhz = (cap0 >> 8) & 0xFFu;
    if (baseMhz == 0)
        baseMhz = 200u; /* BCM2712 sw_sdio default base clock */
    sdhciBaseClockHz_ = baseMhz * 1000000u;

    if (!sdhciResetLines(0x01u)) {
        IOLog("RAVYN PI5 SDHCI: SW_RESET_ALL failed\n");
        return false;
    }

    /* Clear 1.8V signaling / UHS mode bits in HOST_CONTROL_2 */
    sdhciWrite(0x3C, 0x00000000u);

    /* Power cycle bus to 3.3V (OFF -> wait -> 3.3V ON) */
    sdhciWrite(0x28, 0x00000000u);
    IODelay(5000);
    sdhciWrite(0x28, 0x00000F00u); /* 3.3V (0x0E) | Bus Power ON (0x01) */
    IODelay(15000);

    /* Enable all status bits for polling; keep IRQ signals masked */
    sdhciWrite(0x34, 0xFFFF00FFu);
    sdhciWrite(0x38, 0x00000000u);
    sdhciWrite(0x30, 0xFFFFFFFFu);

    if (!sdhciSetClock(400000u))
        return false;

    uint32_t resp[4] = {};

    /* CMD0: GO_IDLE_STATE */
    if (!sdhciSendCmd(0, 0, kSdhciRespNone, nullptr)) {
        IOLog("RAVYN PI5 SDHCI: CMD0 failed\n");
        return false;
    }
    IODelay(2000);

    /* CMD8: SEND_IF_COND (2.7-3.6V, check pattern 0xAA) */
    bool v2 = false;
    if (sdhciSendCmd(8, 0x000001AAu, kSdhciResp48, resp) && (resp[0] & 0xFFFu) == 0x1AAu) {
        v2 = true;
    }

    /* ACMD41: SD_SEND_OP_COND (HCS=1 if v2, 3.2-3.4V, S18R=0 to remain at 3.3V) */
    uint32_t ocr = 0;
    bool ready = false;
    const uint32_t acmd41Arg = (v2 ? 0x40000000u : 0x00000000u) | 0x00FF8000u;
    for (uint32_t attempt = 0; attempt < 500; ++attempt) {
        if (!sdhciSendCmd(55, 0, kSdhciResp48, resp)) {
            IODelay(2000);
            continue;
        }
        if (sdhciSendCmd(41, acmd41Arg, kSdhciResp48NoCrc, resp)) {
            ocr = resp[0];
            if (ocr & 0x80000000u) {
                ready = true;
                break;
            }
        }
        IODelay(2000);
    }
    if (!ready) {
        IOLog("RAVYN PI5 SDHCI: ACMD41 card ready timeout (v2=%d last_ocr=0x%08x)\n", v2 ? 1 : 0, ocr);
        return false;
    }
    sdhciSdhc_ = ((ocr & 0x40000000u) != 0);

    /* CMD2: ALL_SEND_CID */
    if (!sdhciSendCmd(2, 0, kSdhciResp136, resp)) {
        IOLog("RAVYN PI5 SDHCI: CMD2 failed\n");
        return false;
    }
    const uint32_t cid3 = resp[3], cid2 = resp[2];

    /* CMD3: SEND_RELATIVE_ADDR */
    if (!sdhciSendCmd(3, 0, kSdhciResp48, resp)) {
        IOLog("RAVYN PI5 SDHCI: CMD3 failed\n");
        return false;
    }
    sdhciRca_ = resp[0] & 0xFFFF0000u;

    /* CMD9: SEND_CSD (capacity calculation) */
    if (!sdhciSendCmd(9, sdhciRca_, kSdhciResp136, resp)) {
        IOLog("RAVYN PI5 SDHCI: CMD9 failed\n");
        return false;
    }
    const uint32_t csdVer = (resp[3] >> 22) & 0x3u;
    if (csdVer == 1) {
        /* CSD Version 2.0 (SDHC/SDXC): SDHCI shifts R2 >> 8, so CSD[69:48] is at resp[1][29:8] */
        const uint64_t cSize = static_cast<uint64_t>((resp[1] >> 8) & 0x3FFFFFu);
        blockCount_ = (cSize + 1ULL) * 1024ULL;
        capacity_ = blockCount_ * blockSize;
    } else {
        /* CSD Version 1.0 fallback */
        const uint32_t readBlLen = (resp[2] >> 8) & 0xFu;
        const uint32_t cSize = ((resp[2] & 0x03u) << 10) | ((resp[1] >> 22) & 0x3FFu);
        const uint32_t cSizeMult = ((resp[1] >> 7) & 0x7u);
        capacity_ = (static_cast<uint64_t>(cSize + 1u) << (cSizeMult + 2u)) << readBlLen;
        blockCount_ = capacity_ / blockSize;
    }

    /* CMD7: SELECT_CARD */
    if (!sdhciSendCmd(7, sdhciRca_, kSdhciResp48Busy, resp)) {
        IOLog("RAVYN PI5 SDHCI: CMD7 select card failed\n");
        return false;
    }

    /* Switch to 4-bit bus width: CMD55 + ACMD6(2) */
    if (sdhciSendCmd(55, sdhciRca_, kSdhciResp48, resp) &&
        sdhciSendCmd(6, 2, kSdhciResp48, resp)) {
        sdhciWrite(0x28, 0x00000F02u); /* 3.3V ON | 4-bit bus width */
    }

    if (!sdhciSdhc_) {
        sdhciSendCmd(16, 512, kSdhciResp48, resp);
    }

    /* Default rock-solid 25 MHz 4-bit; optional boot-arg ravyn_sdhci_mhz=50 */
    int targetMhz = 25;
    PE_parse_boot_argn("ravyn_sdhci_mhz", &targetMhz, sizeof(targetMhz));
    if (targetMhz < 1 || targetMhz > 50)
        targetMhz = 25;
    if (!sdhciSetClock(static_cast<uint32_t>(targetMhz) * 1000000u))
        return false;

    int roArg = 0;
    if (PE_parse_boot_argn("ravyn_sdhci_ro", &roArg, sizeof(roArg)) && roArg == 1)
        sdhciReadOnly_ = true;

    IOLog("RAVYN PI5 SDHCI: card online! RCA=0x%04x SDHC=%d CSDv%u CID=%08x:%08x clk=%dMHz ro=%d sectors=%llu (%llu MiB)\n",
          sdhciRca_ >> 16, sdhciSdhc_ ? 1 : 0, csdVer + 1u, cid3, cid2,
          targetMhz, sdhciReadOnly_ ? 1 : 0, blockCount_, capacity_ / (1024ULL * 1024ULL));
    return true;
}

bool RavynRecoveryRAMDisk::sdhciTransferOnce(UInt64 lba, uint32_t count, bool isRead, uint8_t *buf)
{
    if (!sdhciWaitInhibit(0x03u, 1000)) {
        IOLog("RAVYN PI5 SDHCI: xfer inhibit timeout lba=%llu cnt=%u PSTATE=0x%08x\n",
              lba, count, sdhciRead(0x24));
        return false;
    }

    sdhciWrite(0x30, 0xFFFFFFFFu); /* clear INT_STATUS */
    sdhciWrite(0x04, (count << 16) | 0x7200u); /* 512B blocks, count sectors */
    sdhciWrite(0x08, sdhciSdhc_ ? static_cast<uint32_t>(lba) : static_cast<uint32_t>(lba * 512ULL));

    uint32_t cmdIdx;
    uint32_t xferMode;
    if (count == 1) {
        cmdIdx = isRead ? 17u : 24u;
        xferMode = isRead ? 0x0010u : 0x0000u; /* DATA_XFER_DIR=1 for read */
    } else {
        cmdIdx = isRead ? 18u : 25u;
        /* MULTI_BLK(0x20) | AUTO_CMD12(0x04) | BLK_CNT_EN(0x02) | DIR */
        xferMode = 0x0026u | (isRead ? 0x0010u : 0x0000u);
    }
    const uint32_t cmdWord = (cmdIdx << 8) | 0x3Au; /* DATA_PRESENT(0x20) | IDX(0x10) | CRC(0x08) | R1(0x02) */
    sdhciWrite(0x0C, (cmdWord << 16) | xferMode);

    /* Wait for CMD_COMPLETE */
    bool cmdOk = false;
    for (uint32_t i = 0; i < 200000; ++i) {
        uint32_t st = sdhciRead(0x30);
        if (st & 0x8000u) {
            IOLog("RAVYN PI5 SDHCI: CMD%u err lba=%llu cnt=%u INT=0x%08x\n", cmdIdx, lba, count, st);
            sdhciWrite(0x30, st);
            return false;
        }
        if (st & 0x01u) {
            sdhciWrite(0x30, 0x01u);
            cmdOk = true;
            break;
        }
        IODelay(1);
    }
    if (!cmdOk) {
        IOLog("RAVYN PI5 SDHCI: CMD%u timeout lba=%llu cnt=%u\n", cmdIdx, lba, count);
        return false;
    }

    /* PIO transfer each 512-byte sector via BUFFER_DATA_PORT (0x20) */
    const uint32_t readyBit = isRead ? 0x20u : 0x10u; /* BUF_RD_READY / BUF_WR_READY */
    for (uint32_t b = 0; b < count; ++b) {
        bool blkReady = false;
        for (uint32_t i = 0; i < 400000; ++i) {
            uint32_t st = sdhciRead(0x30);
            if (st & 0x8000u) {
                IOLog("RAVYN PI5 SDHCI: data err blk=%u/%u lba=%llu rd=%d INT=0x%08x\n",
                      b, count, lba, isRead ? 1 : 0, st);
                sdhciWrite(0x30, st);
                return false;
            }
            if (st & readyBit) {
                sdhciWrite(0x30, readyBit);
                blkReady = true;
                break;
            }
            IODelay(1);
        }
        if (!blkReady) {
            IOLog("RAVYN PI5 SDHCI: data ready timeout blk=%u/%u lba=%llu rd=%d INT=0x%08x PSTATE=0x%08x\n",
                  b, count, lba, isRead ? 1 : 0, sdhciRead(0x30), sdhciRead(0x24));
            return false;
        }

        uint32_t *words = reinterpret_cast<uint32_t *>(buf + static_cast<size_t>(b) * 512u);
        if (isRead) {
            for (uint32_t w = 0; w < 128; ++w)
                words[w] = registers_[0x20 >> 2];
        } else {
            for (uint32_t w = 0; w < 128; ++w)
                registers_[0x20 >> 2] = words[w];
        }
        __asm__ volatile("dsb sy" ::: "memory");
    }

    /* Wait for XFER_COMPLETE (includes Auto-CMD12 and write busy completion) */
    bool xferOk = false;
    for (uint32_t i = 0; i < 500000; ++i) {
        uint32_t st = sdhciRead(0x30);
        if (st & 0x8000u) {
            IOLog("RAVYN PI5 SDHCI: xfer complete err lba=%llu cnt=%u rd=%d INT=0x%08x\n",
                  lba, count, isRead ? 1 : 0, st);
            sdhciWrite(0x30, st);
            return false;
        }
        if (st & 0x02u) {
            sdhciWrite(0x30, 0x02u);
            xferOk = true;
            break;
        }
        IODelay(1);
    }
    if (!xferOk) {
        IOLog("RAVYN PI5 SDHCI: xfer complete timeout lba=%llu cnt=%u rd=%d\n",
              lba, count, isRead ? 1 : 0);
        return false;
    }

    if (!isRead) {
        sdhciWaitInhibit(0x02u, 1000);
    }
    return true;
}

bool RavynRecoveryRAMDisk::sdhciTransfer(UInt64 lba, uint32_t count, bool isRead, uint8_t *buf)
{
    for (int attempt = 0; attempt < 3; ++attempt) {
        if (sdhciTransferOnce(lba, count, isRead, buf))
            return true;
        sdhciResetLines(0x06u);
        if (count > 1) {
            uint32_t r[4];
            sdhciSendCmd(12, 0, kSdhciResp48Busy, r);
        }
        IODelay(1000);
    }
    return false;
}

bool RavynRecoveryRAMDisk::start(IOService *provider)
{
    int enabled = 0;
    const bool ramDiskArg = PE_parse_boot_argn("ravyn_recovery_ram_disk", &enabled, sizeof(enabled)) && (enabled == 1);
    const bool diskArg = PE_parse_boot_argn("ravyn_recovery_disk", &enabled, sizeof(enabled)) && (enabled == 1);
    if ((!ramDiskArg && !diskArg) || !IOBlockStorageDevice::start(provider))
        return false;

    lock_ = IOLockAlloc();
    if (!lock_)
        return false;

    DTEntry entry;
    void *value = nullptr;
    unsigned length = 0;
    uint64_t range[2];

    // 1. Check device tree for native Raspberry Pi 5 BCM2712 SDHCI controller
    if (DTFindEntry("name", "ravyn-pi5-sdhci", &entry) == kSuccess &&
        DTGetProperty(entry, "reg", &value, &length) == kSuccess &&
        length == sizeof(range)) {
        memcpy(range, value, sizeof(range));
        if (range[0] != 0 && range[1] >= 0x1000ULL) {
            memory_ = IOMemoryDescriptor::withPhysicalAddress(range[0], range[1], kIODirectionInOut);
            mapping_ = memory_ ? memory_->map(kIOMapInhibitCache) : nullptr;
            if (mapping_ && mapping_->getVirtualAddress()) {
                registers_ = reinterpret_cast<volatile uint32_t *>(mapping_->getVirtualAddress());
                sdhciBounce_ = static_cast<UInt8 *>(IOMalloc(maxChunkSectors * blockSize));
                if (sdhciBounce_ && sdhciInitCard()) {
                    sdhci_ = true;
                    persistent_ = true;
                    /* Smoke-test LBA 0 and LBA 1 (MBR/GPT signature) */
                    if (sdhciTransfer(0, 2, true, sdhciBounce_)) {
                        const uint16_t mbrSig = static_cast<uint16_t>(sdhciBounce_[510]) |
                                                (static_cast<uint16_t>(sdhciBounce_[511]) << 8);
                        IOLog("RAVYN PI5 SDHCI: LBA0 MBR=0x%04x LBA1 GPT='%.8s'\n",
                              mbrSig, reinterpret_cast<const char *>(sdhciBounce_ + 512));
                    } else {
                        IOLog("RAVYN PI5 SDHCI: warning: initial LBA0/1 probe read failed\n");
                    }
                    ravyn_pi5_start_drivers();
                } else {
                    IOLog("RAVYN PI5 SDHCI: card init failed at PA 0x%llx\n", range[0]);
                    if (sdhciBounce_) {
                        IOFree(sdhciBounce_, maxChunkSectors * blockSize);
                        sdhciBounce_ = nullptr;
                    }
                    OSSafeReleaseNULL(mapping_);
                    OSSafeReleaseNULL(memory_);
                    registers_ = nullptr;
                }
            }
        }
    }

    // 2. Otherwise check device tree for QEMU persistent MMIO block device
    if (!sdhci_ &&
        DTFindEntry("name", "ravyn-recovery-disk", &entry) == kSuccess &&
        DTGetProperty(entry, "reg", &value, &length) == kSuccess &&
        length == sizeof(range)) {
        memcpy(range, value, sizeof(range));
        if (range[0] == 0x10090e0000ULL && range[1] == 0x20000ULL) {
            memory_ = IOMemoryDescriptor::withPhysicalAddress(range[0], range[1], kIODirectionInOut);
            mapping_ = memory_ ? memory_->map(kIOMapInhibitCache) : nullptr;
            if (mapping_ && mapping_->getVirtualAddress()) {
                registers_ = reinterpret_cast<volatile uint32_t *>(mapping_->getVirtualAddress());
                if (registers_[0] == 0x52564E44) {
                    persistent_ = true;
                    buffer_ = reinterpret_cast<volatile uint8_t *>(mapping_->getVirtualAddress()) + 0x1000;
                    const uint64_t cap_lo = registers_[0x08 / 4];
                    const uint64_t cap_hi = registers_[0x0C / 4];
                    capacity_ = (cap_hi << 32) | cap_lo;
                    blockCount_ = capacity_ / blockSize;
                }
            }
        }
    }

    if (persistent_) {
        // apfs_boot_util walks from this controller through the block driver,
        // whole media and GPT to find the iSC partition. Only designate the
        // deliberately provisioned installed-system disk as embedded storage.
        int mainStorage = 0;
        if (PE_parse_boot_argn("rvn_main_disk", &mainStorage, sizeof(mainStorage)) &&
            mainStorage == 1) {
            setProperty("EmbeddedDeviceTypeRoot", kOSBooleanTrue);
            IOLog("RAVYN RECOVERY DISK: embedded main-storage controller\n");
        }
        IOLog("RAVYN RECOVERY DISK: %s online, %llu bytes, %llu sectors\n",
              sdhci_ ? "Pi 5 native SDHCI" : "persistent MMIO",
              capacity_, blockCount_);
    } else {
        volatileBytes_ = static_cast<UInt8 *>(IOMalloc(capacity_));
        if (!volatileBytes_)
            return false;
        bzero(volatileBytes_, capacity_);
        IOLog("RAVYN RAM DISK: online, %llu bytes, independent volatile storage\n", capacity_);
    }

    online_ = true;
    registerService();
    return true;
}

void RavynRecoveryRAMDisk::stop(IOService *provider)
{
    if (lock_) {
        IOLockLock(lock_);
        online_ = false;
        IOLockUnlock(lock_);
    }
    IOBlockStorageDevice::stop(provider);
}

void RavynRecoveryRAMDisk::free()
{
    if (sdhciBounce_) {
        IOFree(sdhciBounce_, maxChunkSectors * blockSize);
        sdhciBounce_ = nullptr;
    }
    if (volatileBytes_) {
        IOFree(volatileBytes_, capacity_);
        volatileBytes_ = nullptr;
    }
    OSSafeReleaseNULL(mapping_);
    OSSafeReleaseNULL(memory_);
    if (lock_) {
        IOLockFree(lock_);
        lock_ = nullptr;
    }
    IOBlockStorageDevice::free();
}

UInt32 RavynRecoveryRAMDisk::doGetFormatCapacities(UInt64 *values, UInt32 count) const
{
    if (!values)
        return 1;
    if (!count)
        return 0;
    values[0] = capacity_;
    return 1;
}

IOReturn RavynRecoveryRAMDisk::reportBlockSize(UInt64 *out)
{
    if (!out) return kIOReturnBadArgument;
    *out = blockSize;
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::reportMaxValidBlock(UInt64 *out)
{
    if (!out) return kIOReturnBadArgument;
    *out = blockCount_ ? (blockCount_ - 1) : 0;
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::reportMediaState(bool *present, bool *changed)
{
    if (!present || !lock_) return kIOReturnBadArgument;
    IOLockLock(lock_);
    *present = online_;
    IOLockUnlock(lock_);
    if (changed) *changed = false;
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::reportEjectability(bool *out)
{
    if (!out) return kIOReturnBadArgument;
    *out = false;
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::reportRemovability(bool *out)
{
    if (!out) return kIOReturnBadArgument;
    *out = false;
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::reportWriteProtection(bool *out)
{
    if (!out) return kIOReturnBadArgument;
    *out = sdhci_ ? sdhciReadOnly_ : false;
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::doAsyncReadWrite(IOMemoryDescriptor *buffer,
    UInt64 block, UInt64 count, IOStorageAttributes *, IOStorageCompletion *completion)
{
    if (!buffer || !completion || !completion->action || !lock_ || !count ||
        block >= blockCount_ || count > blockCount_ - block)
        return kIOReturnBadArgument;
    const IOByteCount length = count * blockSize;
    const IODirection direction = buffer->getDirection();
    if (buffer->getLength() < length ||
        (direction != kIODirectionIn && direction != kIODirectionOut))
        return kIOReturnBadArgument;

    IOLockLock(lock_);
    if (!online_) {
        IOLockUnlock(lock_);
        return kIOReturnOffline;
    }

    if (sdhci_) {
        if (direction == kIODirectionOut && sdhciReadOnly_) {
            IOLockUnlock(lock_);
            IOStorage::complete(completion, kIOReturnLockedWrite, 0);
            return kIOReturnSuccess;
        }
        UInt64 currentBlock = block;
        UInt64 remainingSectors = count;
        IOByteCount bufferOffset = 0;
        bool success = true;

        while (remainingSectors > 0) {
            const uint32_t chunk = static_cast<uint32_t>(
                (remainingSectors > maxChunkSectors) ? maxChunkSectors : remainingSectors);
            const IOByteCount chunkBytes = static_cast<IOByteCount>(chunk) * blockSize;

            if (direction == kIODirectionIn) {
                if (!sdhciTransfer(currentBlock, chunk, true, sdhciBounce_)) {
                    success = false;
                    break;
                }
                const IOByteCount copied = buffer->writeBytes(bufferOffset, sdhciBounce_, chunkBytes);
                if (copied != chunkBytes) {
                    success = false;
                    break;
                }
            } else {
                const IOByteCount copied = buffer->readBytes(bufferOffset, sdhciBounce_, chunkBytes);
                if (copied != chunkBytes) {
                    success = false;
                    break;
                }
                if (!sdhciTransfer(currentBlock, chunk, false, sdhciBounce_)) {
                    success = false;
                    break;
                }
            }

            currentBlock += chunk;
            remainingSectors -= chunk;
            bufferOffset += chunkBytes;
        }

        IOLockUnlock(lock_);
        IOStorage::complete(completion, success ? kIOReturnSuccess : kIOReturnIOError, bufferOffset);
        return kIOReturnSuccess;
    }

    if (!persistent_) {
        UInt8 *start = volatileBytes_ + block * blockSize;
        const IOByteCount copied = direction == kIODirectionIn ?
            buffer->writeBytes(0, start, length) : buffer->readBytes(0, start, length);
        IOLockUnlock(lock_);
        IOStorage::complete(completion, copied == length ? kIOReturnSuccess : kIOReturnUnderrun, copied);
        return kIOReturnSuccess;
    }

    UInt64 currentBlock = block;
    UInt64 remainingSectors = count;
    IOByteCount bufferOffset = 0;
    bool success = true;

    while (remainingSectors > 0) {
        const UInt64 chunk = (remainingSectors > maxChunkSectors) ? maxChunkSectors : remainingSectors;
        const IOByteCount chunkBytes = chunk * blockSize;

        registers_[0x18 / 4] = static_cast<uint32_t>(currentBlock & 0xFFFFFFFF);
        registers_[0x1C / 4] = static_cast<uint32_t>(currentBlock >> 32);
        registers_[0x20 / 4] = static_cast<uint32_t>(chunk);

        if (direction == kIODirectionIn) {
            registers_[0x24 / 4] = 1;
            if (registers_[0x28 / 4] != 0) {
                success = false;
                break;
            }
            const IOByteCount copied = buffer->writeBytes(bufferOffset,
                const_cast<const void *>(reinterpret_cast<volatile void *>(buffer_)), chunkBytes);
            if (copied != chunkBytes) {
                success = false;
                break;
            }
        } else {
            const IOByteCount copied = buffer->readBytes(bufferOffset,
                const_cast<void *>(reinterpret_cast<volatile void *>(buffer_)), chunkBytes);
            if (copied != chunkBytes) {
                success = false;
                break;
            }
            registers_[0x24 / 4] = 2;
            if (registers_[0x28 / 4] != 0) {
                success = false;
                break;
            }
        }

        currentBlock += chunk;
        remainingSectors -= chunk;
        bufferOffset += chunkBytes;
    }

    IOLockUnlock(lock_);
    IOStorage::complete(completion, success ? kIOReturnSuccess : kIOReturnIOError, bufferOffset);
    return kIOReturnSuccess;
}

IOReturn RavynRecoveryRAMDisk::doSynchronize(UInt64 block, UInt64 count,
    IOStorageSynchronizeOptions)
{
    if (!lock_ || block > blockCount_ || count > blockCount_ - block)
        return kIOReturnBadArgument;

    IOLockLock(lock_);
    if (!online_) {
        IOLockUnlock(lock_);
        return kIOReturnOffline;
    }

    if (sdhci_) {
        /* Every SDHCI PIO write waits for DAT_INHIBIT clear before returning. */
        IOLockUnlock(lock_);
        return kIOReturnSuccess;
    }

    if (persistent_) {
        registers_[0x24 / 4] = 3;
        const uint32_t status = registers_[0x28 / 4];
        IOLockUnlock(lock_);
        return status == 0 ? kIOReturnSuccess : kIOReturnIOError;
    }

    IOLockUnlock(lock_);
    return kIOReturnSuccess;
}
