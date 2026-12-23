# Needs devkitA64 and libnx. `make` leaves a ready-to-copy SD card folder in sd/.
ifeq ($(strip $(DEVKITPRO)),)
$(error Set DEVKITPRO, or build with the devkitpro/devkita64 Docker image (see README))
endif
TOPDIR := $(CURDIR)
APP_JSON := $(CURDIR)/dockview.json
include $(DEVKITPRO)/libnx/switch_rules

TARGET := dockview
TID    := 420000000000D0CC
ARCH   := -march=armv8-a+crc+crypto -mtune=cortex-a57 -mtp=soft -fPIE
CFLAGS := -g -Wall -Wextra -O2 -ffunction-sections -fdata-sections $(ARCH) -D__SWITCH__ -D_GNU_SOURCE -I$(LIBNX)/include
LDFLAGS := -specs=$(DEVKITPRO)/libnx/switch.specs -g $(ARCH) -Wl,--gc-sections
OBJ    := $(patsubst source/%.c,build/%.o,$(wildcard source/*.c))
OUT    := sd/atmosphere/contents/$(TID)

all: build/$(TARGET).nsp
	@mkdir -p $(OUT)/flags
	@cp $< $(OUT)/exefs.nsp
	@touch $(OUT)/flags/boot2.flag
	@printf '{"name":"DockView","tid":"$(TID)","requires_reboot":false}\n' > $(OUT)/toolbox.json
	@echo "Copy the contents of sd/ to the root of your SD card."

build/%.o: source/%.c $(wildcard source/*.h)
	@mkdir -p build
	$(CC) $(CFLAGS) -c $< -o $@

build/$(TARGET).elf: $(OBJ)
	$(CC) $(LDFLAGS) $^ -L$(LIBNX)/lib -lnx -o $@

build/$(TARGET).nsp: build/$(TARGET).nso build/$(TARGET).npdm

clean:
	rm -rf build sd
.PHONY: all clean
