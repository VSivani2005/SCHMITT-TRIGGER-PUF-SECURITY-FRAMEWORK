# Locates the Raspberry Pi Pico SDK (minimal version of the SDK's own
# external/pico_sdk_import.cmake). Set PICO_SDK_PATH in the environment or
# pass -DPICO_SDK_PATH=... to cmake.
if (DEFINED ENV{PICO_SDK_PATH} AND (NOT PICO_SDK_PATH))
    set(PICO_SDK_PATH $ENV{PICO_SDK_PATH})
endif ()
if (NOT PICO_SDK_PATH)
    message(FATAL_ERROR "PICO_SDK_PATH not set (git clone https://github.com/raspberrypi/pico-sdk "
                        "&& git -C pico-sdk submodule update --init)")
endif ()
get_filename_component(PICO_SDK_PATH "${PICO_SDK_PATH}" REALPATH BASE_DIR "${CMAKE_BINARY_DIR}")
if (NOT EXISTS ${PICO_SDK_PATH}/pico_sdk_init.cmake)
    message(FATAL_ERROR "No pico_sdk_init.cmake in ${PICO_SDK_PATH}")
endif ()
set(PICO_SDK_PATH ${PICO_SDK_PATH} CACHE PATH "Path to the Raspberry Pi Pico SDK" FORCE)
include(${PICO_SDK_PATH}/pico_sdk_init.cmake)
