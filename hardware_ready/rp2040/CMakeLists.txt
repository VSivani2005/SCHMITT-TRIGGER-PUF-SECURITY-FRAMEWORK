cmake_minimum_required(VERSION 3.13)

# Needs the Raspberry Pi Pico SDK: set PICO_SDK_PATH (environment or -D).
include(pico_sdk_import.cmake)

project(puf_rp2040 C CXX ASM)
set(CMAKE_C_STANDARD 11)
pico_sdk_init()

add_executable(puf_rp2040
    main.c
    ${CMAKE_CURRENT_LIST_DIR}/../../embedded/common/pufkey.c
)
pico_generate_pio_header(puf_rp2040 ${CMAKE_CURRENT_LIST_DIR}/relax.pio)
target_include_directories(puf_rp2040 PRIVATE ${CMAKE_CURRENT_LIST_DIR}/../../embedded/common)
target_link_libraries(puf_rp2040 pico_stdlib hardware_pio hardware_adc)

# Host link over USB CDC only. UART stdio would claim GP0/GP1, which are PUF inputs.
pico_enable_stdio_usb(puf_rp2040 1)
pico_enable_stdio_uart(puf_rp2040 0)
target_compile_definitions(puf_rp2040 PRIVATE PICO_STDIO_ENABLE_CRLF_SUPPORT=0)

pico_add_extra_outputs(puf_rp2040)   # -> puf_rp2040.uf2 (drag onto the Pico)
