.DEFAULT_GOAL := offline-elf
LINK_AT := 1
include Makefile

DISABLE_BT_IDLE_SHUTDOWN ?= 1
DEFINES += -DCONFIG_DISABLE_BT_IDLE_SHUTDOWN=$(DISABLE_BT_IDLE_SHUTDOWN)

.PHONY: offline-elf offline-linker-inputs
offline-elf: $(OUT_ELF)

$(OUT_ELF): offline-linker-inputs

offline-linker-inputs:
	$(CC) $(CFLAGS) $(DEFINES) $(INCLUDES) -D__LD__ -E -P cpu/br28/sdk_used_list.c -o cpu/br28/sdk_used_list.used
	$(CC) $(CFLAGS) $(DEFINES) $(INCLUDES) -D__LD__ -E -P cpu/br28/sdk_ld.c -o cpu/br28/sdk.ld
