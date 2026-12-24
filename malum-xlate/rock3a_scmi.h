/* ROCK 3A CPU clock through the firmware's SCMI clock protocol, as Linux does it (rk356x.dtsi: the cpus use
 * <&scmi_clk 0>, "arm,scmi-smc" with smc-id 0x82000010 and shared memory at 0x10f000, outside XNU's RAM).
 * TF-A switches ARMCLK and its dividers; the caller sets vdd_cpu first (malum-kext/rock3a/cpufreq_rk3568.hpp).
 * EL2 traps SMC (HCR_EL2.TSC), so the kext asks EL2 with HVC ROCK3A_HVC_CPU_RATE and EL2 makes the call.
 * Message layout: Arm SCMI 3.1 (DEN0056), shared memory transport section 5.1; plain literals and inline
 * functions so that malum_el2.c and the host tests use the same code. */
#ifndef ROCK3A_SCMI_H
#define ROCK3A_SCMI_H

#include <stdint.h>

#define ROCK3A_SCMI_SHMEM_PA 0x0010f000ULL
#define ROCK3A_SCMI_SHMEM_SIZE 0x100u
#define ROCK3A_SCMI_SMC_ID 0x82000010ULL
/* x1: ARMCLK rate in Hz to set, 0 to only read it. Returns x0 = SCMI status of the last message (0 = success,
 * negative SCMI error, -100 refused rate, -101 channel busy), x1 = ARMCLK rate after the call. */
#define ROCK3A_HVC_CPU_RATE 0x7777000AULL

#define SCMI_PROTOCOL_CLOCK 0x14u
#define SCMI_CLOCK_RATE_SET 0x5u
#define SCMI_CLOCK_RATE_GET 0x6u
#define SCMI_ARMCLK_ID 0u

/* Shared memory: channel status (bit 0 free), flags, length (header + payload), header, payload. */
#define SCMI_SHM_STATUS 0x04u
#define SCMI_SHM_FLAGS 0x10u
#define SCMI_SHM_LENGTH 0x14u
#define SCMI_SHM_HEADER 0x18u
#define SCMI_SHM_PAYLOAD 0x1cu
#define SCMI_SHM_FREE 1u

/* Whole MHz between the boot rate and the board DTB's highest cpu0_opp_table point; the firmware decides how it
 * makes the rate (it answers with what it set) and the kext sets vdd_cpu for the next DT point above. */
static inline int rock3a_cpu_rate_allowed(uint64_t hz) {
    return hz >= 816000000ULL && hz <= 1992000000ULL && hz % 1000000ULL == 0u;
}

static inline uint32_t scmi_header(uint32_t protocol, uint32_t message, uint32_t token) {
    return (message & 0xffu) | ((protocol & 0xffu) << 10) | ((token & 0x3ffu) << 18);
}

/* Writes one command into the channel (shm: ROCK3A_SCMI_SHMEM_SIZE bytes) and marks it busy; the caller then
 * makes the SMC. payload_words <= 4. */
static inline void scmi_put(volatile uint8_t *shm, uint32_t header, const uint32_t *payload, unsigned payload_words) {
    *(volatile uint32_t *)(shm + SCMI_SHM_FLAGS) = 0u; /* polled, no completion interrupt */
    *(volatile uint32_t *)(shm + SCMI_SHM_LENGTH) = 4u + 4u * payload_words;
    *(volatile uint32_t *)(shm + SCMI_SHM_HEADER) = header;
    for (unsigned i = 0; i < payload_words; ++i)
        *(volatile uint32_t *)(shm + SCMI_SHM_PAYLOAD + 4u * i) = payload[i];
    *(volatile uint32_t *)(shm + SCMI_SHM_STATUS) = 0u; /* busy until the platform answers */
}

static inline int scmi_free(const volatile uint8_t *shm) {
    return (*(const volatile uint32_t *)(shm + SCMI_SHM_STATUS) & SCMI_SHM_FREE) != 0u;
}

/* Response word i (0: status). */
static inline uint32_t scmi_get(const volatile uint8_t *shm, unsigned i) {
    return *(const volatile uint32_t *)(shm + SCMI_SHM_PAYLOAD + 4u * i);
}

/* CLOCK_RATE_SET payload: flags 0 (synchronous, round down), clock id, rate low/high. */
static inline void scmi_rate_set_payload(uint64_t hz, uint32_t out[4]) {
    out[0] = 0u;
    out[1] = SCMI_ARMCLK_ID;
    out[2] = (uint32_t)hz;
    out[3] = (uint32_t)(hz >> 32);
}

#endif
