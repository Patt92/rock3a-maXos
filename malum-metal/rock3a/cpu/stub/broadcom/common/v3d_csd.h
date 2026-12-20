#pragma once
// ROCK 3A CPU build: compute-dispatch register fields for the unused V3D path (Mesa layout).
#define V3D_CSD_CFG012_WG_COUNT_SHIFT 16
#define V3D_CSD_CFG012_WG_OFFSET_SHIFT 0
#define V3D_CSD_CFG3_OVERLAP_WITH_PREV (1 << 26)
#define V3D_CSD_CFG3_MAX_SG_ID_SHIFT 20
#define V3D_CSD_CFG3_BATCHES_PER_SG_M1_SHIFT 12
#define V3D_CSD_CFG3_WGS_PER_SG_SHIFT 8
#define V3D_CSD_CFG3_WG_SIZE_SHIFT 0
#define V3D_CSD_CFG5_PROPAGATE_NANS (1 << 2)
#define V3D_CSD_CFG5_SINGLE_SEG (1 << 1)
#define V3D_CSD_CFG5_THREADING (1 << 0)
