/* Flat image for emulation: code, constants and data in one region. */
MEMORY { RAM (rwx) : ORIGIN = 0x20000000, LENGTH = 256K }
SECTIONS {
  .text : { *(.text*) *(.rodata*) } > RAM
  .data : { *(.data*) } > RAM
  .bss  : { __bss_start = .; *(.bss*) *(COMMON) __bss_end = .; } > RAM
}
